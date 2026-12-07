"""Recommendation engine for Clash Royale card upgrades, wild cards, and next Meta decks."""

from __future__ import annotations

from collections import Counter
from typing import Any

from level_impact_fetcher import load_level_impact

RARITY_ORDER = ["common", "rare", "epic", "legendary", "champion"]

RARITY_LABELS_ZH: dict[str, str] = {
    "common": "Common",
    "rare": "Rare",
    "epic": "Epic",
    "legendary": "Legendary",
    "champion": "Champion",
}

RARITY_BASE_LEVEL: dict[str, int] = {
    "common": 1,
    "rare": 3,
    "epic": 6,
    "legendary": 9,
    "champion": 11,
}

MAX_CARD_LEVEL = 16

# Copies required to upgrade from actual_level -> actual_level + 1 (up to Lv 16)
UPGRADE_COSTS: dict[str, dict[int, int]] = {
    "common": {
        1: 2,
        2: 4,
        3: 10,
        4: 20,
        5: 50,
        6: 100,
        7: 200,
        8: 400,
        9: 800,
        10: 1000,
        11: 1500,
        12: 3000,
        13: 5000,
        14: 5500,
        15: 7500,
    },
    "rare": {
        3: 2,
        4: 4,
        5: 10,
        6: 20,
        7: 50,
        8: 100,
        9: 200,
        10: 400,
        11: 500,
        12: 750,
        13: 1250,
        14: 1000,
        15: 1400,
    },
    "epic": {
        6: 2,
        7: 4,
        8: 10,
        9: 20,
        10: 40,
        11: 50,
        12: 100,
        13: 200,
        14: 130,
        15: 180,
    },
    "legendary": {
        9: 2,
        10: 4,
        11: 6,
        12: 10,
        13: 20,
        14: 14,
        15: 20,
    },
    "champion": {
        11: 2,
        12: 8,
        13: 20,
        14: 11,
        15: 15,
    },
}

# Gold cost per upgrade step (actual_level -> actual_level + 1, Lv 16 update)
GOLD_UPGRADE_COSTS: dict[int, int] = {
    1: 5,
    2: 20,
    3: 50,
    4: 150,
    5: 400,
    6: 1000,
    7: 2000,
    8: 4000,
    9: 8000,
    10: 15000,
    11: 25000,
    12: 40000,
    13: 60000,
    14: 90000,
    15: 120000,
}

# Relative effort weight per single copy across rarities (for cross-rarity deck cost comparison)
RARITY_EFFORT_PER_COPY: dict[str, float] = {
    "common": 1.0,
    "rare": 4.0,
    "epic": 20.0,
    "legendary": 200.0,
    "champion": 400.0,
}

EVO_SHARDS_PER_UNLOCK = 6

# Level dependency tiers: how much card level affects real in-game interactions
HIGH_LEVEL_DEPENDENCY_CARDS: set[str] = {
    # Key spells with strict level breakpoints
    "The Log",
    "Zap",
    "Fireball",
    "Poison",
    "Arrows",
    "Barbarian Barrel",
    "Giant Snowball",
    "Lightning",
    "Rocket",
    "Void",
    "Earthquake",
    "Mirror",
    # Win conditions / primary damage cores
    "Hog Rider",
    "Royal Hogs",
    "Royal Giant",
    "Goblin Barrel",
    "Goblin Drill",
    "Balloon",
    "Graveyard",
    "X-Bow",
    "Mortar",
    "Miner",
    "Wall Breakers",
    "Battle Ram",
    "Ram Rider",
    "Golem",
    "Lava Hound",
    "Electro Giant",
    "Goblin Giant",
    "Giant",
    "Elixir Golem",
    "Three Musketeers",
    "Sparky",
    "Mega Knight",
    "P.E.K.K.A",
    "Skeleton Barrel",
    "Suspicious Bush",
    "Rune Giant",
    "Royal Recruits",
    # Spell-sensitive / key ranged troops where -1 level gets one-shot
    "Musketeer",
    "Wizard",
    "Ice Wizard",
    "Electro Wizard",
    "Mother Witch",
    "Princess",
    "Dart Goblin",
    "Firecracker",
    "Magic Archer",
    "Flying Machine",
    "Zappies",
    "Archers",
    "Goblin Gang",
    "Furnace",
    "Little Prince",
    "Archer Queen",
}

LOW_LEVEL_DEPENDENCY_CARDS: set[str] = {
    # Pure cycle / distraction / utility spells where mechanics matter far more than stats (0.65)
    "Skeletons",
    "Tornado",
    "Freeze",
    "Rage",
    "Clone",
    "Tombstone",
    "Skeleton Army",
    "Elixir Collector",
}

MODERATE_LOW_LEVEL_DEPENDENCY_CARDS: dict[str, float] = {
    # Low-cost cards with real -1 level tower/kill breakpoints (0.82 - 0.85)
    "Ice Spirit": 0.85,      # -1 lv dies to equal-level Princess Tower before jumping
    "Fire Spirit": 0.82,     # -1 lv fails to connect to equal-level Princess Tower
    "Electro Spirit": 0.82,  # -1 lv fails to connect to equal-level Princess Tower
    "Heal Spirit": 0.80,
    "Bats": 0.82,            # -1 lv takes 2 hits vs equal-level Skeletons/Bats
    "Ice Golem": 0.82,       # -1 lv death nova fails to kill equal-level Skeletons/Bats
    "Guards": 0.85,          # Shield survives any single hit regardless of level
}

LEVEL_DEP_CONFIG: dict[str, dict[str, Any]] = {
    "high": {
        "multiplier": 1.20,
        "badge": "High Level Dependency",
        "desc": "Win condition, key spell breakpoint, or spell-sensitive unit",
    },
    "medium": {
        "multiplier": 1.00,
        "badge": "Medium Level Dependency",
        "desc": "Standard tank, DPS troop, building, or champion",
    },
    "low": {
        "multiplier": 0.65,
        "badge": "Low Level Dependency",
        "desc": "Cycle, distraction, or utility card; mechanics matter more than stats",
    },
}


# Critical -1 level interaction breakpoints: card -> list of (meta_counterpart_name, weight)
# When counterparts have high current Meta usage, -1 level becomes significantly more punishing.
CRITICAL_BREAKPOINTS: dict[str, list[tuple[str, float]]] = {
    # Troops that get one-shot by equal-level Fireball / Poison when -1 level
    "Musketeer": [("Fireball", 0.45), ("Poison", 0.30)],
    "Wizard": [("Fireball", 0.45), ("Poison", 0.30)],
    "Ice Wizard": [("Fireball", 0.45), ("Poison", 0.25)],
    "Electro Wizard": [("Fireball", 0.45), ("Poison", 0.30)],
    "Mother Witch": [("Fireball", 0.45), ("Poison", 0.30)],
    "Flying Machine": [("Fireball", 0.45), ("Arrows", 0.25)],
    "Zappies": [("Fireball", 0.45), ("Arrows", 0.25)],
    "Magic Archer": [("Fireball", 0.40), ("Arrows", 0.25)],
    "Furnace": [("Fireball", 0.35), ("Poison", 0.30)],
    "Little Prince": [("Fireball", 0.40), ("Poison", 0.35)],
    "Archer Queen": [("Lightning", 0.45), ("Fireball", 0.25)],
    # Small/medium spells with strict kill thresholds
    "The Log": [("Princess", 0.45), ("Dart Goblin", 0.45), ("Goblin Barrel", 0.35), ("Goblin Gang", 0.30)],
    "Barbarian Barrel": [("Princess", 0.40), ("Dart Goblin", 0.40), ("Goblin Barrel", 0.35), ("Goblin Gang", 0.30)],
    "Zap": [("Goblin Barrel", 0.45), ("Goblin Gang", 0.40), ("Goblins", 0.35), ("Bats", 0.25), ("Skeletons", 0.20)],
    "Giant Snowball": [("Goblin Barrel", 0.35), ("Goblin Gang", 0.35), ("Bats", 0.25), ("Minions", 0.25)],
    "Arrows": [("Firecracker", 0.45), ("Archers", 0.40), ("Guards", 0.35), ("Princess", 0.30), ("Dart Goblin", 0.30), ("Minions", 0.25)],
    "Fireball": [("Musketeer", 0.40), ("Ice Wizard", 0.40), ("Electro Wizard", 0.40), ("Wizard", 0.35), ("Mother Witch", 0.35), ("Flying Machine", 0.35), ("Barbarians", 0.30)],
    "Poison": [("Musketeer", 0.35), ("Electro Wizard", 0.35), ("Little Prince", 0.35), ("Furnace", 0.30), ("Graveyard", 0.25)],
    "Lightning": [("Archer Queen", 0.40), ("Witch", 0.35), ("Electro Wizard", 0.30), ("Inferno Tower", 0.30)],
    # Swarm / fragile ranged units punished by small spells when -1 level
    "Goblin Barrel": [("Zap", 0.45), ("Giant Snowball", 0.40), ("The Log", 0.30), ("Barbarian Barrel", 0.30)],
    "Goblin Gang": [("Zap", 0.45), ("Giant Snowball", 0.35), ("The Log", 0.25)],
    "Princess": [("The Log", 0.35), ("Arrows", 0.35), ("Barbarian Barrel", 0.35)],
    "Dart Goblin": [("The Log", 0.35), ("Arrows", 0.35), ("Barbarian Barrel", 0.35)],
    "Firecracker": [("Arrows", 0.45), ("The Log", 0.30)],
    "Archers": [("Arrows", 0.45), ("The Log", 0.25)],
}


def compute_meta_card_usage_rates(
    meta_data: dict[str, Any] | None,
    card_catalog: dict[int, dict[str, Any]],
) -> dict[str, float]:
    """Calculate each card's appearance rate across cached Meta decks (weighted by usage_count)."""
    decks = (meta_data or {}).get("decks", [])
    if not decks:
        return {}
    total_weight = sum(max(1, int(d.get("usage_count", 1))) for d in decks)
    if total_weight <= 0:
        return {}
    weighted_hits: dict[str, float] = {}
    for d in decks:
        w = max(1, int(d.get("usage_count", 1)))
        for cid in set(d.get("card_ids", [])):
            name = (card_catalog.get(int(cid)) or {}).get("name")
            if name:
                weighted_hits[name] = weighted_hits.get(name, 0.0) + w
    return {name: hits / total_weight for name, hits in weighted_hits.items()}


def get_level_dependency(
    card_name: str,
    meta_usage_by_name: dict[str, float] | None = None,
    level_impact_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute hybrid dynamic level-dependency multiplier.

    Combines:
      1. Live Meta Breakpoint weighting (critical -1 lv interactions weighted by current Meta usage)
      2. Mid-ladder empirical win-rate sensitivity from level_impact.json (via Empirical Bayes shrinkage)
    """
    # Step 1: Base prior by card archetype
    if card_name in LOW_LEVEL_DEPENDENCY_CARDS:
        base_prior = 0.65
    elif card_name in MODERATE_LOW_LEVEL_DEPENDENCY_CARDS:
        base_prior = MODERATE_LOW_LEVEL_DEPENDENCY_CARDS[card_name]
    elif card_name in HIGH_LEVEL_DEPENDENCY_CARDS:
        base_prior = 1.14
    else:
        base_prior = 1.00

    # Step 2: Live Meta breakpoint adjustment
    bp_boost = 0.0
    active_bps: list[str] = []
    if meta_usage_by_name and card_name in CRITICAL_BREAKPOINTS:
        for counterpart, weight in CRITICAL_BREAKPOINTS[card_name]:
            rate = meta_usage_by_name.get(counterpart, 0.0)
            if rate >= 0.03:
                bp_boost += rate * weight
                active_bps.append(f"{counterpart} {int(round(rate * 100))}%")
    meta_mult = max(0.62, min(1.32, base_prior + min(0.18, bp_boost)))

    # Step 3: Blend with mid-ladder empirical data if available
    emp_entry = ((level_impact_data or {}).get("cards") or {}).get(card_name)
    empirical_mult: float | None = None
    empirical_samples = 0
    confidence = 0.0
    source = "meta_dynamic"

    if emp_entry:
        empirical_mult = float(emp_entry.get("empirical_multiplier", meta_mult))
        confidence = float(emp_entry.get("confidence", 0.0))
        empirical_samples = int(emp_entry.get("under_games", 0)) + int(emp_entry.get("over_games", 0))
        final_mult = ((1.0 - confidence) * meta_mult) + (confidence * empirical_mult)
        source = "hybrid"
    else:
        final_mult = meta_mult

    final_mult = round(max(0.62, min(1.35, final_mult)), 2)

    if final_mult >= 1.12:
        tier = "high"
    elif final_mult <= 0.82:
        tier = "low"
    else:
        tier = "medium"

    cfg = LEVEL_DEP_CONFIG[tier]
    return {
        "tier": tier,
        "multiplier": final_mult,
        "meta_multiplier": round(meta_mult, 2),
        "empirical_multiplier": round(empirical_mult, 2) if empirical_mult is not None else None,
        "empirical_samples": empirical_samples,
        "empirical_confidence": round(confidence, 2),
        "source": source,
        "active_breakpoints": active_bps[:3],
        "badge": cfg["badge"],
        "desc": cfg["desc"],
    }


def get_next_level_requirement(rarity: str, actual_level: int) -> int | None:
    """Return copies needed for actual_level -> actual_level + 1 (None if Lv >= MAX_CARD_LEVEL)."""
    if actual_level >= MAX_CARD_LEVEL:
        return None
    table = UPGRADE_COSTS.get(rarity, UPGRADE_COSTS["common"])
    clamped_lv = max(actual_level, RARITY_BASE_LEVEL.get(rarity, 1))
    return table.get(clamped_lv, table[max(table.keys())])


def get_cards_needed_to_target(
    rarity: str,
    actual_level: int,
    current_count: int,
    target_level: int = MAX_CARD_LEVEL,
) -> int:
    """Calculate total additional copies needed to reach target_level (up to MAX_CARD_LEVEL)."""
    if actual_level >= target_level:
        return 0
    table = UPGRADE_COSTS.get(rarity, UPGRADE_COSTS["common"])
    total_required = 0
    start_lv = max(actual_level, RARITY_BASE_LEVEL.get(rarity, 1))
    for lv in range(start_lv, min(target_level, MAX_CARD_LEVEL)):
        total_required += table.get(lv, 0)
    return max(0, total_required - max(0, current_count))


def simulate_upgrade_state(rarity: str, actual_level: int, count: int) -> dict[str, Any]:
    """Simulate upgrading a card as far as current copies allow, computing Gold costs.

    Returns:
      - potential_level: highest level reachable right now by spending Gold
      - levels_upgradeable_now: how many levels can be upgraded right now
      - leftover_count: remaining copies after reaching potential_level
      - required_after_cap: copies needed for potential_level -> potential_level + 1
      - shortage_after_cap: additional copies needed beyond leftover_count
      - gold_to_cap_now: Gold required to upgrade from actual_level -> potential_level
      - gold_to_max: Gold required to upgrade from actual_level -> MAX_CARD_LEVEL
      - copies_capped_to_max: True if existing copies already cover all the way to Lv 16
    """
    lv = max(actual_level, RARITY_BASE_LEVEL.get(rarity, 1))
    rem = max(0, int(count))
    gold_to_cap_now = 0

    while lv < MAX_CARD_LEVEL:
        req = get_next_level_requirement(rarity, lv)
        if req is None or rem < req:
            break
        rem -= req
        gold_to_cap_now += GOLD_UPGRADE_COSTS.get(lv, 0)
        lv += 1

    potential_level = lv
    levels_upgradeable_now = max(0, potential_level - actual_level)
    gold_to_max = sum(
        GOLD_UPGRADE_COSTS.get(step, 0)
        for step in range(max(actual_level, RARITY_BASE_LEVEL.get(rarity, 1)), MAX_CARD_LEVEL)
    )

    if potential_level >= MAX_CARD_LEVEL:
        required_after_cap = None
        shortage_after_cap = 0
        progress_after_cap = 1.0
    else:
        required_after_cap = get_next_level_requirement(rarity, potential_level) or 1
        shortage_after_cap = max(0, required_after_cap - rem)
        progress_after_cap = min(1.0, rem / required_after_cap)

    return {
        "potential_level": potential_level,
        "levels_upgradeable_now": levels_upgradeable_now,
        "leftover_count": rem,
        "required_after_cap": required_after_cap,
        "shortage_after_cap": shortage_after_cap,
        "progress_after_cap": round(progress_after_cap, 3),
        "gold_to_cap_now": gold_to_cap_now,
        "gold_to_max": gold_to_max,
        "copies_capped_to_max": potential_level >= MAX_CARD_LEVEL,
    }


def compute_account_gold_summary(card_metrics: dict[int, dict[str, Any]]) -> dict[str, int]:
    """Aggregate total Gold needed to upgrade to current copy cap and to full Lv 16 across all owned cards."""
    total_to_cap = sum(int(m.get("gold_to_cap_now", 0)) for m in card_metrics.values())
    total_to_max = sum(int(m.get("gold_to_max", 0)) for m in card_metrics.values())
    upgradeable_cards = sum(1 for m in card_metrics.values() if m.get("levels_upgradeable_now", 0) > 0)
    return {
        "gold_to_cap_now": total_to_cap,
        "gold_to_max": total_to_max,
        "upgradeable_cards": upgradeable_cards,
    }


def _count_battlelog_card_usage(battlelog: list[dict[str, Any]]) -> tuple[Counter[int], int]:
    """Count how many recent battles the player used each card."""
    counts: Counter[int] = Counter()
    valid_battles = 0
    for battle in battlelog:
        team = battle.get("team") or []
        if not team:
            continue
        cards = team[0].get("cards") or []
        if len(cards) != 8:
            continue
        valid_battles += 1
        for card in cards:
            if "id" in card:
                counts[int(card["id"])] += 1
    return counts, valid_battles


# Curated archetype synergy partners: core_card -> list of (partner_card, bonus_score)
# Combined with live Meta co-occurrence so even off-meta cores get accurate upgrade advice.
CORE_SYNERGY_PARTNERS: dict[str, list[tuple[str, float]]] = {
    "Golem": [("Baby Dragon", 40.0), ("Night Witch", 38.0), ("Electro Dragon", 34.0), ("Lumberjack", 32.0), ("Lightning", 30.0), ("Tornado", 28.0), ("Barbarian Barrel", 26.0), ("Mega Minion", 24.0)],
    "Lava Hound": [("Balloon", 40.0), ("Skeleton Dragons", 32.0), ("Barbarians", 30.0), ("Mega Minion", 28.0), ("Tombstone", 26.0), ("Fireball", 26.0), ("Zap", 26.0), ("Guards", 24.0)],
    "Hog Rider": [("Earthquake", 35.0), ("Firecracker", 34.0), ("Mighty Miner", 32.0), ("Cannon", 28.0), ("Tesla", 28.0), ("The Log", 28.0), ("Valkyrie", 28.0), ("Ice Spirit", 24.0)],
    "Royal Giant": [("Fisherman", 40.0), ("Hunter", 35.0), ("Monk", 32.0), ("Mother Witch", 30.0), ("Phoenix", 28.0), ("Lightning", 30.0), ("The Log", 26.0), ("Electro Spirit", 24.0)],
    "Royal Hogs": [("Archer Queen", 38.0), ("Earthquake", 34.0), ("Royal Delivery", 32.0), ("Royal Recruits", 32.0), ("Flying Machine", 30.0), ("Cannon", 28.0), ("Zappies", 28.0), ("The Log", 26.0)],
    "Goblin Barrel": [("Princess", 38.0), ("Goblin Gang", 36.0), ("Dart Goblin", 32.0), ("Inferno Tower", 30.0), ("Rocket", 30.0), ("Knight", 28.0), ("The Log", 26.0), ("Ice Spirit", 24.0)],
    "Graveyard": [("Poison", 38.0), ("Baby Dragon", 34.0), ("Ice Wizard", 34.0), ("Tornado", 32.0), ("Knight", 30.0), ("Barbarian Barrel", 30.0), ("Tombstone", 28.0), ("Giant", 28.0)],
    "Balloon": [("Lumberjack", 40.0), ("Lava Hound", 38.0), ("Miner", 34.0), ("Freeze", 32.0), ("Musketeer", 30.0), ("Bowler", 28.0), ("Inferno Dragon", 28.0), ("Barbarian Barrel", 26.0)],
    "X-Bow": [("Tesla", 40.0), ("Archers", 35.0), ("Knight", 32.0), ("Fireball", 30.0), ("The Log", 28.0), ("Ice Spirit", 24.0), ("Skeletons", 22.0)],
    "Goblin Giant": [("Sparky", 40.0), ("Dark Prince", 32.0), ("Mini P.E.K.K.A", 30.0), ("Rage", 30.0), ("Zap", 28.0), ("Electro Wizard", 28.0), ("Mega Minion", 26.0)],
    "Sparky": [("Goblin Giant", 40.0), ("Giant", 35.0), ("Rage", 32.0), ("Mini P.E.K.K.A", 30.0), ("Dark Prince", 30.0), ("Zap", 28.0), ("Tornado", 26.0)],
    "Electro Giant": [("Tornado", 40.0), ("Lightning", 36.0), ("Golden Knight", 32.0), ("Bowler", 30.0), ("Baby Dragon", 28.0), ("Cannon", 28.0), ("Barbarian Barrel", 26.0)],
    "P.E.K.K.A": [("Battle Ram", 38.0), ("Bandit", 36.0), ("Royal Ghost", 34.0), ("Electro Wizard", 34.0), ("Magic Archer", 32.0), ("Poison", 28.0), ("Zap", 28.0)],
    "Mega Knight": [("Wall Breakers", 34.0), ("Miner", 32.0), ("Inferno Dragon", 32.0), ("Prince", 32.0), ("Archer Queen", 30.0), ("Bats", 28.0), ("Zap", 28.0)],
    "Miner": [("Poison", 36.0), ("Wall Breakers", 36.0), ("Balloon", 34.0), ("Bomb Tower", 30.0), ("Knight", 28.0), ("Bats", 28.0), ("The Log", 26.0)],
    "Goblin Drill": [("Poison", 36.0), ("Bomber", 32.0), ("Tesla", 30.0), ("Knight", 28.0), ("The Log", 26.0), ("Giant Snowball", 26.0)],
    "Mortar": [("Miner", 34.0), ("Skeleton King", 34.0), ("Cannon Cart", 32.0), ("Goblin Gang", 30.0), ("Fireball", 28.0), ("Archers", 28.0), ("The Log", 26.0)],
    "Ram Rider": [("P.E.K.K.A", 34.0), ("Bandit", 32.0), ("Lumberjack", 32.0), ("Electro Wizard", 32.0), ("Baby Dragon", 28.0), ("Barbarian Barrel", 28.0), ("Giant Snowball", 28.0)],
    "Giant": [("Graveyard", 36.0), ("Prince", 36.0), ("Sparky", 34.0), ("Bowler", 32.0), ("Night Witch", 30.0), ("Mega Minion", 28.0), ("Arrows", 28.0), ("Zap", 28.0)],
    "Three Musketeers": [("Elixir Collector", 40.0), ("Royal Ghost", 34.0), ("Heal Spirit", 32.0), ("Battle Ram", 32.0), ("Golden Knight", 30.0), ("Barbarian Barrel", 28.0)],
}


def compute_core_synergy_bonuses(
    target_core_ids: list[int] | None,
    meta_data: dict[str, Any] | None,
    card_catalog: dict[int, dict[str, Any]],
) -> dict[int, dict[str, Any]]:
    """Compute upgrade bonus & synergy reason for cards that pair with the user's target core(s).

    Combines curated Clash Royale archetype pairings (e.g. Golem -> Baby Dragon, Night Witch)
    with live co-occurrence rates across cached Meta decks.
    """
    if not target_core_ids:
        return {}

    name_to_id = {c["name"]: int(cid) for cid, c in card_catalog.items()}
    bonuses: dict[int, dict[str, Any]] = {}
    meta_decks = (meta_data or {}).get("decks", [])

    for core_cid in target_core_ids:
        core_cid = int(core_cid)
        core_name = (card_catalog.get(core_cid) or {}).get("name", str(core_cid))

        # Core card itself gets top priority bonus
        entry = bonuses.setdefault(core_cid, {"bonus": 0.0, "is_core": True, "for_cores": []})
        entry["bonus"] = max(entry["bonus"], 55.0)
        entry["is_core"] = True
        if core_name not in entry["for_cores"]:
            entry["for_cores"].append(core_name)

        # 1. Curated archetype partners (works even for off-meta cores like Golem!)
        for partner_name, score in CORE_SYNERGY_PARTNERS.get(core_name, []):
            pid = name_to_id.get(partner_name)
            if pid and pid != core_cid:
                p_entry = bonuses.setdefault(pid, {"bonus": 0.0, "is_core": False, "for_cores": []})
                p_entry["bonus"] = max(p_entry["bonus"], score)
                if core_name not in p_entry["for_cores"]:
                    p_entry["for_cores"].append(core_name)

        # 2. Live Meta co-occurrence partners
        matching_decks = [d for d in meta_decks if core_cid in set(int(x) for x in d.get("card_ids", []))]
        if matching_decks:
            total_w = sum(max(1, int(d.get("usage_count", 1))) for d in matching_decks)
            co_hits: Counter[int] = Counter()
            for d in matching_decks:
                w = max(1, int(d.get("usage_count", 1)))
                for cid in set(int(x) for x in d.get("card_ids", [])):
                    if cid != core_cid:
                        co_hits[cid] += w
            for pid, hits in co_hits.most_common(10):
                rate = hits / total_w
                if rate >= 0.25:
                    co_score = round(18.0 + rate * 22.0, 1)
                    p_entry = bonuses.setdefault(pid, {"bonus": 0.0, "is_core": False, "for_cores": []})
                    p_entry["bonus"] = max(p_entry["bonus"], co_score)
                    if core_name not in p_entry["for_cores"]:
                        p_entry["for_cores"].append(core_name)

    return bonuses


def arrange_deck_slots(
    card_ids: list[int],
    core_evo_ids: list[int],
    core_hero_ids: list[int],
    player_cards: dict[int, dict[str, Any]],
    card_catalog: dict[int, dict[str, Any]],
) -> tuple[list[int], list[int], list[int]]:
    """Arrange 8 cards into Clash Royale's authentic 3-slot rules:

    - Max 2 Evolutions per deck (NEVER 3 Evolutions).
    - Slot 2 ([S2], index 1) is the Champion / Hero slot whenever a Champion
      (e.g. Archer Queen) or Hero card is in the deck.
    - Slots 1 ([S1], index 0) and 3 ([S3], index 2) hold Evolutions (max 2 total),
      or a 2nd Hero if applicable.
    """
    deck_set = set(card_ids)
    # 1. Identify Evolutions (strictly capped at 2)
    evos: list[int] = []
    for cid in core_evo_ids:
        if cid in deck_set and cid not in evos and len(evos) < 2:
            evos.append(cid)

    # 2. Identify Heroes & Champion-rarity cards (Champions belong in Slot 2!)
    heroes_or_champs: list[int] = []
    for cid in core_hero_ids:
        if cid in deck_set and cid not in heroes_or_champs and cid not in evos:
            heroes_or_champs.append(cid)
    for cid in card_ids:
        rarity = (player_cards.get(cid) or card_catalog.get(cid) or {}).get("rarity")
        if rarity == "champion" and cid not in heroes_or_champs and cid not in evos:
            heroes_or_champs.append(cid)

    # Cap total special cards to 3 (max 2 Evos, max 2 Heroes/Champions)
    evos = evos[:2]
    heroes_or_champs = heroes_or_champs[: max(0, 3 - len(evos))]

    slot_0: int | None = None
    slot_1: int | None = None
    slot_2: int | None = None

    # Place Champion / primary Hero in Slot 2 (index 1) as in-game!
    if heroes_or_champs:
        slot_1 = heroes_or_champs[0]
        if len(evos) >= 1:
            slot_0 = evos[0]
        if len(evos) >= 2:
            slot_2 = evos[1]
        elif len(heroes_or_champs) >= 2:
            if slot_0 is None:
                slot_0 = heroes_or_champs[1]
            else:
                slot_2 = heroes_or_champs[1]
    else:
        # No Hero/Champion in deck: put up to 2 Evos in Slot 1 & Slot 2
        if len(evos) >= 1:
            slot_0 = evos[0]
        if len(evos) >= 2:
            slot_1 = evos[1]

    assigned = [c for c in (slot_0, slot_1, slot_2) if c is not None]
    remaining = [cid for cid in card_ids if cid not in assigned]

    # Fill any empty slot among slots 0..2 with remaining normal cards (NOT as a 3rd Evo)
    final_slots = [slot_0, slot_1, slot_2]
    for i in range(3):
        if final_slots[i] is None and remaining:
            final_slots[i] = remaining.pop(0)

    ordered = [c for c in final_slots if c is not None] + remaining
    return ordered, evos, [c for c in heroes_or_champs if c in core_hero_ids]


def build_card_metrics(
    player_data: dict[str, Any],
    card_catalog: dict[int, dict[str, Any]],
    my_decks: list[dict[str, Any]],
    battlelog: list[dict[str, Any]],
    meta_data: dict[str, Any] | None,
    target_core_ids: list[int] | None = None,
) -> dict[int, dict[str, Any]]:
    """Compute unified investment metrics for every card in the player's collection."""
    my_deck_counter: Counter[int] = Counter()
    my_deck_names_by_card: dict[int, list[str]] = {}
    for deck in my_decks:
        dname = deck.get("name", "未命名卡組")
        for cid in set(deck.get("card_ids", [])):
            int_id = int(cid)
            my_deck_counter[int_id] += 1
            my_deck_names_by_card.setdefault(int_id, []).append(dname)

    battlelog_counts, total_battles = _count_battlelog_card_usage(battlelog)

    meta_decks = (meta_data or {}).get("decks", [])[:50]
    meta_deck_counter: Counter[int] = Counter()
    for mdeck in meta_decks:
        for cid in set(mdeck.get("card_ids", [])):
            meta_deck_counter[int(cid)] += 1

    meta_usage_by_name = compute_meta_card_usage_rates(meta_data, card_catalog)
    level_impact_data = load_level_impact()
    core_synergy_map = compute_core_synergy_bonuses(target_core_ids, meta_data, card_catalog)

    player_cards = player_data.get("cards_by_id", {})
    # Precompute potential_level for every owned card so we can measure high-level teammate synergy
    pot_lv_by_id: dict[int, int] = {}
    for pcid, pc in player_cards.items():
        pr = pc.get("rarity") or (card_catalog.get(pcid) or {}).get("rarity", "common")
        pot_lv_by_id[pcid] = simulate_upgrade_state(pr, int(pc.get("actual_level", 1)), int(pc.get("count", 0)))["potential_level"]

    # Precompute per-card Meta usage rate, Bayesian-smoothed Meta win rate, and best high-level teammate average
    all_meta_decks = (meta_data or {}).get("decks", [])
    total_meta_w = sum(max(1, int(d.get("usage_count", 1))) for d in all_meta_decks) or 1
    card_meta_w: dict[int, float] = {}
    card_meta_wins: dict[int, float] = {}
    card_meta_decided: dict[int, float] = {}
    card_teammate_avgs: dict[int, list[float]] = {}

    for md in all_meta_decks:
        d_ids = [int(x) for x in md.get("card_ids", [])]
        if len(d_ids) != 8:
            continue
        w = max(1, int(md.get("usage_count", 1)))
        wins = float(md.get("wins", 0))
        decided = float(md.get("wins", 0) + md.get("losses", 0))
        pot_lvs = [pot_lv_by_id.get(x, RARITY_BASE_LEVEL.get((card_catalog.get(x) or {}).get("rarity", "common"), 1)) for x in d_ids]
        sum_pot = sum(pot_lvs)
        for idx_c, cid_c in enumerate(d_ids):
            card_meta_w[cid_c] = card_meta_w.get(cid_c, 0.0) + w
            card_meta_wins[cid_c] = card_meta_wins.get(cid_c, 0.0) + wins
            card_meta_decided[cid_c] = card_meta_decided.get(cid_c, 0.0) + decided
            other7_avg = (sum_pot - pot_lvs[idx_c]) / 7.0
            card_teammate_avgs.setdefault(cid_c, []).append(other7_avg)

    metrics: dict[int, dict[str, Any]] = {}

    for cid, pcard in player_cards.items():
        catalog_entry = card_catalog.get(cid, {})
        rarity = pcard.get("rarity") or catalog_entry.get("rarity", "common")
        actual_level = int(pcard.get("actual_level", 1))
        count = int(pcard.get("count", 0))
        req_next = get_next_level_requirement(rarity, actual_level)
        sim = simulate_upgrade_state(rarity, actual_level, count)

        if actual_level >= MAX_CARD_LEVEL:
            can_upgrade_now = False
            shortage_next = 0
            progress_next = 1.0
            status_label = f"Maxed (Lv.{MAX_CARD_LEVEL})"
        elif sim["copies_capped_to_max"]:
            can_upgrade_now = True
            shortage_next = 0
            progress_next = 1.0
            status_label = f"Copies capped to Lv.{MAX_CARD_LEVEL} (+{sim['levels_upgradeable_now']} lv, Gold only)"
        else:
            req_val = req_next or 1
            shortage_next = max(0, req_val - count)
            can_upgrade_now = count >= req_val
            progress_next = min(1.0, count / req_val)
            if sim["levels_upgradeable_now"] > 0:
                status_label = (
                    f"Copies reach Lv.{sim['potential_level']} ({sim['shortage_after_cap']:,} more for Lv.{sim['potential_level'] + 1})"
                )
            else:
                status_label = f"Need {shortage_next:,} copies for Lv.{actual_level + 1}"

        my_deck_cnt = my_deck_counter.get(cid, 0)
        bl_uses = battlelog_counts.get(cid, 0)
        bl_rate = (bl_uses / total_battles) if total_battles > 0 else 0.0
        meta_cnt = meta_deck_counter.get(cid, 0)

        # Investment value score: custom decks + target core synergy + battlelog + meta versatility
        my_deck_score = my_deck_cnt * 45.0
        battlelog_score = bl_rate * 25.0
        meta_score = min(meta_cnt * 6.5, 45.0)
        has_evo = bool(pcard.get("has_evolution", False))
        has_hero = bool(pcard.get("has_hero", False))
        special_bonus = (4.0 if has_evo else 0.0) + (4.0 if has_hero else 0.0)
        syn_info = core_synergy_map.get(cid)
        core_synergy_bonus = float(syn_info["bonus"]) if syn_info else 0.0
        base_value = my_deck_score + battlelog_score + meta_score + special_bonus + core_synergy_bonus

        card_name = pcard.get("name") or catalog_entry.get("name", f"Card {cid}")
        level_dep = get_level_dependency(
            card_name,
            meta_usage_by_name=meta_usage_by_name,
            level_impact_data=level_impact_data,
        )

        metrics[cid] = {
            "id": cid,
            "name": card_name,
            "rarity": rarity,
            "rarity_zh": RARITY_LABELS_ZH.get(rarity, rarity),
            "actual_level": actual_level,
            "potential_level": sim["potential_level"],
            "levels_upgradeable_now": sim["levels_upgradeable_now"],
            "leftover_count": sim["leftover_count"],
            "required_after_cap": sim["required_after_cap"],
            "shortage_after_cap": sim["shortage_after_cap"],
            "progress_after_cap": sim["progress_after_cap"],
            "gold_to_cap_now": sim["gold_to_cap_now"],
            "gold_to_max": sim["gold_to_max"],
            "copies_capped_to_max": sim["copies_capped_to_max"],
            "count": count,
            "required_next": req_next,
            "shortage_next": shortage_next,
            "can_upgrade_now": can_upgrade_now,
            "progress_next": round(progress_next, 3),
            "status_label": status_label,
            "level_dep_tier": level_dep["tier"],
            "level_dep_multiplier": level_dep["multiplier"],
            "level_dep_source": level_dep["source"],
            "level_dep_breakpoints": level_dep["active_breakpoints"],
            "level_dep_empirical_samples": level_dep["empirical_samples"],
            "level_dep_badge": level_dep["badge"],
            "level_dep_desc": level_dep["desc"],
            "has_evolution": has_evo,
            "has_hero": has_hero,
            "supports_evolution": bool(
                pcard.get("supports_evolution") or catalog_entry.get("supports_evolution", False)
            ),
            "supports_hero": bool(
                pcard.get("supports_hero") or catalog_entry.get("supports_hero", False)
            ),
            "max_evolution_level": int(
                pcard.get("max_evolution_level") or catalog_entry.get("max_evolution_level", 0)
            ),
            "icon_url": pcard.get("icon_url") or catalog_entry.get("icon_url", ""),
            "evo_icon_url": pcard.get("evo_icon_url") or catalog_entry.get("evo_icon_url", ""),
            "hero_icon_url": pcard.get("hero_icon_url") or catalog_entry.get("hero_icon_url", ""),
            "my_deck_count": my_deck_cnt,
            "my_deck_names": my_deck_names_by_card.get(cid, []),
            "battlelog_uses": bl_uses,
            "battlelog_rate": round(bl_rate, 3),
            "meta_deck_count": meta_cnt,
            "meta_usage_rate": round(card_meta_w.get(cid, 0.0) / total_meta_w, 4),
            "meta_win_rate": round(
                (card_meta_wins.get(cid, 0.0) + 5.0) / (card_meta_decided.get(cid, 0.0) + 10.0), 4
            )
            if card_meta_decided.get(cid, 0.0) >= 10
            else None,
            "meta_decided_games": int(card_meta_decided.get(cid, 0.0)),
            "high_lv_teammate_avg": round(
                sum(sorted(card_teammate_avgs.get(cid, []), reverse=True)[:3])
                / max(1, min(3, len(card_teammate_avgs.get(cid, [])))),
                2,
            )
            if card_teammate_avgs.get(cid)
            else 0.0,
            "core_synergy_bonus": round(core_synergy_bonus, 1),
            "core_synergy_is_core": bool(syn_info["is_core"]) if syn_info else False,
            "core_synergy_for": list(syn_info["for_cores"]) if syn_info else [],
            "base_value": round(base_value, 2),
        }

    return metrics


def _build_reason_text(item: dict[str, Any], include_status: bool = True) -> str:
    """Compose a concise English recommendation note with dynamic level-dependency coefficient."""
    mult = item.get("level_dep_multiplier", 1.0)
    bps = item.get("level_dep_breakpoints") or []
    bp_str = f"; Meta breakpoints: {', '.join(bps)}" if bps else ""
    parts: list[str] = [f"{item['level_dep_badge']} (x{mult:.2f}{bp_str})"]
    if item["meta_deck_count"] > 0:
        parts.append(f"In {item['meta_deck_count']} Top-50 Meta decks")
    if item["has_evolution"]:
        parts.append("Evo unlocked")
    if item.get("has_hero"):
        parts.append("Hero unlocked")
    if include_status:
        if item["can_upgrade_now"]:
            parts.append("Ready to upgrade")
        elif item["actual_level"] < MAX_CARD_LEVEL and item["progress_next"] >= 0.7:
            parts.append(f"{int(item['progress_next'] * 100)}% to next level")

    return " | ".join(parts)


def get_top_upgrade_priorities(
    card_metrics: dict[int, dict[str, Any]],
    top_n: int | None = None,
    use_level_dependency: bool = True,
    sort_mode: str = "balanced",
) -> list[dict[str, Any]]:
    """Rank cards by collection priority with configurable ranking lens.

    sort_mode:
      - 'balanced': overall composite score (default)
      - 'usage': prioritize global Meta usage rate
      - 'winrate': prioritize Bayesian-smoothed Meta win rate
      - 'uplift': prioritize level-dependency impact (how much -1 level hurts)
      - 'synergy': prioritize high-level teammate compatibility in player's own collection
    """
    candidates: list[dict[str, Any]] = []

    for item in card_metrics.values():
        if item["actual_level"] >= MAX_CARD_LEVEL:
            continue

        pot_lv = item["potential_level"]
        is_actively_used = (
            item["my_deck_count"] > 0
            or item["battlelog_uses"] > 0
            or item.get("core_synergy_bonus", 0.0) > 0
        )

        # Evaluate card-collection urgency based on potential_level (after spending existing copies)
        urgency_bonus = (MAX_CARD_LEVEL - pot_lv) * 2.5 if (is_actively_used and pot_lv <= 14) else 0.0
        # Slight reduction when copies can already upgrade now (only waiting on Gold, not copies)
        unspent_discount = item["levels_upgradeable_now"] * 4.0
        dep_mult = item["level_dep_multiplier"] if use_level_dependency else 1.0

        if item["copies_capped_to_max"]:
            # Already has enough copies for Lv 16; no need to collect more copies
            priority_score = max(0.0, (item["base_value"] * 0.25) * dep_mult)
        else:
            priority_score = max(0.0, (item["base_value"] + urgency_bonus - unspent_discount) * dep_mult)

        row = dict(item)
        row["priority_score"] = round(priority_score, 1)
        row["reason"] = _build_reason_text(item, include_status=False)
        candidates.append(row)

    if sort_mode == "usage":
        candidates.sort(
            key=lambda x: (not x["copies_capped_to_max"], x["meta_usage_rate"], x["priority_score"]),
            reverse=True,
        )
    elif sort_mode == "winrate":
        candidates.sort(
            key=lambda x: (
                not x["copies_capped_to_max"],
                x["meta_win_rate"] is not None,
                x["meta_win_rate"] or 0.0,
                x["priority_score"],
            ),
            reverse=True,
        )
    elif sort_mode == "uplift":
        candidates.sort(
            key=lambda x: (
                not x["copies_capped_to_max"],
                x["level_dep_multiplier"],
                x["priority_score"],
            ),
            reverse=True,
        )
    elif sort_mode == "synergy":
        candidates.sort(
            key=lambda x: (
                not x["copies_capped_to_max"],
                x["high_lv_teammate_avg"],
                x["priority_score"],
            ),
            reverse=True,
        )
    else:
        candidates.sort(
            key=lambda x: (
                not x["copies_capped_to_max"],
                x["priority_score"],
                x["level_dep_multiplier"] if use_level_dependency else 1.0,
                x["meta_deck_count"],
                -x["potential_level"],
            ),
            reverse=True,
        )

    for idx, row in enumerate(candidates, start=1):
        row["rank"] = idx
    return candidates if top_n is None else candidates[:top_n]


def get_wildcard_recommendations_by_rarity(
    card_metrics: dict[int, dict[str, Any]],
    top_per_rarity: int = 3,
    use_level_dependency: bool = True,
) -> dict[str, list[dict[str, Any]]]:
    """Return Top N wild card investment recommendations for each of the 5 rarities."""
    grouped: dict[str, list[dict[str, Any]]] = {r: [] for r in RARITY_ORDER}

    for item in card_metrics.values():
        rarity = item["rarity"]
        if rarity not in grouped:
            continue
        # Never recommend spending Wild Cards on cards that already have enough copies for Lv 16
        if item["copies_capped_to_max"] or item["actual_level"] >= MAX_CARD_LEVEL:
            continue

        pot_lv = item["potential_level"]
        # Cards with 0 upgradeable levels right now need wild cards more urgently than cards with surplus copies
        if item["levels_upgradeable_now"] == 0:
            wc_bonus = 10.0 + (item["progress_after_cap"] * 10.0)
        else:
            wc_bonus = max(0.0, 4.0 - item["levels_upgradeable_now"] * 2.0)

        level_gap_bonus = (MAX_CARD_LEVEL - pot_lv) * 1.5 if (
            item["my_deck_count"] > 0 or item["meta_deck_count"] > 0
        ) else 0.0
        dep_mult = item["level_dep_multiplier"] if use_level_dependency else 1.0

        wc_score = (item["base_value"] + wc_bonus + level_gap_bonus) * dep_mult
        row = dict(item)
        row["wildcard_score"] = round(wc_score, 1)
        row["reason"] = _build_reason_text(item, include_status=False)
        grouped[rarity].append(row)

    result: dict[str, list[dict[str, Any]]] = {}
    for rarity in RARITY_ORDER:
        items = grouped[rarity]
        items.sort(
            key=lambda x: (
                x["wildcard_score"],
                x["level_dep_multiplier"] if use_level_dependency else 1.0,
                x["meta_deck_count"],
            ),
            reverse=True,
        )
        result[rarity] = items[:top_per_rarity]
    return result


def analyze_my_deck_bottlenecks(
    deck: dict[str, Any],
    card_metrics: dict[int, dict[str, Any]],
    card_catalog: dict[int, dict[str, Any]],
    use_level_dependency: bool = True,
) -> dict[str, Any]:
    """Analyze level bottlenecks for a single custom deck."""
    card_ids = [int(cid) for cid in deck.get("card_ids", [])]
    cards_detail: list[dict[str, Any]] = []

    for cid in card_ids:
        if cid in card_metrics:
            info = dict(card_metrics[cid])
            info["owned"] = True
        else:
            cat = card_catalog.get(cid, {})
            rarity = cat.get("rarity", "common")
            info = {
                "id": cid,
                "name": cat.get("name", f"Card {cid}"),
                "rarity": rarity,
                "rarity_zh": RARITY_LABELS_ZH.get(rarity, rarity),
                "actual_level": 0,
                "count": 0,
                "required_next": None,
                "shortage_next": 0,
                "can_upgrade_now": False,
                "progress_next": 0.0,
                "status_label": "Not unlocked",
                "has_evolution": False,
                "icon_url": cat.get("icon_url", ""),
                "owned": False,
            }
        cards_detail.append(info)

    levels = [c["actual_level"] for c in cards_detail if c["actual_level"] > 0]
    avg_level = round(sum(levels) / len(levels), 2) if levels else 0.0
    min_level = min(levels) if levels else 0

    # Pick the biggest bottleneck among cards < MAX_CARD_LEVEL, weighting by level dependency
    # so low-dependency cycle/utility cards don't overshadow high-dependency win-cons/spells.
    def _effective_bottleneck_level(card: dict[str, Any]) -> float:
        if not use_level_dependency:
            return float(card["actual_level"])
        tier = card.get("level_dep_tier", "medium")
        offset = -0.5 if tier == "high" else (1.5 if tier == "low" else 0.0)
        return card["actual_level"] + offset

    upgradeable = [c for c in cards_detail if c["owned"] and c["actual_level"] < MAX_CARD_LEVEL]
    upgradeable.sort(
        key=lambda c: (
            _effective_bottleneck_level(c),
            c["actual_level"],
            -c["progress_next"],
        )
    )
    top_bottlenecks = upgradeable[:2]

    return {
        "avg_level": avg_level,
        "min_level": min_level,
        "gold_to_cap_now": sum(int(c.get("gold_to_cap_now", 0)) for c in cards_detail),
        "gold_to_max": sum(int(c.get("gold_to_max", 0)) for c in cards_detail),
        "cards": sorted(cards_detail, key=lambda c: (c["actual_level"], not c["can_upgrade_now"])),
        "top_bottlenecks": top_bottlenecks,
        "ready_count": sum(1 for c in cards_detail if c["can_upgrade_now"]),
    }


WIN_CONDITION_CARDS: set[str] = {
    "Hog Rider",
    "Royal Hogs",
    "Royal Giant",
    "Goblin Barrel",
    "Goblin Drill",
    "Balloon",
    "Graveyard",
    "X-Bow",
    "Mortar",
    "Miner",
    "Wall Breakers",
    "Battle Ram",
    "Ram Rider",
    "Golem",
    "Lava Hound",
    "Electro Giant",
    "Goblin Giant",
    "Giant",
    "Elixir Golem",
    "Three Musketeers",
    "Sparky",
    "Mega Knight",
    "P.E.K.K.A",
    "Skeleton Barrel",
    "Suspicious Bush",
    "Rune Giant",
    "Royal Recruits",
}

SPELL_CARDS: set[str] = {
    "The Log",
    "Zap",
    "Fireball",
    "Poison",
    "Arrows",
    "Barbarian Barrel",
    "Giant Snowball",
    "Lightning",
    "Rocket",
    "Void",
    "Earthquake",
    "Tornado",
    "Freeze",
    "Rage",
    "Clone",
    "Mirror",
    "Royal Delivery",
    "Goblin Curse",
}


def _card_role(name: str) -> str:
    if name in WIN_CONDITION_CARDS:
        return "wincon"
    if name in SPELL_CARDS:
        return "spell"
    return "support"


def _score_candidate_deck(
    mdeck: dict[str, Any],
    player_cards: dict[int, dict[str, Any]],
    card_catalog: dict[int, dict[str, Any]],
    my_deck_sets: list[set[int]],
    all_my_deck_cards: set[int],
    core_set: set[int],
    available_evo_shards: int,
    target_level: int,
    deck_source: str = "meta",
) -> dict[str, Any] | None:
    card_ids = [int(cid) for cid in mdeck.get("card_ids", [])]
    if len(set(card_ids)) != 8:
        return None

    deck_set = set(card_ids)
    is_exact_my_deck = any(deck_set == existing for existing in my_deck_sets)
    core_matches = len(deck_set & core_set) if core_set else 0

    core_evo_ids = [int(cid) for cid in mdeck.get("evo_card_ids", []) if int(cid) in deck_set]
    core_hero_ids = [int(cid) for cid in mdeck.get("hero_card_ids", []) if int(cid) in deck_set]
    core_evo_set = set(core_evo_ids)
    core_hero_set = set(core_hero_ids)

    card_rows: list[dict[str, Any]] = []
    total_level = 0
    total_potential_level = 0
    total_shortage_copies = 0
    deck_gold_to_cap = 0
    deck_gold_to_max = 0
    shortage_by_rarity: dict[str, int] = {r: 0 for r in RARITY_ORDER}
    total_effort = 0.0
    unowned_count = 0
    missing_evo_ids: list[int] = []
    missing_hero_ids: list[int] = []

    for cid in card_ids:
        pcard = player_cards.get(cid)
        cat = card_catalog.get(cid, {})
        rarity = (pcard or cat).get("rarity", "common")
        name = (pcard or cat).get("name", f"Card {cid}")
        icon_url = (pcard or cat).get("icon_url", "")

        if pcard:
            actual_lv = int(pcard["actual_level"])
            count = int(pcard["count"])
            has_evo = bool(pcard.get("has_evolution", False))
            has_hero = bool(pcard.get("has_hero", False))
            sim = simulate_upgrade_state(rarity, actual_lv, count)
            potential_lv = sim["potential_level"]
            card_gold_cap = sim["gold_to_cap_now"]
            card_gold_max = sim["gold_to_max"]
            shortage_target = get_cards_needed_to_target(rarity, actual_lv, count, target_level)
            req_next = get_next_level_requirement(rarity, actual_lv)
            shortage_next = max(0, (req_next or 0) - count) if actual_lv < MAX_CARD_LEVEL else 0
        else:
            unowned_count += 1
            actual_lv = max(1, RARITY_BASE_LEVEL.get(rarity, 1) - 1)
            potential_lv = actual_lv
            count = 0
            has_evo = False
            has_hero = False
            card_gold_cap = 0
            card_gold_max = sum(
                GOLD_UPGRADE_COSTS.get(step, 0)
                for step in range(RARITY_BASE_LEVEL.get(rarity, 1), MAX_CARD_LEVEL)
            )
            shortage_target = get_cards_needed_to_target(
                rarity, RARITY_BASE_LEVEL.get(rarity, 1), 0, target_level
            ) + 1
            shortage_next = 1

        total_level += actual_lv
        total_potential_level += potential_lv
        deck_gold_to_cap += card_gold_cap
        deck_gold_to_max += card_gold_max
        total_shortage_copies += shortage_target
        shortage_by_rarity[rarity] = shortage_by_rarity.get(rarity, 0) + shortage_target
        total_effort += shortage_target * RARITY_EFFORT_PER_COPY.get(rarity, 1.0)

        is_core_evo = cid in core_evo_set
        is_core_hero = cid in core_hero_set
        if is_core_evo and not has_evo:
            missing_evo_ids.append(cid)
        if is_core_hero and not has_hero:
            missing_hero_ids.append(cid)

        card_rows.append(
            {
                "id": cid,
                "name": name,
                "rarity": rarity,
                "rarity_zh": RARITY_LABELS_ZH.get(rarity, rarity),
                "actual_level": actual_lv if pcard else 0,
                "potential_level": potential_lv if pcard else 0,
                "owned": pcard is not None,
                "count": count,
                "shortage_next": shortage_next,
                "shortage_to_14": shortage_target,
                "gold_to_cap_now": card_gold_cap,
                "gold_to_max": card_gold_max,
                "is_core_evo": is_core_evo,
                "is_core_hero": is_core_hero,
                "has_evolution": has_evo,
                "has_hero": has_hero,
                "in_my_decks": cid in all_my_deck_cards,
                "icon_url": icon_url,
            }
        )

    avg_level = total_level / 8.0
    avg_potential_level = total_potential_level / 8.0
    max_overlap = max((len(deck_set & s) for s in my_deck_sets), default=0)
    shared_with_any = len(deck_set & all_my_deck_cards)

    missing_evo_count = len(missing_evo_ids)
    shards_needed = missing_evo_count * EVO_SHARDS_PER_UNLOCK
    unlockable_evos = min(missing_evo_count, max(0, available_evo_shards) // EVO_SHARDS_PER_UNLOCK)
    unmet_evos = missing_evo_count - unlockable_evos
    evo_penalty = (unmet_evos * 8.0) + (unlockable_evos * 2.0)

    missing_hero_count = len(missing_hero_ids)
    hero_penalty = missing_hero_count * 8.0
    total_special_penalty = evo_penalty + hero_penalty

    effort_penalty = min((total_effort / 40000.0) * 28.0, 28.0) + (unowned_count * 6.0)

    usage_rate = float(mdeck.get("usage_rate", 0.0))
    win_rate = float(mdeck.get("win_rate", 0.5))

    level_score = (avg_potential_level / float(MAX_CARD_LEVEL)) * 45.0
    overlap_score = (shared_with_any * 3.5) + (max_overlap * 1.5)
    meta_strength_score = min(usage_rate * 250.0, 15.0) + max(0.0, (win_rate - 0.45) * 40.0)

    base_score = level_score + overlap_score + meta_strength_score - effort_penalty
    final_score = base_score - total_special_penalty

    missing_evo_names = [
        (card_catalog.get(cid) or player_cards.get(cid) or {}).get("name", str(cid))
        for cid in missing_evo_ids
    ]
    missing_hero_names = [
        (card_catalog.get(cid) or player_cards.get(cid) or {}).get("name", str(cid))
        for cid in missing_hero_ids
    ]

    ordered_card_ids, arranged_evos, arranged_heroes = arrange_deck_slots(
        card_ids=card_ids,
        core_evo_ids=core_evo_ids,
        core_hero_ids=core_hero_ids,
        player_cards=player_cards,
        card_catalog=card_catalog,
    )

    return {
        "card_ids": ordered_card_ids,
        "evo_card_ids": arranged_evos,
        "hero_card_ids": arranged_heroes,
        "tower_troop_id": int(mdeck.get("tower_troop_id") or 159000000),
        "deck_source": deck_source,
        "cards": sorted(
            card_rows,
            key=lambda c: (not (c["is_core_evo"] or c["is_core_hero"]), c["actual_level"]),
        ),
        "avg_level": round(avg_level, 2),
        "avg_potential_level": round(avg_potential_level, 2),
        "gold_to_cap_now": deck_gold_to_cap,
        "gold_to_max": deck_gold_to_max,
        "total_shortage_to_14": total_shortage_copies,
        "shortage_by_rarity": {k: v for k, v in shortage_by_rarity.items() if v > 0},
        "max_overlap": max_overlap,
        "shared_with_any_my_deck": shared_with_any,
        "usage_count": int(mdeck.get("usage_count", 0)),
        "usage_rate": usage_rate,
        "win_rate": win_rate,
        "missing_evo_ids": missing_evo_ids,
        "missing_evo_names": missing_evo_names,
        "missing_hero_ids": missing_hero_ids,
        "missing_hero_names": missing_hero_names,
        "evo_shards_needed": shards_needed,
        "unlockable_with_shards": unlockable_evos,
        "unmet_evos": unmet_evos,
        "evo_penalty": round(evo_penalty, 1),
        "hero_penalty": round(hero_penalty, 1),
        "total_special_penalty": round(total_special_penalty, 1),
        "core_matches": core_matches,
        "core_total_requested": len(core_set),
        "is_exact_my_deck": is_exact_my_deck,
        "base_score": round(base_score, 1),
        "score": round(final_score, 1),
    }


def _adapt_meta_deck_for_cores(
    template_deck: dict[str, Any],
    core_ids: list[int],
    player_cards: dict[int, dict[str, Any]],
    card_catalog: dict[int, dict[str, Any]],
) -> dict[str, Any] | None:
    """Adapt a proven Meta deck by swapping in missing core cards into matching-role slots."""
    cards = [int(cid) for cid in template_deck.get("card_ids", [])]
    if len(set(cards)) != 8:
        return None

    core_set = set(core_ids)
    missing_cores = [cid for cid in core_ids if cid not in cards]
    if not missing_cores:
        return None

    new_cards = list(cards)
    for target_cid in missing_cores:
        target_name = card_catalog.get(target_cid, {}).get("name", "")
        target_role = _card_role(target_name)
        target_elixir = card_catalog.get(target_cid, {}).get("elixir_cost") or 4

        replaceable = [cid for cid in new_cards if cid not in core_set]
        if not replaceable:
            return None

        # Prefer replacing same-role card with closest elixir cost (and lower player level)
        def _replace_priority(cid: int) -> tuple[int, int, int]:
            cname = card_catalog.get(cid, {}).get("name", "")
            crole = _card_role(cname)
            celixir = card_catalog.get(cid, {}).get("elixir_cost") or 4
            plv = int(player_cards.get(cid, {}).get("actual_level", 1))
            same_role = 0 if crole == target_role else 1
            return (same_role, abs(celixir - target_elixir), plv)

        replaceable.sort(key=_replace_priority)
        drop_cid = replaceable[0]
        new_cards[new_cards.index(drop_cid)] = target_cid

    # Preserve up to 2 Evo slots + up to 1-2 Hero slots (max 3 total, NEVER 3 Evos)
    evo_ids: list[int] = [int(c) for c in template_deck.get("evo_card_ids", []) if int(c) in new_cards][:2]
    hero_ids: list[int] = [int(c) for c in template_deck.get("hero_card_ids", []) if int(c) in new_cards]
    used_special = set(evo_ids) | set(hero_ids)

    for cid in core_ids:
        if len(used_special) >= 3 or cid in used_special:
            continue
        pcard = player_cards.get(cid, {})
        cat = card_catalog.get(cid, {})
        if (pcard.get("has_hero") or cat.get("supports_hero")) and len(hero_ids) < 2:
            hero_ids.append(cid)
            used_special.add(cid)
        elif (pcard.get("has_evolution") or cat.get("supports_evolution")) and len(evo_ids) < 2:
            evo_ids.append(cid)
            used_special.add(cid)

    return {
        "card_ids": new_cards,
        "evo_card_ids": evo_ids[:2],
        "hero_card_ids": hero_ids[: max(0, 3 - len(evo_ids[:2]))],
        "tower_troop_id": template_deck.get("tower_troop_id", 159000000),
        "usage_count": 0,
        "usage_rate": 0.0,
        "win_rate": float(template_deck.get("win_rate", 0.5)),
    }


def get_next_meta_deck_recommendations(
    player_data: dict[str, Any],
    card_catalog: dict[int, dict[str, Any]],
    my_decks: list[dict[str, Any]],
    meta_data: dict[str, Any] | None,
    available_evo_shards: int = 0,
    top_n: int = 5,
    target_level: int = MAX_CARD_LEVEL,
    required_core_ids: list[int] | None = None,
    ignore_special_penalty: bool = False,
) -> list[dict[str, Any]]:
    """Recommend Top N decks to build next, supporting any core card (including off-meta)."""
    meta_decks = (meta_data or {}).get("decks", [])
    if not meta_decks:
        return []

    core_ids_list = [int(cid) for cid in (required_core_ids or [])]
    core_set = set(core_ids_list)
    player_cards = player_data.get("cards_by_id", {})
    min_wr_samples = 10
    wr_prior_games = 10.0  # Bayesian smoothing toward 50% (5 wins / 10 pseudo-games)

    def _smoothed_wr(wins: float, decided: float) -> float | None:
        if decided < min_wr_samples:
            return None
        return (wins + wr_prior_games * 0.5) / (decided + wr_prior_games)
    my_deck_sets = [set(int(cid) for cid in d.get("card_ids", [])) for d in my_decks]
    all_my_deck_cards: set[int] = set().union(*my_deck_sets) if my_deck_sets else set()
    sort_score_key = "base_score" if ignore_special_penalty else "score"

    # General browsing focuses on proven multi-game Meta decks; core search scans all observed decks
    if not core_set:
        high_usage = [d for d in meta_decks if int(d.get("usage_count", 0)) >= 2]
        search_pool = high_usage if len(high_usage) >= top_n else meta_decks
    else:
        search_pool = meta_decks

    scored_meta: list[dict[str, Any]] = []
    for mdeck in search_pool:
        deck_set = {int(cid) for cid in mdeck.get("card_ids", [])}
        if not core_set and any(deck_set == existing for existing in my_deck_sets):
            continue
        if core_set and not (deck_set & core_set):
            continue
        scored = _score_candidate_deck(
            mdeck=mdeck,
            player_cards=player_cards,
            card_catalog=card_catalog,
            my_deck_sets=my_deck_sets,
            all_my_deck_cards=all_my_deck_cards,
            core_set=core_set,
            available_evo_shards=available_evo_shards,
            target_level=target_level,
            deck_source="meta",
        )
        if scored:
            scored_meta.append(scored)

    if not core_set:
        scored_meta.sort(key=lambda d: (d[sort_score_key], d["avg_potential_level"]), reverse=True)
        return scored_meta[:top_n]

    # Exact matches from observed Top-50 Meta decks
    exact_meta = [d for d in scored_meta if d["core_matches"] == len(core_set)]
    exact_meta.sort(key=lambda d: (d[sort_score_key], d["avg_potential_level"]), reverse=True)

    results = list(exact_meta[:top_n])
    seen_keys = {tuple(sorted(d["card_ids"])) for d in results}

    # If chosen core card(s) had fewer than top_n Meta matches (including 0 off-meta matches),
    # adapt the player's highest-scoring Meta templates around the chosen core card(s).
    if len(results) < top_n:
        template_candidates: list[dict[str, Any]] = []
        for mdeck in meta_decks[:40]:
            scored_tpl = _score_candidate_deck(
                mdeck=mdeck,
                player_cards=player_cards,
                card_catalog=card_catalog,
                my_deck_sets=my_deck_sets,
                all_my_deck_cards=all_my_deck_cards,
                core_set=set(),
                available_evo_shards=available_evo_shards,
                target_level=target_level,
                deck_source="meta",
            )
            if scored_tpl:
                template_candidates.append(scored_tpl)
        template_candidates.sort(key=lambda d: (d[sort_score_key], d["avg_potential_level"]), reverse=True)

        adapted_list: list[dict[str, Any]] = []
        for tpl in template_candidates:
            adapted_raw = _adapt_meta_deck_for_cores(tpl, core_ids_list, player_cards, card_catalog)
            if not adapted_raw:
                continue
            key = tuple(sorted(adapted_raw["card_ids"]))
            if key in seen_keys:
                continue
            seen_keys.add(key)
            scored_adapted = _score_candidate_deck(
                mdeck=adapted_raw,
                player_cards=player_cards,
                card_catalog=card_catalog,
                my_deck_sets=my_deck_sets,
                all_my_deck_cards=all_my_deck_cards,
                core_set=core_set,
                available_evo_shards=available_evo_shards,
                target_level=target_level,
                deck_source="adapted",
            )
            if scored_adapted:
                adapted_list.append(scored_adapted)

        adapted_list.sort(key=lambda d: (d[sort_score_key], d["avg_potential_level"]), reverse=True)
        needed = top_n - len(results)
        results.extend(adapted_list[:needed])

    return results[:top_n]


def get_core_support_upgrade_recommendations(
    matched_decks: list[dict[str, Any]],
    card_metrics: dict[int, dict[str, Any]],
    core_ids: list[int],
    top_n: int = 8,
    use_level_dependency: bool = True,
) -> list[dict[str, Any]]:
    """Recommend which cards to prioritize collecting/investing in for the selected core card(s)."""
    if not matched_decks:
        return []

    core_set = {int(cid) for cid in core_ids}
    freq: Counter[int] = Counter()
    for deck in matched_decks:
        for cid in deck.get("card_ids", []):
            freq[int(cid)] += 1

    rows: list[dict[str, Any]] = []
    for cid, deck_cnt in freq.items():
        metric = card_metrics.get(cid)
        if not metric or metric["actual_level"] >= MAX_CARD_LEVEL:
            continue
        is_core = cid in core_set
        dep_mult = metric["level_dep_multiplier"] if use_level_dependency else 1.0
        score = (
            (50.0 if is_core else 0.0)
            + (deck_cnt * 20.0)
            + (MAX_CARD_LEVEL - metric["actual_level"]) * 2.0
        ) * dep_mult
        row = dict(metric)
        row["is_selected_core"] = is_core
        row["matched_deck_count"] = deck_cnt
        row["core_upgrade_score"] = round(score, 1)
        rows.append(row)

    rows.sort(
        key=lambda x: (x["is_selected_core"], x["core_upgrade_score"], -x["actual_level"]),
        reverse=True,
    )
    return rows[:top_n]


def get_evo_and_hero_investment_recommendations(
    player_data: dict[str, Any],
    card_catalog: dict[int, dict[str, Any]],
    card_metrics: dict[int, dict[str, Any]],
    my_decks: list[dict[str, Any]],
    meta_data: dict[str, Any] | None,
    top_n: int = 5,
    sort_mode: str = "balanced",
) -> dict[str, list[dict[str, Any]]]:
    """Recommend which locked Evolutions and Heroes to invest in next.

    Factors in:
      1. Card usage rate across global Meta, player's saved decks, recent battles, and target core synergy.
      2. Form uplift: how often Meta decks activate this card's Evo/Hero vs running it normal,
         plus empirical Meta win-rate difference (with form vs without form).
      3. Strict 3-slot mutual exclusion:
         - Same-card exclusion: if player already unlocked the OTHER form (e.g. has Hero Valkyrie,
           evaluating Evo Valkyrie), apply a strong penalty (-22 pts) since both cannot be active together.
         - Deck slot crowding: checks whether unlocking this Evo/Hero fills an OPEN slot in player's
           saved decks (max 2 Evos, max 3 special slots total) or competes with already-unlocked Evos/Heroes.
    """
    meta_decks = (meta_data or {}).get("decks", [])
    total_meta_weight = sum(max(1, int(d.get("usage_count", 1))) for d in meta_decks) or 1

    # Aggregate Meta stats per card: total appearances, active Evo appearances, active Hero appearances, win rates
    meta_stats: dict[int, dict[str, float]] = {}
    for d in meta_decks:
        w = max(1, int(d.get("usage_count", 1)))
        wins = float(d.get("wins", 0))
        decided = float(d.get("wins", 0) + d.get("losses", 0))
        evo_set = {int(x) for x in d.get("evo_card_ids", [])}
        hero_set = {int(x) for x in d.get("hero_card_ids", [])}

        for cid in {int(x) for x in d.get("card_ids", [])}:
            st = meta_stats.setdefault(
                cid,
                {
                    "total_w": 0.0,
                    "evo_w": 0.0,
                    "evo_wins": 0.0,
                    "evo_decided": 0.0,
                    "hero_w": 0.0,
                    "hero_wins": 0.0,
                    "hero_decided": 0.0,
                    "norm_w": 0.0,
                    "norm_wins": 0.0,
                    "norm_decided": 0.0,
                },
            )
            st["total_w"] += w
            if cid in evo_set:
                st["evo_w"] += w
                st["evo_wins"] += wins
                st["evo_decided"] += decided
            elif cid in hero_set:
                st["hero_w"] += w
                st["hero_wins"] += wins
                st["hero_decided"] += decided
            else:
                st["norm_w"] += w
                st["norm_wins"] += wins
                st["norm_decided"] += decided

    player_cards = player_data.get("cards_by_id", {})
    min_wr_samples = 10
    wr_prior_games = 10.0  # Bayesian smoothing toward 50% (5 wins / 10 pseudo-games)

    def _smoothed_wr(wins: float, decided: float) -> float | None:
        if decided < min_wr_samples:
            return None
        return (wins + wr_prior_games * 0.5) / (decided + wr_prior_games)

    def _analyze_my_deck_slot_fit(cid: int, form: str) -> tuple[int, int]:
        """Return (open_slot_decks, crowded_slot_decks) among player's saved decks containing cid."""
        open_fit = 0
        crowded = 0
        for deck in my_decks:
            d_ids = [int(x) for x in deck.get("card_ids", [])]
            if cid not in d_ids:
                continue
            other_ids = [x for x in d_ids if x != cid]
            existing_evos = sum(1 for x in other_ids if (player_cards.get(x) or {}).get("has_evolution"))
            existing_heroes = sum(
                1
                for x in other_ids
                if (player_cards.get(x) or {}).get("has_hero")
                or (card_catalog.get(x) or {}).get("rarity") == "champion"
            )
            total_special = min(2, existing_evos) + min(2, existing_heroes)

            if form == "evo":
                if existing_evos < 2 and total_special < 3:
                    open_fit += 1
                else:
                    crowded += 1
            else:
                if existing_heroes < 1 and total_special < 3:
                    open_fit += 1
                else:
                    crowded += 1
        return open_fit, crowded

    evo_candidates: list[dict[str, Any]] = []
    hero_candidates: list[dict[str, Any]] = []

    for cid, cat in card_catalog.items():
        pcard = player_cards.get(cid)
        metric = card_metrics.get(cid)
        if not pcard or not metric:
            continue

        st = meta_stats.get(cid, {})
        total_w = st.get("total_w", 0.0)
        usage_rate = total_w / total_meta_weight
        norm_decided = st.get("norm_decided", 0.0)
        norm_wr = _smoothed_wr(st.get("norm_wins", 0.0), norm_decided)

        for form in ("evo", "hero"):
            if form == "evo":
                if not cat.get("supports_evolution") or pcard.get("has_evolution"):
                    continue
                form_w = st.get("evo_w", 0.0)
                form_decided = st.get("evo_decided", 0.0)
                form_wr = _smoothed_wr(st.get("evo_wins", 0.0), form_decided)
                has_other_form = bool(pcard.get("has_hero"))
                form_icon = pcard.get("evo_icon_url") or cat.get("evo_icon_url") or pcard.get("icon_url", "")
            else:
                if not cat.get("supports_hero") or pcard.get("has_hero"):
                    continue
                form_w = st.get("hero_w", 0.0)
                form_decided = st.get("hero_decided", 0.0)
                form_wr = _smoothed_wr(st.get("hero_wins", 0.0), form_decided)
                has_other_form = bool(pcard.get("has_evolution"))
                form_icon = pcard.get("hero_icon_url") or cat.get("hero_icon_url") or pcard.get("icon_url", "")

            # 1. Usage & relevance score
            activation_rate = (form_w / total_w) if total_w > 0 else 0.0
            meta_usage_score = min(usage_rate * 180.0, 28.0)
            # Confidence-weighted activation score so 1-2 game cards don't get full +26
            act_confidence = total_w / (total_w + 8.0) if total_w > 0 else 0.0
            activation_score = activation_rate * 26.0 * act_confidence
            player_usage_score = (
                metric["my_deck_count"] * 22.0
                + metric["battlelog_rate"] * 18.0
                + min(metric.get("core_synergy_bonus", 0.0) * 0.6, 25.0)
            )
            # Card level readiness: higher potential level means you can actually play it right away
            level_readiness_score = (metric["potential_level"] / float(MAX_CARD_LEVEL)) * 16.0

            # 2. Form vs Normal win-rate lift (only when BOTH sides have >= 10 games, Bayesian-smoothed)
            wr_lift = 0.0
            if form_wr is not None and norm_wr is not None:
                wr_lift = form_wr - norm_wr
                wr_lift_score = max(-8.0, min(12.0, wr_lift * 60.0))
            elif form_wr is not None:
                wr_lift_score = max(-4.0, min(8.0, (form_wr - 0.50) * 40.0))
            else:
                wr_lift_score = 0.0

            # 3. 3-slot mutual exclusion & slot crowding
            same_card_penalty = 22.0 if has_other_form else 0.0
            open_slot_decks, crowded_slot_decks = _analyze_my_deck_slot_fit(cid, form)
            slot_fit_bonus = open_slot_decks * 14.0
            slot_crowd_penalty = crowded_slot_decks * 10.0

            final_score = (
                meta_usage_score
                + activation_score
                + player_usage_score
                + level_readiness_score
                + wr_lift_score
                + slot_fit_bonus
                - same_card_penalty
                - slot_crowd_penalty
            )

            row = {
                "id": cid,
                "name": metric["name"],
                "rarity": metric["rarity"],
                "form": form,
                "actual_level": metric["actual_level"],
                "potential_level": metric["potential_level"],
                "icon_url": form_icon,
                "meta_usage_rate": round(usage_rate, 4),
                "meta_form_uses": int(form_w),
                "meta_total_uses": int(total_w),
                "activation_rate": round(activation_rate, 3),
                "form_win_rate": round(form_wr, 4) if form_wr is not None else None,
                "normal_win_rate": round(norm_wr, 4) if norm_wr is not None else None,
                "form_decided": int(form_decided),
                "normal_decided": int(norm_decided),
                "wr_lift": round(wr_lift, 4),
                "my_deck_count": metric["my_deck_count"],
                "has_other_form": has_other_form,
                "same_card_penalty": same_card_penalty,
                "open_slot_decks": open_slot_decks,
                "crowded_slot_decks": crowded_slot_decks,
                "slot_crowd_penalty": slot_crowd_penalty,
                "high_lv_teammate_avg": metric.get("high_lv_teammate_avg", 0.0),
                "uplift_index": round((activation_rate * act_confidence * 100.0) + (wr_lift * 150.0), 1),
                "core_synergy_for": metric.get("core_synergy_for", []),
                "score": round(final_score, 1),
            }

            if form == "evo":
                evo_candidates.append(row)
            else:
                hero_candidates.append(row)

    def _sort_key(x: dict[str, Any]) -> tuple[Any, ...]:
        if sort_mode == "usage":
            return (x["meta_usage_rate"], x["meta_form_uses"], x["score"])
        if sort_mode == "winrate":
            return (x["form_win_rate"] is not None, x["form_win_rate"] or 0.0, x["score"])
        if sort_mode == "uplift":
            return (x["uplift_index"], x["wr_lift"], x["activation_rate"], x["score"])
        if sort_mode == "synergy":
            return (x["high_lv_teammate_avg"], x["potential_level"], x["score"])
        return (x["score"], x["activation_rate"], x["meta_usage_rate"])

    evo_candidates.sort(key=_sort_key, reverse=True)
    hero_candidates.sort(key=_sort_key, reverse=True)
    return {
        "evo": evo_candidates[:top_n],
        "hero": hero_candidates[:top_n],
    }
