/* Fractardom Frontend Controller */

const appState = {
  catalog: null,
  games: [],
  activeGameId: null,
  state: null,
  selectedTargetId: null,
  selectedNewClass: "legionnaire",
  selectedNewCompanions: new Set(["aldric", "orin"]),
  selectedEncounterEnemies: [],
  busy: false,
  dbInspection: null,
  activeDbTab: "characters",
  ollamaModels: [],
  selectedHealTargetId: null,
  highlightedHealItemId: null,
};

const PROVIDER_DEFAULTS = {
  ollama: { model: "llama3.1", baseUrl: "http://localhost:11434" },
  openai: { model: "gpt-4o-mini", baseUrl: "https://api.openai.com/v1" },
  anthropic: { model: "claude-3-5-sonnet-latest", baseUrl: "https://api.anthropic.com/v1" },
  gemini: { model: "gemini-2.5-flash", baseUrl: "https://generativelanguage.googleapis.com/v1beta" },
  offline: { model: "chroniqueur-local", baseUrl: "" },
};

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function formatNarrative(text) {
  const safe = escapeHtml(text || "");
  return safe
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\n\n/g, "</p><p>")
    .replace(/\n/g, "<br>");
}

function fmtMod(n) {
  const num = Number(n || 0);
  return num >= 0 ? `+${num}` : `${num}`;
}

async function api(path, options = {}) {
  const opts = {
    headers: { "Content-Type": "application/json" },
    ...options,
  };
  if (opts.body && typeof opts.body !== "string") {
    opts.body = JSON.stringify(opts.body);
  }
  const resp = await fetch(path, opts);
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.error || `Erreur serveur (${resp.status})`);
  }
  return data;
}

function setLoading(isLoading, message = "Le Maître du Jeu consulte les chroniques...") {
  appState.busy = isLoading;
  $("loading-text").textContent = message;
  $("loading-indicator").classList.toggle("hidden", !isLoading);
  ["btn-send-action", "btn-combat-attack", "btn-combat-defend", "btn-combat-item", "btn-combat-flee"].forEach((id) => {
    const el = $(id);
    if (el) el.disabled = isLoading;
  });
  document.querySelectorAll(".combat-ability-btn").forEach((btn) => {
    btn.disabled = isLoading;
  });
}

function showWarning(msg) {
  const el = $("warning-banner");
  if (!msg) {
    el.classList.add("hidden");
    el.textContent = "";
  } else {
    el.textContent = "⚠️ " + msg;
    el.classList.remove("hidden");
  }
}

function openModal(id) {
  $(id).classList.remove("hidden");
}

function closeModal(id) {
  $(id).classList.add("hidden");
}

// ------------------------------------------------------------------
// Initialization & Catalog
// ------------------------------------------------------------------
async function init() {
  bindStaticEvents();
  try {
    appState.catalog = await api("/api/catalog");
    $("landing-lore").textContent = appState.catalog.intro_en;
    renderNewGameOptions();
    await refreshGamesList();
  } catch (err) {
    alert("Erreur d'initialisation : " + err.message);
  }
}

async function refreshGamesList() {
  const data = await api("/api/games");
  appState.games = data.games || [];
  renderSavedGames($("landing-games-list"));
  renderSavedGames($("modal-games-list"));
}

function renderSavedGames(container) {
  if (!container) return;
  if (!appState.games.length) {
    container.innerHTML = `<p class="muted">Aucune chronique sauvegardée pour l'instant.</p>`;
    return;
  }
  container.innerHTML = appState.games
    .map(
      (g) => `
      <div class="saved-game-item">
        <div>
          <div class="saved-game-title">${escapeHtml(g.title)}</div>
          <div class="saved-game-meta">
            ${escapeHtml(g.player_name)} (${escapeHtml(g.player_class)}) • PV ${escapeHtml(g.player_hp)} • Tour ${g.turn_number} • ${escapeHtml(g.location)}
          </div>
          <div class="saved-game-meta">🗄️ ${escapeHtml(g.db_file)} • 🤖 ${escapeHtml(g.llm_provider)}/${escapeHtml(g.llm_model)}</div>
        </div>
        <div class="btn-group">
          <button type="button" class="btn btn-xs btn-primary" data-load-game="${escapeHtml(g.id)}">Charger</button>
          <button type="button" class="btn btn-xs btn-danger-soft" data-delete-game="${escapeHtml(g.id)}">🗑️</button>
        </div>
      </div>`
    )
    .join("");

  container.querySelectorAll("[data-load-game]").forEach((btn) => {
    btn.addEventListener("click", () => loadGame(btn.dataset.loadGame));
  });
  container.querySelectorAll("[data-delete-game]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Supprimer définitivement cette partie et sa base SQLite ?")) return;
      const gid = btn.dataset.deleteGame;
      await api(`/api/games/${encodeURIComponent(gid)}`, { method: "DELETE" });
      if (appState.activeGameId === gid) {
        appState.activeGameId = null;
        appState.state = null;
        $("game-view").classList.add("hidden");
        $("landing-view").classList.remove("hidden");
        $("db-pill").classList.add("hidden");
        $("llm-pill").classList.add("hidden");
      }
      await refreshGamesList();
    });
  });
}

function renderNewGameOptions() {
  const cat = appState.catalog;
  if (!cat) return;

  // Classes
  const clsEl = $("ng-classes");
  clsEl.innerHTML = cat.classes
    .map(
      (c) => `
      <div class="choice-card ${appState.selectedNewClass === c.key ? "selected" : ""}" data-class-key="${escapeHtml(c.key)}">
        <h4>${c.portrait_icon} ${escapeHtml(c.name)} <span class="muted">(${escapeHtml(c.archetype)})</span></h4>
        <p>${escapeHtml(c.description)}</p>
        <p style="margin-top:4px;color:var(--gold)">PV ${c.max_hp} • ✨ ${escapeHtml(c.ability_name)}</p>
      </div>`
    )
    .join("");
  clsEl.querySelectorAll("[data-class-key]").forEach((card) => {
    card.addEventListener("click", () => {
      appState.selectedNewClass = card.dataset.classKey;
      renderNewGameOptions();
    });
  });

  // Companions
  const compEl = $("ng-companions");
  compEl.innerHTML = cat.companions
    .map(
      (c) => `
      <div class="choice-card ${appState.selectedNewCompanions.has(c.key) ? "selected" : ""}" data-comp-key="${escapeHtml(c.key)}">
        <h4>${c.portrait_icon} ${escapeHtml(c.name)}</h4>
        <p>${escapeHtml(c.char_class)} • PV ${c.max_hp}</p>
        <p style="margin-top:4px">${escapeHtml(c.ability_name)}</p>
      </div>`
    )
    .join("");
  compEl.querySelectorAll("[data-comp-key]").forEach((card) => {
    card.addEventListener("click", () => {
      const k = card.dataset.compKey;
      if (appState.selectedNewCompanions.has(k)) {
        appState.selectedNewCompanions.delete(k);
      } else {
        appState.selectedNewCompanions.add(k);
      }
      renderNewGameOptions();
    });
  });

  // Locations
  const locSel = $("ng-location");
  if (!locSel.options.length) {
    locSel.innerHTML = cat.locations
      .map((l) => `<option value="${escapeHtml(l.key)}">${escapeHtml(l.location_name)} (${escapeHtml(l.region)})</option>`)
      .join("");
  }
}

// ------------------------------------------------------------------
// Load & Render Full Campaign State
// ------------------------------------------------------------------
async function loadGame(gameId) {
  try {
    setLoading(true, "Chargement de la base SQLite...");
    const data = await api(`/api/games/${encodeURIComponent(gameId)}`);
    appState.activeGameId = gameId;
    appState.state = data.state;
    appState.selectedTargetId = null;
    showWarning(null);
    closeModal("modal-campaigns");
    closeModal("modal-new-game");
    $("landing-view").classList.add("hidden");
    $("game-view").classList.remove("hidden");
    renderGame();
  } catch (err) {
    alert("Impossible de charger la partie : " + err.message);
  } finally {
    setLoading(false);
  }
}

function renderGame() {
  const st = appState.state;
  if (!st || !st.meta) return;

  $("active-campaign-subtitle").textContent = `${st.meta.title} • Tour ${st.meta.turn_number}`;
  $("db-pill").textContent = `🗄️ ${st.meta.db_file}`;
  $("db-pill").classList.remove("hidden");
  $("llm-pill").textContent = `🤖 ${st.meta.llm_provider}: ${st.meta.llm_model}`;
  $("llm-pill").classList.remove("hidden");

  renderPlayer(st.player, Boolean(st.combat));
  renderCompanions(st.companions || []);
  renderEnvironment(st.environment || {});
  renderChronicle(st.history || []);
  renderDocks(st);
}

function renderPlayer(p, inCombat) {
  if (!p) return;
  $("player-level-badge").textContent = `Niv. ${p.level}`;
  const hpPct = Math.max(0, Math.min(100, Math.round((p.hp / Math.max(1, p.max_hp)) * 100)));
  const xpNext = [0, 300, 900, 2700, 6500, 14000][p.level] || 14000;
  const xpPct = Math.min(100, Math.round((p.xp / xpNext) * 100));

  const statusHtml = (p.status_effects || [])
    .map((s) => `<span class="status-tag ${s === "inconscient" ? "bad" : ""}">${escapeHtml(s)}</span>`)
    .join("");

  const statsOrder = [
    ["FOR", p.str_stat, p.modifiers?.str],
    ["DEX", p.dex_stat, p.modifiers?.dex],
    ["CON", p.con_stat, p.modifiers?.con],
    ["INT", p.int_stat, p.modifiers?.int],
    ["SAG", p.wis_stat, p.modifiers?.wis],
    ["CHA", p.cha_stat, p.modifiers?.cha],
  ];

  const invHtml = (p.inventory || [])
    .map((it) => {
      const details = [];
      if (it.damage_dice) details.push(`${it.damage_dice} ${it.damage_type}`);
      if (it.armor_base_ac) details.push(`CA base ${it.armor_base_ac}`);
      if (it.ac_bonus) details.push(`+${it.ac_bonus} CA`);
      if (it.heal_dice && !["none", "null"].includes(String(it.heal_dice).toLowerCase())) {
        details.push(`Soin ${it.heal_dice}`);
      }
      if (it.quantity > 1) details.push(`x${it.quantity}`);

      let btn = "";
      if (["weapon", "armor", "shield", "relic"].includes(it.item_type)) {
        btn = `<button type="button" class="btn btn-xs btn-ghost" data-equip-owner="${escapeHtml(p.id)}" data-equip-item="${escapeHtml(it.id)}">${it.equipped ? "Retirer" : "Équiper"}</button>`;
      } else if (it.item_type === "consumable" && !inCombat) {
        btn = `<button type="button" class="btn btn-xs btn-emerald" data-use-owner="${escapeHtml(p.id)}" data-use-item="${escapeHtml(it.id)}">Utiliser</button>`;
      }
      return `
        <div class="inv-item ${it.equipped ? "equipped" : ""}">
          <div class="inv-info">
            <div class="inv-name">${escapeHtml(it.name)} ${it.equipped ? "★" : ""}</div>
            <div class="inv-meta">${escapeHtml(details.join(" • ") || it.item_type)}</div>
          </div>
          ${btn}
        </div>`;
    })
    .join("");

  $("player-card-content").innerHTML = `
    <div class="hero-title">
      <div class="portrait">${p.portrait_icon || "⚔️"}</div>
      <div>
        <div class="hero-name">${escapeHtml(p.name)}</div>
        <div class="hero-sub">${escapeHtml(p.char_class)} • ${escapeHtml(p.race)}</div>
      </div>
    </div>

    <div class="bar-wrap">
      <div class="bar-label"><span>❤️ Points de vie</span><strong>${p.hp} / ${p.max_hp}</strong></div>
      <div class="bar-track"><div class="bar-fill bar-hp" style="width:${hpPct}%"></div></div>
    </div>

    <div class="bar-wrap">
      <div class="bar-label"><span>⭐ Expérience</span><span>${p.xp} / ${xpNext} XP</span></div>
      <div class="bar-track"><div class="bar-fill bar-xp" style="width:${xpPct}%"></div></div>
    </div>

    <div class="vitals-row">
      <div class="vital-chip"><span class="v-label">Armure (CA)</span><span class="v-val">🛡️ ${p.ac}</span></div>
      <div class="vital-chip"><span class="v-label">Maîtrise</span><span class="v-val">+${p.proficiency_bonus}</span></div>
      <div class="vital-chip"><span class="v-label">Or</span><span class="v-val">🪙 ${p.gold}</span></div>
    </div>

    ${statusHtml ? `<div class="status-tags">${statusHtml}</div>` : ""}

    <div class="stats-grid">
      ${statsOrder
        .map(
          ([k, val, mod]) => `
        <div class="stat-box">
          <span class="s-key">${k}</span>
          <span class="s-val">${val}</span>
          <span class="s-mod">${fmtMod(mod)}</span>
        </div>`
        )
        .join("")}
    </div>

    ${(() => {
      const abilities = Array.isArray(p.abilities) && p.abilities.length
        ? p.abilities
        : p.ability_name
        ? [{ level: 1, key: p.ability_key, name: p.ability_name, kind: "active", description: p.ability_description }]
        : [];
      const unlockedHtml = abilities
        .map(
          (a) => `
          <div class="ability-box">
            <div class="ability-head">
              <strong>✨ ${escapeHtml(a.name)}</strong>
              <span class="ability-pill ${a.kind === "active" ? "active" : ""}">Niv. ${a.level} • ${a.kind === "active" ? "Actif" : "Passif"}</span>
            </div>
            <span class="muted">${escapeHtml(a.description)}</span>
          </div>`
        )
        .join("");
      const nextHtml = p.next_feature
        ? `
          <div class="ability-box ability-next">
            <div class="ability-head">
              <span>🔒 ${escapeHtml(p.next_feature.name)}</span>
              <span class="ability-pill">Niv. ${p.next_feature.level}</span>
            </div>
            <span class="muted">${escapeHtml(p.next_feature.description)}</span>
          </div>`
        : "";
      return unlockedHtml || nextHtml
        ? `<div class="inv-section-title">Capacités (${abilities.length})</div>${unlockedHtml}${nextHtml}`
        : "";
    })()}

    <div class="inv-section-title">Inventaire (${(p.inventory || []).length})</div>
    <div class="inv-list">${invHtml || `<div class="muted">Sac vide</div>`}</div>
  `;

  $("player-card-content").querySelectorAll("[data-equip-item]").forEach((btn) => {
    btn.addEventListener("click", () => equipItem(btn.dataset.equipOwner, btn.dataset.equipItem));
  });
  $("player-card-content").querySelectorAll("[data-use-item]").forEach((btn) => {
    btn.addEventListener("click", () => openHealModal({ highlightItemId: btn.dataset.useItem }));
  });
}

function renderCompanions(companions) {
  $("companions-count").textContent = String(companions.length);
  if (!companions.length) {
    $("companions-list").innerHTML = `<p class="muted">Vous voyagez seul sur les routes brisées.</p>`;
    return;
  }

  $("companions-list").innerHTML = companions
    .map((c) => {
      const hpPct = Math.max(0, Math.min(100, Math.round((c.hp / Math.max(1, c.max_hp)) * 100)));
      const invHtml = (c.inventory || [])
        .map(
          (it) =>
            `<li>${escapeHtml(it.name)}${it.quantity > 1 ? ` x${it.quantity}` : ""}${it.equipped ? " ★" : ""} <span class="muted">(${escapeHtml(it.damage_dice || it.heal_dice || it.item_type)})</span></li>`
        )
        .join("");
      const tags = (c.status_effects || [])
        .map((s) => `<span class="status-tag ${s === "inconscient" ? "bad" : ""}">${escapeHtml(s)}</span>`)
        .join("");

      const compAbilities = Array.isArray(c.abilities) && c.abilities.length
        ? c.abilities
        : c.ability_name
        ? [{ level: 1, name: c.ability_name, kind: "active", description: c.ability_description }]
        : [];
      const compAbilitiesHtml = compAbilities
        .map(
          (a) =>
            `<p style="margin:4px 0;color:var(--gold)">✨ <strong>${escapeHtml(a.name)}</strong> <span class="muted">(Niv. ${a.level} • ${a.kind === "active" ? "Actif" : "Passif"})</span> : <span style="color:var(--text-main)">${escapeHtml(a.description)}</span></p>`
        )
        .join("");
      const compNextHtml = c.next_feature
        ? `<p class="muted" style="margin:4px 0;font-size:11px">🔒 Niv. ${c.next_feature.level} — ${escapeHtml(c.next_feature.name)} : ${escapeHtml(c.next_feature.description)}</p>`
        : "";

      return `
        <div class="companion-card ${c.is_alive ? "" : "downed"}">
          <div class="hero-title" style="margin-bottom:6px">
            <div class="portrait" style="width:32px;height:32px;font-size:17px">${c.portrait_icon || "🧭"}</div>
            <div>
              <div class="hero-name" style="font-size:14px">${escapeHtml(c.name)}</div>
              <div class="hero-sub">${escapeHtml(c.char_class)} • Niv. ${c.level || 1} • CA ${c.ac}</div>
            </div>
          </div>
          <div class="bar-wrap">
            <div class="bar-label"><span>❤️ PV</span><strong>${c.hp}/${c.max_hp}</strong></div>
            <div class="bar-track"><div class="bar-fill bar-hp" style="width:${hpPct}%"></div></div>
          </div>
          <div class="bar-wrap" style="margin-bottom:4px">
            <div class="bar-label"><span>🤝 Loyauté</span><span>${c.loyalty}/100</span></div>
            <div class="bar-track" style="height:6px"><div class="bar-fill bar-loyalty" style="width:${c.loyalty}%"></div></div>
          </div>
          ${tags ? `<div class="status-tags">${tags}</div>` : ""}
          <details>
            <summary>Capacités &amp; inventaire (${compAbilities.length} cap., ${(c.inventory || []).length} obj.)</summary>
            <p class="muted" style="margin:6px 0">${escapeHtml(c.personality)}</p>
            ${compAbilitiesHtml}
            ${compNextHtml}
            <ul style="padding-left:16px;margin:6px 0 0">${invHtml}</ul>
          </details>
        </div>`;
    })
    .join("");
}

function renderEnvironment(env) {
  $("env-day-badge").textContent = `Jour ${env.day_number || 1}`;
  const skulls = "💀".repeat(Math.max(1, Math.min(5, Number(env.danger_level || 1))));
  $("environment-content").innerHTML = `
    <div class="env-region">${escapeHtml(env.region || "Fractardom")}</div>
    <div class="env-location">${escapeHtml(env.location_name || "")}</div>
    <div class="env-desc">${escapeHtml(env.location_description || "")}</div>
    <div class="env-grid">
      <div class="env-stat"><span>Météo</span>${escapeHtml(env.weather || "-")}</div>
      <div class="env-stat"><span>Moment</span>${escapeHtml(env.time_of_day || "-")}</div>
      <div class="env-stat" style="grid-column:1/-1"><span>Dangerosité</span>${skulls} (${env.danger_level || 1}/5)</div>
    </div>
  `;

  const quests = env.active_quests || [];
  const exits = env.nearby_exits || [];
  const features = env.notable_features || [];

  $("quests-content").innerHTML = `
    <div class="inv-section-title" style="margin-top:0">Quêtes actives</div>
    <ul class="clickable-list">
      ${quests.length ? quests.map((q) => `<li>📜 ${escapeHtml(q)}</li>`).join("") : `<li class="muted">Aucune quête enregistrée.</li>`}
    </ul>
    <div class="inv-section-title">Issues proches (cliquer pour y aller)</div>
    <ul class="clickable-list interactive" id="exits-list">
      ${exits.length ? exits.map((x) => `<li data-prefill="Je me dirige prudemment vers ${escapeHtml(x)}.">🧭 ${escapeHtml(x)}</li>`).join("") : `<li class="muted">-</li>`}
    </ul>
    <div class="inv-section-title">Éléments notables (cliquer pour inspecter)</div>
    <ul class="clickable-list interactive" id="features-list">
      ${features.length ? features.map((f) => `<li data-prefill="J'examine attentivement : ${escapeHtml(f)}.">🔍 ${escapeHtml(f)}</li>`).join("") : `<li class="muted">-</li>`}
    </ul>
  `;

  $("quests-content").querySelectorAll("[data-prefill]").forEach((li) => {
    li.addEventListener("click", () => {
      const inp = $("player-input");
      if (inp && !appState.state?.combat) {
        inp.value = li.dataset.prefill;
        inp.focus();
      }
    });
  });
}

function renderMechanicsBlock(entry) {
  const mech = entry.mechanical_data || {};
  const events = mech.events || [];
  if (!events.length) {
    return `<div>${formatNarrative(entry.content)}</div>`;
  }
  const rows = events
    .map((ev) => {
      if (ev.event_type === "attack") {
        const cls = ev.hit ? "hit" : "miss";
        const diceInfo = `1d20(${ev.d20})${fmtMod(ev.attack_modifier)}=${ev.attack_total} vs CA ${ev.target_ac}`;
        const dmgInfo = ev.hit
          ? `→ <strong>TOUCHÉ${ev.is_crit ? " CRITIQUE" : ""} ! -${ev.damage} PV</strong> (${ev.damage_type}) [${ev.target_hp_before}→${ev.target_hp_after}/${ev.target_max_hp} PV]`
          : `→ MANQUÉ${ev.is_fumble ? " (ÉCHEC CRITIQUE)" : ""}`;
        return `<div class="mech-event-row ${cls}"><span class="dice-chip">🎲 ${diceInfo}</span>${escapeHtml(ev.attacker_name)} ➔ ${escapeHtml(ev.target_name)} (${escapeHtml(ev.weapon_name)}) ${dmgInfo}</div>`;
      }
      if (ev.event_type === "defend") {
        return `<div class="mech-event-row defend"><span class="dice-chip">🛡️ GARDE</span>${escapeHtml(ev.summary)}</div>`;
      }
      if (ev.event_type === "heal" || ev.event_type === "use_item") {
        return `<div class="mech-event-row heal"><span class="dice-chip">💚 SOIN</span>${escapeHtml(ev.summary)}</div>`;
      }
      return `<div class="mech-event-row">${escapeHtml(ev.summary || "")}</div>`;
    })
    .join("");

  const rewardsHtml = mech.rewards?.summary
    ? `<div class="mech-event-row heal" style="margin-top:6px">🏆 <strong>${escapeHtml(mech.rewards.summary)}</strong></div>`
    : "";

  const levelUpsHtml = (mech.rewards?.level_ups || [])
    .map((lu) => {
      const feats = (lu.unlocked_features || [])
        .map((f) => `✨ <strong>${escapeHtml(f.name)}</strong> (${f.kind === "active" ? "Actif" : "Passif"}) : ${escapeHtml(f.description)}`)
        .join(" • ");
      return `<div class="mech-event-row levelup" style="margin-top:5px">⭐ <strong>${escapeHtml(lu.character_name)} passe au niveau ${lu.new_level}</strong> (+${lu.hp_gain} PV max)${feats ? ` — ${feats}` : ""}</div>`;
    })
    .join("");

  return `<div><strong>${escapeHtml(entry.content.split("\n")[0] || "Résolution des règles de combat")}</strong>${rows}${rewardsHtml}${levelUpsHtml}</div>`;
}

function renderChronicle(history) {
  const feed = $("chronicle-feed");
  feed.innerHTML = history
    .map((h) => {
      const body =
        h.entry_type === "combat_mechanics"
          ? renderMechanicsBlock(h)
          : `<p style="margin:0">${formatNarrative(h.content)}</p>`;
      return `
        <article class="entry entry-${escapeHtml(h.entry_type)}">
          <div class="entry-meta">
            <span>${escapeHtml(h.actor_name || h.entry_type)}</span>
            <span>Tour ${h.turn_number}</span>
          </div>
          ${body}
        </article>`;
    })
    .join("");
  feed.scrollTop = feed.scrollHeight;
}

function renderDocks(st) {
  const mode = st.meta.mode;
  const combat = st.combat;

  $("exploration-dock").classList.toggle("hidden", mode !== "exploration");
  $("combat-dock").classList.toggle("hidden", mode !== "combat" || !combat);
  $("gameover-dock").classList.toggle("hidden", mode !== "gameover");

  if (mode === "exploration") {
    // Suggested actions from latest narration
    let suggestions = [];
    for (let i = st.history.length - 1; i >= 0; i--) {
      const s = st.history[i].mechanical_data?.suggested_actions;
      if (Array.isArray(s) && s.length) {
        suggestions = s;
        break;
      }
    }
    const sugEl = $("suggested-actions");
    sugEl.innerHTML = suggestions
      .map((s) => `<button type="button" class="chip-action" data-quick-act="${escapeHtml(s)}">${escapeHtml(s)}</button>`)
      .join("");
    sugEl.querySelectorAll("[data-quick-act]").forEach((btn) => {
      btn.addEventListener("click", () => submitExplorationAction(btn.dataset.quickAct));
    });
  }

  if (mode === "combat" && combat) {
    $("combat-round-badge").textContent = `Round ${combat.round_number}`;
    const currentActorId = combat.initiative_order?.[combat.current_turn_index]?.id;

    $("initiative-strip").innerHTML = (combat.initiative_order || [])
      .map(
        (c) => `
        <span class="init-chip ${c.role === "enemy" ? "enemy" : ""} ${c.id === currentActorId ? "active-turn" : ""}">
          ${escapeHtml(c.name)} (${c.initiative})
        </span>`
      )
      .join("");

    const enemies = combat.enemies || [];
    const livingEnemies = enemies.filter((e) => e.is_alive && e.hp > 0);
    if (!livingEnemies.some((e) => e.id === appState.selectedTargetId)) {
      appState.selectedTargetId = livingEnemies[0]?.id || null;
    }

    $("enemy-cards").innerHTML = enemies
      .map((e) => {
        const hpPct = Math.max(0, Math.min(100, Math.round((e.hp / Math.max(1, e.max_hp)) * 100)));
        const isSelected = e.id === appState.selectedTargetId && e.is_alive;
        const wpn = (e.inventory || []).find((i) => i.item_type === "weapon")?.name || "Arme";
        return `
          <div class="enemy-card ${isSelected ? "selected" : ""} ${!e.is_alive ? "dead" : ""}" data-enemy-id="${escapeHtml(e.id)}">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px">
              <strong>${e.portrait_icon || "👹"} ${escapeHtml(e.name)}</strong>
              <span class="badge">CA ${e.ac}</span>
            </div>
            <div class="bar-track" style="height:7px;margin-bottom:4px">
              <div class="bar-fill bar-hp" style="width:${hpPct}%"></div>
            </div>
            <div class="muted" style="font-size:11px;display:flex;justify-content:space-between">
              <span>❤️ ${e.hp}/${e.max_hp} PV</span>
              <span>${escapeHtml(wpn)}</span>
            </div>
          </div>`;
      })
      .join("");

    $("enemy-cards").querySelectorAll("[data-enemy-id]").forEach((card) => {
      card.addEventListener("click", () => {
        if (card.classList.contains("dead")) return;
        appState.selectedTargetId = card.dataset.enemyId;
        renderDocks(appState.state);
      });
    });

    // Update combat buttons with player's weapon / unlocked active abilities / consumables
    const p = st.player;
    const eqWpn = (p.inventory || []).find((i) => i.equipped && i.item_type === "weapon");
    const hasExtraAttack = (p.abilities || []).some((a) => a.key === "extra_attack");
    $("btn-combat-attack").textContent = `⚔️ Attaquer${hasExtraAttack ? " x2" : ""} (${eqWpn ? eqWpn.damage_dice : "1d4"})`;

    const activeAbilities = (p.abilities || []).filter((a) => a.kind === "active");
    const abilityList = activeAbilities.length
      ? activeAbilities
      : p.ability_name
      ? [{ key: p.ability_key, name: p.ability_name, description: p.ability_description }]
      : [];
    const abGroup = $("combat-abilities-group");
    abGroup.innerHTML = abilityList
      .map(
        (a) =>
          `<button type="button" class="btn btn-gold combat-ability-btn" data-ability-key="${escapeHtml(a.key)}" title="${escapeHtml(a.description || "")}" ${appState.busy ? "disabled" : ""}>✨ ${escapeHtml(a.name)}</button>`
      )
      .join("");
    abGroup.querySelectorAll(".combat-ability-btn").forEach((btn) => {
      btn.addEventListener("click", () => submitCombatAction("ability", btn.dataset.abilityKey));
    });

    const consumables = (p.inventory || []).filter((i) => i.item_type === "consumable");
    const sel = $("combat-item-select");
    if (consumables.length) {
      sel.innerHTML = consumables
        .map((c) => `<option value="${escapeHtml(c.id)}">${escapeHtml(c.name)} (x${c.quantity})</option>`)
        .join("");
      sel.disabled = false;
      $("btn-combat-item").disabled = appState.busy;
    } else {
      sel.innerHTML = `<option value="">Aucun consommable</option>`;
      sel.disabled = true;
      $("btn-combat-item").disabled = true;
    }
  }
}

// ------------------------------------------------------------------
// Gameplay Actions
// ------------------------------------------------------------------
async function submitExplorationAction(text) {
  const input = (text ?? $("player-input").value).trim();
  if (!input || !appState.activeGameId || appState.busy) return;
  $("player-input").value = "";
  try {
    setLoading(true, "Le Maître du Jeu tisse la suite de votre aventure...");
    const data = await api(`/api/games/${encodeURIComponent(appState.activeGameId)}/action`, {
      method: "POST",
      body: { input },
    });
    appState.state = data.state;
    showWarning(data.warning || null);
    renderGame();
  } catch (err) {
    showWarning(err.message);
  } finally {
    setLoading(false);
  }
}

async function submitCombatAction(actionType, abilityKey = null) {
  if (!appState.activeGameId || appState.busy) return;
  const flavorNote = $("combat-flavor-input").value.trim();
  const payload = {
    action_type: actionType,
    target_id: appState.selectedTargetId,
    flavor_note: flavorNote,
  };
  if (actionType === "ability" && abilityKey) {
    payload.ability_key = abilityKey;
  }
  if (actionType === "use_item") {
    const itemId = $("combat-item-select").value;
    if (!itemId) return;
    payload.item_id = itemId;
    payload.target_id = appState.state?.player?.id;
  }
  $("combat-flavor-input").value = "";
  try {
    setLoading(true, "Lancer des dés (règles fixes) puis narration du combat par le LLM...");
    const data = await api(`/api/games/${encodeURIComponent(appState.activeGameId)}/combat`, {
      method: "POST",
      body: payload,
    });
    appState.state = data.state;
    showWarning(data.warning || null);
    renderGame();
  } catch (err) {
    showWarning(err.message);
  } finally {
    setLoading(false);
  }
}

async function equipItem(ownerId, itemId) {
  if (!appState.activeGameId) return;
  const data = await api(`/api/games/${encodeURIComponent(appState.activeGameId)}/inventory/equip`, {
    method: "POST",
    body: { owner_id: ownerId, item_id: itemId },
  });
  appState.state = data.state;
  renderGame();
}

function getPartyMembers() {
  if (!appState.state) return [];
  const members = [];
  if (appState.state.player) members.push(appState.state.player);
  if (Array.isArray(appState.state.companions)) members.push(...appState.state.companions);
  return members;
}

function setHealFeedback(msg, isError = false) {
  const el = $("heal-feedback");
  if (!el) return;
  if (!msg) {
    el.classList.add("hidden");
    el.textContent = "";
    el.classList.remove("error");
  } else {
    el.textContent = msg;
    el.classList.toggle("error", isError);
    el.classList.remove("hidden");
  }
}

function openHealModal({ targetId = null, highlightItemId = null } = {}) {
  if (!appState.activeGameId || !appState.state || appState.state.combat) return;
  const party = getPartyMembers();
  if (!party.length) return;
  appState.highlightedHealItemId = highlightItemId;
  if (targetId && party.some((m) => m.id === targetId)) {
    appState.selectedHealTargetId = targetId;
  } else {
    const injured = party.filter((m) => m.hp < m.max_hp);
    if (injured.length) {
      injured.sort((a, b) => a.hp / Math.max(1, a.max_hp) - b.hp / Math.max(1, b.max_hp));
      appState.selectedHealTargetId = injured[0].id;
    } else {
      appState.selectedHealTargetId = party[0].id;
    }
  }
  setHealFeedback(null);
  renderHealModal();
  openModal("modal-heal");
}

function renderHealModal() {
  const party = getPartyMembers();
  if (!party.length) return;
  if (!party.some((m) => m.id === appState.selectedHealTargetId)) {
    appState.selectedHealTargetId = party[0].id;
  }
  const selectedTarget = party.find((m) => m.id === appState.selectedHealTargetId) || party[0];

  // 1. Party target cards
  const targetsEl = $("heal-targets");
  targetsEl.innerHTML = party
    .map((m) => {
      const hpPct = Math.max(0, Math.min(100, Math.round((m.hp / Math.max(1, m.max_hp)) * 100)));
      const missing = Math.max(0, m.max_hp - m.hp);
      const isSelected = m.id === selectedTarget.id;
      return `
        <div class="choice-card ${isSelected ? "selected" : ""}" data-heal-target="${escapeHtml(m.id)}">
          <h4>${m.portrait_icon || "⚔️"} ${escapeHtml(m.name)}</h4>
          <div class="bar-track" style="height:7px;margin:5px 0">
            <div class="bar-fill bar-hp" style="width:${hpPct}%"></div>
          </div>
          <p>❤️ <strong>${m.hp}/${m.max_hp} PV</strong> ${missing > 0 ? `<span style="color:#ff9c9c">(-${missing} PV)</span>` : `<span style="color:var(--emerald)">(Pleine santé)</span>`}</p>
        </div>`;
    })
    .join("");
  targetsEl.querySelectorAll("[data-heal-target]").forEach((card) => {
    card.addEventListener("click", () => {
      appState.selectedHealTargetId = card.dataset.healTarget;
      renderHealModal();
    });
  });

  // 2. Unlocked healing abilities across party
  const HEAL_KEYS = new Set(["lay_on_hands", "healing_word", "second_wind"]);
  const abilityRows = [];
  party.forEach((member) => {
    if (!member.is_alive || member.hp <= 0) return;
    (member.abilities || []).forEach((ab) => {
      if (HEAL_KEYS.has(ab.key)) {
        abilityRows.push({ caster: member, ability: ab });
      }
    });
  });

  const abEl = $("heal-abilities-list");
  if (!abilityRows.length) {
    abEl.innerHTML = `<p class="muted" style="margin:0">Aucun membre du groupe ne possède de sort ou capacité de soin.</p>`;
  } else {
    abEl.innerHTML = abilityRows
      .map(({ caster, ability }) => {
        const isSelfOnly = ability.key === "second_wind";
        const effectiveTarget = isSelfOnly ? caster : selectedTarget;
        const alreadyFull = effectiveTarget.hp >= effectiveTarget.max_hp;
        const btnLabel = isSelfOnly
          ? `💚 Lancer sur ${escapeHtml(caster.name)} (soi)`
          : `💚 Lancer sur ${escapeHtml(selectedTarget.name)}`;
        return `
          <div class="heal-action-row">
            <div>
              <strong>✨ ${escapeHtml(ability.name)}</strong>
              <span class="muted"> — par ${escapeHtml(caster.name)}</span>
              <div class="muted" style="font-size:11.5px">${escapeHtml(ability.description)}${isSelfOnly ? " (Lanceur uniquement)" : ""}</div>
            </div>
            <button
              type="button"
              class="btn btn-xs btn-emerald"
              data-cast-caster="${escapeHtml(caster.id)}"
              data-cast-key="${escapeHtml(ability.key)}"
              data-cast-target="${escapeHtml(effectiveTarget.id)}"
              ${alreadyFull || appState.busy ? "disabled" : ""}
              title="${alreadyFull ? "Déjà au maximum de PV" : ""}"
            >${btnLabel}</button>
          </div>`;
      })
      .join("");
    abEl.querySelectorAll("[data-cast-key]").forEach((btn) => {
      btn.addEventListener("click", () =>
        castOutOfCombatHeal(btn.dataset.castCaster, btn.dataset.castKey, btn.dataset.castTarget)
      );
    });
  }

  // 3. Consumables across party inventories
  const itemRows = [];
  party.forEach((member) => {
    (member.inventory || []).forEach((it) => {
      if (it.item_type === "consumable") {
        itemRows.push({ owner: member, item: it });
      }
    });
  });

  const itemsEl = $("heal-items-list");
  if (!itemRows.length) {
    itemsEl.innerHTML = `<p class="muted" style="margin:0">Aucune potion ni consommable disponible dans le groupe.</p>`;
  } else {
    itemsEl.innerHTML = itemRows
      .map(({ owner, item }) => {
        const dice = item.heal_dice || "1d4+2";
        const alreadyFull = selectedTarget.hp >= selectedTarget.max_hp;
        const isHighlighted = item.id === appState.highlightedHealItemId;
        return `
          <div class="heal-action-row ${isHighlighted ? "highlighted" : ""}">
            <div>
              <strong>🧪 ${escapeHtml(item.name)}</strong> ${item.quantity > 1 ? `<span class="badge">x${item.quantity}</span>` : ""}
              <span class="muted"> — sac de ${escapeHtml(owner.name)}</span>
              <div class="muted" style="font-size:11.5px">Soin : ${escapeHtml(dice)}${item.description ? ` • ${escapeHtml(item.description)}` : ""}</div>
            </div>
            <button
              type="button"
              class="btn btn-xs btn-emerald"
              data-heal-owner="${escapeHtml(owner.id)}"
              data-heal-item="${escapeHtml(item.id)}"
              ${alreadyFull || appState.busy ? "disabled" : ""}
              title="${alreadyFull ? "Déjà au maximum de PV" : ""}"
            >🧪 Utiliser sur ${escapeHtml(selectedTarget.name)}</button>
          </div>`;
      })
      .join("");
    itemsEl.querySelectorAll("[data-heal-item]").forEach((btn) => {
      btn.addEventListener("click", () =>
        useItemOutOfCombat(btn.dataset.healOwner, btn.dataset.healItem, selectedTarget.id)
      );
    });
  }
}

async function castOutOfCombatHeal(casterId, abilityKey, targetId) {
  if (!appState.activeGameId || appState.busy) return;
  try {
    setLoading(true, "Incantation du soin...");
    const data = await api(`/api/games/${encodeURIComponent(appState.activeGameId)}/ability`, {
      method: "POST",
      body: { caster_id: casterId, ability_key: abilityKey, target_id: targetId },
    });
    appState.state = data.state;
    renderGame();
    renderHealModal();
    setHealFeedback(`✅ ${data.event?.summary || "Soin appliqué."}`);
  } catch (err) {
    setHealFeedback(`⚠️ ${err.message}`, true);
  } finally {
    setLoading(false);
  }
}

async function useItemOutOfCombat(ownerId, itemId, targetId = null) {
  if (!appState.activeGameId || appState.busy) return;
  try {
    setLoading(true, "Application du consommable...");
    const data = await api(`/api/games/${encodeURIComponent(appState.activeGameId)}/inventory/use`, {
      method: "POST",
      body: { owner_id: ownerId, item_id: itemId, target_id: targetId || ownerId },
    });
    appState.state = data.state;
    renderGame();
    if (!$("modal-heal").classList.contains("hidden")) {
      renderHealModal();
      setHealFeedback(`✅ ${data.event?.summary || "Consommable utilisé."}`);
    }
  } catch (err) {
    if (!$("modal-heal").classList.contains("hidden")) {
      setHealFeedback(`⚠️ ${err.message}`, true);
    } else {
      showWarning(err.message);
    }
  } finally {
    setLoading(false);
  }
}

async function doRest(restType) {
  if (!appState.activeGameId || appState.busy) return;
  try {
    setLoading(true, restType === "long" ? "Campement pour la nuit..." : "Courte halte...");
    const data = await api(`/api/games/${encodeURIComponent(appState.activeGameId)}/rest`, {
      method: "POST",
      body: { rest_type: restType },
    });
    appState.state = data.state;
    renderGame();
  } catch (err) {
    showWarning(err.message);
  } finally {
    setLoading(false);
  }
}

async function startEncounter(enemyKeys) {
  if (!appState.activeGameId || appState.busy) return;
  closeModal("modal-encounter");
  try {
    setLoading(true, "Jet d'initiative et mise en place du combat...");
    const data = await api(`/api/games/${encodeURIComponent(appState.activeGameId)}/encounter`, {
      method: "POST",
      body: { enemies: enemyKeys || [] },
    });
    appState.state = data.state;
    showWarning(data.warning || null);
    renderGame();
  } catch (err) {
    showWarning(err.message);
  } finally {
    setLoading(false);
  }
}

// ------------------------------------------------------------------
// LLM Helpers & DB Inspector
// ------------------------------------------------------------------
function getModelValue(prefix) {
  const sel = $(`${prefix}-model-select`);
  const inp = $(`${prefix}-model`);
  if (sel && !sel.classList.contains("hidden") && sel.value) {
    return sel.value.trim();
  }
  return (inp?.value || "").trim();
}

function syncModelControl(prefix, models) {
  const provider = $(`${prefix}-provider`)?.value;
  const inp = $(`${prefix}-model`);
  const sel = $(`${prefix}-model-select`);
  if (!inp || !sel) return;

  const list = Array.isArray(models) ? models.filter(Boolean) : [];
  const useDropdown = provider === "ollama" && list.length > 0;

  if (useDropdown) {
    const currentVal = (inp.value || sel.value || "").trim();
    sel.innerHTML = list
      .map((m) => `<option value="${escapeHtml(m)}">${escapeHtml(m)}</option>`)
      .join("");
    sel.value = list.includes(currentVal) ? currentVal : list[0];
    inp.value = sel.value;
    sel.classList.remove("hidden");
    inp.classList.add("hidden");
  } else {
    sel.classList.add("hidden");
    inp.classList.remove("hidden");
  }
}

async function fetchOllamaModels(prefix, { silent = false } = {}) {
  const provider = $(`${prefix}-provider`)?.value;
  const baseUrl = $(`${prefix}-base-url`).value.trim() || "http://localhost:11434";
  const statusEl = $(`${prefix}-llm-status`);
  if (provider !== "ollama") {
    syncModelControl(prefix, []);
    return;
  }
  if (!silent && statusEl) {
    statusEl.textContent = "Interrogation d'Ollama...";
  }
  try {
    const data = await api(`/api/llm/ollama-models?base_url=${encodeURIComponent(baseUrl)}`);
    if (data.ok && data.models?.length) {
      appState.ollamaModels = data.models;
      syncModelControl(prefix, data.models);
      if (statusEl) {
        statusEl.textContent = `✅ ${data.models.length} modèle(s) Ollama détecté(s).`;
      }
    } else {
      appState.ollamaModels = [];
      syncModelControl(prefix, []);
      if (!silent && statusEl) {
        statusEl.textContent = `⚠️ ${data.error || "Aucun modèle trouvé sur Ollama."}`;
      }
    }
  } catch (err) {
    appState.ollamaModels = [];
    syncModelControl(prefix, []);
    if (!silent && statusEl) {
      statusEl.textContent = `⚠️ ${err.message}`;
    }
  }
}

async function testLLM(prefix) {
  const statusEl = $(`${prefix}-llm-status`);
  statusEl.textContent = "Test de connexion en cours...";
  const res = await api("/api/llm/test", {
    method: "POST",
    body: {
      provider: $(`${prefix}-provider`).value,
      model: getModelValue(prefix),
      base_url: $(`${prefix}-base-url`).value,
      api_key: $(`${prefix}-api-key`).value,
    },
  });
  if (res.provider === "ollama" && Array.isArray(res.models)) {
    appState.ollamaModels = res.models;
    syncModelControl(prefix, res.models);
  }
  statusEl.textContent = (res.ok ? "✅ " : "❌ ") + res.message;
}

async function openDbInspector() {
  if (!appState.activeGameId) {
    alert("Chargez ou créez d'abord une partie pour inspecter sa base SQLite.");
    return;
  }
  const data = await api(`/api/games/${encodeURIComponent(appState.activeGameId)}/db`);
  appState.dbInspection = data;
  $("db-inspect-meta").textContent = `${data.db_path} (${(data.size_bytes / 1024).toFixed(1)} Ko)`;
  renderDbInspector();
  openModal("modal-db");
}

function renderDbInspector() {
  const data = appState.dbInspection;
  if (!data) return;
  const tableNames = Object.keys(data.tables || {});
  if (!tableNames.includes(appState.activeDbTab)) {
    appState.activeDbTab = tableNames[0];
  }
  $("db-tabs").innerHTML = tableNames
    .map(
      (t) => `
      <button type="button" class="btn btn-xs btn-ghost ${appState.activeDbTab === t ? "active" : ""}" data-db-tab="${escapeHtml(t)}">
        ${escapeHtml(t)} (${data.tables[t].count})
      </button>`
    )
    .join("");
  $("db-tabs").querySelectorAll("[data-db-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      appState.activeDbTab = btn.dataset.dbTab;
      renderDbInspector();
    });
  });

  const rows = data.tables[appState.activeDbTab]?.rows || [];
  if (!rows.length) {
    $("db-table-content").innerHTML = `<p class="muted">Table vide.</p>`;
    return;
  }
  const cols = Object.keys(rows[0]);
  $("db-table-content").innerHTML = `
    <table class="db-table">
      <thead><tr>${cols.map((c) => `<th>${escapeHtml(c)}</th>`).join("")}</tr></thead>
      <tbody>
        ${rows
          .map(
            (r) =>
              `<tr>${cols
                .map((c) => `<td>${escapeHtml(String(r[c] ?? "").slice(0, 260))}</td>`)
                .join("")}</tr>`
          )
          .join("")}
      </tbody>
    </table>`;
}

function openEncounterModal() {
  if (!appState.catalog || !appState.activeGameId) return;
  appState.selectedEncounterEnemies = [];
  renderEncounterPicker();
  openModal("modal-encounter");
}

function renderEncounterPicker() {
  const list = appState.catalog.bestiary || [];
  $("encounter-bestiary").innerHTML = list
    .map((b) => {
      const count = appState.selectedEncounterEnemies.filter((k) => k === b.key).length;
      return `
        <div class="choice-card ${count > 0 ? "selected" : ""}" data-bestiary-key="${escapeHtml(b.key)}">
          <h4>${b.portrait_icon} ${escapeHtml(b.name)} ${count > 0 ? `(x${count})` : ""}</h4>
          <p>Niv. ${b.level} • ❤️ ${b.max_hp} PV • 🛡️ CA ${b.base_ac}</p>
        </div>`;
    })
    .join("");
  $("encounter-bestiary").querySelectorAll("[data-bestiary-key]").forEach((card) => {
    card.addEventListener("click", () => {
      const k = card.dataset.bestiaryKey;
      if (appState.selectedEncounterEnemies.length >= 4) {
        appState.selectedEncounterEnemies.shift();
      }
      appState.selectedEncounterEnemies.push(k);
      renderEncounterPicker();
    });
  });
}

// ------------------------------------------------------------------
// Event Wiring
// ------------------------------------------------------------------
function bindStaticEvents() {
  document.querySelectorAll("[data-close-modal]").forEach((el) => {
    el.addEventListener("click", () => closeModal(el.dataset.closeModal));
  });

  $("intro-lang-en").addEventListener("click", () => {
    if (!appState.catalog) return;
    $("landing-lore").textContent = appState.catalog.intro_en;
    $("intro-lang-en").classList.add("active");
    $("intro-lang-fr").classList.remove("active");
  });
  $("intro-lang-fr").addEventListener("click", () => {
    if (!appState.catalog) return;
    $("landing-lore").textContent = appState.catalog.intro_fr;
    $("intro-lang-fr").classList.add("active");
    $("intro-lang-en").classList.remove("active");
  });

  const openNew = () => {
    openModal("modal-new-game");
    syncModelControl("ng", appState.ollamaModels);
    if ($("ng-provider").value === "ollama") {
      fetchOllamaModels("ng", { silent: true });
    }
  };
  $("btn-new-campaign").addEventListener("click", openNew);
  $("btn-landing-new").addEventListener("click", openNew);
  $("btn-gameover-new").addEventListener("click", openNew);

  $("btn-open-campaigns").addEventListener("click", async () => {
    await refreshGamesList();
    openModal("modal-campaigns");
  });

  $("btn-open-db").addEventListener("click", openDbInspector);

  $("btn-open-llm").addEventListener("click", () => {
    if (!appState.state?.meta) {
      alert("Chargez ou créez d'abord une partie.");
      return;
    }
    const m = appState.state.meta;
    $("set-provider").value = m.llm_provider || "ollama";
    $("set-model").value = m.llm_model || "";
    $("set-base-url").value = m.llm_base_url || "";
    $("set-language").value = m.language || "fr";
    $("set-api-key").value = "";
    $("set-llm-status").textContent = "";
    syncModelControl("set", appState.ollamaModels);
    openModal("modal-llm");
    if ($("set-provider").value === "ollama") {
      fetchOllamaModels("set", { silent: true });
    }
  });

  // Keep hidden text input synced with dropdown selection
  $("ng-model-select").addEventListener("change", (e) => {
    $("ng-model").value = e.target.value;
  });
  $("set-model-select").addEventListener("change", (e) => {
    $("set-model").value = e.target.value;
  });

  // Provider change defaults & Ollama dropdown toggling
  $("ng-provider").addEventListener("change", (e) => {
    const def = PROVIDER_DEFAULTS[e.target.value];
    if (def) {
      $("ng-model").value = def.model;
      $("ng-base-url").value = def.baseUrl;
    }
    if (e.target.value === "ollama") {
      syncModelControl("ng", appState.ollamaModels);
      fetchOllamaModels("ng", { silent: true });
    } else {
      syncModelControl("ng", []);
      $("ng-llm-status").textContent = "";
    }
  });
  $("set-provider").addEventListener("change", (e) => {
    const def = PROVIDER_DEFAULTS[e.target.value];
    if (def) {
      $("set-model").value = def.model;
      $("set-base-url").value = def.baseUrl;
    }
    if (e.target.value === "ollama") {
      syncModelControl("set", appState.ollamaModels);
      fetchOllamaModels("set", { silent: true });
    } else {
      syncModelControl("set", []);
      $("set-llm-status").textContent = "";
    }
  });

  $("ng-base-url").addEventListener("change", () => {
    if ($("ng-provider").value === "ollama") {
      fetchOllamaModels("ng", { silent: true });
    }
  });
  $("set-base-url").addEventListener("change", () => {
    if ($("set-provider").value === "ollama") {
      fetchOllamaModels("set", { silent: true });
    }
  });

  $("btn-ng-fetch-ollama").addEventListener("click", () => fetchOllamaModels("ng"));
  $("btn-ng-test-llm").addEventListener("click", () => testLLM("ng"));
  $("btn-set-fetch-ollama").addEventListener("click", () => fetchOllamaModels("set"));
  $("btn-set-test-llm").addEventListener("click", () => testLLM("set"));

  // Create new campaign
  $("new-game-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const payload = {
        title: $("ng-title").value.trim(),
        player_name: $("ng-player-name").value.trim(),
        class_key: appState.selectedNewClass,
        companion_keys: Array.from(appState.selectedNewCompanions),
        location_key: $("ng-location").value,
        language: $("ng-language").value,
        llm_provider: $("ng-provider").value,
        llm_model: getModelValue("ng"),
        llm_base_url: $("ng-base-url").value.trim(),
        api_key: $("ng-api-key").value.trim(),
      };
      const data = await api("/api/games", { method: "POST", body: payload });
      appState.activeGameId = data.state.meta.id;
      appState.state = data.state;
      closeModal("modal-new-game");
      $("landing-view").classList.add("hidden");
      $("game-view").classList.remove("hidden");
      renderGame();
      await refreshGamesList();
    } catch (err) {
      alert("Erreur de création : " + err.message);
    }
  });

  // Save LLM Settings
  $("llm-settings-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!appState.activeGameId) return;
    const data = await api(`/api/games/${encodeURIComponent(appState.activeGameId)}/settings`, {
      method: "POST",
      body: {
        llm_provider: $("set-provider").value,
        llm_model: getModelValue("set"),
        llm_base_url: $("set-base-url").value.trim(),
        api_key: $("set-api-key").value.trim(),
        language: $("set-language").value,
      },
    });
    appState.state = data.state;
    renderGame();
    closeModal("modal-llm");
  });

  // Exploration form & quick bar
  $("exploration-form").addEventListener("submit", (e) => {
    e.preventDefault();
    submitExplorationAction();
  });
  $("btn-open-heal").addEventListener("click", () => openHealModal());
  $("btn-short-rest").addEventListener("click", () => doRest("short"));
  $("btn-long-rest").addEventListener("click", () => doRest("long"));
  $("btn-trigger-encounter").addEventListener("click", openEncounterModal);
  $("btn-encounter-random").addEventListener("click", () => startEncounter([]));
  $("btn-encounter-start").addEventListener("click", () =>
    startEncounter(appState.selectedEncounterEnemies)
  );

  // Combat buttons
  $("btn-combat-attack").addEventListener("click", () => submitCombatAction("attack"));
  $("btn-combat-defend").addEventListener("click", () => submitCombatAction("defend"));
  $("btn-combat-item").addEventListener("click", () => submitCombatAction("use_item"));
  $("btn-combat-flee").addEventListener("click", () => submitCombatAction("flee"));
}

document.addEventListener("DOMContentLoaded", init);
