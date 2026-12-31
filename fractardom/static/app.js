/* Fractardom Frontend Controller */

const appState = {
  catalog: null,
  games: [],
  activeGameId: null,
  state: null,
  llmStatus: null,
  selectedTargetId: null,
  selectedNewClass: "legionnaire",
  selectedNewCompanions: new Set(["aldric", "orin"]),
  selectedEncounterEnemies: [],
  busy: false,
  dbInspection: null,
  activeDbTab: "characters",
  providerModels: {},
  modelFetchSeq: { ng: 0, set: 0 },
  modelFetchTimers: { ng: null, set: null },
  lastModelFetchKey: { ng: "", set: "" },
  selectedHealTargetId: null,
  highlightedHealItemId: null,
  mapMode: "world",
  mapFogEnabled: true,
  selectedMapItem: null,
  selectedNextSiteKey: null,
};

const PROVIDER_DEFAULTS = {
  ollama: {
    label: "Ollama",
    model: "",
    baseUrl: "http://localhost:11434",
    apiKeyUrl: null,
    apiKeyHint: "",
    apiKeyPlaceholder: "Non requise pour Ollama local",
  },
  gemini: {
    label: "Google Gemini",
    model: "",
    baseUrl: "https://generativelanguage.googleapis.com/v1beta",
    apiKeyUrl: "https://aistudio.google.com/apikey",
    apiKeyHint: "Ouvrir Google AI Studio (clé API gratuite disponible)",
    apiKeyPlaceholder: "Clé API Gemini (ou variable GEMINI_API_KEY)",
  },
  groq: {
    label: "Groq",
    model: "",
    baseUrl: "https://api.groq.com/openai/v1",
    apiKeyUrl: "https://console.groq.com/keys",
    apiKeyHint: "Ouvrir Groq Console (clé API gratuite disponible)",
    apiKeyPlaceholder: "Clé API Groq (ou variable GROQ_API_KEY)",
  },
  openrouter: {
    label: "OpenRouter",
    model: "",
    baseUrl: "https://openrouter.ai/api/v1",
    apiKeyUrl: "https://openrouter.ai/keys",
    apiKeyHint: "Ouvrir OpenRouter (clé API gratuite pour openrouter/free et modèles :free)",
    apiKeyPlaceholder: "Clé API OpenRouter (ou variable OPENROUTER_API_KEY)",
  },
  openai: {
    label: "OpenAI / Compatible",
    model: "",
    baseUrl: "https://api.openai.com/v1",
    apiKeyUrl: "https://openrouter.ai/keys",
    apiKeyHint: "Obtenir une clé API OpenAI / compatible (ou gratuite via OpenRouter)",
    apiKeyPlaceholder: "Clé API (optionnelle en local, ou variable OPENAI_API_KEY)",
  },
  anthropic: {
    label: "Anthropic",
    model: "",
    baseUrl: "https://api.anthropic.com/v1",
    apiKeyUrl: "https://console.anthropic.com/settings/keys",
    apiKeyHint: "Ouvrir la console Anthropic pour créer une clé API",
    apiKeyPlaceholder: "Clé API Anthropic (ou variable ANTHROPIC_API_KEY)",
  },
  offline: {
    label: "Hors-ligne",
    model: "chroniqueur-local",
    baseUrl: "",
    apiKeyUrl: null,
    apiKeyHint: "",
    apiKeyPlaceholder: "Non requise en mode hors-ligne",
  },
};

function resolveProviderApiKeyLink(provider, baseUrl = "") {
  const urlLower = String(baseUrl || "").toLowerCase();
  if (provider === "openai") {
    if (urlLower.includes("groq.com")) {
      return { url: "https://console.groq.com/keys", hint: "Ouvrir Groq Console (clé API gratuite)" };
    }
    if (urlLower.includes("openrouter.ai")) {
      return { url: "https://openrouter.ai/keys", hint: "Ouvrir OpenRouter (clé API gratuite)" };
    }
    if (urlLower.includes("mistral.ai")) {
      return { url: "https://console.mistral.ai/api-keys/", hint: "Ouvrir Mistral Console (plan Experiment gratuit)" };
    }
    if (urlLower.includes("cerebras.ai")) {
      return { url: "https://cloud.cerebras.ai/", hint: "Ouvrir Cerebras Cloud (clé API gratuite)" };
    }
    if (urlLower.includes("openai.com")) {
      return { url: "https://platform.openai.com/api-keys", hint: "Ouvrir OpenAI Platform pour gérer vos clés API" };
    }
  }
  const def = PROVIDER_DEFAULTS[provider];
  if (!def || !def.apiKeyUrl) return null;
  return { url: def.apiKeyUrl, hint: def.apiKeyHint || "Obtenir une clé d'API" };
}

function syncProviderActions(prefix) {
  const provider = $(`${prefix}-provider`)?.value || "ollama";
  const baseUrl = $(`${prefix}-base-url`)?.value || "";
  const fetchBtn = $(`btn-${prefix}-fetch-models`);
  const keyLink = $(`btn-${prefix}-get-api-key`);
  const apiKeyInp = $(`${prefix}-api-key`);

  if (fetchBtn) {
    fetchBtn.classList.toggle("hidden", provider === "offline");
  }
  if (apiKeyInp) {
    const def = PROVIDER_DEFAULTS[provider];
    apiKeyInp.placeholder = def?.apiKeyPlaceholder || "Clé API (optionnelle si variable d'env.)";
  }
  if (keyLink) {
    const info = resolveProviderApiKeyLink(provider, baseUrl);
    if (info && info.url) {
      keyLink.href = info.url;
      keyLink.title = info.hint;
      keyLink.classList.remove("hidden");
    } else {
      keyLink.href = "#";
      keyLink.classList.add("hidden");
    }
  }
}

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
    btn.disabled = isLoading || btn.dataset.exhausted === "1";
  });
}

function showWarning(msg, { showLlmBtn = false } = {}) {
  const el = $("warning-banner");
  if (!msg) {
    el.classList.add("hidden");
    el.innerHTML = "";
  } else {
    const actionHtml = showLlmBtn
      ? ` <button type="button" class="btn btn-xs btn-gold" id="btn-warning-open-llm">🔑 Configurer la clé API</button>`
      : "";
    el.innerHTML = `<span>⚠️ ${escapeHtml(msg)}</span>${actionHtml}`;
    el.classList.remove("hidden");
    const btn = $("btn-warning-open-llm");
    if (btn) {
      btn.addEventListener("click", () => {
        $("btn-open-llm")?.click();
        setTimeout(() => $("set-api-key")?.focus(), 50);
      });
    }
  }
}

function checkLoadedGameLlmStatus(llmStatus) {
  appState.llmStatus = llmStatus || null;
  if (llmStatus && llmStatus.requires_api_key && !llmStatus.has_api_key) {
    const label = PROVIDER_DEFAULTS[llmStatus.provider]?.label || llmStatus.provider;
    showWarning(
      `Clé API ${label} absente sur cet appareil pour cette partie — saisissez-la une fois dans « LLM » (elle sera mémorisée localement hors du .db).`,
      { showLlmBtn: true }
    );
  } else {
    showWarning(null);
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
    checkLoadedGameLlmStatus(data.llm_status);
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
  renderMiniMap(st.map || null);
  renderEnvironment(st.environment || {});
  renderChronicle(st.history || []);
  renderDocks(st);
  if (!$("modal-map").classList.contains("hidden")) {
    renderMapModal();
  }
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
        .map((a) => {
          const hasUses = a.kind === "active" && typeof a.max_uses === "number";
          const rem = hasUses ? Number(a.uses_remaining ?? 0) : null;
          const exhausted = hasUses && rem <= 0;
          const pillText = hasUses
            ? `⚡ ${rem}/${a.max_uses}/jour`
            : `Niv. ${a.level} • ${a.kind === "active" ? "Actif" : "Passif"}`;
          const pillCls = exhausted ? "exhausted" : a.kind === "active" ? "active" : "";
          return `
          <div class="ability-box ${exhausted ? "ability-exhausted" : ""}">
            <div class="ability-head">
              <strong>✨ ${escapeHtml(a.name)}</strong>
              <span class="ability-pill ${pillCls}" title="${hasUses ? "Rechargée après un repos long" : ""}">${pillText}</span>
            </div>
            <span class="muted">${escapeHtml(a.description)}</span>
          </div>`;
        })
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
        .map((a) => {
          const hasUses = a.kind === "active" && typeof a.max_uses === "number";
          const rem = hasUses ? Number(a.uses_remaining ?? 0) : null;
          const exhausted = hasUses && rem <= 0;
          const chargeBadge = hasUses
            ? ` <span class="ability-pill ${exhausted ? "exhausted" : "active"}">⚡ ${rem}/${a.max_uses}/jour</span>`
            : "";
          return `<p style="margin:4px 0;color:var(--gold)">✨ <strong>${escapeHtml(a.name)}</strong>${chargeBadge} <span class="muted">(Niv. ${a.level} • ${a.kind === "active" ? "Actif" : "Passif"})</span> : <span style="color:var(--text-main)">${escapeHtml(a.description)}</span></p>`;
        })
        .join("");
      const activeCompCharges = compAbilities
        .filter((a) => a.kind === "active" && typeof a.max_uses === "number")
        .map((a) => {
          const rem = Number(a.uses_remaining ?? 0);
          return `<span class="ability-pill ${rem <= 0 ? "exhausted" : "active"}" title="Rechargée après un repos long">⚡ ${escapeHtml(a.name)} ${rem}/${a.max_uses}</span>`;
        })
        .join(" ");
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
          ${activeCompCharges ? `<div class="status-tags" style="margin-top:4px">${activeCompCharges}</div>` : ""}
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
  const missionState = appState.state?.mission || null;
  const curMission = missionState?.current || null;
  const completedMissions = missionState?.completed || [];

  let missionCardHtml = "";
  if (curMission) {
    const q = curMission.quest || {};
    if (curMission.status === "exploring") {
      missionCardHtml = `
        <div class="mission-sidebar-card">
          <div class="mission-sidebar-title">🧭 Exploration du site</div>
          <div class="muted" style="font-size:12px">Explorez <strong>${escapeHtml(curMission.site_name)}</strong> — une quête vous sera proposée au fil de vos pas.</div>
        </div>`;
    } else if (curMission.status === "quest_proposed") {
      missionCardHtml = `
        <div class="mission-sidebar-card proposed">
          <div class="mission-sidebar-title">${escapeHtml(q.icon || "📜")} Quête proposée</div>
          <div style="font-size:12.5px;font-weight:600;color:#f4ebd8">${escapeHtml(q.title || "")}</div>
          <div class="muted" style="font-size:11.5px;margin-top:2px">Acceptez ou refusez cette quête dans le bandeau d'action.</div>
        </div>`;
    } else if (curMission.status === "quest_active") {
      missionCardHtml = `
        <div class="mission-sidebar-card active">
          <div class="mission-sidebar-title">🎯 Objectif de mission</div>
          <div style="font-size:12.5px;font-weight:700;color:var(--gold)">${escapeHtml(q.icon || "📜")} ${escapeHtml(q.title || "")}</div>
          <div style="font-size:12px;margin-top:3px">${escapeHtml(q.objective || "")}</div>
          <div class="muted" style="font-size:11px;margin-top:4px">Continuez l'exploration pour obtenir une opportunité de compléter la quête.</div>
        </div>`;
    } else if (curMission.status === "opportunity_ready") {
      missionCardHtml = `
        <div class="mission-sidebar-card ready">
          <div class="mission-sidebar-title">✨ Opportunité prête !</div>
          <div style="font-size:12.5px;font-weight:700;color:#8ee5b8">${escapeHtml(q.icon || "🏆")} ${escapeHtml(q.title || "")}</div>
          <div style="font-size:12px;margin-top:3px">${escapeHtml(q.objective || "")}</div>
        </div>`;
    } else if (curMission.status === "completed") {
      missionCardHtml = `
        <div class="mission-sidebar-card ready">
          <div class="mission-sidebar-title">🏆 Site accompli</div>
          <div style="font-size:12px">${escapeHtml(curMission.completion_summary || "Mission terminée !")}</div>
        </div>`;
    }
  }

  const completedHtml = completedMissions.length
    ? `
      <div class="inv-section-title">Missions accomplies (${completedMissions.length})</div>
      <ul class="clickable-list">
        ${completedMissions
          .slice(0, 5)
          .map((m) => `<li>🏆 <strong>${escapeHtml(m.quest?.title || m.site_name)}</strong> <span class="muted">(${escapeHtml(m.site_name)})</span></li>`)
          .join("")}
      </ul>`
    : "";

  $("quests-content").innerHTML = `
    ${missionCardHtml}
    ${
      quests.length && (!curMission || !["quest_active", "opportunity_ready"].includes(curMission.status))
        ? `<div class="inv-section-title">Quêtes actives</div>
           <ul class="clickable-list">${quests.map((q) => `<li>📜 ${escapeHtml(q)}</li>`).join("")}</ul>`
        : ""
    }
    ${completedHtml}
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

function renderMissionBanner(st) {
  const banner = $("mission-banner");
  if (!banner) return;
  const mode = st.meta?.mode;
  const mission = st.mission?.current;
  if (mode !== "exploration" || st.combat || !mission) {
    banner.classList.add("hidden");
    banner.innerHTML = "";
    return;
  }

  const q = mission.quest || {};
  if (mission.status === "quest_proposed" && q.title) {
    const rewardBits = [`⭐ +${q.reward_xp || 180} XP`, `🪙 +${q.reward_gold || 45} po`];
    if (q.reward_item?.name) rewardBits.push(`🏺 ${q.reward_item.name}`);
    banner.className = "mission-banner proposed";
    banner.innerHTML = `
      <div class="mission-banner-head">
        <div>
          <span class="mission-tag">PROPOSITION DE QUÊTE</span>
          <h4>${escapeHtml(q.icon || "📜")} ${escapeHtml(q.title)}</h4>
        </div>
        <span class="muted" style="font-size:11.5px">${escapeHtml(q.giver || "")}</span>
      </div>
      <p class="mission-banner-desc">${escapeHtml(q.proposal_hook || "")}</p>
      <div class="mission-banner-obj">🎯 <strong>Objectif :</strong> ${escapeHtml(q.objective || "")}</div>
      <div class="mission-banner-foot">
        <span class="mission-rewards">${escapeHtml(rewardBits.join(" • "))}</span>
        <div class="btn-group">
          <button type="button" class="btn btn-xs btn-emerald" id="btn-quest-accept" ${appState.busy ? "disabled" : ""}>✅ Accepter la quête</button>
          <button type="button" class="btn btn-xs btn-ghost" id="btn-quest-refuse" ${appState.busy ? "disabled" : ""}>❌ Refuser</button>
        </div>
      </div>`;
    $("btn-quest-accept").addEventListener("click", () => respondToQuest(true));
    $("btn-quest-refuse").addEventListener("click", () => respondToQuest(false));
    return;
  }

  if (mission.status === "opportunity_ready" && q.title) {
    const trial = q.trial || {};
    const ttype = trial.type || "boss_combat";
    const badge = trial.badge || "✨ ÉPREUVE FINALE";
    const trialTitle = trial.title ? ` — ${trial.title}` : "";
    const promptHtml = trial.prompt
      ? `<div class="trial-prompt-box">${formatNarrative(trial.prompt)}</div>`
      : "";

    let actionsHtml = "";
    if (ttype === "boss_combat") {
      const preview = trial.enemies_preview
        ? `<div class="trial-preview">⚔️ <strong>Adversaires :</strong> ${escapeHtml(trial.enemies_preview)}</div>`
        : "";
      actionsHtml = `
        ${preview}
        <div class="mission-banner-foot">
          <span class="muted" style="font-size:12px">🎯 ${escapeHtml(q.objective || "")}</span>
          <div class="btn-group">
            <button type="button" class="btn btn-xs btn-danger" data-trial-approach="trial" ${appState.busy ? "disabled" : ""}>⚔️ Relever le combat de boss</button>
            <button type="button" class="btn btn-xs btn-ghost" data-trial-approach="defer" ${appState.busy ? "disabled" : ""}>⏳ Différer</button>
          </div>
        </div>`;
    } else if (ttype === "riddle") {
      const choicesHtml = (trial.choices || [])
        .map(
          (ch) =>
            `<button type="button" class="btn btn-xs btn-gold" data-trial-approach="trial" data-trial-choice="${escapeHtml(ch.key)}" ${appState.busy ? "disabled" : ""}>🧩 ${escapeHtml(ch.label)}</button>`
        )
        .join("");
      actionsHtml = `
        <div class="trial-choices-row">${choicesHtml}</div>
        <div class="mission-banner-foot">
          <span class="muted" style="font-size:11.5px">⚠️ Une mauvaise réponse déclenche le piège et réveille les gardiens d'élite.</span>
          <div class="btn-group">
            <button type="button" class="btn btn-xs btn-danger-soft" data-trial-approach="fight" ${appState.busy ? "disabled" : ""}>⚔️ Forcer par les armes</button>
            <button type="button" class="btn btn-xs btn-ghost" data-trial-approach="defer" ${appState.busy ? "disabled" : ""}>⏳ Différer</button>
          </div>
        </div>`;
    } else if (ttype === "dilemma") {
      const cardsHtml = (trial.choices || [])
        .map(
          (ch) => `
            <button type="button" class="trial-dilemma-btn" data-trial-approach="trial" data-trial-choice="${escapeHtml(ch.key)}" ${appState.busy ? "disabled" : ""}>
              <strong>${escapeHtml(ch.label)}</strong>
              <span>${escapeHtml(ch.hint || "")}</span>
            </button>`
        )
        .join("");
      actionsHtml = `
        <div class="trial-dilemma-grid">${cardsHtml}</div>
        <div class="mission-banner-foot">
          <span class="muted" style="font-size:11.5px">🎯 ${escapeHtml(q.objective || "")}</span>
          <button type="button" class="btn btn-xs btn-ghost" data-trial-approach="defer" ${appState.busy ? "disabled" : ""}>⏳ Différer</button>
        </div>`;
    } else {
      // gauntlet
      const optsHtml = (trial.options || [])
        .map(
          (opt) =>
            `<button type="button" class="btn btn-xs btn-primary" data-trial-approach="trial" data-trial-choice="${escapeHtml(opt.key)}" ${appState.busy ? "disabled" : ""}>${escapeHtml(opt.label)} (${String(opt.stat || "wis").toUpperCase()} DD ${Number(opt.dc || 13)})</button>`
        )
        .join("");
      actionsHtml = `
        <div class="trial-choices-row">${optsHtml}</div>
        <div class="mission-banner-foot">
          <span class="muted" style="font-size:11.5px">⚠️ Un échec déclenche un piège et le combat contre les gardiens d'élite.</span>
          <div class="btn-group">
            <button type="button" class="btn btn-xs btn-danger-soft" data-trial-approach="fight" ${appState.busy ? "disabled" : ""}>⚔️ Combattre les gardiens</button>
            <button type="button" class="btn btn-xs btn-ghost" data-trial-approach="defer" ${appState.busy ? "disabled" : ""}>⏳ Différer</button>
          </div>
        </div>`;
    }

    banner.className = "mission-banner opportunity";
    banner.innerHTML = `
      <div class="mission-banner-head">
        <div>
          <span class="mission-tag opportunity">${escapeHtml(badge)}</span>
          <h4>${escapeHtml(q.icon || "🏆")} ${escapeHtml(q.title)}${escapeHtml(trialTitle)}</h4>
        </div>
      </div>
      <p class="mission-banner-desc">${escapeHtml(q.opportunity_hook || "")}</p>
      ${promptHtml}
      ${actionsHtml}`;

    banner.querySelectorAll("[data-trial-approach]").forEach((btn) => {
      btn.addEventListener("click", () =>
        attemptMissionCompletion(btn.dataset.trialApproach, btn.dataset.trialChoice || "")
      );
    });
    return;
  }

  banner.classList.add("hidden");
  banner.innerHTML = "";
}

function renderDocks(st) {
  const mode = st.meta.mode;
  const combat = st.combat;

  $("exploration-dock").classList.toggle("hidden", mode !== "exploration");
  $("combat-dock").classList.toggle("hidden", mode !== "combat" || !combat);
  $("mission-complete-dock").classList.toggle("hidden", mode !== "mission_complete");
  $("gameover-dock").classList.toggle("hidden", mode !== "gameover");
  renderMissionBanner(st);

  if (mode === "mission_complete") {
    const cur = st.mission?.current || {};
    const q = cur.quest || {};
    $("mission-complete-title").textContent = `🏆 Mission accomplie — ${q.title || cur.site_name || "Site conquis"}`;
    $("mission-complete-summary").textContent =
      cur.completion_summary || "Vous avez mené à bien l'objectif de ce site. Choisissez votre prochaine destination !";
  }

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
      .map((a) => {
        const hasUses = typeof a.max_uses === "number";
        const rem = hasUses ? Number(a.uses_remaining ?? 0) : null;
        const exhausted = hasUses && rem <= 0;
        const chargeSuffix = hasUses ? ` (${rem}/${a.max_uses})` : "";
        const tip = exhausted
          ? "Épuisée pour aujourd'hui — prenez un repos long pour la récupérer"
          : `${a.description || ""}${hasUses ? ` (${rem}/${a.max_uses} utilisation(s) restante(s) aujourd'hui)` : ""}`;
        return `<button type="button" class="btn ${exhausted ? "btn-ghost" : "btn-gold"} combat-ability-btn" data-ability-key="${escapeHtml(a.key)}" data-exhausted="${exhausted ? "1" : "0"}" title="${escapeHtml(tip)}" ${appState.busy || exhausted ? "disabled" : ""}>✨ ${escapeHtml(a.name)}${chargeSuffix}</button>`;
      })
      .join("");
    abGroup.querySelectorAll(".combat-ability-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (btn.dataset.exhausted === "1") return;
        submitCombatAction("ability", btn.dataset.abilityKey);
      });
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
        const hasUses = typeof ability.max_uses === "number";
        const rem = hasUses ? Number(ability.uses_remaining ?? 0) : 1;
        const exhausted = hasUses && rem <= 0;
        const chargeBadge = hasUses
          ? ` <span class="ability-pill ${exhausted ? "exhausted" : "active"}">⚡ ${rem}/${ability.max_uses}/jour</span>`
          : "";
        const btnLabel = exhausted
          ? "Épuisée (repos long)"
          : isSelfOnly
          ? `💚 Lancer sur ${escapeHtml(caster.name)} (soi)`
          : `💚 Lancer sur ${escapeHtml(selectedTarget.name)}`;
        const tip = exhausted
          ? "Plus d'utilisation disponible aujourd'hui — prenez un repos long"
          : alreadyFull
          ? "Déjà au maximum de PV"
          : "";
        return `
          <div class="heal-action-row">
            <div>
              <strong>✨ ${escapeHtml(ability.name)}</strong>${chargeBadge}
              <span class="muted"> — par ${escapeHtml(caster.name)}</span>
              <div class="muted" style="font-size:11.5px">${escapeHtml(ability.description)}${isSelfOnly ? " (Lanceur uniquement)" : ""}</div>
            </div>
            <button
              type="button"
              class="btn btn-xs ${exhausted ? "btn-ghost" : "btn-emerald"}"
              data-cast-caster="${escapeHtml(caster.id)}"
              data-cast-key="${escapeHtml(ability.key)}"
              data-cast-target="${escapeHtml(effectiveTarget.id)}"
              ${alreadyFull || exhausted || appState.busy ? "disabled" : ""}
              title="${escapeHtml(tip)}"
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

async function respondToQuest(accept) {
  if (!appState.activeGameId || appState.busy) return;
  try {
    setLoading(true, accept ? "Acceptation de la quête..." : "Refus de la quête...");
    const data = await api(`/api/games/${encodeURIComponent(appState.activeGameId)}/mission/respond`, {
      method: "POST",
      body: { accept: Boolean(accept) },
    });
    appState.state = data.state;
    showWarning(null);
    renderGame();
  } catch (err) {
    showWarning(err.message);
  } finally {
    setLoading(false);
  }
}

async function attemptMissionCompletion(approach = "trial", choiceKey = "") {
  if (!appState.activeGameId || appState.busy) return;
  try {
    const msg =
      approach === "fight"
        ? "Engagement contre les gardiens de l'épreuve finale..."
        : approach === "defer"
        ? "Report de l'épreuve..."
        : "Résolution de l'épreuve finale de la mission...";
    setLoading(true, msg);
    const data = await api(`/api/games/${encodeURIComponent(appState.activeGameId)}/mission/complete`, {
      method: "POST",
      body: { approach, choice_key: choiceKey },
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

function openNextSiteModal() {
  const sites = appState.state?.mission?.available_sites || [];
  if (!sites.length) return;
  const preferred = sites.find((s) => !s.completed && !s.is_current) || sites.find((s) => !s.is_current) || sites[0];
  appState.selectedNextSiteKey = preferred?.key || null;
  renderNextSiteGrid();
  openModal("modal-next-site");
}

function renderNextSiteGrid() {
  const sites = appState.state?.mission?.available_sites || [];
  const grid = $("next-site-grid");
  if (!grid) return;
  grid.innerHTML = sites
    .map((s) => {
      const selected = s.key === appState.selectedNextSiteKey;
      const skulls = "💀".repeat(Math.max(1, Math.min(5, Number(s.danger_level || 2))));
      const statusTag = s.completed
        ? `<span class="badge" style="color:var(--emerald);border-color:rgba(63,166,116,0.5)">✅ Accompli</span>`
        : s.is_current
        ? `<span class="badge">📍 Actuel</span>`
        : "";
      return `
        <div class="choice-card ${selected ? "selected" : ""}" data-site-key="${escapeHtml(s.key)}">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:3px">
            <h4 style="margin:0">${s.icon || "🏚️"} ${escapeHtml(s.location_name)}</h4>
            ${statusTag}
          </div>
          <p style="color:var(--gold);margin-bottom:3px">${escapeHtml(s.region)} • Danger ${skulls}</p>
          <p>${escapeHtml(s.description)}</p>
        </div>`;
    })
    .join("");
  grid.querySelectorAll("[data-site-key]").forEach((card) => {
    card.addEventListener("click", () => {
      appState.selectedNextSiteKey = card.dataset.siteKey;
      renderNextSiteGrid();
    });
  });
}

async function confirmNextSiteExpedition() {
  if (!appState.activeGameId || !appState.selectedNextSiteKey || appState.busy) return;
  closeModal("modal-next-site");
  try {
    setLoading(true, "Départ en expédition vers le nouveau site...");
    const data = await api(`/api/games/${encodeURIComponent(appState.activeGameId)}/mission/depart`, {
      method: "POST",
      body: { site_key: appState.selectedNextSiteKey },
    });
    appState.state = data.state;
    showWarning(null);
    renderGame();
    await refreshGamesList();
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
  if (sel && !sel.classList.contains("hidden") && !sel.disabled && sel.value) {
    return sel.value.trim();
  }
  if (inp && !inp.classList.contains("hidden")) {
    return (inp.value || "").trim();
  }
  return "";
}

function syncModelControl(prefix, models, options = {}) {
  const { loading = false, requiresApiKey = false, keepExistingInput = false } = options;
  const provider = $(`${prefix}-provider`)?.value || "ollama";
  const inp = $(`${prefix}-model`);
  const sel = $(`${prefix}-model-select`);
  if (!inp || !sel) return;

  if (provider === "offline") {
    sel.disabled = false;
    sel.classList.add("hidden");
    inp.value = "chroniqueur-local";
    inp.classList.remove("hidden");
    return;
  }

  if (loading) {
    sel.innerHTML = `<option value="">⏳ Chargement des modèles...</option>`;
    sel.disabled = true;
    sel.classList.remove("hidden");
    inp.classList.add("hidden");
    return;
  }

  const list = Array.isArray(models) ? models.filter(Boolean) : [];
  if (list.length > 0) {
    const currentVal = (inp.value || (!sel.disabled ? sel.value : "") || "").trim();
    sel.innerHTML = list
      .map((m) => {
        const label = m === "openrouter/free" ? "openrouter/free (routeur gratuit auto)" : m;
        return `<option value="${escapeHtml(m)}">${escapeHtml(label)}</option>`;
      })
      .join("");
    sel.disabled = false;
    sel.value = list.includes(currentVal) ? currentVal : list[0];
    inp.value = sel.value;
    sel.classList.remove("hidden");
    inp.classList.add("hidden");
    return;
  }

  if (requiresApiKey && !keepExistingInput) {
    sel.innerHTML = `<option value="">🔑 Clé API requise pour lister les modèles</option>`;
    sel.disabled = true;
    sel.classList.remove("hidden");
    inp.value = "";
    inp.classList.add("hidden");
    return;
  }

  sel.disabled = false;
  sel.classList.add("hidden");
  inp.placeholder = requiresApiKey
    ? "Saisissez votre clé API pour charger la liste..."
    : "Nom du modèle (saisie manuelle)";
  inp.classList.remove("hidden");
}

function formatKeySourceHint(keySource) {
  if (keySource === "saved") return " (clé mémorisée localement)";
  if (keySource === "env") return " (clé détectée via variable d'env.)";
  if (keySource === "session") return " (clé de session active)";
  return "";
}

async function fetchProviderModels(prefix, { silent = false, preserveExistingOnKeyRequired = false, force = false } = {}) {
  const provider = $(`${prefix}-provider`)?.value || "ollama";
  const baseUrl = ($(`${prefix}-base-url`)?.value || "").trim();
  const apiKey = ($(`${prefix}-api-key`)?.value || "").trim();
  const statusEl = $(`${prefix}-llm-status`);
  const providerLabel = PROVIDER_DEFAULTS[provider]?.label || provider;

  if (appState.modelFetchTimers[prefix]) {
    clearTimeout(appState.modelFetchTimers[prefix]);
    appState.modelFetchTimers[prefix] = null;
  }

  if (provider === "offline") {
    appState.lastModelFetchKey[prefix] = `offline||`;
    syncModelControl(prefix, ["chroniqueur-local"]);
    if (statusEl) statusEl.textContent = "";
    return;
  }

  const fetchKey = `${provider}|${baseUrl}|${apiKey}`;
  if (!force && appState.lastModelFetchKey[prefix] === fetchKey && (appState.providerModels[provider]?.length || 0) > 0) {
    syncModelControl(prefix, appState.providerModels[provider]);
    return;
  }

  const seq = (appState.modelFetchSeq[prefix] = (appState.modelFetchSeq[prefix] || 0) + 1);
  const existingModel = ($(`${prefix}-model`)?.value || "").trim();
  syncModelControl(prefix, [], { loading: true });
  if (statusEl && !silent) {
    statusEl.textContent = `⏳ Chargement des modèles ${providerLabel}...`;
  }

  try {
    const data = await api("/api/llm/models", {
      method: "POST",
      body: { provider, base_url: baseUrl, api_key: apiKey },
    });
    // Ignore stale responses if the user switched provider or triggered a newer fetch
    if (seq !== appState.modelFetchSeq[prefix] || $(`${prefix}-provider`)?.value !== provider) {
      return;
    }

    appState.lastModelFetchKey[prefix] = fetchKey;

    if (data.ok && Array.isArray(data.models) && data.models.length > 0) {
      appState.providerModels[provider] = data.models;
      syncModelControl(prefix, data.models);
      const apiKeyEl = $(`${prefix}-api-key`);
      if (apiKeyEl && !apiKeyEl.value.trim() && (data.key_source === "saved" || data.key_source === "env")) {
        apiKeyEl.placeholder = "•••••••• (clé mémorisée — laissez vide pour conserver)";
      }
      const selectedModel = getModelValue(prefix);
      const replacedHint =
        existingModel && !data.models.includes(existingModel) && selectedModel
          ? ` — modèle précédent introuvable, sélectionné : ${selectedModel}`
          : "";
      if (statusEl) {
        statusEl.textContent = `✅ ${data.models.length} modèle(s) ${providerLabel} disponible(s)${formatKeySourceHint(data.key_source)}${replacedHint}.`;
      }
    } else if (data.requires_api_key) {
      appState.providerModels[provider] = [];
      syncModelControl(prefix, [], {
        requiresApiKey: true,
        keepExistingInput: Boolean(preserveExistingOnKeyRequired && existingModel),
      });
      if (statusEl) {
        statusEl.textContent = `🔑 ${data.error || `Saisissez votre clé API ${providerLabel} pour charger les modèles.`}`;
      }
    } else {
      appState.providerModels[provider] = [];
      syncModelControl(prefix, [], { requiresApiKey: false });
      if (statusEl) {
        statusEl.textContent = `⚠️ ${data.error || `Aucun modèle trouvé pour ${providerLabel}.`}`;
      }
    }
  } catch (err) {
    if (seq !== appState.modelFetchSeq[prefix] || $(`${prefix}-provider`)?.value !== provider) {
      return;
    }
    appState.providerModels[provider] = [];
    syncModelControl(prefix, [], { requiresApiKey: false });
    if (statusEl) {
      statusEl.textContent = `⚠️ ${err.message}`;
    }
  }
}

function scheduleProviderModelsFetch(prefix, delayMs = 450) {
  if (appState.modelFetchTimers[prefix]) {
    clearTimeout(appState.modelFetchTimers[prefix]);
  }
  const provider = $(`${prefix}-provider`)?.value || "ollama";
  if (provider === "offline" || provider === "ollama") return;
  appState.modelFetchTimers[prefix] = setTimeout(() => {
    appState.modelFetchTimers[prefix] = null;
    fetchProviderModels(prefix, { silent: false, force: true });
  }, delayMs);
}

async function testLLM(prefix) {
  const statusEl = $(`${prefix}-llm-status`);
  statusEl.textContent = "Test de connexion en cours...";
  const provider = $(`${prefix}-provider`).value;
  try {
    const res = await api("/api/llm/test", {
      method: "POST",
      body: {
        provider,
        model: getModelValue(prefix),
        base_url: $(`${prefix}-base-url`).value,
        api_key: $(`${prefix}-api-key`).value,
      },
    });
    if (Array.isArray(res.models) && res.models.length) {
      appState.providerModels[res.provider] = res.models;
      if (res.model) {
        $(`${prefix}-model`).value = res.model;
      }
      syncModelControl(prefix, res.models);
    }
    statusEl.textContent = (res.ok ? "✅ " : "❌ ") + res.message;
  } catch (err) {
    statusEl.textContent = "❌ " + err.message;
  }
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

// ------------------------------------------------------------------
// Interactive Cartographer (World Parchment Map + Local Dungeon Graph)
// ------------------------------------------------------------------
function buildWorldMapSvg(mapState, { interactive = false, fogEnabled = true, maskPrefix = "wm" } = {}) {
  const W = 1600;
  const H = 900;
  const nodes = mapState?.nodes || [];
  const edges = mapState?.edges || [];
  const landmarks = mapState?.landmarks || [];
  const currentId = mapState?.current_node_id || "";
  const imgUrl = mapState?.world_image || "/assets/fractardom_world_map.jpg";
  const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));

  const visitedNodes = nodes.filter((n) => n.discovered);
  const currentNode = byId[currentId] || visitedNodes[visitedNodes.length - 1] || null;

  // Fog of war radial cutouts over every discovered landmark and visited node
  const cutouts = [];
  landmarks
    .filter((lm) => lm.discovered)
    .forEach((lm) => {
      cutouts.push(
        `<circle cx="${(lm.world_x / 100) * W}" cy="${(lm.world_y / 100) * H}" r="260" fill="url(#${maskPrefix}-hole)" />`
      );
    });
  visitedNodes.forEach((n) => {
    cutouts.push(
      `<circle cx="${(n.world_x / 100) * W}" cy="${(n.world_y / 100) * H}" r="215" fill="url(#${maskPrefix}-hole)" />`
    );
  });

  // Dotted travel paths between discovered nodes that span different points
  const edgeLines = edges
    .filter((e) => e.discovered && byId[e.from_id]?.discovered && byId[e.to_id]?.discovered)
    .map((e) => {
      const a = byId[e.from_id];
      const b = byId[e.to_id];
      const x1 = (a.world_x / 100) * W;
      const y1 = (a.world_y / 100) * H;
      const x2 = (b.world_x / 100) * W;
      const y2 = (b.world_y / 100) * H;
      return `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#e7c36b" stroke-width="${interactive ? 3.5 : 5}" stroke-dasharray="10 8" stroke-opacity="0.8" stroke-linecap="round" />`;
    })
    .join("");

  // Kingdom landmarks
  const landmarkPins = landmarks
    .map((lm) => {
      const cx = (lm.world_x / 100) * W;
      const cy = (lm.world_y / 100) * H;
      const revealed = lm.discovered || !fogEnabled;
      const labelText = revealed ? lm.name : "Terres inexplorées";
      const pillW = Math.min(310, Math.max(135, labelText.length * 10 + 34));
      const labelSvg = interactive
        ? `
          <rect x="${cx - pillW / 2}" y="${cy + 24}" width="${pillW}" height="30" rx="7"
            fill="${revealed ? "rgba(15, 16, 22, 0.88)" : "rgba(12, 13, 18, 0.72)"}"
            stroke="${revealed ? "#d4aa52" : "#444a62"}" stroke-width="1.5" />
          <text x="${cx}" y="${cy + 44}" text-anchor="middle" fill="${revealed ? "#f3e5c0" : "#8b90a3"}"
            font-size="16" font-family="Georgia, serif" font-weight="700">${escapeHtml(labelText)}</text>`
        : "";
      return `
        <g class="${interactive ? "map-node-pin" : ""}" data-map-kind="landmark" data-map-id="${escapeHtml(lm.id)}">
          <circle cx="${cx}" cy="${cy}" r="${interactive ? 21 : 28}"
            fill="${revealed ? "#1c1914" : "#11131b"}"
            stroke="${revealed ? "#d4aa52" : "#555c78"}" stroke-width="${interactive ? 3 : 4}" />
          <text x="${cx}" y="${cy + (interactive ? 7 : 10)}" text-anchor="middle" font-size="${interactive ? 20 : 28}">${revealed ? lm.icon : "❓"}</text>
          ${labelSvg}
        </g>`;
    })
    .join("");

  // Visited campaign nodes (distinct small pins + pulsing gold beacon for current location)
  const nodePins = visitedNodes
    .map((n) => {
      const cx = (n.world_x / 100) * W;
      const cy = (n.world_y / 100) * H;
      const isCurrent = n.id === currentId;
      const pulse = isCurrent
        ? `<circle class="map-pulse-ring" cx="${cx}" cy="${cy}" r="${interactive ? 24 : 36}" fill="none" stroke="#ffd873" stroke-width="${interactive ? 4 : 6}" />`
        : "";
      const battleTag =
        interactive && n.combats_won > 0
          ? `<circle cx="${cx + 15}" cy="${cy - 15}" r="11" fill="#8f2424" stroke="#f2b8b8" stroke-width="1.5" />
             <text x="${cx + 15}" y="${cy - 11}" text-anchor="middle" font-size="11">⚔️</text>`
          : "";
      const currentTag =
        interactive && isCurrent
          ? `<rect x="${cx - 64}" y="${cy - 52}" width="128" height="24" rx="12" fill="#d4aa52" />
             <text x="${cx}" y="${cy - 36}" text-anchor="middle" fill="#12100d" font-size="13" font-weight="800">VOUS ÊTES ICI</text>`
          : "";
      return `
        <g class="${interactive ? "map-node-pin" : ""}" data-map-kind="node" data-map-id="${escapeHtml(n.id)}">
          ${pulse}
          <circle cx="${cx}" cy="${cy}" r="${isCurrent ? (interactive ? 14 : 22) : (interactive ? 9 : 13)}"
            fill="${isCurrent ? "#f5c555" : "#c79a42"}"
            stroke="#14110c" stroke-width="3" />
          ${battleTag}
          ${currentTag}
        </g>`;
    })
    .join("");

  const fogOverlay = fogEnabled
    ? `<rect x="0" y="0" width="${W}" height="${H}" fill="rgba(8, 10, 16, 0.80)" mask="url(#${maskPrefix}-fog)" pointer-events="none" />`
    : "";

  return `
    <svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Carte du royaume de Fractardom">
      <defs>
        <radialGradient id="${maskPrefix}-hole">
          <stop offset="0%" stop-color="black" stop-opacity="1" />
          <stop offset="68%" stop-color="black" stop-opacity="0.92" />
          <stop offset="100%" stop-color="black" stop-opacity="0" />
        </radialGradient>
        <mask id="${maskPrefix}-fog">
          <rect x="0" y="0" width="${W}" height="${H}" fill="white" />
          ${cutouts.join("")}
        </mask>
      </defs>
      <image href="${escapeHtml(imgUrl)}" x="0" y="0" width="${W}" height="${H}" preserveAspectRatio="xMidYMid slice" />
      ${fogOverlay}
      ${edgeLines}
      ${landmarkPins}
      ${nodePins}
    </svg>`;
}

function buildLocalMapSvg(mapState) {
  const nodes = mapState?.nodes || [];
  const edges = mapState?.edges || [];
  const currentId = mapState?.current_node_id || "";
  if (!nodes.length) {
    return `<div style="display:grid;place-items:center;height:100%" class="muted">Aucun lieu cartographié pour l'instant.</div>`;
  }

  const SCALE = 210;
  const coords = nodes.map((n) => ({
    ...n,
    px: Number(n.local_x || 0) * SCALE,
    py: Number(n.local_y || 0) * SCALE,
  }));
  const byId = Object.fromEntries(coords.map((n) => [n.id, n]));

  const xs = coords.map((n) => n.px);
  const ys = coords.map((n) => n.py);
  const padX = 240;
  const padY = 175;
  const minX = Math.min(...xs) - padX;
  const maxX = Math.max(...xs) + padX;
  const minY = Math.min(...ys) - padY;
  const maxY = Math.max(...ys) + padY;
  const width = Math.max(760, maxX - minX);
  const height = Math.max(430, maxY - minY);
  const viewMinX = (minX + maxX) / 2 - width / 2;
  const viewMinY = (minY + maxY) / 2 - height / 2;

  const edgeSvg = edges
    .map((e) => {
      const a = byId[e.from_id];
      const b = byId[e.to_id];
      if (!a || !b) return "";
      const bothVisited = a.discovered && b.discovered;
      return `<line x1="${a.px}" y1="${a.py}" x2="${b.px}" y2="${b.py}"
        stroke="${bothVisited ? "#d4aa52" : "#5e657d"}"
        stroke-width="${bothVisited ? 3.5 : 2.2}"
        stroke-dasharray="${bothVisited ? "none" : "8 7"}"
        stroke-opacity="${bothVisited ? 0.85 : 0.65}" />`;
    })
    .join("");

  const nodesSvg = coords
    .map((n) => {
      const isCurrent = n.id === currentId;
      const isVisited = Boolean(n.discovered);
      const label = n.name.length > 28 ? `${n.name.slice(0, 26)}…` : n.name;
      const boxW = Math.max(150, Math.min(250, label.length * 8.2 + 34));
      const pulse = isCurrent
        ? `<circle class="map-pulse-ring" cx="${n.px}" cy="${n.py}" r="34" fill="none" stroke="#ffd873" stroke-width="3.5" />`
        : "";
      const battleBadge =
        n.combats_won > 0
          ? `<circle cx="${n.px + 25}" cy="${n.py - 22}" r="13" fill="#8f2424" stroke="#ffb3b3" stroke-width="1.5" />
             <text x="${n.px + 25}" y="${n.py - 18}" text-anchor="middle" font-size="12">⚔️</text>`
          : "";
      const dangerSkulls = isVisited ? "💀".repeat(Math.max(1, Math.min(5, Number(n.danger_level || 1)))) : "Inexploré";

      return `
        <g class="map-node-pin" data-map-kind="node" data-map-id="${escapeHtml(n.id)}">
          ${pulse}
          <circle cx="${n.px}" cy="${n.py}" r="${isCurrent ? 30 : 25}"
            fill="${isCurrent ? "#2f2616" : isVisited ? "#1b1d27" : "#11131b"}"
            stroke="${isCurrent ? "#f5c555" : isVisited ? "#b89042" : "#555c78"}"
            stroke-width="${isCurrent ? 4 : 2.5}"
            stroke-dasharray="${isVisited ? "none" : "6 4"}" />
          <text x="${n.px}" y="${n.py + 8}" text-anchor="middle" font-size="22">${isVisited ? n.icon : "❔"}</text>
          ${battleBadge}
          <rect x="${n.px - boxW / 2}" y="${n.py + 35}" width="${boxW}" height="42" rx="7"
            fill="${isCurrent ? "rgba(38, 30, 16, 0.94)" : "rgba(16, 18, 26, 0.9)"}"
            stroke="${isCurrent ? "#f5c555" : isVisited ? "#3a3f54" : "#2c3144"}" stroke-width="1.4" />
          <text x="${n.px}" y="${n.py + 54}" text-anchor="middle"
            fill="${isCurrent ? "#ffe39a" : isVisited ? "#e8e3d6" : "#9b978d"}"
            font-size="13" font-family="Georgia, serif" font-weight="700">${escapeHtml(label)}</text>
          <text x="${n.px}" y="${n.py + 70}" text-anchor="middle" fill="#9b978d" font-size="10.5">${escapeHtml(dangerSkulls)}</text>
        </g>`;
    })
    .join("");

  return `
    <svg viewBox="${viewMinX} ${viewMinY} ${width} ${height}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Plan des lieux explorés">
      <defs>
        <pattern id="parchment-grid" width="60" height="60" patternUnits="userSpaceOnUse">
          <path d="M 60 0 L 0 0 0 60" fill="none" stroke="rgba(212, 170, 82, 0.07)" stroke-width="1" />
        </pattern>
      </defs>
      <rect x="${viewMinX}" y="${viewMinY}" width="${width}" height="${height}" fill="url(#parchment-grid)" />
      ${edgeSvg}
      ${nodesSvg}
    </svg>`;
}

function renderMiniMap(mapState) {
  const container = $("minimap-container");
  const badge = $("map-stats-badge");
  if (!container || !mapState) return;
  const visited = mapState.stats?.visited ?? 0;
  badge.textContent = `${visited} lieu${visited > 1 ? "x" : ""}`;
  container.innerHTML = buildWorldMapSvg(mapState, {
    interactive: false,
    fogEnabled: true,
    maskPrefix: "mini",
  });
}

function openMapModal(mode = null) {
  if (!appState.state?.map) {
    alert("Chargez ou créez d'abord une partie pour consulter la carte.");
    return;
  }
  if (mode) appState.mapMode = mode;
  const mapState = appState.state.map;
  const currentNode = (mapState.nodes || []).find((n) => n.id === mapState.current_node_id);
  appState.selectedMapItem = currentNode ? { kind: "node", data: currentNode } : null;
  renderMapModal();
  openModal("modal-map");
}

function renderMapModal() {
  const mapState = appState.state?.map;
  if (!mapState) return;

  const stats = mapState.stats || {};
  $("map-modal-subtitle").textContent =
    `${stats.visited || 0} lieu(x) exploré(s) • ${stats.rumored || 0} passage(s) repéré(s) • ` +
    `${stats.landmarks_discovered || 0}/${stats.landmarks_total || 7} régions du royaume révélées`;

  const isWorld = appState.mapMode === "world";
  $("tab-map-world").classList.toggle("active", isWorld);
  $("tab-map-local").classList.toggle("active", !isWorld);
  $("fog-toggle-wrap").classList.toggle("hidden", !isWorld);
  $("toggle-fog").checked = appState.mapFogEnabled;

  const wrap = $("map-canvas-wrap");
  wrap.innerHTML = isWorld
    ? buildWorldMapSvg(mapState, {
        interactive: true,
        fogEnabled: appState.mapFogEnabled,
        maskPrefix: "modal",
      })
    : buildLocalMapSvg(mapState);

  wrap.querySelectorAll("[data-map-id]").forEach((pin) => {
    pin.addEventListener("click", () => {
      const kind = pin.dataset.mapKind;
      const id = pin.dataset.mapId;
      if (kind === "landmark") {
        const lm = (mapState.landmarks || []).find((l) => l.id === id);
        if (lm) appState.selectedMapItem = { kind: "landmark", data: lm };
      } else {
        const node = (mapState.nodes || []).find((n) => n.id === id);
        if (node) appState.selectedMapItem = { kind: "node", data: node };
      }
      renderMapDetail();
    });
  });

  renderMapDetail();
}

function renderMapDetail() {
  const card = $("map-detail-card");
  const sel = appState.selectedMapItem;
  const mapState = appState.state?.map;
  if (!card || !sel || !mapState) return;

  const d = sel.data;
  const isCurrent = sel.kind === "node" && d.id === mapState.current_node_id;
  const isVeiledLandmark = sel.kind === "landmark" && !d.discovered && appState.mapFogEnabled;
  const inCombat = Boolean(appState.state?.combat);

  const title = isVeiledLandmark ? "❓ Terres inexplorées" : `${d.icon || "📍"} ${d.name}`;
  const desc = isVeiledLandmark
    ? "Cette région de Fractardom est encore voilée par le brouillard de guerre. Explorez les marches pour la révéler."
    : d.description || (d.discovered ? "Lieu exploré lors de votre chronique." : "Passage repéré mais pas encore exploré.");

  const metaBits = [];
  if (!isVeiledLandmark && d.region) metaBits.push(d.region);
  if (!isVeiledLandmark && d.danger_level) metaBits.push(`Danger ${"💀".repeat(Math.min(5, d.danger_level))}`);
  if (sel.kind === "node" && d.discovered) metaBits.push(`Visité ${d.visited_count}x`);
  if (sel.kind === "node" && d.combats_won > 0) metaBits.push(`⚔️ ${d.combats_won} victoire(s)`);
  if (isCurrent) metaBits.push("📍 Position actuelle");

  const canTravel = !inCombat && !isCurrent && !isVeiledLandmark && appState.state?.meta?.mode === "exploration";
  const travelBtn = canTravel
    ? `<button type="button" class="btn btn-primary btn-xs" id="btn-map-travel">🧭 S'y rendre</button>`
    : "";

  card.innerHTML = `
    <div class="map-detail-info">
      <div class="map-detail-title">${escapeHtml(title)}</div>
      <div class="map-detail-meta">${escapeHtml(metaBits.join(" • "))}</div>
      <div style="font-size:12.5px;margin-top:3px;color:#d6cfbe">${escapeHtml(desc)}</div>
    </div>
    ${travelBtn}
  `;

  const btn = $("btn-map-travel");
  if (btn) {
    btn.addEventListener("click", () => {
      closeModal("modal-map");
      const inp = $("player-input");
      if (inp) {
        inp.value = `Je me dirige vers ${d.name}.`;
        inp.focus();
      }
    });
  }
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
    syncProviderActions("ng");
    fetchProviderModels("ng", { silent: false, force: true });
  };
  $("btn-new-campaign").addEventListener("click", openNew);
  $("btn-landing-new").addEventListener("click", openNew);
  $("btn-gameover-new").addEventListener("click", openNew);
  $("btn-mission-new-game").addEventListener("click", openNew);
  $("btn-mission-next-site").addEventListener("click", openNextSiteModal);
  $("btn-confirm-next-site").addEventListener("click", confirmNextSiteExpedition);

  $("btn-open-map").addEventListener("click", () => openMapModal("world"));
  $("minimap-container").addEventListener("click", () => openMapModal("world"));
  $("btn-minimap-world").addEventListener("click", () => openMapModal("world"));
  $("btn-minimap-local").addEventListener("click", () => openMapModal("local"));
  $("tab-map-world").addEventListener("click", () => {
    appState.mapMode = "world";
    renderMapModal();
  });
  $("tab-map-local").addEventListener("click", () => {
    appState.mapMode = "local";
    renderMapModal();
  });
  $("toggle-fog").addEventListener("change", (e) => {
    appState.mapFogEnabled = e.target.checked;
    renderMapModal();
  });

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
    $("set-base-url").value = m.llm_base_url || PROVIDER_DEFAULTS[$("set-provider").value]?.baseUrl || "";
    $("set-language").value = m.language || "fr";
    $("set-api-key").value = "";
    $("set-llm-status").textContent = "";
    syncProviderActions("set");
    openModal("modal-llm");
    fetchProviderModels("set", { silent: false, preserveExistingOnKeyRequired: true, force: true });
  });

  // Keep hidden text input synced with dropdown selection
  $("ng-model-select").addEventListener("change", (e) => {
    $("ng-model").value = e.target.value;
  });
  $("set-model-select").addEventListener("change", (e) => {
    $("set-model").value = e.target.value;
  });

  // Provider change defaults & automatic live model discovery
  const onProviderChange = (prefix) => {
    const provider = $(`${prefix}-provider`).value;
    const def = PROVIDER_DEFAULTS[provider];
    if (def) {
      $(`${prefix}-model`).value = def.model;
      $(`${prefix}-base-url`).value = def.baseUrl;
    }
    // Never carry over an API key from a different provider
    $(`${prefix}-api-key`).value = "";
    $(`${prefix}-llm-status`).textContent = "";
    appState.lastModelFetchKey[prefix] = "";
    syncProviderActions(prefix);
    fetchProviderModels(prefix, { silent: false, force: true });
  };

  $("ng-provider").addEventListener("change", () => onProviderChange("ng"));
  $("set-provider").addEventListener("change", () => onProviderChange("set"));

  // Re-fetch live models automatically when Base URL or API key changes
  ["ng", "set"].forEach((prefix) => {
    $(`${prefix}-base-url`).addEventListener("change", () => {
      syncProviderActions(prefix);
      fetchProviderModels(prefix, { silent: false, force: true });
    });
    $(`${prefix}-api-key`).addEventListener("input", () => {
      scheduleProviderModelsFetch(prefix, 450);
    });
    $(`${prefix}-api-key`).addEventListener("change", () => {
      const provider = $(`${prefix}-provider`).value;
      if (provider !== "offline" && provider !== "ollama") {
        fetchProviderModels(prefix, { silent: false });
      }
    });
  });

  $("btn-ng-fetch-models").addEventListener("click", () => fetchProviderModels("ng", { silent: false, force: true }));
  $("btn-ng-test-llm").addEventListener("click", () => testLLM("ng"));
  $("btn-set-fetch-models").addEventListener("click", () => fetchProviderModels("set", { silent: false, force: true }));
  $("btn-set-test-llm").addEventListener("click", () => testLLM("set"));

  // Create new campaign
  $("new-game-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const llmProvider = $("ng-provider").value;
    const llmModel = getModelValue("ng");
    if (llmProvider !== "offline" && !llmModel) {
      $("ng-llm-status").textContent =
        "⚠️ Veuillez renseigner votre clé API ou sélectionner un modèle disponible avant de créer la partie.";
      const apiKeyEl = $("ng-api-key");
      if (apiKeyEl && !apiKeyEl.value.trim()) {
        apiKeyEl.focus();
      }
      return;
    }
    try {
      const payload = {
        title: $("ng-title").value.trim(),
        player_name: $("ng-player-name").value.trim(),
        class_key: appState.selectedNewClass,
        companion_keys: Array.from(appState.selectedNewCompanions),
        location_key: $("ng-location").value,
        language: $("ng-language").value,
        llm_provider: llmProvider,
        llm_model: llmModel,
        llm_base_url: $("ng-base-url").value.trim(),
        api_key: $("ng-api-key").value.trim(),
      };
      const data = await api("/api/games", { method: "POST", body: payload });
      appState.activeGameId = data.state.meta.id;
      appState.state = data.state;
      checkLoadedGameLlmStatus(data.llm_status);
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
    const llmProvider = $("set-provider").value;
    const llmModel = getModelValue("set");
    if (llmProvider !== "offline" && !llmModel) {
      $("set-llm-status").textContent =
        "⚠️ Veuillez renseigner votre clé API ou sélectionner un modèle disponible avant d'enregistrer.";
      return;
    }
    const data = await api(`/api/games/${encodeURIComponent(appState.activeGameId)}/settings`, {
      method: "POST",
      body: {
        llm_provider: llmProvider,
        llm_model: llmModel,
        llm_base_url: $("set-base-url").value.trim(),
        api_key: $("set-api-key").value.trim(),
        language: $("set-language").value,
      },
    });
    appState.state = data.state;
    checkLoadedGameLlmStatus(data.llm_status);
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
