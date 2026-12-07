"""Manage custom player decks persisted in my_decks.json."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote

DEFAULT_MY_DECKS_PATH = Path(__file__).resolve().parent / "my_decks.json"
DEFAULT_TOWER_TROOP_ID = 159000000


def load_my_decks(filepath: Path = DEFAULT_MY_DECKS_PATH) -> list[dict[str, Any]]:
    """Load saved custom decks from my_decks.json."""
    if not filepath.exists():
        return []
    try:
        with filepath.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and isinstance(data.get("decks"), list):
            return data["decks"]
        return []
    except (json.JSONDecodeError, OSError):
        return []


def save_my_decks(decks: list[dict[str, Any]], filepath: Path = DEFAULT_MY_DECKS_PATH) -> None:
    """Persist custom decks to my_decks.json."""
    with filepath.open("w", encoding="utf-8") as f:
        json.dump(decks, f, ensure_ascii=False, indent=2)


def parse_deck_link(url_or_text: str) -> list[int]:
    """Parse 8 card IDs from an in-game Clash Royale 'Copy Deck' link.

    Supports formats such as:
    - https://link.clashroyale.com/en/?clashroyale://copyDeck?deck=26000000;26000001;...
    - https://link.clashroyale.com/deck/en?deck=26000000;26000001;...&l=Royals
    - deck=26000000;26000001;...
    """
    if not url_or_text or not url_or_text.strip():
        raise ValueError("Please paste a valid in-game Copy Deck link.")

    decoded = unquote(url_or_text.strip())
    match = re.search(r"deck=([0-9;,\s]+)", decoded, flags=re.IGNORECASE)
    if not match:
        raise ValueError("Could not find `deck=ID1;ID2;...` in the link.")

    raw_ids = re.split(r"[;,\s]+", match.group(1).strip())
    card_ids: list[int] = []
    seen: set[int] = set()
    for token in raw_ids:
        if not token:
            continue
        cid = int(token)
        if cid not in seen:
            seen.add(cid)
            card_ids.append(cid)

    if len(card_ids) != 8:
        raise ValueError(f"Parsed {len(card_ids)} unique cards; a standard deck requires exactly 8 cards.")

    return card_ids


def parse_tower_troop_from_link(url_or_text: str) -> int | None:
    """Extract optional Tower Troop ID (`tt=...`) from a Clash Royale deck share link."""
    if not url_or_text:
        return None
    decoded = unquote(url_or_text.strip())
    match = re.search(r"[?&]tt=(\d+)", decoded, flags=re.IGNORECASE)
    return int(match.group(1)) if match else None


def validate_deck_cards(
    card_ids: list[int],
    card_catalog: dict[int, dict[str, Any]] | None = None,
) -> list[int]:
    """Validate that a deck contains exactly 8 unique valid card IDs."""
    cleaned: list[int] = []
    seen: set[int] = set()
    for cid in card_ids:
        int_id = int(cid)
        if int_id not in seen:
            seen.add(int_id)
            cleaned.append(int_id)

    if len(cleaned) != 8:
        raise ValueError(f"A deck must contain exactly 8 unique cards (got {len(cleaned)}).")

    if card_catalog is not None:
        unknown = [cid for cid in cleaned if cid not in card_catalog]
        if unknown:
            raise ValueError(f"Unknown card IDs detected: {unknown}.")

    return cleaned


def add_deck(
    name: str,
    card_ids: list[int],
    source: str = "manual",
    card_catalog: dict[int, dict[str, Any]] | None = None,
    tower_troop_id: int | None = None,
    filepath: Path = DEFAULT_MY_DECKS_PATH,
) -> dict[str, Any]:
    """Add a new custom deck and save to my_decks.json."""
    deck_name = (name or "").strip()
    if not deck_name:
        raise ValueError("Please enter a deck name.")

    validated_ids = validate_deck_cards(card_ids, card_catalog=card_catalog)
    decks = load_my_decks(filepath)

    new_deck = {
        "id": uuid.uuid4().hex[:8],
        "name": deck_name,
        "card_ids": validated_ids,
        "tower_troop_id": int(tower_troop_id) if tower_troop_id else DEFAULT_TOWER_TROOP_ID,
        "source": source,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    decks.append(new_deck)
    save_my_decks(decks, filepath)
    return new_deck


def update_deck(
    deck_id: str,
    name: str | None = None,
    card_ids: list[int] | None = None,
    tower_troop_id: int | None = None,
    card_catalog: dict[int, dict[str, Any]] | None = None,
    filepath: Path = DEFAULT_MY_DECKS_PATH,
) -> bool:
    """Update an existing custom deck's name, cards, and/or Tower Troop."""
    decks = load_my_decks(filepath)
    for deck in decks:
        if deck.get("id") == deck_id:
            if name is not None:
                cleaned_name = name.strip()
                if not cleaned_name:
                    raise ValueError("Deck name cannot be empty.")
                deck["name"] = cleaned_name
            if card_ids is not None:
                deck["card_ids"] = validate_deck_cards(card_ids, card_catalog=card_catalog)
            if tower_troop_id is not None:
                deck["tower_troop_id"] = int(tower_troop_id)
            save_my_decks(decks, filepath)
            return True
    return False


def delete_deck(deck_id: str, filepath: Path = DEFAULT_MY_DECKS_PATH) -> bool:
    """Delete a custom deck by ID."""
    decks = load_my_decks(filepath)
    remaining = [d for d in decks if d.get("id") != deck_id]
    if len(remaining) == len(decks):
        return False
    save_my_decks(remaining, filepath)
    return True


def extract_recent_decks_from_battlelog(battlelog: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extract unique 8-card decks used by the player in recent battlelog."""
    grouped: dict[tuple[int, ...], dict[str, Any]] = {}

    for battle in battlelog:
        team = battle.get("team") or []
        opponent = battle.get("opponent") or []
        if not team or not opponent:
            continue

        player_entry = team[0]
        cards = player_entry.get("cards") or []
        if len(cards) != 8:
            continue

        card_ids = [int(c["id"]) for c in cards if "id" in c]
        if len(set(card_ids)) != 8:
            continue

        deck_key = tuple(sorted(card_ids))
        player_crowns = int(player_entry.get("crowns", 0))
        opp_crowns = int(opponent[0].get("crowns", 0))
        battle_time = battle.get("battleTime", "")
        # Only the first 3 deck slots are active Evolution / Hero slots
        active_slots = cards[:3]
        evo_ids = [int(c["id"]) for c in active_slots if int(c.get("evolutionLevel", 0)) & 1]
        hero_ids = [int(c["id"]) for c in active_slots if int(c.get("evolutionLevel", 0)) & 2]
        support_cards = player_entry.get("supportCards") or []
        tower_troop_id = (
            int(support_cards[0]["id"])
            if support_cards and "id" in support_cards[0]
            else DEFAULT_TOWER_TROOP_ID
        )

        if deck_key not in grouped:
            grouped[deck_key] = {
                "card_ids": card_ids,
                "tower_troop_id": tower_troop_id,
                "games": 0,
                "wins": 0,
                "losses": 0,
                "draws": 0,
                "last_played": battle_time,
                "evo_card_ids": evo_ids,
                "hero_card_ids": hero_ids,
                "battle_types": set(),
            }

        stats = grouped[deck_key]
        stats["games"] += 1
        if player_crowns > opp_crowns:
            stats["wins"] += 1
        elif player_crowns < opp_crowns:
            stats["losses"] += 1
        else:
            stats["draws"] += 1

        if battle_time > stats["last_played"]:
            stats["last_played"] = battle_time
            stats["card_ids"] = card_ids
            stats["tower_troop_id"] = tower_troop_id
            stats["evo_card_ids"] = evo_ids
            stats["hero_card_ids"] = hero_ids
        if battle.get("type"):
            stats["battle_types"].add(battle["type"])

    results: list[dict[str, Any]] = []
    for stats in grouped.values():
        decided = stats["wins"] + stats["losses"]
        win_rate = (stats["wins"] / decided) if decided > 0 else 0.0
        results.append(
            {
                "card_ids": stats["card_ids"],
                "tower_troop_id": stats["tower_troop_id"],
                "games": stats["games"],
                "wins": stats["wins"],
                "losses": stats["losses"],
                "draws": stats["draws"],
                "win_rate": round(win_rate, 4),
                "last_played": stats["last_played"],
                "evo_card_ids": stats["evo_card_ids"],
                "hero_card_ids": stats["hero_card_ids"],
                "battle_types": sorted(stats["battle_types"]),
            }
        )

    results.sort(key=lambda item: (item["games"], item["last_played"]), reverse=True)
    return results
