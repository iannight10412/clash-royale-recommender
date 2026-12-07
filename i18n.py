"""Bilingual UI strings (English & Traditional Chinese) for Clash Royale Planner."""

from __future__ import annotations

from typing import Any

LANG_OPTIONS = {
    "en": "English",
    "zh": "繁體中文",
}

RARITY_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "common": "Common",
        "rare": "Rare",
        "epic": "Epic",
        "legendary": "Legendary",
        "champion": "Champion",
    },
    "zh": {
        "common": "普通",
        "rare": "稀有",
        "epic": "史詩",
        "legendary": "傳奇",
        "champion": "英雄",
    },
}

TOWER_LABELS: dict[str, dict[int, str]] = {
    "en": {
        159000000: "Tower Princess",
        159000001: "Cannoneer",
        159000002: "Dagger Duchess",
        159000004: "Royal Chef",
    },
    "zh": {
        159000000: "皇家公主塔",
        159000001: "加農砲手",
        159000002: "飛刀公爵夫人",
        159000004: "皇家廚師",
    },
}

LEVEL_DEP_TEXT: dict[str, dict[str, tuple[str, str]]] = {
    "en": {
        "high": ("High Level Dependency", "Win condition, key spell breakpoint, or spell-sensitive unit"),
        "medium": ("Medium Level Dependency", "Standard tank, DPS troop, building, or champion"),
        "low": ("Low Level Dependency", "Cycle, distraction, or utility card; mechanics matter more than stats"),
    },
    "zh": {
        "high": ("高吃等", "核心輸出或關鍵法術血線互動，等級影響大"),
        "medium": ("一般", "主力攻防單位，升等可穩定提升換血優勢"),
        "low": ("低吃等", "過牌、拉扯或功能控場為主，低等仍具高實用性"),
    },
}

TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "page_title": "Clash Royale | Card & Deck Planner",
        "settings": "Settings",
        "language": "Language",
        "player_tag": "Player Tag",
        "player_tag_help": "Enter any Clash Royale player tag (with or without #).",
        "load_player": "Load Player",
        "reload_player": "Reload Player Data",
        "level_dep_toggle": "Apply Level-Dependency Weighting",
        "level_dep_help": "ON: High-dependency win-cons & key spells x1.20, low-dependency cycle/utility x0.65. OFF: all cards x1.00.",
        "evo_shards": "Available Evo Shards",
        "evo_shards_help": "Unlocking 1 Evolution takes 6 shards.",
        "sidebar_core_label": "Target Core Card(s) (Optional)",
        "sidebar_core_help": "Boosts upgrade & wild card priority for your chosen core and its key synergy partners (e.g. Golem -> Baby Dragon, Night Witch), and filters Next Deck.",
        "sidebar_core_ph": "e.g. Golem, Hog Rider, Royal Giant...",
        "meta_snapshot": "Global Meta Snapshot",
        "meta_cache": "Global Meta Cache",
        "meta_updated": "Updated: {time}\n\nCached Decks: {count} ({battles} ranked battles)",
        "meta_unavailable": "Meta cache is not available yet.",
        "update_meta_btn": "Update Top-50 Meta Cache",
        "enter_tag_prompt": "Enter your Clash Royale Player Tag in the left sidebar (for example `#2LC009JJ0`) to start.",
        "loading_player": "Loading data for {tag}...",
        "api_error": "API error: {err}",
        "kpi_player": "Player",
        "kpi_trophies": "Trophies",
        "kpi_best": "Best {val}",
        "kpi_evos_heroes": "Evos / Heroes",
        "kpi_cards_count": "Cards {owned}/{total}",
        "kpi_session_decks": "Session Decks",
        "kpi_saved_decks": "Saved Decks",
        "kpi_gold_cap": "Gold to Current Cap",
        "kpi_gold_cap_sub": "{gold} ({cnt} upgradeable)",
        "kpi_gold_max": "Gold to Full Max",
        "kpi_gold_max_sub": "{gold} (all Lv.16)",
        "no_saved_decks_hint": "No saved decks yet. Add your main decks in 'My Decks' to give them top priority.",
        "tab_collection": "Card Collection Priority",
        "tab_wildcards": "Wild Cards by Rarity",
        "tab_mydecks": "My Decks",
        "tab_nextdeck": "Next Deck",
        "tab_evohub": "Evo & Hero Investment",
        "t5_title": "Evolution & Hero Investment Advice",
        "t5_caption": "Compares card usage rate, active Evo/Hero vs Normal form uplift, and 3-slot mutual exclusion (max 2 Evos + 1 Hero/Champion per deck).",
        "t5_rules": """
- **Usage & Relevance**: Global Meta usage rate (up to `+28`) + Saved Decks (`+22` each) + Recent usage (`+18`) + Target Core synergy (`+25` max) + Card Potential Level readiness (`+16` max).
- **Form Uplift (With vs Without)**: Meta activation rate (`%` of Meta appearances using this Evo/Hero, up to `+26`) + win-rate lift vs running the card without Evo/Hero (`-8` to `+12`).
- **3-Slot Mutual Exclusion**:
  - **Same-Card Exclusion**: If you already unlocked the other form on the same card (e.g. own Hero, evaluating Evo), applies `-22` pts since both cannot be used together.
  - **Deck Slot Fit**: `+14` per saved deck where this form fills an open Evo/Hero slot; `-10` per saved deck where your existing unlocked Evos/Heroes already fill the 3 slots.
""",
        "t5_shards_status": "Available Evo Shards: **{shards}** (enough to unlock **{unlockable}** Evolution(s) right now; 6 shards each).",
        "t5_evo_heading": "Top 5 Evolutions to Unlock",
        "t5_hero_heading": "Top 5 Heroes to Unlock",
        "t5_all_evos_done": "You have unlocked all available Evolutions.",
        "t5_all_heroes_done": "You have unlocked all available Heroes.",
        "t5_meta_line": "Meta Usage: {usage}% | Form Activation: {act}% ({form_u}/{tot_u} Meta games)",
        "t5_wr_compare": "Smoothed WR — With Form: {with_wr}% ({fg}g) vs Normal: {norm_wr}% ({ng}g) ({lift})",
        "t5_wr_form_only": "Smoothed Meta WR (With Form): {with_wr}% ({fg} games; normal-form sample < 10)",
        "t5_wr_no_data": "Meta sample < 10 games (win-rate comparison hidden to avoid noise)",
        "t5_warn_same_card": "Mutual Exclusion (-22 pts): You already unlocked this card's {other}; cannot use both in the same deck.",
        "t5_warn_crowded": "Slot Crowding (-{pen} pts): Competes with existing Evos/Heroes in {n} saved deck(s).",
        "t5_ok_open_slot": "Fits Open Slot (+{bonus} pts): Directly fills an empty slot in {n} saved deck(s).",
        "sort_mode_label": "Ranking Focus",
        "sort_balanced": "Balanced (Overall)",
        "sort_usage": "Meta Usage Rate",
        "sort_winrate": "Meta Win Rate",
        "sort_uplift": "Impact / Form Uplift",
        "sort_synergy": "High-Level Card Synergy",
        "teammate_avg_lv": "Teammate Avg Lv.{lv}",
        "meta_wr_short": "Meta WR: {wr}%",
        "meta_usage_short": "Usage: {u}%",
        "t1_title": "Card Collection Priority (All Rarities)",
        "t1_caption": "Simulates spending existing copies first (Potential Level) and prioritizes cards that genuinely lack copies.",
        "scoring_rules": "Scoring Rules",
        "t1_rules": """
- **Base Score**: Saved Decks x `45` + Recent Battle Usage Rate x `25` + Top-50 Meta Count x `6.5` (cap `45`) + Evo/Hero `+4` each.
- **Potential Level Adjustment**: `(16 - Potential Level) x 2.5` if actively used; `-4` per level already upgradeable now; cards capped to Lv.16 multiplied by `0.25`.
- **Dynamic Level Dependency (Sidebar Toggle)**: Combines live Meta `-1 level` interaction breakpoints (`0.62`–`1.32`) with mid-ladder empirical win-rate sensitivity (`level_impact.json`) via Empirical Bayes shrinkage (`0.62`–`1.35`).
""",
        "all_maxed": "All owned cards are maxed (Lv.16).",
        "status_filter": "Status Filter",
        "status_all": "All Non-Maxed ({n})",
        "status_ready": "Upgradeable Now ({n})",
        "status_needs": "Needs More Copies ({n})",
        "rarity_filter": "Rarity Filter",
        "search_card": "Search Card",
        "search_placeholder": "e.g. Knight, Arrows",
        "top_n_heading": "Top {n} Priority Cards",
        "no_filter_match": "No cards match the current filter.",
        "copies_reach": " (Copies reach Lv.{lv})",
        "t1_card_meta": "Copies: {count} / {req} | Gold to Cap: {cap} | Gold to Max: {max_g} | Score: {score}",
        "t2_title": "Wild Card Priority by Rarity (Top 3 Each)",
        "t2_caption": "Cards whose existing copies already cover Lv.16 are automatically excluded.",
        "t2_rules": """
- **Exclusion**: Cards whose existing copies already cover Lv.16 are excluded.
- **Base Score**: Saved Decks x `45` + Recent Usage Rate x `25` + Top-50 Meta Count x `6.5` (cap `45`) + Evo/Hero `+4` each.
- **Copy Shortage Bonus**: `+10` to `+20` when 0 levels are upgradeable now; `0` to `+2` when surplus copies exist; plus `(16 - Potential Level) x 1.5`.
- **Level Dependency**: High `x1.20`, Medium `x1.00`, Low `x0.65` (sidebar toggle).
""",
        "t2_empty": "No cards in this rarity need additional copies.",
        "t2_lv_pot": "Lv.{lv} -> Potential Lv.{pot}",
        "t2_lv_only": "Lv.{lv}",
        "t2_score": "Score {s}",
        "t2_after_cap": "After cap: need {n} copies",
        "t2_need": "Need {n} copies",
        "t2_stats": "- Saved Decks: **{my}** | Top-50 Meta: **{meta}**\n- Progress: `{count} / {req}`\n- Gold to Cap: `{cap}` | Max: `{max_g}`",
        "t3_title_public": "My Decks (Private to Your Session)",
        "t3_caption_public": "Decks added here are private to your browser session and never shared with other visitors.",
        "t3_title_local": "My Decks & Bottleneck Analysis",
        "t3_rules_title": "Bottleneck Rules",
        "t3_rules": """
- Picks the top 2 non-maxed (`Lv < 16`) bottlenecks in each deck by actual level and level dependency.
- When Level-Dependency Weighting is ON, high-dependency cards shift `-0.5` effective levels and low-dependency cycle cards shift `+1.5`.
- Slots `[S1]`-`[S3]` represent active Evolution / Hero slots. Each deck also tracks its Tower Troop.
""",
        "add_deck": "Add a Deck",
        "method": "Method",
        "m_link": "Paste Copy Deck Link",
        "m_manual": "Select 8 Cards Manually",
        "m_recent": "Import from Recent Battles",
        "deck_name": "Deck Name",
        "deck_name_ph_link": "e.g. Royal Hogs AQ",
        "deck_name_ph_manual": "e.g. Log Bait",
        "tower_troop": "Tower Troop",
        "tower_troop_link": "Tower Troop (auto-detected if link includes tt=)",
        "copy_link": "In-Game Copy Deck Link",
        "parse_save": "Parse & Save",
        "select_8": "Select 8 Cards (first 3 are Evo / Hero slots)",
        "save_deck": "Save Deck",
        "recent_empty": "No standard 8-card decks found in recent battlelog.",
        "recent_deck_label": "Recent Deck #{i}",
        "recent_meta": "**Recent Deck #{i}** | **{games} games** ({w}W {l}L, {wr}% WR) | Tower: {tower}",
        "saved_btn": "Saved",
        "import_btn": "Import Deck",
        "export_import": "Export / Import My Decks (JSON)",
        "restore_ph": "Paste exported JSON to restore decks",
        "restore_btn": "Restore Decks from JSON",
        "restored_msg": "Restored {n} deck(s).",
        "invalid_json": "Invalid JSON: {err}",
        "saved_decks_heading": "Saved Decks ({n})",
        "no_saved_decks": "No decks saved yet.",
        "tower_prefix": "Tower Troop: {tower}",
        "deck_stats": "Avg Level: **Lv.{avg}** | Lowest: **Lv.{min_lv}**\n\nGold to Cap: **{cap}** | Gold to Max: **{max_g}**",
        "delete": "Delete",
        "bottleneck_first": "Top Bottleneck: **{name}** (Lv.{lv}, {status})",
        "bottleneck_second": " | Next: **{name}** (Lv.{lv}, {status})",
        "deck_all_maxed": "All cards in this deck are maxed (Lv.16).",
        "edit_deck": "Edit Deck",
        "save_changes": "Save Changes",
        "t4_title": "Next Deck Recommendations (Top 5 | Custom Core Supported)",
        "t4_caption": "Ranked by Potential Avg Level, Lv.16 copy cost, overlap, and Slot 1-3 Evo/Hero readiness. Off-meta core cards are automatically adapted.",
        "t4_rules": """
- **Base Score (No Evo/Hero Penalty)**: `(Avg Potential Level / 16) x 45` + `Shared Cards x 3.5` + `Max Single-Deck Overlap x 1.5` + Meta Strength - Copy Shortage Penalty (`0` to `-28`).
- **Evo / Hero Penalty (Slots 1-3 Only)**: Missing Core Evo `-8` (`-2` if unlockable with shards); Missing Core Hero `-8`.
- **Total Score** = `Base Score - Evo/Hero Penalty`.
""",
        "core_select_label": "Target Core Card(s) (optional, pick 1-3)",
        "core_select_ph": "e.g. Hog Rider, Royal Giant, Sparky, Pekka...",
        "core_meta_opt": "{name} ({n} Meta decks)",
        "core_offmeta_opt": "{name} (Off-Meta - auto-adapted)",
        "ignore_penalty": "Sort without Evo/Hero Penalty",
        "ignore_penalty_help": "Sort purely by Base Score (Potential Level, overlap, and copy cost).",
        "core_notice_adapted_only": "Core '{names}' did not appear in cached Top-50 Meta decks. Generated {n} role-matched decks adapted from your highest-level Meta templates.",
        "core_notice_mixed": "Showing {meta} Top-50 Meta deck(s) + {adapted} adapted deck(s) built around '{names}'.",
        "core_notice_meta": "Showing {meta} Top-50 Meta deck(s) containing '{names}'.",
        "core_support_title": "Priority Support Cards for '{names}'",
        "src_adapted": "[Adapted for Core]",
        "src_meta": "[Global Meta]",
        "in_my_decks": " | [In My Decks]",
        "deck_header_scores": "### #{rank} {src} | Base Score (No Evo/Hero): **{base}** | Total Score: **{total}**{my_tag}",
        "m_avg_pot": "Avg / Pot. Lv",
        "m_pot_sub": "Pot. Lv.{lv}",
        "m_source": "Deck Source",
        "m_adapted": "Adapted",
        "m_tpl_wr": "Template WR {wr}%",
        "m_meta_wr": "Meta WR / Games",
        "m_games_sub": "{n} games ({rate}%)",
        "m_overlap": "Saved Deck Overlap",
        "m_max_single": "Max single {n}",
        "m_gold_cap_max": "Gold Cap / Max",
        "m_max_gold_sub": "Max {val}",
        "m_pen": "Evo / Hero Penalty",
        "m_pen_sub": "Evo -{evo} / Hero -{hero}",
        "miss_evo_unmet": "Missing Core Evo (Slots 1-3): {names} (needs {need} shards; have {have}; -{pen} pts).",
        "miss_evo_ok": "Missing Core Evo (Slots 1-3): {names} (needs {need} shards; unlockable now; -{pen} pts).",
        "miss_hero": "Missing Core Hero (Slots 1-3): {names} (-{pen} pts).",
        "all_special_ok": "All required Slot 1-3 Evolutions and Heroes are unlocked.",
        "breakdown_title": "Card Breakdown (Levels, Shortage & Gold)",
        "col_role": "Role",
        "role_core": "Core",
        "role_support": "Support",
        "col_card": "Card",
        "col_rarity": "Rarity",
        "col_dep": "Level Dep.",
        "col_level": "Level",
        "col_pot_lv": "Potential Lv",
        "col_copies": "Copies",
        "col_shortage": "Shortage (Lv.16)",
        "col_gold_cap": "Gold to Cap",
        "col_gold_max": "Gold to Max",
        "col_status": "Status",
        "col_in_decks": "In Decks",
        "col_core_evo": "Core Evo",
        "col_core_hero": "Core Hero",
        "col_shared": "In Saved Decks",
        "unlocked": "Unlocked",
        "missing": "Missing",
        "locked": "Locked",
        "yes": "Yes",
        "no": "No",
        "never": "Never",
        "disclaimer": "This content is not affiliated with, endorsed, sponsored, or specifically approved by Supercell and Supercell is not responsible for it.",
    },
    "zh": {
        "page_title": "皇室戰爭｜卡牌收集與牌組分析",
        "settings": "設定",
        "language": "語言 / Language",
        "player_tag": "玩家標籤",
        "player_tag_help": "輸入皇室戰爭玩家標籤（例如 #2LC009JJ0）。",
        "load_player": "載入玩家資料",
        "reload_player": "重新載入玩家資料",
        "level_dep_toggle": "套用「吃等程度」加權",
        "level_dep_help": "開啟：高吃等核心與關鍵法術 ×1.20，過牌與功能卡 ×0.65。關閉：全卡牌皆以 ×1.00 計算。",
        "evo_shards": "現有覺醒碎片數",
        "evo_shards_help": "解鎖 1 張覺醒卡需要 6 片碎片。",
        "sidebar_core_label": "想玩的核心卡（選填，最多 2 張）",
        "sidebar_core_help": "選擇後會自動提高該核心與其必備搭檔（例如哥倫石人 → 飛龍寶寶、暗夜女巫）在收集順序、外卡推薦與推薦牌組中的權重。",
        "sidebar_core_ph": "例如：Golem、Hog Rider、Royal Giant...",
        "meta_snapshot": "全球環境快取",
        "meta_cache": "全球環境快取",
        "meta_updated": "更新時間：{time}\n\n收錄牌組：{count} 套（分析 {battles} 場排名賽）",
        "meta_unavailable": "尚未建立環境快取資料。",
        "update_meta_btn": "更新全球前 50 名環境資料",
        "enter_tag_prompt": "請在左側欄輸入皇室戰爭玩家標籤（例如 `#2LC009JJ0`）以開始分析。",
        "loading_player": "正在載入 {tag} 的資料...",
        "api_error": "API 錯誤：{err}",
        "kpi_player": "玩家",
        "kpi_trophies": "獎盃",
        "kpi_best": "最高 {val}",
        "kpi_evos_heroes": "覺醒 / 英雄已解鎖",
        "kpi_cards_count": "全卡 {owned}/{total}",
        "kpi_session_decks": "本次自訂牌組",
        "kpi_saved_decks": "已存牌組",
        "kpi_gold_cap": "現在升至上限金幣",
        "kpi_gold_cap_sub": "{gold}（{cnt} 張可升）",
        "kpi_gold_max": "全卡升滿所需金幣",
        "kpi_gold_max_sub": "{gold}（全 Lv.16）",
        "no_saved_decks_hint": "尚未建立自訂牌組，可先到「我的牌組」新增平常使用的牌組，系統會給予最高權重。",
        "tab_collection": "全卡牌優先收集順序",
        "tab_wildcards": "各稀有度外卡推薦",
        "tab_mydecks": "我的牌組",
        "tab_nextdeck": "下一套推薦牌組",
        "tab_evohub": "覺醒與英雄投資建議",
        "t5_title": "覺醒（進化）與英雄投資建議",
        "t5_caption": "綜合卡牌使用率、開覺醒／英雄對比沒開時的出場佔比與勝率提升，並納入每套牌組僅 3 槽（最多 2 進化＋1 英雄）的互斥排擠效應。",
        "t5_rules": """
- **使用率與卡等就緒度**：全球 Meta 出場率（上限 `+28`）＋ 自訂牌組（每套 `+22`）＋ 近期對戰（`+18`）＋ 指定核心搭檔（上限 `+25`）＋ 卡量可達等級就緒度（上限 `+16`）。
- **有無覺醒／英雄對比**：Meta 啟用比例（這張卡在熱門牌組中有幾 % 是開覺醒／英雄上場，上限 `+26`）＋ 開啟型態對比未開啟的實戰勝率差（`-8` ～ `+12`）。
- **3 卡槽互斥與排擠扣分**：
  - **同卡互斥**：若此卡已解鎖另一型態（例如已有英雄、評估覺醒），因同場無法並存直接扣 `22` 分。
  - **牌組空槽／搶槽**：若解鎖後能直接補進自訂牌組的空槽位，每套 `+14` 分；若該牌組前 3 槽已被現有覺醒／英雄佔滿而互相排擠，每套 `-10` 分。
""",
        "t5_shards_status": "目前持有覺醒碎片：**{shards} 片**（可立即解鎖 **{unlockable} 張**覺醒卡，每張需 6 片）。",
        "t5_evo_heading": "優先解鎖「覺醒（進化）」Top 5",
        "t5_hero_heading": "優先解鎖「英雄」Top 5",
        "t5_all_evos_done": "您已解鎖目前所有可用的覺醒卡。",
        "t5_all_heroes_done": "您已解鎖目前所有可用的英雄型態。",
        "t5_meta_line": "Meta 總出場率：{usage}% ｜ 開啟此型態比例：{act}%（{form_u}/{tot_u} 場）",
        "t5_wr_compare": "平滑勝率對比 — 有開：{with_wr}%（{fg} 場）vs 沒開：{norm_wr}%（{ng} 場）（{lift}）",
        "t5_wr_form_only": "開啟此型態平滑勝率：{with_wr}%（{fg} 場；未開啟樣本不足 10 場不對比）",
        "t5_wr_no_data": "Meta 樣本不足 10 場（隱藏勝率對比以避免小樣本失真）",
        "t5_warn_same_card": "同卡互斥（-22 分）：此卡已解鎖{other}型態，同場無法並存，除非要換打法否則不建議優先投資。",
        "t5_warn_crowded": "3 槽排擠（-{pen} 分）：在 {n} 套自訂牌組中會與現有已解鎖覺醒／英雄搶槽位。",
        "t5_ok_open_slot": "直接補齊空槽（+{bonus} 分）：可直接放進 {n} 套自訂牌組目前空著的特殊卡槽。",
        "sort_mode_label": "排序依據",
        "sort_balanced": "綜合比較（預設）",
        "sort_usage": "出場率優先",
        "sort_winrate": "勝率優先",
        "sort_uplift": "吃等／質變差別優先",
        "sort_synergy": "現有高等卡相性優先",
        "teammate_avg_lv": "搭檔平均卡等 Lv.{lv}",
        "meta_wr_short": "Meta 勝率 {wr}%",
        "meta_usage_short": "出場率 {u}%",
        "t1_title": "全卡牌優先收集順序（不限稀有度）",
        "t1_caption": "考量蒐集張數比存金幣困難，評分會先扣除現有張數已足夠連升的等級（卡量可達等級），優先推薦真正缺張數的主力卡。",
        "scoring_rules": "評分規則說明",
        "t1_rules": """
- **基礎分數**：自訂牌組數 × `45` ＋ 近期對戰使用率 × `25` ＋ 熱門環境出現套數 × `6.5`（上限 `45`）＋ 覺醒／英雄各 `+4`。
- **卡量可達等級補正**：低等補強加權 `(16 - 卡量可達等級) × 2.5`；現有張數每多夠升 1 級扣 `4` 分；張數已夠升滿 Lv.16 乘以 `0.25` 並排至後方。
- **動態吃等係數（左側欄可開關）**：結合「當季 Meta 關鍵 `-1` 級斷點出場率」與「中段天梯實戰等級差勝率迴歸（`level_impact.json`，貝氏收縮平滑）」，每張卡動態落在 `×0.62` ～ `×1.35`。
""",
        "all_maxed": "目前持有的卡牌皆已滿級（Lv.16）。",
        "status_filter": "狀態篩選",
        "status_all": "全部未滿級（{n} 張）",
        "status_ready": "現有張數可升等（{n} 張）",
        "status_needs": "尚缺張數（{n} 張）",
        "rarity_filter": "稀有度篩選",
        "search_card": "搜尋卡名",
        "search_placeholder": "例如：Knight、Arrows",
        "top_n_heading": "優先順序（前 {n} 名）",
        "no_filter_match": "目前篩選條件下沒有符合的卡牌。",
        "copies_reach": "（卡量可達 Lv.{lv}）",
        "t1_card_meta": "持有張數：{count} / {req} ｜ 升至上限金幣：{cap} ｜ 升滿金幣：{max_g} ｜ 評分：{score}",
        "t2_title": "各稀有度外卡推薦（五種稀有度各 Top 3）",
        "t2_caption": "已自動排除張數已夠直接升到滿級 Lv.16 的卡牌，避免把外卡浪費在只缺金幣的卡上。",
        "t2_rules": """
- **排除條件**：現有張數已足夠升到 Lv.16 的卡牌不列入外卡推薦。
- **基礎分數**：自訂牌組數 × `45` ＋ 近期對戰使用率 × `25` ＋ 熱門環境出現套數 × `6.5`（上限 `45`）＋ 覺醒／英雄各 `+4`。
- **缺卡急迫度**：目前連升 0 級加 `10` ～ `20` 分；已有餘裕可先升等降為 `0` ～ `2` 分；加上 `(16 - 卡量可達等級) × 1.5`。
- **吃等程度係數（左側欄可開關）**：高吃等 `× 1.20`、一般 `× 1.00`、低吃等 `× 0.65`。
""",
        "t2_empty": "此稀有度目前沒有還需要收集張數的卡牌。",
        "t2_lv_pot": "Lv.{lv} → 卡量可達 Lv.{pot}",
        "t2_lv_only": "目前 Lv.{lv}",
        "t2_score": "評分 {s}",
        "t2_after_cap": "升完現有張數後，再升一級差 {n} 張",
        "t2_need": "距下一級還差 {n} 張",
        "t2_stats": "- 支援自訂牌組：**{my} 套** ｜ 熱門環境：**{meta} 套**\n- 持有進度：`{count} / {req}`\n- 升至上限金幣：`{cap}` ｜ 升滿金幣：`{max_g}`",
        "t3_title_public": "我的牌組（僅限個人瀏覽器階段）",
        "t3_caption_public": "這裡新增的牌組僅存在您自己的階段中，不會與其他訪客共用或互相覆蓋。",
        "t3_title_local": "我的牌組管理與短板分析",
        "t3_rules_title": "短板判定規則說明",
        "t3_rules": """
- 針對牌組內未滿級（`Lv < 16`）的卡牌，結合實際等級與吃等程度挑出前 2 張短板。
- 開啟「吃等程度加權」時，高吃等核心與法術優先度提高（等效 `-0.5` 級），低吃等過牌卡往後排（等效 `+1.5` 級）。
- 前 3 格（`[槽1]`～`[槽3]`）對應遊戲內覺醒／英雄卡槽，並可指定每套牌組使用的公主塔種類。
""",
        "add_deck": "新增牌組",
        "method": "新增方式",
        "m_link": "貼上遊戲內「複製牌組連結」",
        "m_manual": "手動選擇 8 張卡",
        "m_recent": "從近期對戰紀錄匯入",
        "deck_name": "牌組名稱",
        "deck_name_ph_link": "例如：女皇豬、皇家巨人",
        "deck_name_ph_manual": "例如：自閉桶、天狗氣球",
        "tower_troop": "使用公主塔種類",
        "tower_troop_link": "使用公主塔種類（若連結內含 tt= 參數會自動採用）",
        "copy_link": "貼上遊戲內複製的牌組連結",
        "parse_save": "解析並儲存",
        "select_8": "選擇 8 張卡牌（前 3 張為覺醒／英雄卡槽）",
        "save_deck": "儲存牌組",
        "recent_empty": "近期對戰紀錄中找不到標準 8 張卡組合。",
        "recent_deck_label": "近期牌組 #{i}",
        "recent_meta": "**近期牌組 #{i}** ｜ **{games} 場**（{w} 勝 {l} 敗，勝率 {wr}%）｜ 公主塔：{tower}",
        "saved_btn": "已儲存",
        "import_btn": "匯入此牌組",
        "export_import": "匯出 / 還原我的牌組（JSON）",
        "restore_ph": "貼上先前匯出的 JSON 以還原牌組",
        "restore_btn": "從 JSON 還原牌組",
        "restored_msg": "已還原 {n} 套牌組。",
        "invalid_json": "JSON 格式錯誤：{err}",
        "saved_decks_heading": "已儲存的牌組（共 {n} 套）",
        "no_saved_decks": "目前尚未儲存任何牌組。",
        "tower_prefix": "使用公主塔：{tower}",
        "deck_stats": "平均等級：**Lv.{avg}** ｜ 最低：**Lv.{min_lv}**\n\n現在可升金幣：**{cap}** ｜ 整套升滿金幣：**{max_g}**",
        "delete": "刪除",
        "bottleneck_first": "短板建議：優先補強 **{name}**（Lv.{lv}，{status}）",
        "bottleneck_second": "；其次為 **{name}**（Lv.{lv}，{status}）",
        "deck_all_maxed": "此牌組所有卡牌皆已滿級（Lv.16）。",
        "edit_deck": "編輯牌組",
        "save_changes": "儲存變更",
        "t4_title": "下一套推薦牌組（Top 5｜支援自選核心）",
        "t4_caption": "依卡量可達平均等級、升至滿級總缺卡成本、自訂牌組重疊度與前 3 槽覺醒／英雄狀態排序；冷門核心將自動由熱門範本適配組建。",
        "t4_rules": """
- **純卡等分數（不含覺醒／英雄）**：`(平均可達等級 ÷ 16) × 45` ＋ `共用卡數 × 3.5` ＋ `單套最高重疊 × 1.5` ＋ 環境強度 − 缺卡成本扣分（`0` ～ `-28`）。
- **覺醒／英雄扣分（僅計前 3 槽）**：缺少核心覺醒 `-8`（手上碎片夠解鎖扣 `-2`）；缺少核心英雄 `-8`。
- **含覺醒／英雄綜合分** ＝ `純卡等分數 − 覺醒／英雄扣分`。
""",
        "core_select_label": "指定想玩的核心卡（可留空，或選 1～3 張）",
        "core_select_ph": "例如：Hog Rider、Royal Giant、Sparky、Pekka...",
        "core_meta_opt": "{name}（出現在 {n} 套熱門牌組）",
        "core_offmeta_opt": "{name}（冷門卡 — 自動適配建組）",
        "ignore_penalty": "排序不計算覺醒／英雄扣分",
        "ignore_penalty_help": "開啟後改以純卡等、重疊度與缺卡成本排序。",
        "core_notice_adapted_only": "核心「{names}」未出現在目前快取的前 50 名熱門牌組中，已自動從您卡等最高的熱門範本適配生成 {n} 套可玩牌組。",
        "core_notice_mixed": "已顯示 {meta} 套熱門環境牌組 ＋ {adapted} 套圍繞「{names}」適配的牌組。",
        "core_notice_meta": "已篩選出 {meta} 套包含「{names}」的熱門環境牌組。",
        "core_support_title": "圍繞「{names}」優先收集單卡清單",
        "src_adapted": "[核心適配]",
        "src_meta": "[全球熱門]",
        "in_my_decks": " ｜ [已在我的牌組中]",
        "deck_header_scores": "### #{rank} {src} ｜ 純卡等分數（不含覺醒／英雄）：**{base}** ｜ 含覺醒／英雄綜合分：**{total}**{my_tag}",
        "m_avg_pot": "平均 / 卡量可達",
        "m_pot_sub": "卡量可達 Lv.{lv}",
        "m_source": "牌組來源",
        "m_adapted": "核心適配",
        "m_tpl_wr": "範本勝率 {wr}%",
        "m_meta_wr": "環境勝率 / 出場",
        "m_games_sub": "{n} 場 ({rate}%)",
        "m_overlap": "自訂牌組重疊",
        "m_max_single": "單套最高 {n} 張",
        "m_gold_cap_max": "升至上限 / 全滿金幣",
        "m_max_gold_sub": "全滿 {val}",
        "m_pen": "覺醒／英雄扣分",
        "m_pen_sub": "覺醒 -{evo} / 英雄 -{hero}",
        "miss_evo_unmet": "缺少核心覺醒（前 3 槽）：{names}（共需 {need} 片碎片，現有 {have} 片不足，扣 {pen} 分）。",
        "miss_evo_ok": "缺少核心覺醒（前 3 槽）：{names}（需 {need} 片碎片，現有碎片足夠解鎖，扣 {pen} 分）。",
        "miss_hero": "缺少核心英雄（前 3 槽）：{names}（扣 {pen} 分）。",
        "all_special_ok": "前 3 槽核心覺醒與英雄型態皆已解鎖。",
        "breakdown_title": "查看 8 張卡等級、缺口與金幣明細",
        "col_role": "分類",
        "role_core": "指定核心",
        "role_support": "搭配卡",
        "col_card": "卡牌名稱",
        "col_rarity": "稀有度",
        "col_dep": "吃等程度",
        "col_level": "目前等級",
        "col_pot_lv": "卡量可達",
        "col_copies": "持有張數",
        "col_shortage": "升滿缺卡 (Lv.16)",
        "col_gold_cap": "升至上限金幣",
        "col_gold_max": "升滿金幣",
        "col_status": "狀態",
        "col_in_decks": "出現套數",
        "col_core_evo": "核心覺醒",
        "col_core_hero": "核心英雄",
        "col_shared": "自訂牌組共用",
        "unlocked": "已解鎖",
        "missing": "缺少",
        "locked": "未解鎖",
        "yes": "是",
        "no": "否",
        "never": "尚未更新",
        "disclaimer": "本工具為非官方粉絲專案，與 Supercell 無關，亦未獲得其認可或贊助；Supercell 不對此承擔任何責任。",
    },
}


def tr(lang: str, key: str, **kwargs: Any) -> str:
    table = TEXTS.get(lang, TEXTS["en"])
    template = table.get(key, TEXTS["en"].get(key, key))
    return template.format(**kwargs) if kwargs else template


def rarity_label(rarity: str, lang: str) -> str:
    return RARITY_LABELS.get(lang, RARITY_LABELS["en"]).get(rarity, rarity)


def tower_label(tower_troop_id: int | None, lang: str) -> str:
    tid = int(tower_troop_id) if tower_troop_id else 159000000
    return TOWER_LABELS.get(lang, TOWER_LABELS["en"]).get(tid, f"Tower Troop {tid}")


def fmt_gold_lang(amount: int, lang: str) -> str:
    if lang == "zh":
        if amount >= 10000:
            return f"{amount / 10000:.1f} 萬"
        return f"{amount:,}"
    if amount >= 1_000_000:
        return f"{amount / 1_000_000:.2f}M"
    if amount >= 1_000:
        return f"{amount / 1_000:.1f}K"
    return f"{amount:,}"


def format_card_status(item: dict[str, Any], lang: str) -> str:
    if lang != "zh":
        return item.get("status_label", "")
    lv = int(item.get("actual_level", 1))
    if lv >= 16:
        return "已滿級（Lv.16）"
    if item.get("copies_capped_to_max"):
        return f"張數已夠升滿（可連升 {item.get('levels_upgradeable_now', 0)} 級，僅缺金幣）"
    if item.get("levels_upgradeable_now", 0) > 0:
        pot = item.get("potential_level", lv)
        short = int(item.get("shortage_after_cap", 0))
        return f"現有張數可升至 Lv.{pot}（再升一級差 {short:,} 張）"
    return f"距下一級還差 {int(item.get('shortage_next', 0)):,} 張"


def format_card_reason(item: dict[str, Any], lang: str) -> str:
    tier = item.get("level_dep_tier", "medium")
    mult = float(item.get("level_dep_multiplier", 1.0))
    bps = item.get("level_dep_breakpoints") or []
    badge, _desc = LEVEL_DEP_TEXT.get(lang, LEVEL_DEP_TEXT["en"]).get(tier, ("", ""))
    parts: list[str] = []

    for_cores = item.get("core_synergy_for") or []
    if for_cores:
        core_str = "、".join(for_cores) if lang == "zh" else ", ".join(for_cores)
        if item.get("core_synergy_is_core"):
            parts.append(f"指定核心卡（{core_str}）" if lang == "zh" else f"Target Core ({core_str})")
        else:
            parts.append(f"核心必備搭檔（搭配 {core_str}）" if lang == "zh" else f"Core Synergy (pairs with {core_str})")

    if lang == "zh":
        bp_str = f"，關鍵斷點：{'、'.join(bps)}" if bps else ""
        parts.append(f"{badge}（×{mult:.2f}{bp_str}）")
        if item.get("meta_deck_count", 0) > 0:
            parts.append(f"出現於 {item['meta_deck_count']} 套前 50 名熱門牌組")
        if item.get("has_evolution"):
            parts.append("已解鎖覺醒")
        if item.get("has_hero"):
            parts.append("已解鎖英雄")
        return "；".join(parts)

    bp_str = f"; Meta breakpoints: {', '.join(bps)}" if bps else ""
    parts.append(f"{badge} (x{mult:.2f}{bp_str})")
    if item.get("meta_deck_count", 0) > 0:
        parts.append(f"In {item['meta_deck_count']} Top-50 Meta decks")
    if item.get("has_evolution"):
        parts.append("Evo unlocked")
    if item.get("has_hero"):
        parts.append("Hero unlocked")
    return " | ".join(parts)
