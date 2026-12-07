"""Mid-ladder empirical level-impact collector for Clash Royale.

Samples mid-ladder players (where card level differences occur frequently),
isolates each card's level advantage/disadvantage relative to the other 7 cards
in the same deck, and estimates empirical level-dependency multipliers stored
in `level_impact.json`.
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from api_client import (
    ClashRoyaleAPIError,
    ClashRoyaleClient,
    calculate_actual_level,
)

DEFAULT_LEVEL_IMPACT_PATH = Path(__file__).resolve().parent / "level_impact.json"
LADDER_TYPES = {"PvP", "pathOfLegend"}


def load_level_impact(filepath: Path = DEFAULT_LEVEL_IMPACT_PATH) -> dict[str, Any] | None:
    """Load cached empirical level impact data if available."""
    if not filepath.exists():
        return None
    try:
        with filepath.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("cards"), dict):
            return data
        return None
    except (json.JSONDecodeError, OSError):
        return None


def save_level_impact(data: dict[str, Any], filepath: Path = DEFAULT_LEVEL_IMPACT_PATH) -> None:
    """Persist empirical level impact data to level_impact.json."""
    with filepath.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _discover_mid_ladder_player_tags(
    client: ClashRoyaleClient,
    target_players: int = 100,
    min_trophies: int = 9000,
    max_trophies: int = 14500,
    request_delay: float = 0.12,
) -> list[str]:
    """Discover active upper-mid / near-top ladder players where Meta cards & level gaps coexist."""
    tags: list[str] = []
    seen: set[str] = set()

    # Search active higher-score clans to find 9,000-14,500 trophy players using Meta decks
    queries = ["royale", "clash", "king", "dragon", "elite", "nova", "pro", "legend"]
    clan_tags: list[str] = []
    seen_clans: set[str] = set()

    for q in queries:
        if len(clan_tags) >= 24:
            break
        try:
            data = client._get(
                "/clans",
                params={"name": q, "minMembers": 35, "minScore": 45000, "limit": 10},
            )
            for clan in data.get("items", []):
                ctag = clan.get("tag")
                if ctag and ctag not in seen_clans:
                    seen_clans.add(ctag)
                    clan_tags.append(ctag)
            time.sleep(request_delay)
        except ClashRoyaleAPIError:
            continue

    from urllib.parse import quote

    for ctag in clan_tags:
        if len(tags) >= target_players:
            break
        try:
            encoded = quote(ctag, safe="")
            data = client._get(f"/clans/{encoded}/members")
            for member in data.get("items", []):
                trophies = int(member.get("trophies", 0))
                ptag = member.get("tag")
                if ptag and ptag not in seen and min_trophies <= trophies <= max_trophies:
                    seen.add(ptag)
                    tags.append(ptag)
                    if len(tags) >= target_players:
                        break
            time.sleep(request_delay)
        except ClashRoyaleAPIError:
            continue

    return tags


def fetch_and_save_level_impact(
    client: ClashRoyaleClient,
    target_players: int = 80,
    request_delay: float = 0.12,
    progress_callback: Callable[[int, int, str], None] | None = None,
    filepath: Path = DEFAULT_LEVEL_IMPACT_PATH,
) -> dict[str, Any]:
    """Collect mid-ladder battlelogs and estimate empirical per-card level dependency."""
    if progress_callback:
        progress_callback(0, target_players, "Discovering mid-ladder players...")

    player_tags = _discover_mid_ladder_player_tags(
        client=client,
        target_players=target_players,
        request_delay=request_delay,
    )

    seen_battles: set[tuple[str, str, str]] = set()
    # Per card name: track wins/games when card is relatively under-leveled vs over-leveled
    # relative to the other 7 cards in the same deck (controlling for whole-deck level gap).
    stats: dict[str, dict[str, float]] = defaultdict(
        lambda: {
            "under_games": 0.0,
            "under_wins": 0.0,
            "even_games": 0.0,
            "even_wins": 0.0,
            "over_games": 0.0,
            "over_wins": 0.0,
        }
    )

    players_sampled = 0
    battles_analyzed = 0
    level_diff_battles = 0

    total = len(player_tags)
    for idx, tag in enumerate(player_tags, start=1):
        if progress_callback:
            progress_callback(idx, total, f"Sampling player {idx}/{total} ({tag})")
        try:
            battlelog = client.get_battlelog(tag)
            players_sampled += 1
        except ClashRoyaleAPIError:
            time.sleep(request_delay * 2)
            continue

        for battle in battlelog:
            if battle.get("type") not in LADDER_TYPES:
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

            pair = sorted([p1.get("tag", ""), p2.get("tag", "")])
            bkey = (battle.get("battleTime", ""), pair[0], pair[1])
            if bkey in seen_battles:
                continue
            seen_battles.add(bkey)
            battles_analyzed += 1

            p1_crowns = int(p1.get("crowns", 0))
            p2_crowns = int(p2.get("crowns", 0))
            if p1_crowns == p2_crowns:
                continue

            p1_levels = [calculate_actual_level(c) for c in p1_cards]
            p2_levels = [calculate_actual_level(c) for c in p2_cards]

            # Skip battles where all 16 cards are identical level (no level-diff signal)
            if len(set(p1_levels + p2_levels)) == 1:
                continue
            level_diff_battles += 1

            for side_cards, side_levels, opp_levels, won in (
                (p1_cards, p1_levels, p2_levels, p1_crowns > p2_crowns),
                (p2_cards, p2_levels, p1_levels, p2_crowns > p1_crowns),
            ):
                opp_avg = sum(opp_levels) / 8.0
                total_side = sum(side_levels)
                win_val = 1.0 if won else 0.0

                for i, card in enumerate(side_cards):
                    cname = card.get("name")
                    if not cname:
                        continue
                    c_lv = side_levels[i]
                    other7_avg = (total_side - c_lv) / 7.0
                    # Isolate this card's level relative to the rest of its own deck
                    # AND only use battles where whole-deck gap isn't extreme (|other7 - opp_avg| <= 1.5)
                    if abs(other7_avg - opp_avg) > 1.5:
                        continue

                    rel_delta = c_lv - other7_avg
                    entry = stats[cname]
                    if rel_delta <= -0.6:
                        entry["under_games"] += 1.0
                        entry["under_wins"] += win_val
                    elif rel_delta >= 0.6:
                        entry["over_games"] += 1.0
                        entry["over_wins"] += win_val
                    else:
                        entry["even_games"] += 1.0
                        entry["even_wins"] += win_val

        if idx < total and request_delay > 0:
            time.sleep(request_delay)

    # Convert per-card empirical win-rate sensitivity into bounded multipliers (0.65 .. 1.35)
    cards_output: dict[str, dict[str, Any]] = {}
    for cname, s in sorted(stats.items()):
        u_g = int(s["under_games"])
        o_g = int(s["over_games"])
        e_g = int(s["even_games"])
        effective_n = min(u_g, o_g) * 2 + min(u_g, e_g)

        if u_g >= 5 and (o_g >= 5 or e_g >= 5):
            u_wr = s["under_wins"] / u_g
            ref_wr = (
                (s["over_wins"] + s["even_wins"]) / (o_g + e_g)
                if (o_g + e_g) > 0
                else 0.5
            )
            # Positive delta_wr means being under-leveled hurts win rate more
            delta_wr = ref_wr - u_wr
            # Center around ~0.04 average drop -> 1.00; clamp to [0.65, 1.35]
            raw_mult = 1.0 + (delta_wr - 0.04) * 3.0
            emp_mult = max(0.65, min(1.35, raw_mult))
            confidence = round(effective_n / (effective_n + 30.0), 3)

            cards_output[cname] = {
                "empirical_multiplier": round(emp_mult, 3),
                "delta_wr": round(delta_wr, 4),
                "under_games": u_g,
                "over_games": o_g,
                "even_games": e_g,
                "confidence": confidence,
            }

    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "players_sampled": players_sampled,
        "battles_analyzed": battles_analyzed,
        "level_diff_battles": level_diff_battles,
        "cards_estimated": len(cards_output),
        "cards": cards_output,
    }
    save_level_impact(payload, filepath)
    return payload


if __name__ == "__main__":
    c = ClashRoyaleClient()
    result = fetch_and_save_level_impact(c, target_players=100, request_delay=0.12)
    print(
        f"Done! players={result['players_sampled']}, battles={result['battles_analyzed']}, "
        f"level_diff_battles={result['level_diff_battles']}, cards_estimated={result['cards_estimated']}"
    )
