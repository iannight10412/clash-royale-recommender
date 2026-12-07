"""Streamlit UI for Clash Royale Card Collection, Gold & Deck Planner."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd
import streamlit as st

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
    add_deck,
    delete_deck,
    extract_recent_decks_from_battlelog,
    load_my_decks,
    parse_deck_link,
    parse_tower_troop_from_link,
    update_deck,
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

st.set_page_config(
    page_title="Clash Royale | Card & Deck Planner",
    layout="wide",
)


@st.cache_resource(show_spinner=False)
def get_api_client() -> ClashRoyaleClient:
    return ClashRoyaleClient()


@st.cache_data(ttl=3600, show_spinner=False)
def cached_get_cards() -> dict[int, dict[str, Any]]:
    client = get_api_client()
    return client.get_cards()


@st.cache_data(ttl=300, show_spinner=False)
def cached_get_player_and_battlelog(player_tag: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    client = get_api_client()
    player = client.get_player(player_tag)
    battlelog = client.get_battlelog(player_tag)
    return player, battlelog


def fmt_int(value: int | None) -> str:
    return f"{value:,}" if value is not None else "-"


def fmt_gold(amount: int) -> str:
    if amount >= 1_000_000:
        return f"{amount / 1_000_000:.2f}M"
    if amount >= 1_000:
        return f"{amount / 1_000:.1f}K"
    return f"{amount:,}"


def format_iso_time(iso_str: str | None) -> str:
    if not iso_str:
        return "Never"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso_str


def format_tower_troop_with_level(
    tower_troop_id: int | None,
    support_cards_by_id: dict[int, dict[str, Any]],
) -> str:
    tid = int(tower_troop_id) if tower_troop_id else DEFAULT_TOWER_TROOP_ID
    label = get_tower_troop_label(tid)
    sc = support_cards_by_id.get(tid)
    if sc:
        return f"{label} (Lv.{sc['actual_level']})"
    return f"{label} (Locked)"


def render_deck_card_strip(
    card_ids: list[int],
    card_catalog: dict[int, dict[str, Any]],
    player_cards: dict[int, dict[str, Any]],
    core_evo_ids: set[int] | None = None,
    core_hero_ids: set[int] | None = None,
    infer_first_three_from_player: bool = False,
) -> None:
    """Render 8 card icons with level & active slot labels.

    Only slots 1..3 (indices 0, 1, 2) are active Evolution / Hero slots in Clash Royale.
    """
    core_evo_ids = core_evo_ids or set()
    core_hero_ids = core_hero_ids or set()
    cols = st.columns(8)
    for idx, cid in enumerate(card_ids[:8]):
        with cols[idx]:
            pcard = player_cards.get(cid)
            cat = card_catalog.get(cid, {})
            name = (pcard or cat).get("name", str(cid))
            is_special_slot = idx < 3

            has_evo = bool(pcard.get("has_evolution")) if pcard else False
            has_hero = bool(pcard.get("has_hero")) if pcard else False
            evo_icon = (pcard or cat).get("evo_icon_url", "")
            hero_icon = (pcard or cat).get("hero_icon_url", "")
            normal_icon = (pcard or cat).get("icon_url", "")

            icon = normal_icon
            slot_badge = ""

            if is_special_slot:
                is_core_evo = cid in core_evo_ids
                is_core_hero = cid in core_hero_ids

                if is_core_evo:
                    icon = evo_icon or normal_icon
                    slot_badge = " [Evo]" if has_evo else " [Missing Evo]"
                elif is_core_hero:
                    icon = hero_icon or normal_icon
                    slot_badge = " [Hero]" if has_hero else " [Missing Hero]"
                elif has_evo or has_hero or infer_first_three_from_player:
                    if has_evo and has_hero:
                        icon = hero_icon or evo_icon or normal_icon
                        slot_badge = " [Evo/Hero]"
                    elif has_hero:
                        icon = hero_icon or normal_icon
                        slot_badge = " [Hero]"
                    elif has_evo:
                        icon = evo_icon or normal_icon
                        slot_badge = " [Evo]"

            if icon:
                st.image(icon, width="stretch")
            lv_text = f"Lv.{pcard['actual_level']}" if pcard else "Locked"
            slot_prefix = f"[S{idx + 1}] " if is_special_slot else ""
            st.caption(f"{slot_prefix}**{name}**\n{lv_text}{slot_badge}")


def main() -> None:
    st.title("Clash Royale | Card & Deck Planner")

    # --- Sidebar ---
    with st.sidebar:
        st.header("Settings")
        raw_tag = st.text_input(
            "Player Tag",
            value=DEFAULT_PLAYER_TAG,
            help="Example: #2LC009JJ0",
        )
        reload_player = st.button("Reload Player Data", width="stretch")

        st.divider()
        use_level_dependency = st.toggle(
            "Apply Level-Dependency Weighting",
            value=True,
            help="ON: High-dependency win-cons & key spells x1.20, low-dependency cycle/utility x0.65. OFF: all cards x1.00.",
        )

        st.divider()
        available_evo_shards = st.number_input(
            "Available Evo Shards",
            min_value=0,
            max_value=60,
            value=0,
            step=1,
            help="Unlocking 1 Evolution takes 6 shards. Used to adjust missing-Evo penalty in Next Deck.",
        )

        st.divider()
        st.subheader("Global Meta Cache")
        meta_data = load_meta_decks()
        if meta_data:
            st.caption(
                f"Updated: {format_iso_time(meta_data.get('updated_at'))}\n\n"
                f"Cached Decks: {len(meta_data.get('decks', []))} "
                f"({meta_data.get('battles_analyzed', 0)} ranked battles)"
            )
        else:
            st.warning("No local meta_decks.json found. Click below to fetch.")

        update_meta_clicked = st.button(
            "Update Top-50 Meta Cache",
            type="primary",
            width="stretch",
        )

    try:
        player_tag = normalize_tag(raw_tag)
    except ValueError as exc:
        st.error(str(exc))
        st.stop()

    if reload_player:
        cached_get_player_and_battlelog.clear()

    if update_meta_clicked:
        progress_bar = st.sidebar.progress(0, text="Fetching global Top-50 leaderboard...")
        try:
            client = get_api_client()

            def on_progress(current: int, total: int, message: str) -> None:
                ratio = (current / total) if total > 0 else 0.0
                progress_bar.progress(min(max(ratio, 0.0), 1.0), text=message)

            meta_data = fetch_and_save_meta_decks(
                client=client,
                top_n=50,
                request_delay=0.15,
                progress_callback=on_progress,
            )
            progress_bar.progress(1.0, text="Meta cache updated")
            st.sidebar.success(f"Updated {len(meta_data.get('decks', []))} decks.")
        except ClashRoyaleAPIError as exc:
            progress_bar.empty()
            st.sidebar.error(f"Meta update failed: {exc}")

    try:
        with st.spinner(f"Loading data for {player_tag}..."):
            card_catalog = cached_get_cards()
            player_data, battlelog = cached_get_player_and_battlelog(player_tag)
    except ClashRoyaleAPIError as exc:
        st.error(f"API error: {exc}")
        st.stop()

    my_decks = load_my_decks()
    card_metrics = build_card_metrics(
        player_data=player_data,
        card_catalog=card_catalog,
        my_decks=my_decks,
        battlelog=battlelog,
        meta_data=meta_data,
    )
    account_gold = compute_account_gold_summary(card_metrics)
    support_cards_by_id = player_data.get("support_cards_by_id", {})
    tower_troop_ids = list(TOWER_TROOP_CATALOG.keys())

    # Player & Gold summary strip
    m1, m2, m3, m4, m5, m6 = st.columns(6)
    m1.metric("Player", player_data["name"], player_data["tag"])
    m2.metric("Trophies", f"{player_data['trophies']:,}", f"Best {player_data['best_trophies']:,}")
    m3.metric(
        "Evos / Heroes",
        f"{sum(1 for c in player_data['cards'] if c['has_evolution'])} / {sum(1 for c in player_data['cards'] if c.get('has_hero'))}",
        f"Cards {len(player_data['cards'])}/{len(card_catalog)}",
    )
    m4.metric("Saved Decks", str(len(my_decks)))
    m5.metric(
        "Gold to Current Cap",
        fmt_gold(account_gold["gold_to_cap_now"]),
        f"{account_gold['gold_to_cap_now']:,} ({account_gold['upgradeable_cards']} upgradeable)",
    )
    m6.metric(
        "Gold to Full Max",
        fmt_gold(account_gold["gold_to_max"]),
        f"{account_gold['gold_to_max']:,} (all Lv.16)",
    )

    if not my_decks:
        st.info("No saved decks yet. Add your main decks in the 'My Decks' tab to give them top priority.")

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "Card Collection Priority",
            "Wild Cards by Rarity",
            "My Decks",
            "Next Deck",
        ]
    )

    # =========================================================================
    # Tab 1: Full Card Collection Priority
    # =========================================================================
    with tab1:
        st.subheader("Card Collection Priority (All Rarities)")
        st.caption(
            "Because copies are much harder to earn than Gold, scoring simulates spending your current copies first (Potential Level) and prioritizes cards that genuinely lack copies."
        )
        with st.expander("Scoring Rules"):
            st.markdown(
                """
                - **Base Score**: Saved Decks x `45` + Recent Battle Usage Rate x `25` + Top-50 Meta Count x `6.5` (cap `45`) + Evo/Hero unlocked `+4` each.
                - **Potential Level Adjustment**: Simulates upgrading with existing copies up to `Potential Level`:
                  - Low-level urgency: `(16 - Potential Level) x 2.5` if actively used and `Potential Level <= 14`.
                  - Unspent-copy discount: `-4` per level already upgradeable now (indicates Gold bottleneck rather than copy shortage).
                  - Cards with enough copies to hit Lv.16 are multiplied by `0.25` and sorted to the bottom.
                - **Level Dependency (Sidebar Toggle)**: High `x1.20` (win-cons, key spells, spell-sensitive troops), Medium `x1.00`, Low `x0.65` (cycle/utility).
                """
            )

        all_upgrades = get_top_upgrade_priorities(
            card_metrics, top_n=None, use_level_dependency=use_level_dependency
        )

        if not all_upgrades:
            st.success("All owned cards are maxed (Lv.16).")
        else:
            ready_total = sum(1 for x in all_upgrades if x["levels_upgradeable_now"] > 0)
            f1, f2, f3 = st.columns([2, 2.5, 2])
            with f1:
                status_filter = st.selectbox(
                    "Status Filter",
                    options=[
                        f"All Non-Maxed ({len(all_upgrades)})",
                        f"Upgradeable Now ({ready_total})",
                        f"Needs More Copies ({len(all_upgrades) - ready_total})",
                    ],
                )
            with f2:
                selected_rarities = st.multiselect(
                    "Rarity Filter",
                    options=RARITY_ORDER,
                    default=RARITY_ORDER,
                    format_func=lambda r: RARITY_LABELS_ZH[r],
                )
            with f3:
                search_query = st.text_input("Search Card", placeholder="e.g. Knight, Arrows")

            filtered_upgrades = all_upgrades
            if status_filter.startswith("Upgradeable Now"):
                filtered_upgrades = [x for x in filtered_upgrades if x["levels_upgradeable_now"] > 0]
            elif status_filter.startswith("Needs More Copies"):
                filtered_upgrades = [x for x in filtered_upgrades if x["levels_upgradeable_now"] == 0]

            if selected_rarities:
                filtered_upgrades = [x for x in filtered_upgrades if x["rarity"] in selected_rarities]
            else:
                filtered_upgrades = []

            if search_query.strip():
                q = search_query.strip().lower()
                filtered_upgrades = [x for x in filtered_upgrades if q in x["name"].lower()]

            st.markdown(f"#### Top {min(10, len(filtered_upgrades))} Priority Cards")
            if not filtered_upgrades:
                st.info("No cards match the current filter.")
            else:
                for item in filtered_upgrades[:10]:
                    with st.container(border=True):
                        c_rank, c_img, c_info, c_status = st.columns([0.6, 0.9, 5.2, 2.5])
                        with c_rank:
                            st.markdown(f"### #{item['rank']}")
                        with c_img:
                            if item["icon_url"]:
                                st.image(item["icon_url"], width=68)
                        with c_info:
                            tags = []
                            if item["has_evolution"]:
                                tags.append("[Evo]")
                            if item.get("has_hero"):
                                tags.append("[Hero]")
                            tag_str = (" " + " ".join(tags)) if tags else ""
                            pot_str = (
                                f" (Copies reach Lv.{item['potential_level']})"
                                if item["levels_upgradeable_now"] > 0
                                else ""
                            )
                            st.markdown(
                                f"**{item['name']}**{tag_str} | `{item['rarity_zh']}` | "
                                f"**Lv.{item['actual_level']}**{pot_str}"
                            )
                            st.write(item["reason"])
                            st.caption(
                                f"Copies: {fmt_int(item['count'])} / {fmt_int(item['required_next'])} | "
                                f"Gold to Cap: {item['gold_to_cap_now']:,} | Gold to Max: {item['gold_to_max']:,} | "
                                f"Score: {item['priority_score']}"
                            )
                        with c_status:
                            if item["copies_capped_to_max"]:
                                st.success(item["status_label"])
                            elif item["levels_upgradeable_now"] > 0:
                                st.info(item["status_label"])
                            else:
                                st.warning(item["status_label"])
                            st.progress(item["progress_after_cap"])

    # =========================================================================
    # Tab 2: All 5 Rarities Wild Card Recommendations
    # =========================================================================
    with tab2:
        st.subheader("Wild Card Priority by Rarity (Top 3 Each)")
        st.caption("Cards that already have enough copies to reach Lv.16 are automatically excluded.")
        with st.expander("Scoring Rules"):
            st.markdown(
                """
                - **Exclusion**: Cards whose existing copies already cover Lv.16 are excluded.
                - **Base Score**: Saved Decks x `45` + Recent Usage Rate x `25` + Top-50 Meta Count x `6.5` (cap `45`) + Evo/Hero `+4` each.
                - **Copy Shortage Bonus**: `+10` to `+20` when 0 levels are upgradeable now; `0` to `+2` when surplus copies exist.
                - **Level Gap Bonus**: `(16 - Potential Level) x 1.5` for cards in Saved Decks or Meta.
                - **Level Dependency (Sidebar Toggle)**: High `x1.20`, Medium `x1.00`, Low `x0.65`.
                """
            )

        wc_by_rarity = get_wildcard_recommendations_by_rarity(
            card_metrics, top_per_rarity=3, use_level_dependency=use_level_dependency
        )

        for rarity in RARITY_ORDER:
            st.markdown(f"#### {RARITY_LABELS_ZH[rarity]}")
            items = wc_by_rarity.get(rarity, [])
            if not items:
                st.caption("No cards in this rarity need additional copies.")
                continue

            cols = st.columns(3)
            for idx, item in enumerate(items):
                with cols[idx]:
                    with st.container(border=True):
                        head_l, head_r = st.columns([1, 2.6])
                        with head_l:
                            if item["icon_url"]:
                                st.image(item["icon_url"], width="stretch")
                        with head_r:
                            st.markdown(f"**#{idx + 1} {item['name']}**")
                            lv_line = (
                                f"Lv.{item['actual_level']} -> Potential Lv.{item['potential_level']}"
                                if item["levels_upgradeable_now"] > 0
                                else f"Lv.{item['actual_level']}"
                            )
                            st.caption(f"{lv_line} (Score {item['wildcard_score']})")
                            if item["levels_upgradeable_now"] > 0:
                                st.info(f"After cap: need {fmt_int(item['shortage_after_cap'])} copies")
                            else:
                                st.warning(f"Need {fmt_int(item['shortage_next'])} copies")

                        st.markdown(
                            f"- Saved Decks: **{item['my_deck_count']}** | Top-50 Meta: **{item['meta_deck_count']}**\n"
                            f"- Progress: `{fmt_int(item['count'])} / {fmt_int(item['required_next'])}`\n"
                            f"- Gold to Cap: `{item['gold_to_cap_now']:,}` | Max: `{item['gold_to_max']:,}`"
                        )
                        st.progress(item["progress_after_cap"])
                        st.caption(item["reason"])

    # =========================================================================
    # Tab 3: My Decks Manager + Tower Troop + Bottleneck Analysis
    # =========================================================================
    with tab3:
        st.subheader("My Decks & Bottleneck Analysis")
        with st.expander("Bottleneck Rules"):
            st.markdown(
                """
                - Picks the top 2 non-maxed (`Lv < 16`) bottlenecks in each deck by actual level and level dependency.
                - When Level-Dependency Weighting is ON, high-dependency cards shift `-0.5` effective levels (higher priority) and low-dependency cycle cards shift `+1.5` (lower priority).
                - Slots `[S1]`–`[S3]` represent active Evolution / Hero slots. Each deck also tracks its Tower Troop.
                """
            )

        with st.expander("Add a Deck", expanded=not bool(my_decks)):
            add_mode = st.radio(
                "Method",
                options=[
                    "Paste Copy Deck Link",
                    "Select 8 Cards Manually",
                    "Import from Recent Battles",
                ],
                horizontal=True,
            )

            # Mode A: Deck Link
            if add_mode == "Paste Copy Deck Link":
                with st.form("add_deck_link_form", clear_on_submit=True):
                    link_name = st.text_input("Deck Name", placeholder="e.g. Royal Hogs AQ, RG Cycle")
                    link_tower = st.selectbox(
                        "Tower Troop (auto-detected if link includes tt=)",
                        options=tower_troop_ids,
                        format_func=lambda tid: format_tower_troop_with_level(tid, support_cards_by_id),
                    )
                    deck_link = st.text_area(
                        "In-Game Copy Deck Link",
                        placeholder="https://link.clashroyale.com/en/?clashroyale://copyDeck?deck=26000000;...",
                        height=80,
                    )
                    submitted = st.form_submit_button("Parse & Save", type="primary")
                    if submitted:
                        try:
                            parsed_ids = parse_deck_link(deck_link)
                            link_tt = parse_tower_troop_from_link(deck_link)
                            final_tt = link_tt if link_tt in TOWER_TROOP_CATALOG else link_tower
                            add_deck(
                                name=link_name,
                                card_ids=parsed_ids,
                                source="link",
                                card_catalog=card_catalog,
                                tower_troop_id=final_tt,
                            )
                            st.success(f"Saved deck '{link_name}'.")
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))

            # Mode B: Manual 8-card Multiselect
            elif add_mode == "Select 8 Cards Manually":
                sorted_catalog = sorted(card_catalog.values(), key=lambda c: c["name"])
                label_to_id = {
                    f"{c['name']} ({RARITY_LABELS_ZH.get(c['rarity'], c['rarity'])})": c["id"]
                    for c in sorted_catalog
                }
                with st.form("add_deck_manual_form", clear_on_submit=True):
                    manual_name = st.text_input("Deck Name", placeholder="e.g. Log Bait, Lavaloon")
                    manual_tower = st.selectbox(
                        "Tower Troop",
                        options=tower_troop_ids,
                        format_func=lambda tid: format_tower_troop_with_level(tid, support_cards_by_id),
                    )
                    selected_labels = st.multiselect(
                        "Select 8 Cards (first 3 are Evo / Hero slots)",
                        options=list(label_to_id.keys()),
                        max_selections=8,
                    )
                    submitted = st.form_submit_button("Save Deck", type="primary")
                    if submitted:
                        try:
                            selected_ids = [label_to_id[lbl] for lbl in selected_labels]
                            add_deck(
                                name=manual_name,
                                card_ids=selected_ids,
                                source="manual",
                                card_catalog=card_catalog,
                                tower_troop_id=manual_tower,
                            )
                            st.success(f"Saved deck '{manual_name}'.")
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))

            # Mode C: One-click Import from Recent Battlelog
            else:
                recent_decks = extract_recent_decks_from_battlelog(battlelog)
                if not recent_decks:
                    st.info("No standard 8-card decks found in recent battlelog.")
                else:
                    existing_sets = [set(int(cid) for cid in d.get("card_ids", [])) for d in my_decks]
                    for idx, rdeck in enumerate(recent_decks[:8]):
                        already_saved = set(rdeck["card_ids"]) in existing_sets
                        tt_id = rdeck.get("tower_troop_id", DEFAULT_TOWER_TROOP_ID)
                        with st.container(border=True):
                            top_l, top_r = st.columns([4, 2])
                            with top_l:
                                st.markdown(
                                    f"**Recent Deck #{idx + 1}** | **{rdeck['games']} games** "
                                    f"({rdeck['wins']}W {rdeck['losses']}L, {rdeck['win_rate'] * 100:.0f}% WR) | "
                                    f"Tower: {format_tower_troop_with_level(tt_id, support_cards_by_id)}"
                                )
                            with top_r:
                                import_name = st.text_input(
                                    "Deck Name",
                                    value=f"Recent Deck #{idx + 1}",
                                    key=f"bl_name_{idx}",
                                    label_visibility="collapsed",
                                )
                                if st.button(
                                    "Saved" if already_saved else "Import Deck",
                                    key=f"bl_import_{idx}",
                                    disabled=already_saved,
                                    width="stretch",
                                ):
                                    try:
                                        add_deck(
                                            name=import_name,
                                            card_ids=rdeck["card_ids"],
                                            source="battlelog",
                                            card_catalog=card_catalog,
                                            tower_troop_id=tt_id,
                                        )
                                        st.success(f"Imported '{import_name}'.")
                                        st.rerun()
                                    except ValueError as exc:
                                        st.error(str(exc))

                            render_deck_card_strip(
                                rdeck["card_ids"],
                                card_catalog,
                                player_data["cards_by_id"],
                                core_evo_ids=set(rdeck.get("evo_card_ids", [])),
                                core_hero_ids=set(rdeck.get("hero_card_ids", [])),
                            )

        st.divider()
        st.subheader(f"Saved Decks ({len(my_decks)})")

        if not my_decks:
            st.caption("No decks saved yet.")
        else:
            sorted_catalog = sorted(card_catalog.values(), key=lambda c: c["name"])
            id_to_label = {
                c["id"]: f"{c['name']} ({RARITY_LABELS_ZH.get(c['rarity'], c['rarity'])})"
                for c in sorted_catalog
            }
            label_to_id = {v: k for k, v in id_to_label.items()}

            for deck in my_decks:
                deck_id = deck["id"]
                deck_tt = deck.get("tower_troop_id", DEFAULT_TOWER_TROOP_ID)
                analysis = analyze_my_deck_bottlenecks(
                    deck, card_metrics, card_catalog, use_level_dependency=use_level_dependency
                )

                with st.container(border=True):
                    h1, h2, h3 = st.columns([4.0, 3.3, 1.2])
                    with h1:
                        st.markdown(f"### {deck['name']}")
                        st.caption(f"Tower Troop: {format_tower_troop_with_level(deck_tt, support_cards_by_id)}")
                    with h2:
                        st.caption(
                            f"Avg Level: **Lv.{analysis['avg_level']}** | Lowest: **Lv.{analysis['min_level']}**\n\n"
                            f"Gold to Cap: **{analysis['gold_to_cap_now']:,}** | Gold to Max: **{analysis['gold_to_max']:,}**"
                        )
                    with h3:
                        if st.button("Delete", key=f"del_{deck_id}", width="stretch"):
                            delete_deck(deck_id)
                            st.rerun()

                    render_deck_card_strip(
                        deck["card_ids"],
                        card_catalog,
                        player_data["cards_by_id"],
                        infer_first_three_from_player=True,
                    )

                    if analysis["top_bottlenecks"]:
                        first = analysis["top_bottlenecks"][0]
                        msg = (
                            f"Top Bottleneck: **{first['name']}** (Lv.{first['actual_level']}, {first['status_label']})"
                        )
                        if len(analysis["top_bottlenecks"]) > 1:
                            second = analysis["top_bottlenecks"][1]
                            msg += (
                                f" | Next: **{second['name']}** (Lv.{second['actual_level']}, {second['status_label']})"
                            )
                        st.warning(msg)
                    else:
                        st.success("All cards in this deck are maxed (Lv.16).")

                    with st.expander("Edit Deck"):
                        with st.form(f"edit_form_{deck_id}"):
                            new_name = st.text_input("Deck Name", value=deck["name"])
                            tt_index = tower_troop_ids.index(deck_tt) if deck_tt in tower_troop_ids else 0
                            new_tower = st.selectbox(
                                "Tower Troop",
                                options=tower_troop_ids,
                                index=tt_index,
                                format_func=lambda tid: format_tower_troop_with_level(tid, support_cards_by_id),
                            )
                            current_labels = [
                                id_to_label[cid] for cid in deck["card_ids"] if cid in id_to_label
                            ]
                            new_labels = st.multiselect(
                                "Cards (8 cards; first 3 are Evo / Hero slots)",
                                options=list(label_to_id.keys()),
                                default=current_labels,
                                max_selections=8,
                            )
                            if st.form_submit_button("Save Changes"):
                                try:
                                    new_ids = [label_to_id[lbl] for lbl in new_labels]
                                    update_deck(
                                        deck_id=deck_id,
                                        name=new_name,
                                        card_ids=new_ids,
                                        tower_troop_id=new_tower,
                                        card_catalog=card_catalog,
                                    )
                                    st.success("Deck updated.")
                                    st.rerun()
                                except ValueError as exc:
                                    st.error(str(exc))

    # =========================================================================
    # Tab 4: Top 5 Next Decks (with Any-Core Selection + Off-Meta Adaptation)
    # =========================================================================
    with tab4:
        st.subheader("Next Deck Recommendations (Top 5 | Custom Core Supported)")
        st.caption(
            "Ranked by Potential Avg Level, Lv.16 copy cost, overlap with your saved decks, and Top-3 slot Evo/Hero readiness. "
            "If a chosen core card does not appear in Top-50 Meta, decks are automatically adapted from top Meta templates."
        )
        with st.expander("Scoring Rules"):
            st.markdown(
                """
                - **Base Score (No Evo/Hero Penalty)**:
                  - Potential Avg Level: `(Avg Potential Level / 16) x 45`
                  - Overlap with Saved Decks: `Shared Cards x 3.5 + Max Single-Deck Overlap x 1.5`
                  - Meta Strength: Usage bonus (up to `+15`) + Win-rate bonus above 45%
                  - Copy Shortage Penalty: weighted copy cost to Lv.16 (`0` to `-28`, plus `-6` per locked card)
                - **Evo / Hero Penalty (Slots 1-3 Only)**:
                  - Missing Core Evo (insufficient shards): `-8` each (`-2` if your Evo Shards can unlock it)
                  - Missing Core Hero: `-8` each
                - **Total Score** = `Base Score - Evo/Hero Penalty` (use toggle to sort by Base Score).
                """
            )

        if not meta_data or not meta_data.get("decks"):
            st.warning("No Meta cache found. Click 'Update Top-50 Meta Cache' in the sidebar.")
        else:
            meta_freq: dict[int, int] = {}
            for md in meta_data.get("decks", []):
                for cid in set(md.get("card_ids", [])):
                    meta_freq[int(cid)] = meta_freq.get(int(cid), 0) + 1

            all_card_ids_sorted = sorted(
                card_catalog.keys(),
                key=lambda cid: (-meta_freq.get(cid, 0), card_catalog[cid]["name"]),
            )
            core_option_labels = {
                cid: (
                    f"{card_catalog[cid]['name']} ({meta_freq[cid]} Meta decks)"
                    if meta_freq.get(cid, 0) > 0
                    else f"{card_catalog[cid]['name']} (Off-Meta - auto-adapted)"
                )
                for cid in all_card_ids_sorted
            }
            c_core, c_opt = st.columns([3.2, 1.8])
            with c_core:
                selected_core_ids = st.multiselect(
                    "Target Core Card(s) (optional, pick 1-3)",
                    options=all_card_ids_sorted,
                    format_func=lambda cid: core_option_labels[cid],
                    max_selections=3,
                    placeholder="e.g. Hog Rider, Royal Giant, Sparky, Pekka...",
                )
            with c_opt:
                st.write("")
                ignore_special_penalty = st.toggle(
                    "Sort without Evo/Hero Penalty",
                    value=False,
                    help="Sort purely by Base Score (Potential Level, overlap, and copy cost).",
                )

            next_decks = get_next_meta_deck_recommendations(
                player_data=player_data,
                card_catalog=card_catalog,
                my_decks=my_decks,
                meta_data=meta_data,
                available_evo_shards=int(available_evo_shards),
                top_n=5,
                required_core_ids=selected_core_ids,
                ignore_special_penalty=ignore_special_penalty,
            )

            if not next_decks:
                st.info("No decks available to recommend.")
            else:
                if selected_core_ids:
                    picked_names = ", ".join(card_catalog[cid]["name"] for cid in selected_core_ids)
                    meta_cnt = sum(1 for d in next_decks if d.get("deck_source") == "meta")
                    adapted_cnt = sum(1 for d in next_decks if d.get("deck_source") == "adapted")
                    if adapted_cnt > 0 and meta_cnt == 0:
                        st.info(
                            f"Core '{picked_names}' did not appear in cached Top-50 Meta decks. "
                            f"Generated {adapted_cnt} role-matched decks adapted from your highest-level Meta templates."
                        )
                    elif adapted_cnt > 0:
                        st.info(
                            f"Showing {meta_cnt} Top-50 Meta deck(s) + {adapted_cnt} adapted deck(s) built around '{picked_names}'."
                        )
                    else:
                        st.info(f"Showing {meta_cnt} Top-50 Meta deck(s) containing '{picked_names}'.")

                    support_upgrades = get_core_support_upgrade_recommendations(
                        matched_decks=next_decks,
                        card_metrics=card_metrics,
                        core_ids=selected_core_ids,
                        top_n=8,
                        use_level_dependency=use_level_dependency,
                    )
                    if support_upgrades:
                        with st.expander(f"Priority Support Cards for '{picked_names}'", expanded=True):
                            sup_rows = []
                            for s in support_upgrades:
                                sup_rows.append(
                                    {
                                        "Role": "Core" if s["is_selected_core"] else "Support",
                                        "Card": s["name"],
                                        "Rarity": s["rarity_zh"],
                                        "Level Dep.": s["level_dep_badge"],
                                        "Level": f"Lv.{s['actual_level']} (Pot. Lv.{s['potential_level']})",
                                        "Status": s["status_label"],
                                        "Gold to Cap": s["gold_to_cap_now"],
                                        "In Decks": f"{s['matched_deck_count']} / {len(next_decks)}",
                                    }
                                )
                            st.dataframe(pd.DataFrame(sup_rows), width="stretch", hide_index=True)

                for rank, mdeck in enumerate(next_decks, start=1):
                    with st.container(border=True):
                        src_tag = "[Adapted for Core]" if mdeck.get("deck_source") == "adapted" else "[Global Meta]"
                        my_deck_badge = " | [In My Decks]" if mdeck.get("is_exact_my_deck") else ""
                        mdeck_tt = mdeck.get("tower_troop_id", DEFAULT_TOWER_TROOP_ID)
                        st.markdown(
                            f"### #{rank} {src_tag} | "
                            f"Base Score (No Evo/Hero): **{mdeck['base_score']}** | "
                            f"Total Score: **{mdeck['score']}**{my_deck_badge}"
                        )
                        st.caption(f"Tower Troop: {format_tower_troop_with_level(mdeck_tt, support_cards_by_id)}")

                        k1, k2, k3, k4, k5 = st.columns(5)
                        k1.metric("Avg / Potential Lv", f"Lv.{mdeck['avg_level']}", f"Pot. Lv.{mdeck['avg_potential_level']}")
                        if mdeck.get("deck_source") == "adapted":
                            k2.metric("Deck Source", "Adapted", f"Template WR {mdeck['win_rate'] * 100:.1f}%")
                        else:
                            k2.metric("Meta WR / Games", f"{mdeck['win_rate'] * 100:.1f}%", f"{mdeck['usage_count']} games ({mdeck['usage_rate'] * 100:.2f}%)")
                        k3.metric("Saved Deck Overlap", f"{mdeck['shared_with_any_my_deck']} / 8", f"Max single {mdeck['max_overlap']}")
                        k4.metric("Gold Cap / Max", fmt_gold(mdeck["gold_to_cap_now"]), f"Max {fmt_gold(mdeck['gold_to_max'])}")
                        total_pen = mdeck.get("total_special_penalty", mdeck.get("evo_penalty", 0))
                        k5.metric(
                            "Evo / Hero Penalty",
                            f"-{total_pen}" if total_pen > 0 else "0",
                            f"Evo -{mdeck['evo_penalty']} / Hero -{mdeck.get('hero_penalty', 0)}",
                        )

                        render_deck_card_strip(
                            mdeck["card_ids"],
                            card_catalog,
                            player_data["cards_by_id"],
                            core_evo_ids=set(mdeck.get("evo_card_ids", [])),
                            core_hero_ids=set(mdeck.get("hero_card_ids", [])),
                        )

                        missing_evos = mdeck.get("missing_evo_names", [])
                        missing_heroes = mdeck.get("missing_hero_names", [])

                        if missing_evos:
                            missing_evo_str = ", ".join(missing_evos)
                            if mdeck["unmet_evos"] > 0:
                                st.error(
                                    f"Missing Core Evo (Slots 1-3): {missing_evo_str} "
                                    f"(needs {mdeck['evo_shards_needed']} shards; have {available_evo_shards}; -{mdeck['evo_penalty']} pts)."
                                )
                            else:
                                st.warning(
                                    f"Missing Core Evo (Slots 1-3): {missing_evo_str} "
                                    f"(needs {mdeck['evo_shards_needed']} shards; unlockable now; -{mdeck['evo_penalty']} pts)."
                                )

                        if missing_heroes:
                            missing_hero_str = ", ".join(missing_heroes)
                            st.error(
                                f"Missing Core Hero (Slots 1-3): {missing_hero_str} (-{mdeck.get('hero_penalty', 0)} pts)."
                            )

                        if not missing_evos and not missing_heroes:
                            st.success("All required Slot 1-3 Evolutions and Heroes are unlocked.")

                        with st.expander("Card Breakdown (Levels, Shortage & Gold)"):
                            df_rows = []
                            for c in mdeck["cards"]:
                                evo_col = "-"
                                if c["is_core_evo"]:
                                    evo_col = "Unlocked" if c["has_evolution"] else "Missing"
                                hero_col = "-"
                                if c.get("is_core_hero"):
                                    hero_col = "Unlocked" if c.get("has_hero") else "Missing"
                                df_rows.append(
                                    {
                                        "Card": c["name"],
                                        "Rarity": c["rarity_zh"],
                                        "Level": f"Lv.{c['actual_level']}" if c["owned"] else "Locked",
                                        "Potential Lv": f"Lv.{c['potential_level']}" if c["owned"] else "-",
                                        "Copies": c["count"],
                                        "Shortage (Lv.16)": c["shortage_to_14"],
                                        "Gold to Cap": c["gold_to_cap_now"],
                                        "Gold to Max": c["gold_to_max"],
                                        "Core Evo": evo_col,
                                        "Core Hero": hero_col,
                                        "In Saved Decks": "Yes" if c["in_my_decks"] else "No",
                                    }
                                )
                            st.dataframe(pd.DataFrame(df_rows), width="stretch", hide_index=True)


if __name__ == "__main__":
    main()
