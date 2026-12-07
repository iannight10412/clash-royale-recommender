"""Clash Royale official Proxy API client."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests
from dotenv import load_dotenv

BASE_URL = "https://proxy.royaleapi.dev/v1"
DEFAULT_PLAYER_TAG = "#2LC009JJ0"

RARITY_DEFAULT_MAX_LEVEL: dict[str, int] = {
    "common": 16,
    "rare": 14,
    "epic": 11,
    "legendary": 8,
    "champion": 6,
}

RARITY_BASE_LEVEL: dict[str, int] = {
    "common": 1,
    "rare": 3,
    "epic": 6,
    "legendary": 9,
    "champion": 11,
}

GLOBAL_MAX_CARD_LEVEL = 16

DEFAULT_TOWER_TROOP_ID = 159000000

TOWER_TROOP_CATALOG: dict[int, dict[str, Any]] = {
    159000000: {"id": 159000000, "name": "Tower Princess", "rarity": "common"},
    159000001: {"id": 159000001, "name": "Cannoneer", "rarity": "epic"},
    159000002: {"id": 159000002, "name": "Dagger Duchess", "rarity": "legendary"},
    159000004: {"id": 159000004, "name": "Royal Chef", "rarity": "legendary"},
}


def get_tower_troop_label(tower_troop_id: int | None) -> str:
    """Return English display label for a Tower Troop ID."""
    tid = int(tower_troop_id) if tower_troop_id else DEFAULT_TOWER_TROOP_ID
    info = TOWER_TROOP_CATALOG.get(tid)
    if info:
        return info["name"]
    return f"Tower Troop {tid}"


class ClashRoyaleAPIError(Exception):
    """Raised when a Clash Royale API request fails."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def normalize_tag(tag: str) -> str:
    """Normalize a player or clan tag to uppercase with leading '#'."""
    cleaned = (tag or "").strip().upper()
    if not cleaned:
        raise ValueError("Player tag cannot be empty.")
    if not cleaned.startswith("#"):
        cleaned = f"#{cleaned}"
    return cleaned


def encode_tag(tag: str) -> str:
    """URL-encode a normalized Clash Royale tag (e.g. '#2LC009JJ0' -> '%232LC009JJ0')."""
    return quote(normalize_tag(tag), safe="")


def normalize_rarity(rarity: str | None) -> str:
    """Normalize rarity strings from the API to lowercase canonical values."""
    value = (rarity or "common").strip().lower()
    if value in RARITY_DEFAULT_MAX_LEVEL:
        return value
    return "common"


def calculate_actual_level(card: dict[str, Any]) -> int:
    """Convert API relative level to in-game actual level (1-16).

    Clash Royale API reports `level` relative to each rarity's base level and
    `maxLevel` as the number of upgrade steps to reach the current cap (16).
    Using `raw_level + (GLOBAL_MAX_CARD_LEVEL - max_level)` matches
    `raw_level + (RARITY_BASE_LEVEL[rarity] - 1)` for all 5 rarities.
    """
    rarity = normalize_rarity(card.get("rarity"))
    raw_level = int(card.get("level", 1))
    max_level = card.get("maxLevel")
    if max_level is not None:
        return raw_level + (GLOBAL_MAX_CARD_LEVEL - int(max_level))
    return raw_level + (RARITY_BASE_LEVEL.get(rarity, 1) - 1)


class ClashRoyaleClient:
    """HTTP client for Clash Royale API via RoyaleAPI proxy."""

    def __init__(self, token: str | None = None, timeout: int = 15) -> None:
        env_path = Path(__file__).resolve().parent / ".env"
        load_dotenv(dotenv_path=env_path, override=False)
        self.token = (token or os.getenv("CR_API_TOKEN") or "").strip()
        if not self.token:
            raise ClashRoyaleAPIError(
                "CR_API_TOKEN is missing. Please check the .env file in the project root."
            )
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/json",
            }
        )

    def _get(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
        max_retries: int = 2,
    ) -> Any:
        url = f"{BASE_URL}{endpoint}"
        last_error: Exception | None = None

        for attempt in range(max_retries + 1):
            try:
                response = self.session.get(url, params=params, timeout=self.timeout)
            except requests.Timeout as exc:
                last_error = exc
                if attempt < max_retries:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise ClashRoyaleAPIError("API request timed out. Please try again.") from exc
            except requests.RequestException as exc:
                raise ClashRoyaleAPIError(f"Failed to connect to API server: {exc}") from exc

            status = response.status_code
            if status == 200:
                return response.json()

            if status == 429 and attempt < max_retries:
                retry_after = response.headers.get("Retry-After")
                delay = float(retry_after) if retry_after and retry_after.isdigit() else 1.0 * (attempt + 1)
                time.sleep(min(delay, 5.0))
                continue

            detail = ""
            try:
                payload = response.json()
                detail = payload.get("message") or payload.get("reason") or ""
            except ValueError:
                detail = response.text[:200]

            if status == 401:
                raise ClashRoyaleAPIError(
                    f"API authentication failed (401): invalid or expired token. {detail}", status_code=401
                )
            if status == 403:
                raise ClashRoyaleAPIError(
                    f"API access denied (403): insufficient permissions or IP mismatch. {detail}",
                    status_code=403,
                )
            if status == 404:
                raise ClashRoyaleAPIError(
                    f"Resource not found (404): please verify the player tag. {detail}", status_code=404
                )
            if status == 429:
                raise ClashRoyaleAPIError(
                    f"Rate limit exceeded (429). Please wait and try again. {detail}",
                    status_code=429,
                )
            if status >= 500:
                if attempt < max_retries:
                    time.sleep(0.8 * (attempt + 1))
                    continue
                raise ClashRoyaleAPIError(
                    f"API server error ({status}). Please try again later. {detail}",
                    status_code=status,
                )

            raise ClashRoyaleAPIError(
                f"Unexpected API status ({status}): {detail}", status_code=status
            )

        raise ClashRoyaleAPIError(f"API request failed: {last_error}")

    def get_cards(self) -> dict[int, dict[str, Any]]:
        """Fetch master card catalog from /cards and return mapping by card ID."""
        data = self._get("/cards")
        items = data.get("items", []) if isinstance(data, dict) else []
        catalog: dict[int, dict[str, Any]] = {}

        for card in items:
            card_id = int(card["id"])
            rarity = normalize_rarity(card.get("rarity"))
            max_evo_level = int(card.get("maxEvolutionLevel", 0))
            icon_urls = card.get("iconUrls") or {}
            catalog[card_id] = {
                "id": card_id,
                "name": card.get("name", f"Card {card_id}"),
                "rarity": rarity,
                "max_level": int(card.get("maxLevel") or RARITY_DEFAULT_MAX_LEVEL.get(rarity, 16)),
                "max_evolution_level": max_evo_level,
                "supports_evolution": bool(max_evo_level & 1),
                "supports_hero": bool(max_evo_level & 2),
                "elixir_cost": card.get("elixirCost"),
                "icon_url": icon_urls.get("medium", ""),
                "evo_icon_url": icon_urls.get("evolutionMedium", ""),
                "hero_icon_url": icon_urls.get("heroMedium", ""),
            }
        return catalog

    def get_player(self, tag: str = DEFAULT_PLAYER_TAG) -> dict[str, Any]:
        """Fetch player profile and normalized card inventory."""
        encoded = encode_tag(tag)
        raw = self._get(f"/players/{encoded}")

        cards_list: list[dict[str, Any]] = []
        cards_by_id: dict[int, dict[str, Any]] = {}

        for card in raw.get("cards", []):
            card_id = int(card["id"])
            rarity = normalize_rarity(card.get("rarity"))
            max_level = int(card.get("maxLevel") or RARITY_DEFAULT_MAX_LEVEL.get(rarity, 16))
            actual_level = calculate_actual_level(card)
            evo_level = int(card.get("evolutionLevel", 0))
            max_evo_level = int(card.get("maxEvolutionLevel", 0))
            icon_urls = card.get("iconUrls") or {}

            entry = {
                "id": card_id,
                "name": card.get("name", f"Card {card_id}"),
                "rarity": rarity,
                "level": int(card.get("level", 1)),
                "max_level": max_level,
                "actual_level": actual_level,
                "count": int(card.get("count", 0)),
                "evolution_level": evo_level,
                "has_evolution": bool(evo_level & 1),
                "has_hero": bool(evo_level & 2),
                "max_evolution_level": max_evo_level,
                "supports_evolution": bool(max_evo_level & 1),
                "supports_hero": bool(max_evo_level & 2),
                "elixir_cost": card.get("elixirCost"),
                "icon_url": icon_urls.get("medium", ""),
                "evo_icon_url": icon_urls.get("evolutionMedium", ""),
                "hero_icon_url": icon_urls.get("heroMedium", ""),
            }
            cards_list.append(entry)
            cards_by_id[card_id] = entry

        current_deck_ids = [int(c["id"]) for c in raw.get("currentDeck", []) if "id" in c]

        support_cards_list: list[dict[str, Any]] = []
        support_cards_by_id: dict[int, dict[str, Any]] = {}
        for sc in raw.get("supportCards", []):
            sc_id = int(sc["id"])
            rarity = normalize_rarity(sc.get("rarity"))
            max_level = int(sc.get("maxLevel") or RARITY_DEFAULT_MAX_LEVEL.get(rarity, 16))
            actual_level = calculate_actual_level(sc)
            icon_urls = sc.get("iconUrls") or {}
            sc_entry = {
                "id": sc_id,
                "name": sc.get("name", f"Tower Troop {sc_id}"),
                "rarity": rarity,
                "level": int(sc.get("level", 1)),
                "max_level": max_level,
                "actual_level": actual_level,
                "count": int(sc.get("count", 0)),
                "icon_url": icon_urls.get("medium", ""),
            }
            support_cards_list.append(sc_entry)
            support_cards_by_id[sc_id] = sc_entry

        current_support = raw.get("currentDeckSupportCards") or []
        current_tower_troop_id = (
            int(current_support[0]["id"]) if current_support and "id" in current_support[0] else DEFAULT_TOWER_TROOP_ID
        )

        return {
            "tag": raw.get("tag", normalize_tag(tag)),
            "name": raw.get("name", "Unknown Player"),
            "trophies": int(raw.get("trophies", 0)),
            "best_trophies": int(raw.get("bestTrophies", 0)),
            "exp_level": int(raw.get("expLevel", 0)),
            "arena": (raw.get("arena") or {}).get("name", ""),
            "clan": (raw.get("clan") or {}).get("name", "No Clan"),
            "current_deck": current_deck_ids,
            "current_tower_troop_id": current_tower_troop_id,
            "cards": cards_list,
            "cards_by_id": cards_by_id,
            "support_cards": support_cards_list,
            "support_cards_by_id": support_cards_by_id,
            "raw": raw,
        }

    def get_battlelog(self, tag: str = DEFAULT_PLAYER_TAG) -> list[dict[str, Any]]:
        """Fetch player's recent battle log."""
        encoded = encode_tag(tag)
        data = self._get(f"/players/{encoded}/battlelog")
        return data if isinstance(data, list) else []

    def get_top_players(self, limit: int = 50) -> list[dict[str, Any]]:
        """Fetch top global players from Path of Legends (fallback to ladder rankings)."""
        endpoints = [
            "/locations/global/pathoflegend/players",
            "/locations/global/rankings/players",
        ]
        last_error: Exception | None = None
        for endpoint in endpoints:
            try:
                data = self._get(endpoint, params={"limit": limit})
                items = data.get("items", []) if isinstance(data, dict) else []
                if items:
                    return items[:limit]
            except ClashRoyaleAPIError as exc:
                last_error = exc
                continue

        if last_error:
            raise last_error
        return []
