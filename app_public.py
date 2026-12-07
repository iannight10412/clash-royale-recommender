"""Public multi-user Streamlit version of Clash Royale Card & Deck Planner.

Differences from local app.py:
- Custom decks are isolated per visitor in st.session_state (never written to a shared server file).
- Supports JSON export/import of custom decks for visitors to keep their decks across sessions.
- Reads pre-cached meta_decks.json without exposing a public Top-50 Meta refresh button.
- Reads CR_API_TOKEN from st.secrets first (for Streamlit Community Cloud), falling back to .env.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections import deque
from datetime import datetime
from typing import Any

import pandas as pd
import streamlit as st

from api_client import (
    ClashRoyaleAPIError,
    ClashRoyaleClient,
    DEFAULT_TOWER_TROOP_ID,
    TOWER_TROOP_CATALOG,
    get_tower_troop_label,
    normalize_tag,
)
from meta_fetcher import load_meta_decks
from my_decks_manager import (
    extract_recent_decks_from_battlelog,
    parse_deck_link,
    parse_tower_troop_from_link,
    validate_deck_cards,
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


IP_MAX_REQUESTS = 10
IP_WINDOW_SECONDS = 600  # 10 minutes
GLOBAL_MAX_REQUESTS = 60
GLOBAL_WINDOW_SECONDS = 600  # 10 minutes


class SlidingWindowRateLimiter:
    """Thread-safe per-IP + global sliding-window rate limiter for upstream API calls."""

    def __init__(
        self,
        ip_limit: int = IP_MAX_REQUESTS,
        ip_window: int = IP_WINDOW_SECONDS,
        global_limit: int = GLOBAL_MAX_REQUESTS,
        global_window: int = GLOBAL_WINDOW_SECONDS,
    ) -> None:
        self.ip_limit = ip_limit
        self.ip_window = ip_window
        self.global_limit = global_limit
        self.global_window = global_window
        self._lock = threading.Lock()
        self._ip_hits: dict[str, deque[float]] = {}
        self._global_hits: deque[float] = deque()

    def _prune(self, dq: deque[float], cutoff: float) -> None:
        while dq and dq[0] <= cutoff:
            dq.popleft()

    def check_and_record(self, client_key: str) -> tuple[bool, int, str]:
        """Return (allowed, retry_after_seconds, reason)."""
        now = time.monotonic()
        with self._lock:
            self._prune(self._global_hits, now - self.global_window)
            if len(self._global_hits) >= self.global_limit:
                retry = max(1, int(self._global_hits[0] + self.global_window - now))
                return False, retry, "Global API rate limit reached. Please try again later."

            ip_dq = self._ip_hits.setdefault(client_key, deque())
            self._prune(ip_dq, now - self.ip_window)
            if len(ip_dq) >= self.ip_limit:
                retry = max(1, int(ip_dq[0] + self.ip_window - now))
                return (
                    False,
                    retry,
                    f"IP rate limit reached (max {self.ip_limit} new player lookups per {self.ip_window // 60} min).",
                )

            ip_dq.append(now)
            self._global_hits.append(now)
            return True, 0, ""


@st.cache_resource(show_spinner=False)
def get_rate_limiter() -> SlidingWindowRateLimiter:
    return SlidingWindowRateLimiter()


def get_client_ip_key() -> str:
    """Extract visitor IP from Streamlit proxy headers, falling back to a session key."""
    try:
        headers = st.context.headers
        if headers:
            xff = headers.get("X-Forwarded-For") or headers.get("x-forwarded-for")
            if xff:
                return xff.split(",")[0].strip()
            real_ip = headers.get("X-Real-Ip") or headers.get("x-real-ip")
            if real_ip:
                return real_ip.strip()
    except Exception:
        pass
    try:
        ip_addr = getattr(st.context, "ip_address", None)
        if ip_addr:
            return str(ip_addr)
    except Exception:
        pass
    if "_anon_client_key" not in st.session_state:
        st.session_state["_anon_client_key"] = f"session:{uuid.uuid4().hex[:12]}"
    return st.session_state["_anon_client_key"]


@st.cache_resource(show_spinner=False)
def get_api_client() -> ClashRoyaleClient:
    token = None
    try:
        token = st.secrets.get("CR_API_TOKEN")
    except Exception:
        token = None
    return ClashRoyaleClient(token=token)


@st.cache_data(ttl=3600, show_spinner=False)
def cached_get_cards() -> dict[int, dict[str, Any]]:
    return get_api_client().get_cards()


@st.cache_data(ttl=300, show_spinner=False)
def cached_get_player_and_battlelog(player_tag: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Fetch player + battlelog with 5-minute shared cache and per-IP/global rate limiting.

    Because this runs inside @st.cache_data, cached tags do NOT consume rate-limit quota.
    """
    client_key = get_client_ip_key()
    allowed, retry_after, reason = get_rate_limiter().check_and_record(client_key)
    if not allowed:
        raise ClashRoyaleAPIError(
            f"{reason} Please wait {retry_after} seconds before querying a new tag.",
            status_code=429,
        )
    client = get_api_client()
    return client.get_player(player_tag), client.get_battlelog(player_tag)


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


def get_session_decks() -> list[dict[str, Any]]:
    if "public_my_decks" not in st.session_state:
        st.session_state["public_my_decks"] = []
    return st.session_state["public_my_decks"]


def render_deck_card_strip(
    card_ids: list[int],
    card_catalog: dict[int, dict[str, Any]],
    player_cards: dict[int, dict[str, Any]],
    core_evo_ids: set[int] | None = None,
    core_hero_ids: set[int] | None = None,
) -> None:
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
                if cid in core_evo_ids:
                    icon = evo_icon or normal_icon
                    slot_badge = " [Evo]" if has_evo else " [Missing Evo]"
                elif cid in core_hero_ids:
                    icon = hero_icon or normal_icon
                    slot_badge = " [Hero]" if has_hero else " [Missing Hero]"
                elif has_evo or has_hero:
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
            value="",
            placeholder="#2LC009JJ0",
            help="Enter any Clash Royale player tag (with or without #).",
        )
        st.button("Load Player", type="primary", width="stretch")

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
            help="Unlocking 1 Evolution takes 6 shards.",
        )

        st.divider()
        st.subheader("Global Meta Snapshot")
        meta_data = load_meta_decks()
        if meta_data:
            st.caption(
                f"Updated: {format_iso_time(meta_data.get('updated_at'))}\n\n"
                f"Cached Decks: {len(meta_data.get('decks', []))} "
                f"({meta_data.get('battles_analyzed', 0)} ranked battles)"
            )
        else:
            st.warning("Meta cache is not available yet.")

    if not raw_tag.strip():
        st.info("Enter your Clash Royale Player Tag in the left sidebar (for example `#2LC009JJ0`) to start.")
        st.caption(
            "This content is not affiliated with, endorsed, sponsored, or specifically approved by Supercell and Supercell is not responsible for it."
        )
        st.stop()

    try:
        player_tag = normalize_tag(raw_tag)
    except ValueError as exc:
        st.error(str(exc))
        st.stop()

    try:
        with st.spinner(f"Loading data for {player_tag}..."):
            card_catalog = cached_get_cards()
            player_data, battlelog = cached_get_player_and_battlelog(player_tag)
    except ClashRoyaleAPIError as exc:
        st.error(f"API error: {exc}")
        st.stop()

    my_decks = get_session_decks()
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

    # Summary KPIs
    m1, m2, m3, m4, m5, m6 = st.columns(6)
    m1.metric("Player", player_data["name"], player_data["tag"])
    m2.metric("Trophies", f"{player_data['trophies']:,}", f"Best {player_data['best_trophies']:,}")
    m3.metric(
        "Evos / Heroes",
        f"{sum(1 for c in player_data['cards'] if c['has_evolution'])} / {sum(1 for c in player_data['cards'] if c.get('has_hero'))}",
        f"Cards {len(player_data['cards'])}/{len(card_catalog)}",
    )
    m4.metric("Session Decks", str(len(my_decks)))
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

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "Card Collection Priority",
            "Wild Cards by Rarity",
            "My Decks",
            "Next Deck",
        ]
    )

    # Tab 1
    with tab1:
        st.subheader("Card Collection Priority (All Rarities)")
        st.caption(
            "Simulates spending existing copies first (Potential Level) and prioritizes cards that genuinely lack copies."
        )
        with st.expander("Scoring Rules"):
            st.markdown(
                """
                - **Base Score**: Saved Decks x `45` + Recent Battle Usage Rate x `25` + Top-50 Meta Count x `6.5` (cap `45`) + Evo/Hero `+4` each.
                - **Potential Level Adjustment**: `(16 - Potential Level) x 2.5` if actively used; `-4` per level already upgradeable now; cards capped to Lv.16 multiplied by `0.25`.
                - **Level Dependency**: High `x1.20`, Medium `x1.00`, Low `x0.65` (sidebar toggle).
                """
            )
        all_upgrades = get_top_upgrade_priorities(
            card_metrics, top_n=None, use_level_dependency=use_level_dependency
        )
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

        filtered = all_upgrades
        if status_filter.startswith("Upgradeable Now"):
            filtered = [x for x in filtered if x["levels_upgradeable_now"] > 0]
        elif status_filter.startswith("Needs More Copies"):
            filtered = [x for x in filtered if x["levels_upgradeable_now"] == 0]
        if selected_rarities:
            filtered = [x for x in filtered if x["rarity"] in selected_rarities]
        else:
            filtered = []
        if search_query.strip():
            q = search_query.strip().lower()
            filtered = [x for x in filtered if q in x["name"].lower()]

        for item in filtered[:10]:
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
                        f"**{item['name']}**{tag_str} | `{item['rarity_zh']}` | **Lv.{item['actual_level']}**{pot_str}"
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

    # Tab 2
    with tab2:
        st.subheader("Wild Card Priority by Rarity (Top 3 Each)")
        st.caption("Cards whose existing copies already cover Lv.16 are automatically excluded.")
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

    # Tab 3 (Session-isolated My Decks)
    with tab3:
        st.subheader("My Decks (Private to Your Session)")
        st.caption("Decks added here are private to your browser session and never shared with other visitors.")

        with st.expander("Add a Deck", expanded=not bool(my_decks)):
            add_mode = st.radio(
                "Method",
                options=["Paste Copy Deck Link", "Select 8 Cards Manually", "Import from Recent Battles"],
                horizontal=True,
            )
            if add_mode == "Paste Copy Deck Link":
                with st.form("pub_link_form", clear_on_submit=True):
                    link_name = st.text_input("Deck Name", placeholder="e.g. Royal Hogs AQ")
                    link_tower = st.selectbox(
                        "Tower Troop",
                        options=tower_troop_ids,
                        format_func=lambda tid: format_tower_troop_with_level(tid, support_cards_by_id),
                    )
                    deck_link = st.text_area("Copy Deck Link", height=80)
                    if st.form_submit_button("Parse & Save", type="primary"):
                        try:
                            if not link_name.strip():
                                raise ValueError("Please enter a deck name.")
                            parsed_ids = validate_deck_cards(parse_deck_link(deck_link), card_catalog)
                            link_tt = parse_tower_troop_from_link(deck_link)
                            final_tt = link_tt if link_tt in TOWER_TROOP_CATALOG else link_tower
                            my_decks.append(
                                {
                                    "id": uuid.uuid4().hex[:8],
                                    "name": link_name.strip(),
                                    "card_ids": parsed_ids,
                                    "tower_troop_id": final_tt,
                                }
                            )
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
            elif add_mode == "Select 8 Cards Manually":
                sorted_catalog = sorted(card_catalog.values(), key=lambda c: c["name"])
                label_to_id = {
                    f"{c['name']} ({RARITY_LABELS_ZH.get(c['rarity'], c['rarity'])})": c["id"]
                    for c in sorted_catalog
                }
                with st.form("pub_manual_form", clear_on_submit=True):
                    manual_name = st.text_input("Deck Name", placeholder="e.g. Log Bait")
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
                    if st.form_submit_button("Save Deck", type="primary"):
                        try:
                            if not manual_name.strip():
                                raise ValueError("Please enter a deck name.")
                            selected_ids = validate_deck_cards(
                                [label_to_id[lbl] for lbl in selected_labels], card_catalog
                            )
                            my_decks.append(
                                {
                                    "id": uuid.uuid4().hex[:8],
                                    "name": manual_name.strip(),
                                    "card_ids": selected_ids,
                                    "tower_troop_id": manual_tower,
                                }
                            )
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
            else:
                recent_decks = extract_recent_decks_from_battlelog(battlelog)
                existing_sets = [set(int(cid) for cid in d.get("card_ids", [])) for d in my_decks]
                for idx, rdeck in enumerate(recent_decks[:8]):
                    already_saved = set(rdeck["card_ids"]) in existing_sets
                    tt_id = rdeck.get("tower_troop_id", DEFAULT_TOWER_TROOP_ID)
                    with st.container(border=True):
                        top_l, top_r = st.columns([4, 2])
                        with top_l:
                            st.markdown(
                                f"**Recent Deck #{idx + 1}** | **{rdeck['games']} games** "
                                f"({rdeck['wins']}W {rdeck['losses']}L) | "
                                f"Tower: {format_tower_troop_with_level(tt_id, support_cards_by_id)}"
                            )
                        with top_r:
                            if st.button(
                                "Saved" if already_saved else "Import Deck",
                                key=f"pub_imp_{idx}",
                                disabled=already_saved,
                                width="stretch",
                            ):
                                my_decks.append(
                                    {
                                        "id": uuid.uuid4().hex[:8],
                                        "name": f"Recent Deck #{idx + 1}",
                                        "card_ids": rdeck["card_ids"],
                                        "tower_troop_id": tt_id,
                                    }
                                )
                                st.rerun()
                        render_deck_card_strip(
                            rdeck["card_ids"],
                            card_catalog,
                            player_data["cards_by_id"],
                            core_evo_ids=set(rdeck.get("evo_card_ids", [])),
                            core_hero_ids=set(rdeck.get("hero_card_ids", [])),
                        )

        with st.expander("Export / Import My Decks (JSON)"):
            st.code(json.dumps(my_decks, indent=2), language="json")
            raw_import = st.text_area("Paste exported JSON to restore decks", height=80)
            if st.button("Restore Decks from JSON"):
                try:
                    parsed = json.loads(raw_import)
                    if not isinstance(parsed, list):
                        raise ValueError("JSON must be a list of decks.")
                    st.session_state["public_my_decks"] = parsed
                    st.success(f"Restored {len(parsed)} deck(s).")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Invalid JSON: {exc}")

        st.divider()
        for deck in list(my_decks):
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
                    if st.button("Delete", key=f"pub_del_{deck_id}", width="stretch"):
                        st.session_state["public_my_decks"] = [
                            d for d in my_decks if d.get("id") != deck_id
                        ]
                        st.rerun()
                render_deck_card_strip(deck["card_ids"], card_catalog, player_data["cards_by_id"])
                if analysis["top_bottlenecks"]:
                    first = analysis["top_bottlenecks"][0]
                    st.warning(
                        f"Top Bottleneck: **{first['name']}** (Lv.{first['actual_level']}, {first['status_label']})"
                    )

    # Tab 4
    with tab4:
        st.subheader("Next Deck Recommendations (Top 5 | Custom Core Supported)")
        if not meta_data or not meta_data.get("decks"):
            st.warning("Meta snapshot is unavailable.")
        else:
            meta_freq: dict[int, int] = {}
            for md in meta_data.get("decks", []):
                for cid in set(md.get("card_ids", [])):
                    meta_freq[int(cid)] = meta_freq.get(int(cid), 0) + 1
            all_ids = sorted(card_catalog.keys(), key=lambda cid: (-meta_freq.get(cid, 0), card_catalog[cid]["name"]))
            c_core, c_opt = st.columns([3.2, 1.8])
            with c_core:
                selected_core_ids = st.multiselect(
                    "Target Core Card(s) (optional, pick 1-3)",
                    options=all_ids,
                    format_func=lambda cid: (
                        f"{card_catalog[cid]['name']} ({meta_freq[cid]} Meta decks)"
                        if meta_freq.get(cid, 0) > 0
                        else f"{card_catalog[cid]['name']} (Off-Meta - auto-adapted)"
                    ),
                    max_selections=3,
                )
            with c_opt:
                st.write("")
                ignore_special_penalty = st.toggle("Sort without Evo/Hero Penalty", value=False)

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

            if selected_core_ids and next_decks:
                support_upgrades = get_core_support_upgrade_recommendations(
                    matched_decks=next_decks,
                    card_metrics=card_metrics,
                    core_ids=selected_core_ids,
                    top_n=8,
                    use_level_dependency=use_level_dependency,
                )
                if support_upgrades:
                    with st.expander("Priority Support Cards for Selected Core", expanded=True):
                        st.dataframe(
                            pd.DataFrame(
                                [
                                    {
                                        "Role": "Core" if s["is_selected_core"] else "Support",
                                        "Card": s["name"],
                                        "Rarity": s["rarity_zh"],
                                        "Level": f"Lv.{s['actual_level']} (Pot. Lv.{s['potential_level']})",
                                        "Status": s["status_label"],
                                        "Gold to Cap": s["gold_to_cap_now"],
                                    }
                                    for s in support_upgrades
                                ]
                            ),
                            width="stretch",
                            hide_index=True,
                        )

            for rank, mdeck in enumerate(next_decks, start=1):
                with st.container(border=True):
                    src_tag = "[Adapted for Core]" if mdeck.get("deck_source") == "adapted" else "[Global Meta]"
                    mdeck_tt = mdeck.get("tower_troop_id", DEFAULT_TOWER_TROOP_ID)
                    st.markdown(
                        f"### #{rank} {src_tag} | Base Score: **{mdeck['base_score']}** | Total Score: **{mdeck['score']}**"
                    )
                    st.caption(f"Tower Troop: {format_tower_troop_with_level(mdeck_tt, support_cards_by_id)}")
                    k1, k2, k3, k4, k5 = st.columns(5)
                    k1.metric("Avg / Pot. Lv", f"Lv.{mdeck['avg_level']}", f"Pot. Lv.{mdeck['avg_potential_level']}")
                    k2.metric("Meta WR", f"{mdeck['win_rate'] * 100:.1f}%", f"{mdeck['usage_count']} games")
                    k3.metric("Overlap", f"{mdeck['shared_with_any_my_deck']} / 8")
                    k4.metric("Gold Cap / Max", fmt_gold(mdeck["gold_to_cap_now"]), f"Max {fmt_gold(mdeck['gold_to_max'])}")
                    total_pen = mdeck.get("total_special_penalty", 0)
                    k5.metric("Evo / Hero Pen.", f"-{total_pen}" if total_pen > 0 else "0")

                    render_deck_card_strip(
                        mdeck["card_ids"],
                        card_catalog,
                        player_data["cards_by_id"],
                        core_evo_ids=set(mdeck.get("evo_card_ids", [])),
                        core_hero_ids=set(mdeck.get("hero_card_ids", [])),
                    )

    st.divider()
    st.caption(
        "This content is not affiliated with, endorsed, sponsored, or specifically approved by Supercell and Supercell is not responsible for it."
    )


if __name__ == "__main__":
    main()
