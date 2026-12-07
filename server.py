"""FastAPI web server wrapping the Clash Royale recommendation engine.

Keeps all existing files intact (app.py, api_client.py, recommender.py, etc.)
and serves both REST JSON endpoints (/api/*) and a local web UI (/).
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from api_client import (
    ClashRoyaleAPIError,
    ClashRoyaleClient,
    DEFAULT_PLAYER_TAG,
    DEFAULT_TOWER_TROOP_ID,
    TOWER_TROOP_CATALOG,
    get_tower_troop_label,
    normalize_tag,
)
from meta_fetcher import fetch_and_save_meta_decks, load_meta_decks
from my_decks_manager import (
    extract_recent_decks_from_battlelog,
    load_my_decks,
    parse_deck_link,
    parse_tower_troop_from_link,
)
from recommender import (
    RARITY_LABELS_ZH,
    RARITY_ORDER,
    analyze_my_deck_bottlenecks,
    build_card_metrics,
    compute_account_gold_summary,
    get_core_support_upgrade_recommendations,
    get_next_meta_deck_recommendations,
    get_top_upgrade_priorities,
    get_wildcard_recommendations_by_rarity,
)

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"

app = FastAPI(
    title="Clash Royale Card & Deck Planner API",
    version="1.0.0",
)

# Simple in-memory TTL cache for local server preview
_cards_cache: dict[str, Any] = {"ts": 0.0, "data": None}
_player_cache: dict[str, dict[str, Any]] = {}
_client: ClashRoyaleClient | None = None

CARDS_TTL_SEC = 3600
PLAYER_TTL_SEC = 300


def get_client() -> ClashRoyaleClient:
    global _client
    if _client is None:
        _client = ClashRoyaleClient()
    return _client


def get_cached_cards() -> dict[int, dict[str, Any]]:
    now = time.time()
    if _cards_cache["data"] is not None and (now - _cards_cache["ts"]) < CARDS_TTL_SEC:
        return _cards_cache["data"]
    data = get_client().get_cards()
    _cards_cache["data"] = data
    _cards_cache["ts"] = now
    return data


def get_cached_player_and_battlelog(tag: str, force_refresh: bool = False) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    norm_tag = normalize_tag(tag)
    now = time.time()
    entry = _player_cache.get(norm_tag)
    if not force_refresh and entry and (now - entry["ts"]) < PLAYER_TTL_SEC:
        return entry["player"], entry["battlelog"]
    client = get_client()
    player = client.get_player(norm_tag)
    battlelog = client.get_battlelog(norm_tag)
    _player_cache[norm_tag] = {"ts": now, "player": player, "battlelog": battlelog}
    return player, battlelog


class CustomDeckPayload(BaseModel):
    id: str
    name: str
    card_ids: list[int]
    tower_troop_id: int = DEFAULT_TOWER_TROOP_ID


class AnalyzeRequest(BaseModel):
    player_tag: str = DEFAULT_PLAYER_TAG
    force_refresh: bool = False
    use_level_dependency: bool = True
    available_evo_shards: int = Field(default=0, ge=0, le=60)
    ignore_special_penalty: bool = False
    required_core_ids: list[int] = Field(default_factory=list)
    my_decks: list[CustomDeckPayload] = Field(default_factory=list)


class ParseLinkRequest(BaseModel):
    link: str


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/catalog")
def get_catalog() -> dict[str, Any]:
    try:
        cards = get_cached_cards()
    except ClashRoyaleAPIError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

    meta = load_meta_decks() or {}
    meta_freq: dict[int, int] = {}
    for md in meta.get("decks", []):
        for cid in set(md.get("card_ids", [])):
            meta_freq[int(cid)] = meta_freq.get(int(cid), 0) + 1

    cards_list = sorted(
        [
            {**card, "meta_deck_count": meta_freq.get(cid, 0)}
            for cid, card in cards.items()
        ],
        key=lambda c: (-c["meta_deck_count"], c["name"]),
    )
    return {
        "cards": cards_list,
        "tower_troops": list(TOWER_TROOP_CATALOG.values()),
        "rarities": [{"key": r, "label": RARITY_LABELS_ZH[r]} for r in RARITY_ORDER],
        "meta_summary": {
            "updated_at": meta.get("updated_at"),
            "deck_count": len(meta.get("decks", [])),
            "battles_analyzed": meta.get("battles_analyzed", 0),
        },
        "local_saved_decks": load_my_decks(),
    }


@app.post("/api/parse-deck-link")
def api_parse_deck_link(req: ParseLinkRequest) -> dict[str, Any]:
    try:
        card_ids = parse_deck_link(req.link)
        tt_id = parse_tower_troop_from_link(req.link)
        cards = get_cached_cards()
        unknown = [cid for cid in card_ids if cid not in cards]
        if unknown:
            raise ValueError(f"Unknown card IDs: {unknown}")
        return {
            "card_ids": card_ids,
            "tower_troop_id": tt_id if tt_id in TOWER_TROOP_CATALOG else None,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ClashRoyaleAPIError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc


@app.post("/api/meta/refresh")
def api_refresh_meta() -> dict[str, Any]:
    try:
        meta = fetch_and_save_meta_decks(get_client(), top_n=50, request_delay=0.12)
        return {
            "updated_at": meta.get("updated_at"),
            "deck_count": len(meta.get("decks", [])),
            "battles_analyzed": meta.get("battles_analyzed", 0),
            "players_sampled": meta.get("players_sampled", 0),
        }
    except ClashRoyaleAPIError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc


@app.post("/api/analyze")
def api_analyze(req: AnalyzeRequest) -> dict[str, Any]:
    try:
        card_catalog = get_cached_cards()
        player_data, battlelog = get_cached_player_and_battlelog(
            req.player_tag, force_refresh=req.force_refresh
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ClashRoyaleAPIError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

    meta_data = load_meta_decks()
    my_decks_dicts = [d.model_dump() for d in req.my_decks]

    card_metrics = build_card_metrics(
        player_data=player_data,
        card_catalog=card_catalog,
        my_decks=my_decks_dicts,
        battlelog=battlelog,
        meta_data=meta_data,
    )
    account_gold = compute_account_gold_summary(card_metrics)
    all_upgrades = get_top_upgrade_priorities(
        card_metrics, top_n=None, use_level_dependency=req.use_level_dependency
    )
    wildcards_by_rarity = get_wildcard_recommendations_by_rarity(
        card_metrics, top_per_rarity=3, use_level_dependency=req.use_level_dependency
    )

    my_decks_analyzed = []
    for d in my_decks_dicts:
        analysis = analyze_my_deck_bottlenecks(
            d, card_metrics, card_catalog, use_level_dependency=req.use_level_dependency
        )
        my_decks_analyzed.append(
            {
                **d,
                "tower_troop_name": get_tower_troop_label(d.get("tower_troop_id")),
                "analysis": analysis,
            }
        )

    recent_decks = extract_recent_decks_from_battlelog(battlelog)[:8]
    for rd in recent_decks:
        rd["tower_troop_name"] = get_tower_troop_label(rd.get("tower_troop_id"))

    next_decks = get_next_meta_deck_recommendations(
        player_data=player_data,
        card_catalog=card_catalog,
        my_decks=my_decks_dicts,
        meta_data=meta_data,
        available_evo_shards=req.available_evo_shards,
        top_n=5,
        required_core_ids=req.required_core_ids,
        ignore_special_penalty=req.ignore_special_penalty,
    )
    for nd in next_decks:
        nd["tower_troop_name"] = get_tower_troop_label(nd.get("tower_troop_id"))

    core_support = (
        get_core_support_upgrade_recommendations(
            matched_decks=next_decks,
            card_metrics=card_metrics,
            core_ids=req.required_core_ids,
            top_n=8,
            use_level_dependency=req.use_level_dependency,
        )
        if req.required_core_ids
        else []
    )

    return {
        "player": {
            "tag": player_data["tag"],
            "name": player_data["name"],
            "trophies": player_data["trophies"],
            "best_trophies": player_data["best_trophies"],
            "exp_level": player_data["exp_level"],
            "clan": player_data["clan"],
            "owned_cards": len(player_data["cards"]),
            "total_cards": len(card_catalog),
            "evos_unlocked": sum(1 for c in player_data["cards"] if c["has_evolution"]),
            "heroes_unlocked": sum(1 for c in player_data["cards"] if c.get("has_hero")),
            "cards_by_id": {str(k): v for k, v in player_data["cards_by_id"].items()},
            "support_cards": player_data.get("support_cards", []),
            "support_cards_by_id": {
                str(k): v for k, v in player_data.get("support_cards_by_id", {}).items()
            },
        },
        "account_gold": account_gold,
        "meta_summary": {
            "updated_at": (meta_data or {}).get("updated_at"),
            "deck_count": len((meta_data or {}).get("decks", [])),
            "battles_analyzed": (meta_data or {}).get("battles_analyzed", 0),
        },
        "all_upgrades": all_upgrades,
        "wildcards_by_rarity": wildcards_by_rarity,
        "my_decks_analyzed": my_decks_analyzed,
        "recent_decks": recent_decks,
        "next_decks": next_decks,
        "core_support": core_support,
    }


@app.get("/", response_class=HTMLResponse)
def serve_index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")
