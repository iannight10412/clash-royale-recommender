"""Public multi-user Streamlit version of Clash Royale Card & Deck Planner.

Features:
- Bilingual UI switcher (English / Traditional Chinese).
- Custom decks are isolated per visitor in st.session_state (never written to a shared server file).
- Per-IP and global sliding-window rate limiting + 5-minute shared player cache.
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
    normalize_tag,
)
from i18n import (
    LANG_OPTIONS,
    LEVEL_DEP_TEXT,
    fmt_gold_lang,
    format_card_reason,
    format_card_status,
    rarity_label,
    tower_label,
    tr,
)
from meta_fetcher import load_meta_decks
from my_decks_manager import (
    extract_recent_decks_from_battlelog,
    parse_deck_link,
    parse_tower_troop_from_link,
    validate_deck_cards,
)
from recommender import (
    RARITY_ORDER,
    analyze_my_deck_bottlenecks,
    build_card_metrics,
    compute_account_gold_summary,
    get_core_support_upgrade_recommendations,
    get_evo_and_hero_investment_recommendations,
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


def format_iso_time(iso_str: str | None, lang: str) -> str:
    if not iso_str:
        return tr(lang, "never")
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso_str


def format_tower_troop_with_level(
    tower_troop_id: int | None,
    support_cards_by_id: dict[int, dict[str, Any]],
    lang: str,
) -> str:
    tid = int(tower_troop_id) if tower_troop_id else DEFAULT_TOWER_TROOP_ID
    label = tower_label(tid, lang)
    sc = support_cards_by_id.get(tid)
    if sc:
        return f"{label} (Lv.{sc['actual_level']})"
    return f"{label} ({tr(lang, 'locked')})"


def get_session_decks() -> list[dict[str, Any]]:
    if "public_my_decks" not in st.session_state:
        st.session_state["public_my_decks"] = []
    return st.session_state["public_my_decks"]


def render_deck_card_strip(
    card_ids: list[int],
    card_catalog: dict[int, dict[str, Any]],
    player_cards: dict[int, dict[str, Any]],
    lang: str,
    core_evo_ids: set[int] | None = None,
    core_hero_ids: set[int] | None = None,
) -> None:
    core_evo_ids = core_evo_ids or set()
    core_hero_ids = core_hero_ids or set()
    evo_lbl = "覺醒" if lang == "zh" else "Evo"
    hero_lbl = "英雄" if lang == "zh" else "Hero"
    champ_lbl = "英雄" if lang == "zh" else "Champion"
    miss_evo_lbl = "缺覺醒" if lang == "zh" else "Missing Evo"
    miss_hero_lbl = "缺英雄" if lang == "zh" else "Missing Hero"
    slot_word = "槽" if lang == "zh" else "S"

    evo_rendered = 0
    cols = st.columns(8)
    for idx, cid in enumerate(card_ids[:8]):
        with cols[idx]:
            pcard = player_cards.get(cid)
            cat = card_catalog.get(cid, {})
            name = (pcard or cat).get("name", str(cid))
            rarity = (pcard or cat).get("rarity", "common")
            is_special_slot = idx < 3

            has_evo = bool(pcard.get("has_evolution")) if pcard else False
            has_hero = bool(pcard.get("has_hero")) if pcard else False
            evo_icon = (pcard or cat).get("evo_icon_url", "")
            hero_icon = (pcard or cat).get("hero_icon_url", "")
            normal_icon = (pcard or cat).get("icon_url", "")

            icon = normal_icon
            slot_badge = ""
            if is_special_slot:
                if rarity == "champion":
                    slot_badge = f" [{champ_lbl}]"
                elif cid in core_evo_ids and evo_rendered < 2:
                    icon = evo_icon or normal_icon
                    slot_badge = f" [{evo_lbl}]" if has_evo else f" [{miss_evo_lbl}]"
                    evo_rendered += 1
                elif cid in core_hero_ids:
                    icon = hero_icon or normal_icon
                    slot_badge = f" [{hero_lbl}]" if has_hero else f" [{miss_hero_lbl}]"
                elif not core_evo_ids and not core_hero_ids:
                    # Only infer Evo/Hero for custom decks without explicit slot metadata, capping Evos at 2
                    if has_hero:
                        icon = hero_icon or normal_icon
                        slot_badge = f" [{hero_lbl}]"
                    elif has_evo and evo_rendered < 2:
                        icon = evo_icon or normal_icon
                        slot_badge = f" [{evo_lbl}]"
                        evo_rendered += 1

            if icon:
                st.image(icon, width="stretch")
            lv_text = f"Lv.{pcard['actual_level']}" if pcard else tr(lang, "locked")
            slot_prefix = f"[{slot_word}{idx + 1}] " if is_special_slot else ""
            st.caption(f"{slot_prefix}**{name}**\n{lv_text}{slot_badge}")


def main() -> None:
    # --- Sidebar ---
    with st.sidebar:
        lang = st.selectbox(
            "Language / 語言",
            options=list(LANG_OPTIONS.keys()),
            format_func=lambda code: LANG_OPTIONS[code],
            index=0,
        )
        st.divider()
        st.header(tr(lang, "settings"))
        raw_tag = st.text_input(
            tr(lang, "player_tag"),
            value="",
            placeholder="#2LC009JJ0",
            help=tr(lang, "player_tag_help"),
        )
        st.button(tr(lang, "load_player"), type="primary", width="stretch")

        st.divider()
        use_level_dependency = st.toggle(
            tr(lang, "level_dep_toggle"),
            value=True,
            help=tr(lang, "level_dep_help"),
        )

        st.divider()
        available_evo_shards = st.number_input(
            tr(lang, "evo_shards"),
            min_value=0,
            max_value=60,
            value=0,
            step=1,
            help=tr(lang, "evo_shards_help"),
        )

        st.divider()
        st.subheader(tr(lang, "meta_snapshot"))
        meta_data = load_meta_decks()
        if meta_data:
            st.caption(
                tr(
                    lang,
                    "meta_updated",
                    time=format_iso_time(meta_data.get("updated_at"), lang),
                    count=len(meta_data.get("decks", [])),
                    battles=meta_data.get("battles_analyzed", 0),
                )
            )
        else:
            st.warning(tr(lang, "meta_unavailable"))

    st.title(tr(lang, "page_title"))

    if not raw_tag.strip():
        st.info(tr(lang, "enter_tag_prompt"))
        st.caption(tr(lang, "disclaimer"))
        st.stop()

    try:
        player_tag = normalize_tag(raw_tag)
    except ValueError as exc:
        st.error(str(exc))
        st.stop()

    try:
        with st.spinner(tr(lang, "loading_player", tag=player_tag)):
            card_catalog = cached_get_cards()
            player_data, battlelog = cached_get_player_and_battlelog(player_tag)
    except ClashRoyaleAPIError as exc:
        st.error(tr(lang, "api_error", err=exc))
        st.stop()

    # Global Target Core selector in sidebar (boosts Tab 1, Tab 2 & syncs with Tab 4)
    with st.sidebar:
        st.divider()
        sorted_core_ids = sorted(card_catalog.keys(), key=lambda cid: card_catalog[cid]["name"])
        sidebar_core_ids = st.multiselect(
            tr(lang, "sidebar_core_label"),
            options=sorted_core_ids,
            format_func=lambda cid: card_catalog[cid]["name"],
            max_selections=2,
            placeholder=tr(lang, "sidebar_core_ph"),
            help=tr(lang, "sidebar_core_help"),
        )

    my_decks = get_session_decks()
    card_metrics = build_card_metrics(
        player_data=player_data,
        card_catalog=card_catalog,
        my_decks=my_decks,
        battlelog=battlelog,
        meta_data=meta_data,
        target_core_ids=sidebar_core_ids,
    )
    account_gold = compute_account_gold_summary(card_metrics)
    support_cards_by_id = player_data.get("support_cards_by_id", {})
    tower_troop_ids = list(TOWER_TROOP_CATALOG.keys())

    # Summary KPIs
    m1, m2, m3, m4, m5, m6 = st.columns(6)
    m1.metric(tr(lang, "kpi_player"), player_data["name"], player_data["tag"])
    m2.metric(
        tr(lang, "kpi_trophies"),
        f"{player_data['trophies']:,}",
        tr(lang, "kpi_best", val=f"{player_data['best_trophies']:,}"),
    )
    m3.metric(
        tr(lang, "kpi_evos_heroes"),
        f"{sum(1 for c in player_data['cards'] if c['has_evolution'])} / {sum(1 for c in player_data['cards'] if c.get('has_hero'))}",
        tr(lang, "kpi_cards_count", owned=len(player_data["cards"]), total=len(card_catalog)),
    )
    m4.metric(tr(lang, "kpi_session_decks"), str(len(my_decks)))
    m5.metric(
        tr(lang, "kpi_gold_cap"),
        fmt_gold_lang(account_gold["gold_to_cap_now"], lang),
        tr(
            lang,
            "kpi_gold_cap_sub",
            gold=f"{account_gold['gold_to_cap_now']:,}",
            cnt=account_gold["upgradeable_cards"],
        ),
    )
    m6.metric(
        tr(lang, "kpi_gold_max"),
        fmt_gold_lang(account_gold["gold_to_max"], lang),
        tr(lang, "kpi_gold_max_sub", gold=f"{account_gold['gold_to_max']:,}"),
    )

    tab1, tab2, tab3, tab4, tab5 = st.tabs(
        [
            tr(lang, "tab_collection"),
            tr(lang, "tab_wildcards"),
            tr(lang, "tab_mydecks"),
            tr(lang, "tab_nextdeck"),
            tr(lang, "tab_evohub"),
        ]
    )

    SORT_MODE_KEYS = ["balanced", "usage", "winrate", "uplift", "synergy"]

    def _sort_mode_label(mode: str) -> str:
        return tr(lang, f"sort_{mode}")

    # =========================================================================
    # Tab 1: Card Collection Priority
    # =========================================================================
    with tab1:
        st.subheader(tr(lang, "t1_title"))
        st.caption(tr(lang, "t1_caption"))
        with st.expander(tr(lang, "scoring_rules")):
            st.markdown(tr(lang, "t1_rules"))

        t1_sort_mode = st.radio(
            tr(lang, "sort_mode_label"),
            options=SORT_MODE_KEYS,
            format_func=_sort_mode_label,
            horizontal=True,
            key="t1_sort_mode",
        )

        all_upgrades = get_top_upgrade_priorities(
            card_metrics,
            top_n=None,
            use_level_dependency=use_level_dependency,
            sort_mode=t1_sort_mode,
        )
        if not all_upgrades:
            st.success(tr(lang, "all_maxed"))
        else:
            ready_total = sum(1 for x in all_upgrades if x["levels_upgradeable_now"] > 0)
            opt_all = tr(lang, "status_all", n=len(all_upgrades))
            opt_ready = tr(lang, "status_ready", n=ready_total)
            opt_needs = tr(lang, "status_needs", n=len(all_upgrades) - ready_total)

            f1, f2, f3 = st.columns([2, 2.5, 2])
            with f1:
                status_filter = st.selectbox(tr(lang, "status_filter"), options=[opt_all, opt_ready, opt_needs])
            with f2:
                selected_rarities = st.multiselect(
                    tr(lang, "rarity_filter"),
                    options=RARITY_ORDER,
                    default=RARITY_ORDER,
                    format_func=lambda r: rarity_label(r, lang),
                )
            with f3:
                search_query = st.text_input(tr(lang, "search_card"), placeholder=tr(lang, "search_placeholder"))

            filtered = all_upgrades
            if status_filter == opt_ready:
                filtered = [x for x in filtered if x["levels_upgradeable_now"] > 0]
            elif status_filter == opt_needs:
                filtered = [x for x in filtered if x["levels_upgradeable_now"] == 0]
            if selected_rarities:
                filtered = [x for x in filtered if x["rarity"] in selected_rarities]
            else:
                filtered = []
            if search_query.strip():
                q = search_query.strip().lower()
                filtered = [x for x in filtered if q in x["name"].lower()]

            if not filtered:
                st.info(tr(lang, "no_filter_match"))
            else:
                evo_tag_txt = "[覺醒]" if lang == "zh" else "[Evo]"
                hero_tag_txt = "[英雄]" if lang == "zh" else "[Hero]"
                score_lbl = "評分" if lang == "zh" else "Score"
                for item in filtered:
                    with st.container(border=True):
                        c_rank, c_img, c_info, c_status = st.columns([0.85, 0.85, 5.0, 2.5])
                        with c_rank:
                            st.markdown(f"### #{item['rank']}")
                            st.caption(f"**{score_lbl}: {item['priority_score']}**")
                        with c_img:
                            if item["icon_url"]:
                                st.image(item["icon_url"], width=68)
                        with c_info:
                            tags = []
                            if item["has_evolution"]:
                                tags.append(evo_tag_txt)
                            if item.get("has_hero"):
                                tags.append(hero_tag_txt)
                            tag_str = (" " + " ".join(tags)) if tags else ""
                            pot_str = (
                                tr(lang, "copies_reach", lv=item["potential_level"])
                                if item["levels_upgradeable_now"] > 0
                                else ""
                            )
                            st.markdown(
                                f"**{item['name']}**{tag_str} | `{rarity_label(item['rarity'], lang)}` | "
                                f"**Lv.{item['actual_level']}**{pot_str} | **{score_lbl}: {item['priority_score']}**"
                            )
                            st.write(format_card_reason(item, lang))
                            extra_bits = [
                                tr(lang, "meta_usage_short", u=f"{item.get('meta_usage_rate', 0.0) * 100:.1f}")
                            ]
                            if item.get("meta_win_rate") is not None:
                                extra_bits.append(
                                    tr(lang, "meta_wr_short", wr=f"{item['meta_win_rate'] * 100:.1f}")
                                )
                            if item.get("high_lv_teammate_avg", 0.0) > 0:
                                extra_bits.append(
                                    tr(lang, "teammate_avg_lv", lv=item["high_lv_teammate_avg"])
                                )
                            st.caption(" | ".join(extra_bits))
                            st.caption(
                                tr(
                                    lang,
                                    "t1_card_meta",
                                    count=fmt_int(item["count"]),
                                    req=fmt_int(item["required_next"]),
                                    cap=f"{item['gold_to_cap_now']:,}",
                                    max_g=f"{item['gold_to_max']:,}",
                                    score=item["priority_score"],
                                )
                            )
                        with c_status:
                            status_txt = format_card_status(item, lang)
                            if item["copies_capped_to_max"]:
                                st.success(status_txt)
                            elif item["levels_upgradeable_now"] > 0:
                                st.info(status_txt)
                            else:
                                st.warning(status_txt)
                            st.progress(item["progress_after_cap"])

    # =========================================================================
    # Tab 2: Wild Cards by Rarity
    # =========================================================================
    with tab2:
        st.subheader(tr(lang, "t2_title"))
        st.caption(tr(lang, "t2_caption"))
        with st.expander(tr(lang, "scoring_rules")):
            st.markdown(tr(lang, "t2_rules"))

        wc_by_rarity = get_wildcard_recommendations_by_rarity(
            card_metrics, top_per_rarity=3, use_level_dependency=use_level_dependency
        )
        for rarity in RARITY_ORDER:
            st.markdown(f"#### {rarity_label(rarity, lang)}")
            items = wc_by_rarity.get(rarity, [])
            if not items:
                st.caption(tr(lang, "t2_empty"))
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
                                tr(lang, "t2_lv_pot", lv=item["actual_level"], pot=item["potential_level"])
                                if item["levels_upgradeable_now"] > 0
                                else tr(lang, "t2_lv_only", lv=item["actual_level"])
                            )
                            st.caption(f"{lv_line} ({tr(lang, 't2_score', s=item['wildcard_score'])})")
                            if item["levels_upgradeable_now"] > 0:
                                st.info(tr(lang, "t2_after_cap", n=fmt_int(item["shortage_after_cap"])))
                            else:
                                st.warning(tr(lang, "t2_need", n=fmt_int(item["shortage_next"])))
                        st.markdown(
                            tr(
                                lang,
                                "t2_stats",
                                my=item["my_deck_count"],
                                meta=item["meta_deck_count"],
                                count=fmt_int(item["count"]),
                                req=fmt_int(item["required_next"]),
                                cap=f"{item['gold_to_cap_now']:,}",
                                max_g=f"{item['gold_to_max']:,}",
                            )
                        )
                        st.progress(item["progress_after_cap"])
                        st.caption(format_card_reason(item, lang))

    # =========================================================================
    # Tab 3: My Decks (Session-isolated)
    # =========================================================================
    with tab3:
        st.subheader(tr(lang, "t3_title_public"))
        st.caption(tr(lang, "t3_caption_public"))
        with st.expander(tr(lang, "t3_rules_title")):
            st.markdown(tr(lang, "t3_rules"))

        with st.expander(tr(lang, "add_deck"), expanded=not bool(my_decks)):
            m_link = tr(lang, "m_link")
            m_manual = tr(lang, "m_manual")
            m_recent = tr(lang, "m_recent")
            add_mode = st.radio(tr(lang, "method"), options=[m_link, m_manual, m_recent], horizontal=True)

            if add_mode == m_link:
                with st.form("pub_link_form", clear_on_submit=True):
                    link_name = st.text_input(tr(lang, "deck_name"), placeholder=tr(lang, "deck_name_ph_link"))
                    link_tower = st.selectbox(
                        tr(lang, "tower_troop_link"),
                        options=tower_troop_ids,
                        format_func=lambda tid: format_tower_troop_with_level(tid, support_cards_by_id, lang),
                    )
                    deck_link = st.text_area(tr(lang, "copy_link"), height=80)
                    if st.form_submit_button(tr(lang, "parse_save"), type="primary"):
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
            elif add_mode == m_manual:
                sorted_catalog = sorted(card_catalog.values(), key=lambda c: c["name"])
                label_to_id = {
                    f"{c['name']} ({rarity_label(c['rarity'], lang)})": c["id"]
                    for c in sorted_catalog
                }
                with st.form("pub_manual_form", clear_on_submit=True):
                    manual_name = st.text_input(tr(lang, "deck_name"), placeholder=tr(lang, "deck_name_ph_manual"))
                    manual_tower = st.selectbox(
                        tr(lang, "tower_troop"),
                        options=tower_troop_ids,
                        format_func=lambda tid: format_tower_troop_with_level(tid, support_cards_by_id, lang),
                    )
                    selected_labels = st.multiselect(
                        tr(lang, "select_8"),
                        options=list(label_to_id.keys()),
                        max_selections=8,
                    )
                    if st.form_submit_button(tr(lang, "save_deck"), type="primary"):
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
                if not recent_decks:
                    st.info(tr(lang, "recent_empty"))
                else:
                    existing_sets = [set(int(cid) for cid in d.get("card_ids", [])) for d in my_decks]
                    for idx, rdeck in enumerate(recent_decks[:8]):
                        already_saved = set(rdeck["card_ids"]) in existing_sets
                        tt_id = rdeck.get("tower_troop_id", DEFAULT_TOWER_TROOP_ID)
                        with st.container(border=True):
                            top_l, top_r = st.columns([4, 2])
                            with top_l:
                                st.markdown(
                                    tr(
                                        lang,
                                        "recent_meta",
                                        i=idx + 1,
                                        games=rdeck["games"],
                                        w=rdeck["wins"],
                                        l=rdeck["losses"],
                                        wr=f"{rdeck['win_rate'] * 100:.0f}",
                                        tower=format_tower_troop_with_level(tt_id, support_cards_by_id, lang),
                                    )
                                )
                            with top_r:
                                if st.button(
                                    tr(lang, "saved_btn") if already_saved else tr(lang, "import_btn"),
                                    key=f"pub_imp_{idx}",
                                    disabled=already_saved,
                                    width="stretch",
                                ):
                                    my_decks.append(
                                        {
                                            "id": uuid.uuid4().hex[:8],
                                            "name": tr(lang, "recent_deck_label", i=idx + 1),
                                            "card_ids": rdeck["card_ids"],
                                            "tower_troop_id": tt_id,
                                        }
                                    )
                                    st.rerun()
                            render_deck_card_strip(
                                rdeck["card_ids"],
                                card_catalog,
                                player_data["cards_by_id"],
                                lang=lang,
                                core_evo_ids=set(rdeck.get("evo_card_ids", [])),
                                core_hero_ids=set(rdeck.get("hero_card_ids", [])),
                            )

        with st.expander(tr(lang, "export_import")):
            st.code(json.dumps(my_decks, indent=2), language="json")
            raw_import = st.text_area(tr(lang, "restore_ph"), height=80)
            if st.button(tr(lang, "restore_btn")):
                try:
                    parsed = json.loads(raw_import)
                    if not isinstance(parsed, list):
                        raise ValueError("JSON must be a list of decks.")
                    st.session_state["public_my_decks"] = parsed
                    st.success(tr(lang, "restored_msg", n=len(parsed)))
                    st.rerun()
                except Exception as exc:
                    st.error(tr(lang, "invalid_json", err=exc))

        st.divider()
        st.subheader(tr(lang, "saved_decks_heading", n=len(my_decks)))
        if not my_decks:
            st.caption(tr(lang, "no_saved_decks"))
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
                    st.caption(
                        tr(
                            lang,
                            "tower_prefix",
                            tower=format_tower_troop_with_level(deck_tt, support_cards_by_id, lang),
                        )
                    )
                with h2:
                    st.caption(
                        tr(
                            lang,
                            "deck_stats",
                            avg=analysis["avg_level"],
                            min_lv=analysis["min_level"],
                            cap=f"{analysis['gold_to_cap_now']:,}",
                            max_g=f"{analysis['gold_to_max']:,}",
                        )
                    )
                with h3:
                    if st.button(tr(lang, "delete"), key=f"pub_del_{deck_id}", width="stretch"):
                        st.session_state["public_my_decks"] = [
                            d for d in my_decks if d.get("id") != deck_id
                        ]
                        st.rerun()
                render_deck_card_strip(deck["card_ids"], card_catalog, player_data["cards_by_id"], lang=lang)
                if analysis["top_bottlenecks"]:
                    first = analysis["top_bottlenecks"][0]
                    msg = tr(
                        lang,
                        "bottleneck_first",
                        name=first["name"],
                        lv=first["actual_level"],
                        status=format_card_status(first, lang),
                    )
                    if len(analysis["top_bottlenecks"]) > 1:
                        sec = analysis["top_bottlenecks"][1]
                        msg += tr(
                            lang,
                            "bottleneck_second",
                            name=sec["name"],
                            lv=sec["actual_level"],
                            status=format_card_status(sec, lang),
                        )
                    st.warning(msg)
                else:
                    st.success(tr(lang, "deck_all_maxed"))

    # =========================================================================
    # Tab 4: Next Deck
    # =========================================================================
    with tab4:
        st.subheader(tr(lang, "t4_title"))
        st.caption(tr(lang, "t4_caption"))
        with st.expander(tr(lang, "scoring_rules")):
            st.markdown(tr(lang, "t4_rules"))

        if not meta_data or not meta_data.get("decks"):
            st.warning(tr(lang, "meta_unavailable"))
        else:
            meta_freq: dict[int, int] = {}
            for md in meta_data.get("decks", []):
                for cid in set(md.get("card_ids", [])):
                    meta_freq[int(cid)] = meta_freq.get(int(cid), 0) + 1
            all_ids = sorted(card_catalog.keys(), key=lambda cid: (-meta_freq.get(cid, 0), card_catalog[cid]["name"]))
            c_core, c_opt = st.columns([3.2, 1.8])
            with c_core:
                selected_core_ids = st.multiselect(
                    tr(lang, "core_select_label"),
                    options=all_ids,
                    default=sidebar_core_ids,
                    format_func=lambda cid: (
                        tr(lang, "core_meta_opt", name=card_catalog[cid]["name"], n=meta_freq[cid])
                        if meta_freq.get(cid, 0) > 0
                        else tr(lang, "core_offmeta_opt", name=card_catalog[cid]["name"])
                    ),
                    max_selections=3,
                    placeholder=tr(lang, "core_select_ph"),
                )
            with c_opt:
                st.write("")
                ignore_special_penalty = st.toggle(
                    tr(lang, "ignore_penalty"),
                    value=False,
                    help=tr(lang, "ignore_penalty_help"),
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

            if selected_core_ids and next_decks:
                picked_names = ", ".join(card_catalog[cid]["name"] for cid in selected_core_ids)
                meta_cnt = sum(1 for d in next_decks if d.get("deck_source") == "meta")
                adapted_cnt = sum(1 for d in next_decks if d.get("deck_source") == "adapted")
                if adapted_cnt > 0 and meta_cnt == 0:
                    st.info(tr(lang, "core_notice_adapted_only", names=picked_names, n=adapted_cnt))
                elif adapted_cnt > 0:
                    st.info(tr(lang, "core_notice_mixed", meta=meta_cnt, adapted=adapted_cnt, names=picked_names))
                else:
                    st.info(tr(lang, "core_notice_meta", meta=meta_cnt, names=picked_names))

                support_upgrades = get_core_support_upgrade_recommendations(
                    matched_decks=next_decks,
                    card_metrics=card_metrics,
                    core_ids=selected_core_ids,
                    top_n=8,
                    use_level_dependency=use_level_dependency,
                )
                if support_upgrades:
                    with st.expander(tr(lang, "core_support_title", names=picked_names), expanded=True):
                        st.dataframe(
                            pd.DataFrame(
                                [
                                    {
                                        tr(lang, "col_role"): tr(lang, "role_core") if s["is_selected_core"] else tr(lang, "role_support"),
                                        tr(lang, "col_card"): s["name"],
                                        tr(lang, "col_rarity"): rarity_label(s["rarity"], lang),
                                        tr(lang, "col_dep"): LEVEL_DEP_TEXT[lang][s["level_dep_tier"]][0],
                                        tr(lang, "col_level"): f"Lv.{s['actual_level']} (Lv.{s['potential_level']})",
                                        tr(lang, "col_status"): format_card_status(s, lang),
                                        tr(lang, "col_gold_cap"): s["gold_to_cap_now"],
                                        tr(lang, "col_in_decks"): f"{s['matched_deck_count']} / {len(next_decks)}",
                                    }
                                    for s in support_upgrades
                                ]
                            ),
                            width="stretch",
                            hide_index=True,
                        )

            for rank, mdeck in enumerate(next_decks, start=1):
                with st.container(border=True):
                    src_tag = tr(lang, "src_adapted") if mdeck.get("deck_source") == "adapted" else tr(lang, "src_meta")
                    my_tag = tr(lang, "in_my_decks") if mdeck.get("is_exact_my_deck") else ""
                    mdeck_tt = mdeck.get("tower_troop_id", DEFAULT_TOWER_TROOP_ID)
                    st.markdown(
                        tr(
                            lang,
                            "deck_header_scores",
                            rank=rank,
                            src=src_tag,
                            base=mdeck["base_score"],
                            total=mdeck["score"],
                            my_tag=my_tag,
                        )
                    )
                    st.caption(
                        tr(
                            lang,
                            "tower_prefix",
                            tower=format_tower_troop_with_level(mdeck_tt, support_cards_by_id, lang),
                        )
                    )
                    k1, k2, k3, k4, k5 = st.columns(5)
                    k1.metric(
                        tr(lang, "m_avg_pot"),
                        f"Lv.{mdeck['avg_level']}",
                        tr(lang, "m_pot_sub", lv=mdeck["avg_potential_level"]),
                    )
                    if mdeck.get("deck_source") == "adapted":
                        k2.metric(
                            tr(lang, "m_source"),
                            tr(lang, "m_adapted"),
                            tr(lang, "m_tpl_wr", wr=f"{mdeck['win_rate'] * 100:.1f}"),
                        )
                    else:
                        k2.metric(
                            tr(lang, "m_meta_wr"),
                            f"{mdeck['win_rate'] * 100:.1f}%",
                            tr(lang, "m_games_sub", n=mdeck["usage_count"], rate=f"{mdeck['usage_rate'] * 100:.2f}"),
                        )
                    k3.metric(
                        tr(lang, "m_overlap"),
                        f"{mdeck['shared_with_any_my_deck']} / 8",
                        tr(lang, "m_max_single", n=mdeck["max_overlap"]),
                    )
                    k4.metric(
                        tr(lang, "m_gold_cap_max"),
                        fmt_gold_lang(mdeck["gold_to_cap_now"], lang),
                        tr(lang, "m_max_gold_sub", val=fmt_gold_lang(mdeck["gold_to_max"], lang)),
                    )
                    total_pen = mdeck.get("total_special_penalty", 0)
                    k5.metric(
                        tr(lang, "m_pen"),
                        f"-{total_pen}" if total_pen > 0 else "0",
                        tr(lang, "m_pen_sub", evo=mdeck["evo_penalty"], hero=mdeck.get("hero_penalty", 0)),
                    )

                    render_deck_card_strip(
                        mdeck["card_ids"],
                        card_catalog,
                        player_data["cards_by_id"],
                        lang=lang,
                        core_evo_ids=set(mdeck.get("evo_card_ids", [])),
                        core_hero_ids=set(mdeck.get("hero_card_ids", [])),
                    )

                    missing_evos = mdeck.get("missing_evo_names", [])
                    missing_heroes = mdeck.get("missing_hero_names", [])
                    if missing_evos:
                        names_str = ", ".join(missing_evos)
                        if mdeck["unmet_evos"] > 0:
                            st.error(
                                tr(
                                    lang,
                                    "miss_evo_unmet",
                                    names=names_str,
                                    need=mdeck["evo_shards_needed"],
                                    have=available_evo_shards,
                                    pen=mdeck["evo_penalty"],
                                )
                            )
                        else:
                            st.warning(
                                tr(
                                    lang,
                                    "miss_evo_ok",
                                    names=names_str,
                                    need=mdeck["evo_shards_needed"],
                                    pen=mdeck["evo_penalty"],
                                )
                            )
                    if missing_heroes:
                        st.error(
                            tr(
                                lang,
                                "miss_hero",
                                names=", ".join(missing_heroes),
                                pen=mdeck.get("hero_penalty", 0),
                            )
                        )
                    if not missing_evos and not missing_heroes:
                        st.success(tr(lang, "all_special_ok"))

                    with st.expander(tr(lang, "breakdown_title")):
                        df_rows = []
                        for c in mdeck["cards"]:
                            evo_col = "-"
                            if c["is_core_evo"]:
                                evo_col = tr(lang, "unlocked") if c["has_evolution"] else tr(lang, "missing")
                            hero_col = "-"
                            if c.get("is_core_hero"):
                                hero_col = tr(lang, "unlocked") if c.get("has_hero") else tr(lang, "missing")
                            df_rows.append(
                                {
                                    tr(lang, "col_card"): c["name"],
                                    tr(lang, "col_rarity"): rarity_label(c["rarity"], lang),
                                    tr(lang, "col_level"): f"Lv.{c['actual_level']}" if c["owned"] else tr(lang, "locked"),
                                    tr(lang, "col_pot_lv"): f"Lv.{c['potential_level']}" if c["owned"] else "-",
                                    tr(lang, "col_copies"): c["count"],
                                    tr(lang, "col_shortage"): c["shortage_to_14"],
                                    tr(lang, "col_gold_cap"): c["gold_to_cap_now"],
                                    tr(lang, "col_gold_max"): c["gold_to_max"],
                                    tr(lang, "col_core_evo"): evo_col,
                                    tr(lang, "col_core_hero"): hero_col,
                                    tr(lang, "col_shared"): tr(lang, "yes") if c["in_my_decks"] else tr(lang, "no"),
                                }
                            )
                        st.dataframe(pd.DataFrame(df_rows), width="stretch", hide_index=True)

    # =========================================================================
    # Tab 5: Evolution & Hero Investment Advice (3-Slot Mutual Exclusion Aware)
    # =========================================================================
    with tab5:
        st.subheader(tr(lang, "t5_title"))
        st.caption(tr(lang, "t5_caption"))
        with st.expander(tr(lang, "scoring_rules")):
            st.markdown(tr(lang, "t5_rules"))

        st.info(
            tr(
                lang,
                "t5_shards_status",
                shards=int(available_evo_shards),
                unlockable=int(available_evo_shards) // 6,
            )
        )

        t5_sort_mode = st.radio(
            tr(lang, "sort_mode_label"),
            options=SORT_MODE_KEYS,
            format_func=_sort_mode_label,
            horizontal=True,
            key="t5_sort_mode",
        )

        evo_hero_recs = get_evo_and_hero_investment_recommendations(
            player_data=player_data,
            card_catalog=card_catalog,
            card_metrics=card_metrics,
            my_decks=my_decks,
            meta_data=meta_data,
            top_n=5,
            sort_mode=t5_sort_mode,
        )

        def _render_special_list(items: list[dict[str, Any]], form: str) -> None:
            if not items:
                st.success(tr(lang, "t5_all_evos_done" if form == "evo" else "t5_all_heroes_done"))
                return
            other_word = (
                ("英雄" if form == "evo" else "覺醒")
                if lang == "zh"
                else ("Hero" if form == "evo" else "Evolution")
            )
            for idx, item in enumerate(items, start=1):
                with st.container(border=True):
                    c_img, c_body = st.columns([0.9, 4.5])
                    with c_img:
                        if item["icon_url"]:
                            st.image(item["icon_url"], width="stretch")
                    with c_body:
                        st.markdown(
                            f"**#{idx} {item['name']}** | `{rarity_label(item['rarity'], lang)}` | "
                            f"Lv.{item['actual_level']} (Pot. Lv.{item['potential_level']}) | "
                            f"**{tr(lang, 't2_score', s=item['score'])}**"
                        )
                        syn_txt = (
                            f" | {tr(lang, 'teammate_avg_lv', lv=item['high_lv_teammate_avg'])}"
                            if item.get("high_lv_teammate_avg", 0.0) > 0
                            else ""
                        )
                        st.caption(
                            tr(
                                lang,
                                "t5_meta_line",
                                usage=f"{item['meta_usage_rate'] * 100:.1f}",
                                act=f"{item['activation_rate'] * 100:.0f}",
                                form_u=item["meta_form_uses"],
                                tot_u=item["meta_total_uses"],
                            )
                            + syn_txt
                        )
                        if item["form_win_rate"] is not None and item["normal_win_rate"] is not None:
                            lift_pct = item["wr_lift"] * 100
                            lift_str = f"{lift_pct:+.1f}%"
                            st.caption(
                                tr(
                                    lang,
                                    "t5_wr_compare",
                                    with_wr=f"{item['form_win_rate'] * 100:.1f}",
                                    fg=item.get("form_decided", 0),
                                    norm_wr=f"{item['normal_win_rate'] * 100:.1f}",
                                    ng=item.get("normal_decided", 0),
                                    lift=lift_str,
                                )
                            )
                        elif item["form_win_rate"] is not None:
                            st.caption(
                                tr(
                                    lang,
                                    "t5_wr_form_only",
                                    with_wr=f"{item['form_win_rate'] * 100:.1f}",
                                    fg=item.get("form_decided", 0),
                                )
                            )
                        else:
                            st.caption(tr(lang, "t5_wr_no_data"))

                        if item["has_other_form"]:
                            st.error(tr(lang, "t5_warn_same_card", other=other_word))
                        if item["open_slot_decks"] > 0:
                            st.success(
                                tr(
                                    lang,
                                    "t5_ok_open_slot",
                                    bonus=item["open_slot_decks"] * 14,
                                    n=item["open_slot_decks"],
                                )
                            )
                        if item["crowded_slot_decks"] > 0:
                            st.warning(
                                tr(
                                    lang,
                                    "t5_warn_crowded",
                                    pen=int(item["slot_crowd_penalty"]),
                                    n=item["crowded_slot_decks"],
                                )
                            )

        col_evo, col_hero = st.columns(2)
        with col_evo:
            st.markdown(f"#### {tr(lang, 't5_evo_heading')}")
            _render_special_list(evo_hero_recs["evo"], "evo")
        with col_hero:
            st.markdown(f"#### {tr(lang, 't5_hero_heading')}")
            _render_special_list(evo_hero_recs["hero"], "hero")

    st.divider()
    st.caption(tr(lang, "disclaimer"))


if __name__ == "__main__":
    main()
