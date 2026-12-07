const STORAGE_KEY = "cr_planner_my_decks_v1";

const state = {
  catalog: null,
  cardsById: {},
  towerTroops: [],
  myDecks: [],
  selectedManualIds: [],
  selectedCoreIds: [],
  lastData: null,
};

const $ = (id) => document.getElementById(id);

function fmtInt(n) {
  return n === null || n === undefined ? "-" : Number(n).toLocaleString();
}

function fmtGold(amount) {
  const n = Number(amount || 0);
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return n.toLocaleString();
}

function fmtIso(iso) {
  if (!iso) return "Never";
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showError(msg) {
  const el = $("errorBanner");
  if (!msg) {
    el.classList.add("hidden");
    el.textContent = "";
  } else {
    el.textContent = msg;
    el.classList.remove("hidden");
  }
}

let loadingTimer = null;

function setLoading(flag, text = "Loading player data...") {
  const el = $("loadingBanner");
  if (loadingTimer) {
    clearTimeout(loadingTimer);
    loadingTimer = null;
  }
  if (!flag) {
    el.classList.add("hidden");
    return;
  }
  // Only show floating loading pill if request takes longer than 250ms (prevents flicker on fast toggles)
  loadingTimer = setTimeout(() => {
    el.textContent = text;
    el.classList.remove("hidden");
  }, 250);
}

function loadMyDecksFromStorage(seedDecks = []) {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) return parsed;
    }
  } catch {
    // ignore storage errors
  }
  if (Array.isArray(seedDecks) && seedDecks.length > 0) {
    saveMyDecksToStorage(seedDecks);
    return seedDecks;
  }
  return [];
}

function saveMyDecksToStorage(decks) {
  state.myDecks = decks;
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(decks));
  } catch {
    // ignore
  }
}

async function fetchCatalog() {
  const res = await fetch("/api/catalog");
  if (!res.ok) throw new Error(`Failed to load catalog (${res.status})`);
  const data = await res.json();
  state.catalog = data;
  state.cardsById = {};
  for (const c of data.cards) state.cardsById[c.id] = c;
  state.towerTroops = data.tower_troops || [];
  state.myDecks = loadMyDecksFromStorage(data.local_saved_decks || []);

  updateMetaInfo(data.meta_summary);
  populateTowerSelects();
  populateCoreSelect();
  renderManualPicker();
}

function updateMetaInfo(meta) {
  if (!meta || !meta.deck_count) {
    $("metaInfo").textContent = "No Meta cache found.";
    return;
  }
  $("metaInfo").innerHTML =
    `Updated: ${escapeHtml(fmtIso(meta.updated_at))}<br/>` +
    `Cached Decks: ${meta.deck_count} (${fmtInt(meta.battles_analyzed)} battles)`;
}

function populateTowerSelects() {
  const supportById = state.lastData?.player?.support_cards_by_id || {};
  const html = state.towerTroops
    .map((t) => {
      const sc = supportById[String(t.id)];
      const lv = sc ? `Lv.${sc.actual_level}` : "Locked";
      return `<option value="${t.id}">${escapeHtml(t.name)} (${lv})</option>`;
    })
    .join("");
  $("linkTowerSelect").innerHTML = html;
  $("manualTowerSelect").innerHTML = html;
}

function populateCoreSelect() {
  const cards = state.catalog?.cards || [];
  $("coreCardSelect").innerHTML = cards
    .map((c) => {
      const suffix =
        c.meta_deck_count > 0
          ? `${c.meta_deck_count} Meta decks`
          : "Off-Meta - auto-adapted";
      return `<option value="${c.id}">${escapeHtml(c.name)} (${suffix})</option>`;
    })
    .join("");
}

async function runAnalyze(forceRefresh = false) {
  showError("");
  setLoading(true, "Loading player data & computing recommendations...");
  try {
    const payload = {
      player_tag: $("playerTagInput").value.trim() || "#2LC009JJ0",
      force_refresh: forceRefresh,
      use_level_dependency: $("levelDepToggle").checked,
      available_evo_shards: Number($("evoShardsInput").value || 0),
      ignore_special_penalty: $("ignoreSpecialToggle").checked,
      required_core_ids: state.selectedCoreIds,
      my_decks: state.myDecks.map((d) => ({
        id: d.id,
        name: d.name,
        card_ids: d.card_ids,
        tower_troop_id: d.tower_troop_id || 159000000,
      })),
    };
    const res = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
    state.lastData = data;
    populateTowerSelects();
    updateMetaInfo(data.meta_summary);
    renderAll();
  } catch (err) {
    showError(err.message || String(err));
  } finally {
    setLoading(false);
  }
}

function renderAll() {
  if (!state.lastData) return;
  renderSummary();
  renderCollectionTab();
  renderWildcardsTab();
  renderMyDecksTab();
  renderNextDecksTab();
}

function renderSummary() {
  const { player, account_gold } = state.lastData;
  $("summaryStrip").innerHTML = `
    <div class="kpi">
      <div class="kpi-label">Player</div>
      <div class="kpi-value">${escapeHtml(player.name)}</div>
      <div class="kpi-sub">${escapeHtml(player.tag)}</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Trophies</div>
      <div class="kpi-value">${fmtInt(player.trophies)}</div>
      <div class="kpi-sub">Best ${fmtInt(player.best_trophies)}</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Evos / Heroes</div>
      <div class="kpi-value">${player.evos_unlocked} / ${player.heroes_unlocked}</div>
      <div class="kpi-sub">Cards ${player.owned_cards}/${player.total_cards}</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Saved Decks</div>
      <div class="kpi-value">${state.myDecks.length}</div>
      <div class="kpi-sub">Stored in browser</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Gold to Current Cap</div>
      <div class="kpi-value">${fmtGold(account_gold.gold_to_cap_now)}</div>
      <div class="kpi-sub">${fmtInt(account_gold.gold_to_cap_now)} (${account_gold.upgradeable_cards} upgradeable)</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Gold to Full Max</div>
      <div class="kpi-value">${fmtGold(account_gold.gold_to_max)}</div>
      <div class="kpi-sub">${fmtInt(account_gold.gold_to_max)} (all Lv.16)</div>
    </div>
  `;
}

function renderCollectionTab() {
  const statusVal = $("statusFilter").value;
  const rarityVal = $("rarityFilter").value;
  const q = $("searchCardInput").value.trim().toLowerCase();

  let list = state.lastData.all_upgrades || [];
  if (statusVal === "ready") list = list.filter((x) => x.levels_upgradeable_now > 0);
  if (statusVal === "needs") list = list.filter((x) => x.levels_upgradeable_now === 0);
  if (rarityVal !== "all") list = list.filter((x) => x.rarity === rarityVal);
  if (q) list = list.filter((x) => x.name.toLowerCase().includes(q));

  const top = list.slice(0, 10);
  if (top.length === 0) {
    $("collectionList").innerHTML = `<div class="banner info">No cards match the current filter.</div>`;
    return;
  }

  $("collectionList").innerHTML = top
    .map((item) => {
      const tags = [];
      if (item.has_evolution) tags.push(`<span class="badge">Evo</span>`);
      if (item.has_hero) tags.push(`<span class="badge">Hero</span>`);
      const potText =
        item.levels_upgradeable_now > 0 ? ` (Copies reach Lv.${item.potential_level})` : "";
      const statusClass = item.copies_capped_to_max
        ? "ok"
        : item.levels_upgradeable_now > 0
        ? "info"
        : "warn";
      return `
        <div class="item-card upgrade-row">
          <div class="rank-num">#${item.rank}</div>
          <img class="card-icon" src="${escapeHtml(item.icon_url)}" alt="${escapeHtml(item.name)}" />
          <div>
            <div class="item-title">
              ${escapeHtml(item.name)} ${tags.join("")}
              <span class="badge">${escapeHtml(item.rarity_zh)}</span>
              <span class="badge">Lv.${item.actual_level}${potText}</span>
            </div>
            <div class="item-meta">${escapeHtml(item.reason)}</div>
            <div class="item-meta">
              Copies: ${fmtInt(item.count)} / ${fmtInt(item.required_next)} |
              Gold to Cap: ${fmtInt(item.gold_to_cap_now)} |
              Gold to Max: ${fmtInt(item.gold_to_max)} |
              Score: ${item.priority_score}
            </div>
          </div>
          <div>
            <div class="banner ${statusClass}" style="margin:0;padding:6px 10px;font-size:0.8rem;">
              ${escapeHtml(item.status_label)}
            </div>
            <div class="progress-bar">
              <div class="progress-fill" style="width:${Math.round(item.progress_after_cap * 100)}%"></div>
            </div>
          </div>
        </div>
      `;
    })
    .join("");
}

function renderWildcardsTab() {
  const wcMap = state.lastData.wildcards_by_rarity || {};
  const rarities = state.catalog?.rarities || [];
  $("wildcardsContainer").innerHTML = rarities
    .map((r) => {
      const items = wcMap[r.key] || [];
      if (items.length === 0) {
        return `<div class="rarity-block"><h3>${escapeHtml(r.label)}</h3><p class="muted">No cards need additional copies.</p></div>`;
      }
      const cardsHtml = items
        .map((item, idx) => {
          const lvText =
            item.levels_upgradeable_now > 0
              ? `Lv.${item.actual_level} -> Potential Lv.${item.potential_level}`
              : `Lv.${item.actual_level}`;
          const needText =
            item.levels_upgradeable_now > 0
              ? `After cap: need ${fmtInt(item.shortage_after_cap)}`
              : `Need ${fmtInt(item.shortage_next)} copies`;
          return `
            <div class="item-card">
              <div class="wc-head">
                <img class="card-icon" src="${escapeHtml(item.icon_url)}" alt="${escapeHtml(item.name)}" />
                <div>
                  <div class="item-title">#${idx + 1} ${escapeHtml(item.name)}</div>
                  <div class="item-meta">${lvText} (Score ${item.wildcard_score})</div>
                  <div class="item-meta">${needText}</div>
                </div>
              </div>
              <div class="item-meta">Saved Decks: ${item.my_deck_count} | Top-50 Meta: ${item.meta_deck_count}</div>
              <div class="item-meta">Progress: ${fmtInt(item.count)} / ${fmtInt(item.required_next)}</div>
              <div class="item-meta">Gold Cap: ${fmtInt(item.gold_to_cap_now)} | Max: ${fmtInt(item.gold_to_max)}</div>
              <div class="progress-bar">
                <div class="progress-fill" style="width:${Math.round(item.progress_after_cap * 100)}%"></div>
              </div>
              <div class="item-meta">${escapeHtml(item.reason)}</div>
            </div>
          `;
        })
        .join("");
      return `<div class="rarity-block"><h3>${escapeHtml(r.label)}</h3><div class="wc-grid">${cardsHtml}</div></div>`;
    })
    .join("");
}

function renderDeckStripHtml(cardIds, coreEvos = [], coreHeroes = [], inferFirstThree = false) {
  const playerCards = state.lastData?.player?.cards_by_id || {};
  const evoSet = new Set(coreEvos);
  const heroSet = new Set(coreHeroes);

  let evoRendered = 0;
  return `
    <div class="deck-strip">
      ${cardIds
        .slice(0, 8)
        .map((cid, idx) => {
          const pcard = playerCards[String(cid)];
          const cat = state.cardsById[cid] || {};
          const name = (pcard || cat).name || String(cid);
          const rarity = (pcard || cat).rarity || "common";
          const isSpecial = idx < 3;
          const hasEvo = Boolean(pcard?.has_evolution);
          const hasHero = Boolean(pcard?.has_hero);
          let icon = (pcard || cat).icon_url || "";
          let tag = "";

          if (isSpecial) {
            if (rarity === "champion") {
              tag = " [Champion]";
            } else if (evoSet.has(cid) && evoRendered < 2) {
              icon = (pcard || cat).evo_icon_url || icon;
              tag = hasEvo ? " [Evo]" : " [Missing Evo]";
              evoRendered += 1;
            } else if (heroSet.has(cid)) {
              icon = (pcard || cat).hero_icon_url || icon;
              tag = hasHero ? " [Hero]" : " [Missing Hero]";
            } else if (inferFirstThree && evoSet.size === 0 && heroSet.size === 0) {
              if (hasHero) {
                icon = (pcard || cat).hero_icon_url || icon;
                tag = " [Hero]";
              } else if (hasEvo && evoRendered < 2) {
                icon = (pcard || cat).evo_icon_url || icon;
                tag = " [Evo]";
                evoRendered += 1;
              }
            }
          }

          const lv = pcard ? `Lv.${pcard.actual_level}` : "Locked";
          const prefix = isSpecial ? `[S${idx + 1}] ` : "";
          return `
            <div class="deck-slot ${isSpecial ? "special" : ""}">
              <img src="${escapeHtml(icon)}" alt="${escapeHtml(name)}" />
              <div><strong>${prefix}${escapeHtml(name)}</strong></div>
              <div class="muted">${lv}${tag}</div>
            </div>
          `;
        })
        .join("")}
    </div>
  `;
}

function renderMyDecksTab() {
  const supportById = state.lastData?.player?.support_cards_by_id || {};
  const recent = state.lastData.recent_decks || [];
  const existingKeys = new Set(state.myDecks.map((d) => [...d.card_ids].sort().join(",")));

  $("recentDecksContainer").innerHTML =
    recent.length === 0
      ? `<p class="muted">No standard 8-card decks found in recent battles.</p>`
      : recent
          .map((rd, idx) => {
            const key = [...rd.card_ids].sort().join(",");
            const saved = existingKeys.has(key);
            const sc = supportById[String(rd.tower_troop_id)];
            const ttLv = sc ? `Lv.${sc.actual_level}` : "Locked";
            return `
              <div class="item-card">
                <div class="deck-header">
                  <div>
                    <strong>Recent Deck #${idx + 1}</strong> | ${rd.games} games (${rd.wins}W ${rd.losses}L, ${Math.round(rd.win_rate * 100)}% WR)
                    <div class="item-meta">Tower Troop: ${escapeHtml(rd.tower_troop_name)} (${ttLv})</div>
                  </div>
                  <button class="btn secondary import-recent-btn" data-idx="${idx}" ${saved ? "disabled" : ""}>
                    ${saved ? "Saved" : "Import Deck"}
                  </button>
                </div>
                ${renderDeckStripHtml(rd.card_ids, rd.evo_card_ids, rd.hero_card_ids, false)}
              </div>
            `;
          })
          .join("");

  document.querySelectorAll(".import-recent-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.idx);
      const rd = recent[idx];
      if (!rd) return;
      const newDeck = {
        id: Math.random().toString(36).slice(2, 10),
        name: `Recent Deck #${idx + 1}`,
        card_ids: rd.card_ids,
        tower_troop_id: rd.tower_troop_id || 159000000,
      };
      saveMyDecksToStorage([...state.myDecks, newDeck]);
      runAnalyze(false);
    });
  });

  const analyzed = state.lastData.my_decks_analyzed || [];
  $("savedDecksContainer").innerHTML =
    analyzed.length === 0
      ? `<p class="muted">No decks saved yet.</p>`
      : analyzed
          .map((d) => {
            const a = d.analysis;
            const sc = supportById[String(d.tower_troop_id)];
            const ttLv = sc ? `Lv.${sc.actual_level}` : "Locked";
            let bottleneckHtml = `<div class="banner ok" style="margin:0;">All cards in this deck are maxed (Lv.16).</div>`;
            if (a.top_bottlenecks && a.top_bottlenecks.length > 0) {
              const first = a.top_bottlenecks[0];
              let msg = `Top Bottleneck: ${escapeHtml(first.name)} (Lv.${first.actual_level}, ${escapeHtml(first.status_label)})`;
              if (a.top_bottlenecks.length > 1) {
                const sec = a.top_bottlenecks[1];
                msg += ` | Next: ${escapeHtml(sec.name)} (Lv.${sec.actual_level}, ${escapeHtml(sec.status_label)})`;
              }
              bottleneckHtml = `<div class="banner warn" style="margin:0;">${msg}</div>`;
            }
            return `
              <div class="item-card">
                <div class="deck-header">
                  <div>
                    <div class="item-title">${escapeHtml(d.name)}</div>
                    <div class="item-meta">
                      Tower Troop: ${escapeHtml(d.tower_troop_name)} (${ttLv}) |
                      Avg Lv.${a.avg_level} (Min Lv.${a.min_level}) |
                      Gold to Cap: ${fmtInt(a.gold_to_cap_now)} | Gold to Max: ${fmtInt(a.gold_to_max)}
                    </div>
                  </div>
                  <button class="btn danger delete-deck-btn" data-id="${escapeHtml(d.id)}">Delete</button>
                </div>
                ${renderDeckStripHtml(d.card_ids, [], [], true)}
                ${bottleneckHtml}
              </div>
            `;
          })
          .join("");

  document.querySelectorAll(".delete-deck-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.id;
      saveMyDecksToStorage(state.myDecks.filter((d) => d.id !== id));
      runAnalyze(false);
    });
  });
}

function renderManualPicker() {
  const filter = ($("manualCardFilter").value || "").trim().toLowerCase();
  const cards = (state.catalog?.cards || []).filter((c) => !filter || c.name.toLowerCase().includes(filter));
  const selectedSet = new Set(state.selectedManualIds);

  $("manualSelectedBar").innerHTML = state.selectedManualIds
    .map((cid, idx) => {
      const c = state.cardsById[cid];
      const prefix = idx < 3 ? `[S${idx + 1}] ` : "";
      return `<span class="pill">${prefix}${escapeHtml(c?.name || cid)} <button data-cid="${cid}">x</button></span>`;
    })
    .join("");

  $("manualSelectedBar").querySelectorAll("button").forEach((btn) => {
    btn.addEventListener("click", () => {
      const cid = Number(btn.dataset.cid);
      state.selectedManualIds = state.selectedManualIds.filter((x) => x !== cid);
      renderManualPicker();
    });
  });

  $("manualCardOptions").innerHTML = cards
    .map((c) => {
      const isSel = selectedSet.has(c.id);
      return `<button class="picker-item ${isSel ? "selected" : ""}" data-cid="${c.id}">${escapeHtml(c.name)}</button>`;
    })
    .join("");

  $("manualCardOptions").querySelectorAll(".picker-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      const cid = Number(btn.dataset.cid);
      if (state.selectedManualIds.includes(cid)) {
        state.selectedManualIds = state.selectedManualIds.filter((x) => x !== cid);
      } else if (state.selectedManualIds.length < 8) {
        state.selectedManualIds = [...state.selectedManualIds, cid];
      }
      renderManualPicker();
    });
  });

  $("saveManualDeckBtn").textContent = `Save Deck (${state.selectedManualIds.length}/8)`;
}

function renderSelectedCoresBar() {
  $("selectedCoresBar").innerHTML = state.selectedCoreIds
    .map((cid) => {
      const c = state.cardsById[cid];
      return `<span class="pill">${escapeHtml(c?.name || cid)} <button data-cid="${cid}">x</button></span>`;
    })
    .join("");

  $("selectedCoresBar").querySelectorAll("button").forEach((btn) => {
    btn.addEventListener("click", () => {
      const cid = Number(btn.dataset.cid);
      state.selectedCoreIds = state.selectedCoreIds.filter((x) => x !== cid);
      renderSelectedCoresBar();
      runAnalyze(false);
    });
  });
}

function renderNextDecksTab() {
  const nextDecks = state.lastData.next_decks || [];
  const support = state.lastData.core_support || [];
  const supportById = state.lastData?.player?.support_cards_by_id || {};

  const noticeEl = $("coreNotice");
  if (state.selectedCoreIds.length > 0 && nextDecks.length > 0) {
    const names = state.selectedCoreIds.map((id) => state.cardsById[id]?.name || id).join(", ");
    const metaCnt = nextDecks.filter((d) => d.deck_source === "meta").length;
    const adaptedCnt = nextDecks.filter((d) => d.deck_source === "adapted").length;
    noticeEl.textContent =
      adaptedCnt > 0 && metaCnt === 0
        ? `Core '${names}' did not appear in cached Top-50 Meta decks. Generated ${adaptedCnt} role-matched decks adapted from your best Meta templates.`
        : adaptedCnt > 0
        ? `Showing ${metaCnt} Top-50 Meta deck(s) + ${adaptedCnt} adapted deck(s) built around '${names}'.`
        : `Showing ${metaCnt} Top-50 Meta deck(s) containing '${names}'.`;
    noticeEl.classList.remove("hidden");
  } else {
    noticeEl.classList.add("hidden");
  }

  if (support.length > 0) {
    $("coreSupportContainer").innerHTML = `
      <details class="rules-box" open>
        <summary>Priority Support Cards for Selected Core</summary>
        <table>
          <thead>
            <tr><th>Role</th><th>Card</th><th>Rarity</th><th>Level</th><th>Status</th><th>Gold to Cap</th><th>In Decks</th></tr>
          </thead>
          <tbody>
            ${support
              .map(
                (s) => `
              <tr>
                <td>${s.is_selected_core ? "Core" : "Support"}</td>
                <td>${escapeHtml(s.name)}</td>
                <td>${escapeHtml(s.rarity_zh)}</td>
                <td>Lv.${s.actual_level} (Pot. Lv.${s.potential_level})</td>
                <td>${escapeHtml(s.status_label)}</td>
                <td>${fmtInt(s.gold_to_cap_now)}</td>
                <td>${s.matched_deck_count} / ${nextDecks.length}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </details>
    `;
  } else {
    $("coreSupportContainer").innerHTML = "";
  }

  $("nextDecksContainer").innerHTML =
    nextDecks.length === 0
      ? `<div class="banner info">No decks available. Click 'Update Top-50 Meta' in the sidebar.</div>`
      : nextDecks
          .map((d, idx) => {
            const srcTag = d.deck_source === "adapted" ? "[Adapted for Core]" : "[Global Meta]";
            const myTag = d.is_exact_my_deck ? ` <span class="badge">In My Decks</span>` : "";
            const sc = supportById[String(d.tower_troop_id)];
            const ttLv = sc ? `Lv.${sc.actual_level}` : "Locked";

            const alerts = [];
            if (d.missing_evo_names?.length) {
              const cls = d.unmet_evos > 0 ? "error" : "warn";
              alerts.push(
                `<div class="banner ${cls}" style="margin:6px 0 0;">Missing Core Evo (Slots 1-3): ${escapeHtml(d.missing_evo_names.join(", "))} (needs ${d.evo_shards_needed} shards, -${d.evo_penalty} pts)</div>`
              );
            }
            if (d.missing_hero_names?.length) {
              alerts.push(
                `<div class="banner error" style="margin:6px 0 0;">Missing Core Hero (Slots 1-3): ${escapeHtml(d.missing_hero_names.join(", "))} (-${d.hero_penalty} pts)</div>`
              );
            }
            if (alerts.length === 0) {
              alerts.push(`<div class="banner ok" style="margin:6px 0 0;">All required Slot 1-3 Evolutions and Heroes are unlocked.</div>`);
            }

            return `
              <div class="item-card">
                <div class="item-title">
                  #${idx + 1} ${srcTag} | Base Score (No Evo/Hero): ${d.base_score} | Total Score: ${d.score} ${myTag}
                </div>
                <div class="item-meta">Tower Troop: ${escapeHtml(d.tower_troop_name)} (${ttLv})</div>
                <div class="deck-kpi-row">
                  <div class="kpi"><div class="kpi-label">Avg / Pot. Lv</div><div class="kpi-value">Lv.${d.avg_level}</div><div class="kpi-sub">Pot. Lv.${d.avg_potential_level}</div></div>
                  <div class="kpi"><div class="kpi-label">${d.deck_source === "adapted" ? "Source" : "Meta WR"}</div><div class="kpi-value">${d.deck_source === "adapted" ? "Adapted" : `${(d.win_rate * 100).toFixed(1)}%`}</div><div class="kpi-sub">${d.deck_source === "adapted" ? `Template ${(d.win_rate * 100).toFixed(1)}%` : `${d.usage_count} games`}</div></div>
                  <div class="kpi"><div class="kpi-label">Overlap</div><div class="kpi-value">${d.shared_with_any_my_deck} / 8</div><div class="kpi-sub">Max single ${d.max_overlap}</div></div>
                  <div class="kpi"><div class="kpi-label">Gold Cap / Max</div><div class="kpi-value">${fmtGold(d.gold_to_cap_now)}</div><div class="kpi-sub">Max ${fmtGold(d.gold_to_max)}</div></div>
                  <div class="kpi"><div class="kpi-label">Evo / Hero Pen.</div><div class="kpi-value">${d.total_special_penalty > 0 ? `-${d.total_special_penalty}` : "0"}</div><div class="kpi-sub">Evo -${d.evo_penalty} / Hero -${d.hero_penalty}</div></div>
                </div>
                ${renderDeckStripHtml(d.card_ids, d.evo_card_ids, d.hero_card_ids, false)}
                ${alerts.join("")}
                <details class="rules-box" style="margin:10px 0 0;">
                  <summary>Card Breakdown (Levels, Shortage & Gold)</summary>
                  <table>
                    <thead>
                      <tr><th>Card</th><th>Rarity</th><th>Level</th><th>Pot. Lv</th><th>Copies</th><th>Shortage (Lv.16)</th><th>Gold Cap</th><th>Gold Max</th><th>Evo</th><th>Hero</th></tr>
                    </thead>
                    <tbody>
                      ${d.cards
                        .map(
                          (c) => `
                        <tr>
                          <td>${escapeHtml(c.name)}</td>
                          <td>${escapeHtml(c.rarity_zh)}</td>
                          <td>${c.owned ? `Lv.${c.actual_level}` : "Locked"}</td>
                          <td>${c.owned ? `Lv.${c.potential_level}` : "-"}</td>
                          <td>${fmtInt(c.count)}</td>
                          <td>${fmtInt(c.shortage_to_14)}</td>
                          <td>${fmtInt(c.gold_to_cap_now)}</td>
                          <td>${fmtInt(c.gold_to_max)}</td>
                          <td>${c.is_core_evo ? (c.has_evolution ? "Unlocked" : "Missing") : "-"}</td>
                          <td>${c.is_core_hero ? (c.has_hero ? "Unlocked" : "Missing") : "-"}</td>
                        </tr>`
                        )
                        .join("")}
                    </tbody>
                  </table>
                </details>
              </div>
            `;
          })
          .join("");
}

function bindEvents() {
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      tab.classList.add("active");
      $(`tab-${tab.dataset.tab}`).classList.add("active");
    });
  });

  document.querySelectorAll(".subtab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".subtab").forEach((t) => t.classList.remove("active"));
      document.querySelectorAll(".subtab-panel").forEach((p) => p.classList.remove("active"));
      tab.classList.add("active");
      $(`subtab-${tab.dataset.subtab}`).classList.add("active");
    });
  });

  $("loadPlayerBtn").addEventListener("click", () => runAnalyze(false));
  $("forceRefreshBtn").addEventListener("click", () => runAnalyze(true));
  $("levelDepToggle").addEventListener("change", () => runAnalyze(false));
  $("evoShardsInput").addEventListener("change", () => runAnalyze(false));
  $("ignoreSpecialToggle").addEventListener("change", () => runAnalyze(false));

  $("statusFilter").addEventListener("change", renderCollectionTab);
  $("rarityFilter").addEventListener("change", renderCollectionTab);
  $("searchCardInput").addEventListener("input", renderCollectionTab);
  $("manualCardFilter").addEventListener("input", renderManualPicker);

  $("refreshMetaBtn").addEventListener("click", async () => {
    showError("");
    setLoading(true, "Fetching global Top-50 battlelogs (takes ~15-20s)...");
    $("refreshMetaBtn").disabled = true;
    try {
      const res = await fetch("/api/meta/refresh", { method: "POST" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Meta refresh failed");
      await fetchCatalog();
      await runAnalyze(false);
    } catch (err) {
      showError(err.message || String(err));
    } finally {
      $("refreshMetaBtn").disabled = false;
      setLoading(false);
    }
  });

  $("saveLinkDeckBtn").addEventListener("click", async () => {
    showError("");
    const name = $("linkDeckName").value.trim();
    const link = $("deckLinkInput").value.trim();
    if (!name) return showError("Please enter a deck name.");
    try {
      const res = await fetch("/api/parse-deck-link", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ link }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to parse deck link.");
      const ttId = data.tower_troop_id || Number($("linkTowerSelect").value || 159000000);
      saveMyDecksToStorage([
        ...state.myDecks,
        { id: Math.random().toString(36).slice(2, 10), name, card_ids: data.card_ids, tower_troop_id: ttId },
      ]);
      $("linkDeckName").value = "";
      $("deckLinkInput").value = "";
      await runAnalyze(false);
    } catch (err) {
      showError(err.message || String(err));
    }
  });

  $("saveManualDeckBtn").addEventListener("click", async () => {
    showError("");
    const name = $("manualDeckName").value.trim();
    if (!name) return showError("Please enter a deck name.");
    if (state.selectedManualIds.length !== 8) return showError("Please select exactly 8 cards.");
    const ttId = Number($("manualTowerSelect").value || 159000000);
    saveMyDecksToStorage([
      ...state.myDecks,
      { id: Math.random().toString(36).slice(2, 10), name, card_ids: [...state.selectedManualIds], tower_troop_id: ttId },
    ]);
    $("manualDeckName").value = "";
    state.selectedManualIds = [];
    renderManualPicker();
    await runAnalyze(false);
  });

  $("addCoreBtn").addEventListener("click", () => {
    const cid = Number($("coreCardSelect").value);
    if (!cid || state.selectedCoreIds.includes(cid) || state.selectedCoreIds.length >= 3) return;
    state.selectedCoreIds = [...state.selectedCoreIds, cid];
    renderSelectedCoresBar();
    runAnalyze(false);
  });

  $("clearCoreBtn").addEventListener("click", () => {
    if (state.selectedCoreIds.length === 0) return;
    state.selectedCoreIds = [];
    renderSelectedCoresBar();
    runAnalyze(false);
  });
}

(async function init() {
  bindEvents();
  setLoading(true, "Initializing...");
  try {
    await fetchCatalog();
    await runAnalyze(false);
  } catch (err) {
    showError(err.message || String(err));
    setLoading(false);
  }
})();
