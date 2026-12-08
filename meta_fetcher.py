"""Fetch and cache top-50 global ladder Meta decks into meta_decks.json."""

from __future__ import annotations

import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from api_client import ClashRoyaleAPIError, ClashRoyaleClient

DEFAULT_META_DECKS_PATH = Path(__file__).resolve().parent / "meta_decks.json"
RANKED_BATTLE_TYPES = {"pathOfLegend", "PvP"}


def load_meta_decks(filepath: Path = DEFAULT_META_DECKS_PATH) -> dict[str, Any] | None:
    """Load cached meta decks data from meta_decks.json if available."""
    if not filepath.exists():
        return None
    try:
        with filepath.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("decks"), list):
            return data
        return None
    except (json.JSONDecodeError, OSError):
        return None


def save_meta_decks(data: dict[str, Any], filepath: Path = DEFAULT_META_DECKS_PATH) -> None:
    """Write meta deck summary to meta_decks.json."""
    with filepath.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _extract_active_slot_forms(cards: list[dict[str, Any]]) -> tuple[list[int], list[int]]:
    """Identify active Evolution (bit 1) and Hero (bit 2) cards from the first 3 deck slots only."""
    evo_ids: list[int] = []
    hero_ids: list[int] = []
    for card in cards[:3]:
        evo_lv = int(card.get("evolutionLevel", 0))
        cid = int(card["id"])
        if evo_lv & 1:
            evo_ids.append(cid)
        if evo_lv & 2:
            hero_ids.append(cid)
    return evo_ids, hero_ids


def fetch_and_save_meta_decks(
    client: ClashRoyaleClient,
    top_n: int = 50,
    request_delay: float = 0.15,
    progress_callback: Callable[[int, int, str], None] | None = None,
    filepath: Path = DEFAULT_META_DECKS_PATH,
) -> dict[str, Any]:
    """Fetch battlelogs from top N global players, aggregate ranked Meta decks, and cache."""
    if progress_callback:
        progress_callback(0, top_n, f"Fetching Top {top_n} global leaderboard...")

    top_players = client.get_top_players(limit=top_n)
    total_players = len(top_players)

    seen_battles: set[tuple[str, str, str]] = set()
    deck_stats: dict[tuple[int, ...], dict[str, Any]] = {}

    players_sampled = 0
    players_failed = 0
    battles_analyzed = 0
    total_deck_appearances = 0

    for idx, player in enumerate(top_players, start=1):
        tag = player.get("tag", "")
        name = player.get("name", tag)
        if progress_callback:
            progress_callback(idx, total_players, f"Fetching battlelog {idx}/{total_players}: {name}")

        if not tag:
            continue

        try:
            battlelog = client.get_battlelog(tag)
            players_sampled += 1
        except ClashRoyaleAPIError:
            players_failed += 1
            time.sleep(request_delay * 2)
            continue

        for battle in battlelog:
            if battle.get("type") not in RANKED_BATTLE_TYPES:
                continue

            team = battle.get("team") or []
            opponent = battle.get("opponent") or []
            if len(team) != 1 or len(opponent) != 1:
                continue

            p1 = team[0]
            p2 = opponent[0]
            p1_cards = p1.get("cards") or []
            p2_cards = p2.get("cards") or []
            if len(p1_cards) != 8 or len(p2_cards) != 8:
                continue

            # Deduplicate mirror battlelogs between two top-50 players
            tags_pair = sorted([p1.get("tag", ""), p2.get("tag", "")])
            battle_key = (battle.get("battleTime", ""), tags_pair[0], tags_pair[1])
            if battle_key in seen_battles:
                continue
            seen_battles.add(battle_key)
            battles_analyzed += 1

            p1_crowns = int(p1.get("crowns", 0))
            p2_crowns = int(p2.get("crowns", 0))

            for side_entry, side_cards, my_crowns, opp_crowns in (
                (p1, p1_cards, p1_crowns, p2_crowns),
                (p2, p2_cards, p2_crowns, p1_crowns),
            ):
                card_ids = [int(c["id"]) for c in side_cards if "id" in c]
                if len(set(card_ids)) != 8:
                    continue

                deck_key = tuple(sorted(card_ids))
                if deck_key not in deck_stats:
                    deck_stats[deck_key] = {
                        "card_ids": list(deck_key),
                        "usage_count": 0,
                        "wins": 0,
                        "losses": 0,
                        "draws": 0,
                        "evo_counter": Counter(),
                        "hero_counter": Counter(),
                        "tower_troop_counter": Counter(),
                    }

                entry = deck_stats[deck_key]
                entry["usage_count"] += 1
                total_deck_appearances += 1

                if my_crowns > opp_crowns:
                    entry["wins"] += 1
                elif my_crowns < opp_crowns:
                    entry["losses"] += 1
                else:
                    entry["draws"] += 1

                evo_ids, hero_ids = _extract_active_slot_forms(side_cards)
                for evo_id in evo_ids:
                    entry["evo_counter"][evo_id] += 1
                for hero_id in hero_ids:
                    entry["hero_counter"][hero_id] += 1

                support_cards = side_entry.get("supportCards") or []
                if support_cards and "id" in support_cards[0]:
                    entry["tower_troop_counter"][int(support_cards[0]["id"])] += 1

        if idx < total_players and request_delay > 0:
            time.sleep(request_delay)

    # Keep all observed ranked decks (up to 300) so even niche/off-meta core cards can be matched
    decks_output: list[dict[str, Any]] = []

    for entry in deck_stats.values():
        usage = entry["usage_count"]
        if usage < 1:
            continue

        decided = entry["wins"] + entry["losses"]
        win_rate = (entry["wins"] / decided) if decided > 0 else 0.5
        usage_rate = (usage / total_deck_appearances) if total_deck_appearances > 0 else 0.0

        # Only 3 total special slots exist in a Clash Royale deck (slots 0, 1, 2).
        # Pick up to 3 most-used (card_id, form) entries with >= 30% appearance in this deck.
        special_candidates: list[tuple[int, int, str]] = []
        for cid, cnt in entry["evo_counter"].items():
            if cnt / usage >= 0.30:
                special_candidates.append((cnt, cid, "evo"))
        for cid, cnt in entry["hero_counter"].items():
            if cnt / usage >= 0.30:
                special_candidates.append((cnt, cid, "hero"))
        special_candidates.sort(key=lambda x: x[0], reverse=True)

        core_evos: list[int] = []
        core_heroes: list[int] = []
        used_slot_cards: list[int] = []
        for _cnt, cid, form in special_candidates:
            if cid in used_slot_cards:
                continue
            if len(used_slot_cards) >= 3:
                break
            used_slot_cards.append(cid)
            if form == "evo":
                core_evos.append(cid)
            else:
                core_heroes.append(cid)

        # Place active Evo / Hero cards in the first 3 slots so UI displays them in slots 1-3
        remaining_cards = [cid for cid in entry["card_ids"] if cid not in used_slot_cards]
        ordered_card_ids = used_slot_cards + remaining_cards

        top_tower = entry["tower_troop_counter"].most_common(1)
        tower_troop_id = top_tower[0][0] if top_tower else 159000000

        # Composite popularity + win-rate score for ranking meta decks
        meta_score = usage * (0.4 + win_rate)

        decks_output.append(
            {
                "card_ids": ordered_card_ids,
                "evo_card_ids": core_evos,
                "hero_card_ids": core_heroes,
                "tower_troop_id": tower_troop_id,
                "usage_count": usage,
                "usage_rate": round(usage_rate, 5),
                "wins": entry["wins"],
                "losses": entry["losses"],
                "draws": entry["draws"],
                "win_rate": round(win_rate, 4),
                "meta_score": round(meta_score, 3),
            }
        )

    decks_output.sort(key=lambda d: (d["meta_score"], d["usage_count"], d["win_rate"]), reverse=True)
    decks_output = decks_output[:300]

    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "top_n": top_n,
        "players_sampled": players_sampled,
        "players_failed": players_failed,
        "battles_analyzed": battles_analyzed,
        "total_deck_appearances": total_deck_appearances,
        "decks": decks_output,
    }
    save_meta_decks(payload, filepath)
    return payload


if __name__ == "__main__":
    c = ClashRoyaleClient()
    res = fetch_and_save_meta_decks(c, top_n=50, request_delay=0.15)
    print(
        f"Meta updated: players={res['players_sampled']}/{res['top_n']}, "
        f"battles={res['battles_analyzed']}, decks={len(res['decks'])}"
    )
