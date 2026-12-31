"""Game Master orchestrator combining per-game SQLite state, deterministic D&D rules, and LLM narration."""

from __future__ import annotations

import json
import random
import re
from pathlib import Path
from typing import Any

from .db import DEFAULT_SAVES_DIR, GameDatabase, parse_int, sanitize_game_id
from .llm import LLMConfig, LLMError, chat_completion, extract_json_object
from .missions import (
    get_site_template,
    get_trial_for_quest,
    pick_quest_for_site,
    roll_opportunity_delay,
    roll_proposal_delay,
    roll_retry_opportunity_delay,
)
from .rules import (
    apply_rest,
    check_level_up,
    resolve_out_of_combat_consumable,
    resolve_out_of_combat_heal_ability,
    resolve_player_combat_turn,
    resolve_skill_check,
    roll_dice,
    start_combat,
)
from .world import (
    BESTIARY,
    FRACTARDOM_INTRO_EN,
    FRACTARDOM_INTRO_FR,
    get_class_template,
    get_companion_template,
    get_location_template,
)


def create_campaign(
    *,
    title: str,
    player_name: str,
    class_key: str = "legionnaire",
    companion_keys: list[str] | None = None,
    location_key: str = "val_rouille",
    language: str = "fr",
    llm_provider: str = "ollama",
    llm_model: str = "llama3.1",
    llm_base_url: str = "http://localhost:11434",
    saves_dir: Path = DEFAULT_SAVES_DIR,
    rng: random.Random | None = None,
) -> tuple[GameDatabase, dict[str, Any]]:
    """Create a brand new campaign with its own dedicated SQLite database."""
    game_id = sanitize_game_id(title or player_name or "fractardom")
    db_path = Path(saves_dir) / f"{game_id}.db"
    db = GameDatabase(db_path)

    lang = "en" if language == "en" else "fr"
    intro_text = FRACTARDOM_INTRO_EN if lang == "en" else FRACTARDOM_INTRO_FR

    db.init_meta(
        game_id=game_id,
        title=(title or f"Chronique de {player_name}").strip(),
        language=lang,
        llm_provider=llm_provider,
        llm_model=llm_model,
        llm_base_url=llm_base_url,
        lore_intro=FRACTARDOM_INTRO_EN,
    )

    # Environment (quests start empty and are dynamically proposed during site exploration)
    loc = get_location_template(location_key)
    loc_env = dict(loc)
    loc_env["active_quests"] = []
    db.init_environment(loc_env)
    db.create_site_mission(
        site_key=str(loc.get("key") or location_key),
        site_name=str(loc["location_name"]),
        region=str(loc.get("region", "Fractardom")),
        turns_until_proposal=roll_proposal_delay(rng=rng),
        started_turn=0,
    )

    # Player
    cls = get_class_template(class_key)
    player = db.create_character(
        {
            "id": "player_hero",
            "name": (player_name or "Aventurier").strip(),
            "role": "player",
            "race": "Humain",
            "char_class": cls["name"],
            "level": 1,
            "xp": 0,
            "max_hp": cls["max_hp"],
            "hp": cls["max_hp"],
            "str_stat": cls["str_stat"],
            "dex_stat": cls["dex_stat"],
            "con_stat": cls["con_stat"],
            "int_stat": cls["int_stat"],
            "wis_stat": cls["wis_stat"],
            "cha_stat": cls["cha_stat"],
            "gold": cls["gold"],
            "portrait_icon": cls["portrait_icon"],
            "ability_key": cls["ability_key"],
            "ability_name": cls["ability_name"],
            "ability_description": cls["ability_description"],
            "backstory": cls["description"],
            "starting_items": cls["starting_items"],
        }
    )

    # Companions
    chosen_comps = companion_keys if companion_keys is not None else ["aldric", "orin"]
    created_companions: list[dict[str, Any]] = []
    for key in chosen_comps[:3]:
        try:
            tmpl = get_companion_template(key)
        except KeyError:
            continue
        comp = db.create_character(
            {
                "id": f"comp_{key}",
                "name": tmpl["name"],
                "role": "companion",
                "race": tmpl["race"],
                "char_class": tmpl["char_class"],
                "level": 1,
                "xp": 0,
                "max_hp": tmpl["max_hp"],
                "hp": tmpl["max_hp"],
                "str_stat": tmpl["str_stat"],
                "dex_stat": tmpl["dex_stat"],
                "con_stat": tmpl["con_stat"],
                "int_stat": tmpl["int_stat"],
                "wis_stat": tmpl["wis_stat"],
                "cha_stat": tmpl["cha_stat"],
                "gold": tmpl["gold"],
                "loyalty": tmpl["loyalty"],
                "personality": tmpl["personality"],
                "backstory": tmpl["backstory"],
                "portrait_icon": tmpl["portrait_icon"],
                "ability_key": tmpl["ability_key"],
                "ability_name": tmpl["ability_name"],
                "ability_description": tmpl["ability_description"],
                "starting_items": tmpl["starting_items"],
            }
        )
        created_companions.append(comp)

    # Opening history entries
    db.add_history(
        turn_number=0,
        entry_type="intro",
        actor_name="Chronique de Fractardom",
        content=intro_text,
        mechanical_data={"original_english_intro": FRACTARDOM_INTRO_EN},
    )

    comp_names = ", ".join(c["name"] for c in created_companions)
    if lang == "en":
        opening = (
            f"You arrive at **{loc['location_name']}** ({loc['region']}). "
            f"{loc['location_description']}\n\n"
            + (
                f"At your side stand your companions: {comp_names}. "
                if comp_names
                else ""
            )
            + "What do you do?"
        )
    else:
        opening = (
            f"Vous parvenez à **{loc['location_name']}** ({loc['region']}). "
            f"{loc['location_description']}\n\n"
            + (
                f"À vos côtés veillent vos compagnons : {comp_names}. "
                if comp_names
                else ""
            )
            + "La pluie martèle la pierre brisée. Que décidez-vous de faire ?"
        )

    db.record_map_location(
        name=loc["location_name"],
        region=loc.get("region", "Fractardom"),
        description=loc.get("location_description", ""),
        danger_level=int(loc.get("danger_level", 2)),
        turn_number=0,
        nearby_exits=loc.get("nearby_exits", []),
    )

    db.add_history(
        turn_number=0,
        entry_type="narration",
        actor_name="Maître du Jeu",
        content=opening,
        mechanical_data={
            "suggested_actions": [
                "Inspecter les arches brisées et les traces dans la boue",
                "Avancer prudemment vers la porte de la garnison",
                "Consulter vos compagnons sur la marche à suivre",
                "Patrouiller aux abords pour repérer d'éventuels maraudeurs",
            ]
        },
    )
    return db, db.get_full_state()


def _format_state_for_prompt(db: GameDatabase, mission_directive: str = "") -> str:
    state = db.get_full_state(history_limit=14)
    env = state["environment"]
    player = state["player"]
    companions = state["companions"]
    history = state["history"]
    mission_info = (state.get("mission") or {}).get("current") or {}

    def _fmt_inv(items: list[dict[str, Any]]) -> str:
        if not items:
            return "aucun"
        parts = []
        for it in items:
            tag = " [équipé]" if it["equipped"] else ""
            qty = f" x{it['quantity']}" if it["quantity"] > 1 else ""
            parts.append(f"{it['name']}{qty}{tag}")
        return ", ".join(parts)

    def _fmt_abilities(char: dict[str, Any]) -> str:
        active = [a for a in (char.get("abilities") or []) if a.get("kind") == "active"]
        if not active:
            return "aucune"
        return ", ".join(
            f"{a['name']} ({a.get('uses_remaining', 0)}/{a.get('max_uses', 0)}/jour)"
            for a in active
        )

    map_state = state.get("map") or {}
    visited_places = [n["name"] for n in map_state.get("nodes", []) if n.get("discovered")]
    rumored_places = [n["name"] for n in map_state.get("nodes", []) if not n.get("discovered")]

    lines = [
        "=== ENVIRONNEMENT ===",
        f"Région : {env.get('region')}",
        f"Lieu : {env.get('location_name')} — {env.get('location_description')}",
        f"Météo : {env.get('weather')} | Moment : {env.get('time_of_day')} (Jour {env.get('day_number')}) | Niveau de danger : {env.get('danger_level')} (entier de 1 à 5)",
        f"Issues proches : {', '.join(env.get('nearby_exits', []))}",
        f"Lieux déjà cartographiés : {', '.join(visited_places[:30]) or env.get('location_name')}",
        f"Passages repérés (inexplorés) : {', '.join(rumored_places[:12]) or 'aucun'}",
        f"Quêtes actives : {' ; '.join(env.get('active_quests', [])) or 'aucune quête acceptée pour l instant'}",
        "",
        "=== MISSION DU SITE ===",
        f"Site exploré : {mission_info.get('site_name', env.get('location_name'))} | Statut : {mission_info.get('status', 'exploring')}",
    ]
    quest_data = mission_info.get("quest") or {}
    if quest_data.get("title"):
        lines.append(
            f"Quête du site : {quest_data.get('title')} — Objectif : {quest_data.get('objective', '')}"
        )
    if mission_directive:
        lines.append("")
        lines.append("=== DIRECTIVE NARRATIVE OBLIGATOIRE CE TOUR ===")
        lines.append(mission_directive)
    lines.extend([
        "",
        "=== JOUEUR ===",
        f"{player['name']} ({player['char_class']} Niv.{player['level']}) | PV: {player['hp']}/{player['max_hp']} | CA: {player['ac']} | Or: {player['gold']} po",
        f"Stats: FOR {player['str_stat']}, DEX {player['dex_stat']}, CON {player['con_stat']}, INT {player['int_stat']}, SAG {player['wis_stat']}, CHA {player['cha_stat']}",
        f"Capacités/sorts (charges du jour): {_fmt_abilities(player)}",
        f"Effets: {', '.join(player['status_effects']) or 'aucun'}",
        f"Inventaire: {_fmt_inv(player['inventory'])}",
        "",
        "=== COMPAGNONS ===",
    ])
    if companions:
        for c in companions:
            status = "Vivant" if c["is_alive"] else "Inconscient"
            lines.append(
                f"- {c['name']} ({c['char_class']}) | {status} | PV: {c['hp']}/{c['max_hp']} | CA: {c['ac']} | Loyauté: {c['loyalty']}/100 | Capacités: {_fmt_abilities(c)} | Personnalité: {c['personality']} | Inventaire: {_fmt_inv(c['inventory'])}"
            )
    else:
        lines.append("(Aucun compagnon)")

    lines.append("")
    lines.append("=== STATUT DU COMBAT & ENNEMIS RÉCENTS (VÉRITÉ SQLITE) ===")
    if state.get("combat"):
        lines.append("Un combat est ACTUELLEMENT EN COURS.")
    else:
        lines.append("AUCUN COMBAT EN COURS (Mode : exploration). Les combats terminés ci-dessous sont FINIS.")
    recent_combats = db.get_recent_combats(limit=3)
    if recent_combats:
        status_labels = {
            "victory": "VICTOIRE — TOUS LES ENNEMIS SONT MORTS/VAINCUS",
            "fled": "FUITE",
            "defeat": "DÉFAITE",
            "active": "EN COURS",
        }
        for cbt in recent_combats:
            label = status_labels.get(cbt["status"], cbt["status"])
            enemies_desc = ", ".join(
                f"{e['name']} ({'VIVANT' if e['is_alive'] and e['hp'] > 0 else 'MORT / VAINCU'}, {e['hp']}/{e['max_hp']} PV)"
                for e in cbt.get("enemies", [])
            )
            turn_range = (
                f"Tours {cbt['started_turn']}-{cbt['ended_turn']}"
                if cbt.get("ended_turn") is not None
                else f"Depuis tour {cbt['started_turn']}"
            )
            summary_part = f" | Résumé : {cbt['summary']}" if cbt.get("summary") else ""
            lines.append(f"- [{turn_range}] {label} — Ennemis : {enemies_desc}{summary_part}")
    else:
        lines.append("(Aucun combat passé)")

    lines.append("")
    lines.append("=== HISTORIQUE RÉCENT ===")
    for h in history[-10:]:
        if h["entry_type"] == "intro":
            continue
        raw_content = h["content"].replace("\n", " | ")
        # Never truncate combat_mechanics/system so kills and victory outcomes are never cut off
        if h["entry_type"] in ("combat_mechanics", "system"):
            snippet = raw_content
        else:
            snippet = raw_content[:1500]
        lines.append(f"[Tour {h['turn_number']} | {h['entry_type']} | {h['actor_name']}] {snippet}")

    return "\n".join(lines)


def _exploration_system_prompt(language: str) -> str:
    lang_rule = (
        "Write all narration, dialogue, and suggestions in rich dark-fantasy English."
        if language == "en"
        else "Écris toute la narration, les dialogues et les suggestions dans un français littéraire sombre et immersif (style Donjons et Dragons)."
    )
    bestiary_keys = ", ".join(BESTIARY.keys())
    return f"""Tu es le Maître du Jeu (DM) d'une campagne Donjons et Dragons dans le royaume brisé de Fractardom.
Contexte du monde : {FRACTARDOM_INTRO_EN}

RÈGLES ABSOLUES :
1. {lang_rule}
2. Tu gères l'exploration, l'ambiance, les PNJ, les compagnons et l'évolution du monde.
3. RESPECT STRICT DE L'ÉTAT SQLITE : Vérifie toujours la section « STATUT DU COMBAT & ENNEMIS RÉCENTS ». Si aucun combat n'est en cours et que des ennemis sont marqués « MORT / VAINCU », ils sont DÉFINITIVEMENT morts : ne les décris JAMAIS comme encore vivants, tapis ou prêts à attaquer, et ne propose JAMAIS d'attaquer un ennemi déjà vaincu !
4. COHÉRENCE DE LA CARTE (ZÉRO DOUBLON) : Si le joueur revient dans un lieu déjà visité ou qu'une issue mène vers un lieu déjà connu, réutilise EXACTEMENT son nom tel qu'il apparaît dans « Lieux déjà cartographiés » ou « Passages repérés » (sans variante d'article ni préfixe « Vers ... »). Dans "nearby_exits", donne uniquement des noms propres de lieux sans préfixe « Vers ... » ni doublon.
5. TU NE RÉSOUS JAMAIS DE COMBAT TOI-MÊME : si une nouvelle bataille éclate (nouvelle embuscade, attaque du joueur, nouveau monstre agressif), renseigne le champ "start_combat" avec une liste de 1 à 3 clés d'ennemis parmi [{bestiary_keys}]. Le moteur de règles fixes prendra immédiatement le relais pour les lancers de dés et les PV !
6. Réponds UNIQUEMENT par un objet JSON valide respectant strictement ce format :
{{
  "narration": "Description vivante de la scène et conséquence de l'action (2 à 4 paragraphes courts).",
  "companion_speech": [
    {{"name": "Nom d'un compagnon présent", "line": "Réplique courte en lien avec la scène"}}
  ],
  "environment_updates": {{
    "location_name": null,
    "location_description": null,
    "direction": null,
    "weather": null,
    "time_of_day": null,
    "danger_level": null,
    "nearby_exits": null,
    "notable_features": null,
    "active_quests": null
  }},
  "state_changes": {{
    "skill_check": null,
    "gold_delta": 0,
    "loyalty_changes": {{}},
    "found_items": []
  }},
  "start_combat": null,
  "suggested_actions": ["Action 1", "Action 2", "Action 3"]
}}

Détails des champs optionnels :
- "skill_check" : si l'action nécessite un test de compétence, mets {{"stat": "dex|str|con|int|wis|cha", "dc": 12, "reason": "Crocheter la serrure"}}, sinon null.
- "found_items" : objets trouvés par le joueur, ex: [{{"name": "Fiole ancienne", "item_type": "consumable", "description": "...", "heal_dice": "2d4+2", "value_gold": 25}}]. (item_type parmi weapon, armor, shield, consumable, relic, misc).
- "start_combat" : null si pas de combat, OU {{"reason": "Embuscade d'orcs", "enemies": ["orc_marauder", "ruin_scavenger"]}}.
"""


def _combat_narration_system_prompt(language: str) -> str:
    lang_rule = (
        "Write in vivid, visceral dark-fantasy English."
        if language == "en"
        else "Écris en français vivant, viscéral et immersif (style Donjons et Dragons)."
    )
    return f"""Tu es le narrateur de combat (Maître du Jeu) pour Fractardom.
Un moteur de règles fixes Donjons et Dragons vient de calculer TOUS les jets de dés, touches, esquives, dégâts et changements de points de vie.

RÈGLES STRICTES :
1. {lang_rule}
2. RESPECTE SCRUPULEUSEMENT CHAQUE FAIT MÉCANIQUE fourni : ne change JAMAIS qui touche, qui manque, le montant exact des dégâts, les PV perdus ou restants, ni qui tombe.
3. Donne vie à ces chiffres avec des détails cinématographiques concrets (exemple : si les règles indiquent que le joueur est touché et perd 3 PV, décris une estafilade à la cuisse qui le fait saigner et lui coûte 3 points de vie).
4. Intègre brièvement l'environnement actuel (pluie, boue, ruines, colonnes brisées) et la réaction des compagnons si pertinent.
5. Reste concis (1 à 3 courts paragraphes maximum), fluide et palpitant. Ne renvoie PAS de JSON, uniquement le texte narratif.
"""


# ----------------------------------------------------------------------
# Built-in Offline / Fallback Narrator (deterministic & vivid)
# ----------------------------------------------------------------------
HIT_LOCATIONS_FR = [
    "à la cuisse, ouvrant une entaille sanglante",
    "à l'épaule, faisant crisser l'armure",
    "au flanc, arrachant un souffle court",
    "à l'avant-bras, projetant des gouttes de sang dans la poussière",
    "en plein torse, faisant reculer la cible d'un pas lourd",
    "près des côtes dans un choc brutal",
]

MISS_DESC_FR = [
    "mais la cible pivote au dernier instant et l'attaque fend l'air humide.",
    "mais l'acier ricoche dans une gerbe d'étincelles sur la garde adverse.",
    "mais le coup s'écrase contre la pierre moussue sans trouver chair.",
    "mais une parade précipitée dévie la trajectoire de justesse.",
]


def _offline_combat_narration(
    events: list[dict[str, Any]],
    env: dict[str, Any],
    status: str,
    rewards: dict[str, Any] | None,
    language: str = "fr",
    rng: random.Random | None = None,
) -> str:
    r = rng or random
    paragraphs: list[str] = []
    loc = env.get("location_name", "les ruines de Fractardom")

    for ev in events:
        etype = ev.get("event_type")
        if etype == "attack":
            att = ev["attacker_name"]
            tgt = ev["target_name"]
            wpn = ev.get("weapon_name", "son arme")
            dmg = ev.get("damage", 0)
            hp_after = ev.get("target_hp_after", 0)
            hp_max = ev.get("target_max_hp", 0)
            if ev.get("hit"):
                loc_hit = r.choice(HIT_LOCATIONS_FR)
                crit = "D'un coup fulgurant et magistral, " if ev.get("is_crit") else ""
                note = f" ({ev['flavor_note']})" if ev.get("flavor_note") else ""
                line = (
                    f"{crit}{att} abat {wpn} sur {tgt}{note} et frappe {loc_hit}, "
                    f"infligeant **{dmg} points de dégâts** ({ev.get('damage_type', 'physique')}) "
                    f"— {tgt} ne tient plus qu'à {hp_after}/{hp_max} PV."
                )
                if ev.get("target_defeated"):
                    line += f" Sous la violence de l'impact, {tgt} s'effondre dans la boue de {loc} !"
                paragraphs.append(line)
            else:
                miss_txt = r.choice(MISS_DESC_FR)
                fumble = " Dans un faux pas maladroit, " if ev.get("is_fumble") else ""
                paragraphs.append(f"{fumble}{att} lance un assaut avec {wpn} contre {tgt}, {miss_txt}")

        elif etype == "defend":
            paragraphs.append(
                f"{ev['attacker_name']} raffermit sa prise, lève sa garde et observe chaque mouvement ennemi (CA portée à {ev['new_effective_ac']})."
            )
        elif etype in ("heal", "use_item"):
            paragraphs.append(
                f"{ev['attacker_name']} fait jouer {ev.get('action_label', 'un soin')} sur {ev['target_name']} : "
                f"les plaies se referment partiellement (+{ev.get('healed', 0)} PV, désormais {ev['target_hp_after']}/{ev['target_max_hp']} PV)."
            )
        elif etype == "flee":
            if ev.get("success"):
                paragraphs.append(
                    f"Profitant d'une brèche entre les pierres éboulées de {loc}, {ev['attacker_name']} entraîne le groupe hors de portée des lames ennemies !"
                )
            else:
                paragraphs.append(
                    f"{ev['attacker_name']} tente de rompre l'encerclement, mais les adversaires coupent toute retraite !"
                )

    if status == "victory":
        rew = rewards["summary"] if rewards else "Les ennemis sont vaincus."
        paragraphs.append(
            f"Le silence retombe lourdement sur {loc}, troublé seulement par vos souffles haletants. {rew}."
        )
    elif status == "defeat":
        paragraphs.append(
            f"La vision se trouble tandis que le froid des pierres de Fractardom vous envahit. Votre chronique s'interrompt dans le sang et les cendres..."
        )

    return "\n\n".join(paragraphs) if paragraphs else "L'affrontement fait rage dans les ruines."


def _offline_exploration_response(
    db: GameDatabase,
    player_input: str,
    rng: random.Random | None = None,
    mission_event: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministic interactive GM fallback when running in offline mode or when LLM is unreachable."""
    r = rng or random
    text = player_input.lower()
    env = db.get_environment()
    companions = db.get_companions(only_in_party=True)
    loc_name = env.get("location_name", "Fractardom")
    danger = int(env.get("danger_level", 2))

    # If a major site mission milestone triggered this turn, weave it directly into the narration
    if mission_event and mission_event.get("type") == "quest_proposed":
        q = mission_event["quest"]
        comp_speech = (
            [
                {
                    "name": companions[0]["name"],
                    "line": f"« {q['title']}… voilà enfin un véritable objectif pour cette expédition. Acceptez-vous cette mission ? »",
                }
            ]
            if companions
            else []
        )
        return {
            "narration": (
                f"Alors que vous poursuivez l'exploration de **{loc_name}**, une rencontre inattendue "
                f"interrompt votre progression ({q['giver']}).\n\n"
                f"{q['proposal_hook']}\n\n"
                f"**Quête proposée — {q['icon']} {q['title']}** : {q['objective']}"
            ),
            "companion_speech": comp_speech,
            "environment_updates": {},
            "state_changes": {},
            "start_combat": None,
            "suggested_actions": [
                "Accepter la quête proposée",
                "Refuser cette quête et poursuivre l'exploration",
            ],
        }

    if mission_event and mission_event.get("type") == "opportunity_ready":
        q = mission_event["quest"]
        comp_speech = (
            [
                {
                    "name": companions[0]["name"],
                    "line": "« C'est maintenant ou jamais ! L'objectif est juste devant nous ! »",
                }
            ]
            if companions
            else []
        )
        return {
            "narration": (
                f"Vos efforts dans **{loc_name}** portent enfin leurs fruits ! {q['opportunity_hook']}\n\n"
                f"**Opportunité de compléter la quête — {q['icon']} {q['title']}** : "
                f"vous pouvez désormais tenter d'accomplir l'objectif et conclure la mission sur ce site."
            ),
            "companion_speech": comp_speech,
            "environment_updates": {},
            "state_changes": {},
            "start_combat": None,
            "suggested_actions": [
                "Inspecter les abords avant de tenter l'objectif",
            ],
        }

    # Detect combat intent or patrol
    combat_keywords = (
        "attaqu", "combat", "batt", "tue", "frapp", "patrouill", "embuscade",
        "orc", "monstre", "ennemi", "fight", "attack", "battle", "scout", "chercher des ennuis",
    )
    if any(k in text for k in combat_keywords):
        pool = (
            ["orc_marauder", "ruin_scavenger"]
            if danger <= 2
            else ["warlord_mercenary", "skeletal_legionnaire", "orc_shaman"]
        )
        enemies = [r.choice(pool)]
        if danger >= 2 and r.random() < 0.65:
            enemies.append(r.choice(pool))
        comp_speech = []
        if companions:
            comp_speech.append(
                {
                    "name": companions[0]["name"],
                    "line": "« Armes au clair ! Ils sortent de l'ombre des ruines ! »",
                }
            )
        return {
            "narration": (
                f"Alors que vous progressez au cœur de **{loc_name}**, un raclement de fer "
                f"déchire le murmure de la pluie. Des silhouettes hostiles surgissent d'entre les "
                f"piliers effondrés, lames dégainées, prêtes à verser le sang !"
            ),
            "companion_speech": comp_speech,
            "environment_updates": {},
            "state_changes": {},
            "start_combat": {"reason": "Rencontre hostile dans les ruines", "enemies": enemies},
            "suggested_actions": [],
        }

    # Detect search / inspect
    if any(k in text for k in ("fouill", "inspect", "examin", "cherch", "relique", "trésor", "search", "inspect")):
        found_gold = r.randint(3, 11)
        found_items = []
        if r.random() < 0.4:
            found_items.append(
                {
                    "name": "Potion de soins oubliée",
                    "item_type": "consumable",
                    "description": "Fiole scellée à la cire impériale (2d4+2 PV).",
                    "heal_dice": "2d4+2",
                    "value_gold": 25,
                }
            )
        comp_speech = (
            [
                {
                    "name": companions[0]["name"],
                    "line": "« Des traces fraîches… quelqu'un est passé ici avant nous, et n'est peut-être pas loin. »",
                }
            ]
            if companions
            else []
        )
        return {
            "narration": (
                f"Vous scrutez méthodiquement les décombres de **{loc_name}**. Sous une dalle "
                f"fendue portant l'aigle de l'ancien empire, vous mettez la main sur une bourse "
                f"moisie contenant {found_gold} pièces d'or frappées d'un roi oublié, ainsi que "
                f"des marques de bottes s'enfonçant vers l'intérieur des ruines."
            ),
            "companion_speech": comp_speech,
            "environment_updates": {},
            "state_changes": {
                "skill_check": {"stat": "wis", "dc": 11, "reason": "Inspection des ruines"},
                "gold_delta": found_gold,
                "found_items": found_items,
            },
            "start_combat": None,
            "suggested_actions": [
                "Suivre les traces vers l'intérieur des ruines",
                "Patrouiller pour débusquer d'éventuels maraudeurs",
                "Interroger vos compagnons sur l'emblème découvert",
            ],
        }

    # Detect moving / advancing
    if any(k in text for k in ("avanc", "entr", "march", "route", "porte", "bastion", "marais", "palais", "go", "enter")):
        exits = env.get("nearby_exits") or []
        next_loc = exits[0] if exits else "Galeries Effondrées de Fractardom"
        return {
            "narration": (
                f"Vous vous engagez résolument vers **{next_loc}**. Les pavés brisés cèdent sous "
                f"vos pas tandis que l'odeur de fer rouillé et de mousse humide s'intensifie. "
                f"Plus loin, une salle voûtée à demi écroulée laisse deviner un ancien poste de garde "
                f"où vacille une lueur suspecte."
            ),
            "companion_speech": (
                [
                    {
                        "name": companions[0]["name"],
                        "line": "« Restons groupés. Ces vieilles pierres cachent autant de pillards que d'orcs. »",
                    }
                ]
                if companions
                else []
            ),
            "environment_updates": {
                "location_name": next_loc,
                "location_description": (
                    f"Une zone délabrée reliée à {loc_name}, où les vestiges impériaux portent "
                    f"encore les stigmates des guerres de succession."
                ),
                "nearby_exits": [
                    loc_name,
                    "Salle d'armes effondrée",
                    "Escalier plongeant vers les cryptes",
                ],
            },
            "state_changes": {},
            "start_combat": None,
            "suggested_actions": [
                "Approcher discrètement de la lueur suspecte",
                "Fouiller la salle d'armes effondrée",
                "Déclencher une reconnaissance offensive",
            ],
        }

    # Generic / talk / roleplay
    comp_speech = []
    if companions:
        c = r.choice(companions)
        comp_speech.append(
            {
                "name": c["name"],
                "line": f"« En tant que {c['char_class'].lower()}, je vous conseille la prudence. Fractardom ne pardonne aucune erreur, mais je vous couvre. »",
            }
        )
    return {
        "narration": (
            f"Votre décision résonne dans l'air humide de **{loc_name}**. Autour de vous, "
            f"les vestiges de l'ancien empire semblent retenir leur souffle : l'eau ruisselle "
            f"le long des colonnes fissurées et au loin, un cri guttural rappelle que les marches "
            f"appartiennent désormais aux maraudeurs et aux bêtes des profondeurs."
        ),
        "companion_speech": comp_speech,
        "environment_updates": {},
        "state_changes": {},
        "start_combat": None,
        "suggested_actions": [
            "Fouiller les décombres à la recherche de reliques",
            "Avancer vers la prochaine zone",
            "Patrouiller pour affronter les rôdeurs des environs",
        ],
    }


def _apply_exploration_effects(
    db: GameDatabase,
    turn_number: int,
    gm_data: dict[str, Any],
    rng: random.Random | None = None,
) -> list[dict[str, Any]]:
    """Apply validated, rule-bounded non-combat changes from the LLM response to SQLite."""
    mechanical_notes: list[dict[str, Any]] = []
    player = db.get_player()

    # 1. Environment updates + Cartographer sync
    env_upd = gm_data.get("environment_updates")
    if isinstance(env_upd, dict):
        prev_env = db.get_environment()
        direction_hint = str(env_upd.get("direction") or "").strip()
        clean_env = {
            k: v
            for k, v in env_upd.items()
            if k not in ("direction", "active_quests") and v is not None and v != ""
        }
        if clean_env:
            updated_env = db.update_environment(clean_env)
            mechanical_notes.append({"type": "environment", "updates": clean_env})
            if updated_env.get("location_name"):
                recorded_node = db.record_map_location(
                    name=updated_env["location_name"],
                    region=updated_env.get("region", ""),
                    description=updated_env.get("location_description", ""),
                    danger_level=int(updated_env.get("danger_level", 2)),
                    turn_number=turn_number,
                    previous_location_name=prev_env.get("location_name", ""),
                    direction_hint=direction_hint,
                    nearby_exits=updated_env.get("nearby_exits", []),
                )
                # Keep environment location_name aligned with canonical deduplicated map name
                # and drop duplicate/self-referencing entries inside nearby_exits.
                sync_updates: dict[str, Any] = {}
                canon_name = recorded_node.get("name") if isinstance(recorded_node, dict) else ""
                if canon_name and canon_name != updated_env["location_name"]:
                    sync_updates["location_name"] = canon_name
                if "nearby_exits" in clean_env and updated_env.get("nearby_exits"):
                    from .cartographer import clean_location_display_name, find_matching_map_node

                    map_nodes = db._get_raw_map_nodes()
                    deduped_exits: list[str] = []
                    seen_ids: set[str] = {recorded_node["id"]} if isinstance(recorded_node, dict) and recorded_node.get("id") else set()
                    for raw_exit in updated_env["nearby_exits"]:
                        raw_str = str(raw_exit).strip()
                        cleaned_exit = clean_location_display_name(raw_str)
                        if not cleaned_exit:
                            continue
                        matched = find_matching_map_node(cleaned_exit, map_nodes)
                        key = matched["id"] if matched else cleaned_exit.lower()
                        if key in seen_ids:
                            continue
                        seen_ids.add(key)
                        # Prefer canonical name for already-discovered rooms; keep cleaned phrasing for rumors
                        label = matched["name"] if (matched and matched.get("discovered")) else cleaned_exit
                        deduped_exits.append(label)
                    if deduped_exits and deduped_exits != updated_env["nearby_exits"]:
                        sync_updates["nearby_exits"] = deduped_exits
                if sync_updates:
                    db.update_environment(sync_updates)

    # 2. State changes
    sc = gm_data.get("state_changes")
    if isinstance(sc, dict) and player:
        # Skill check
        check_req = sc.get("skill_check")
        if isinstance(check_req, dict) and check_req.get("stat"):
            dc = max(5, min(25, parse_int(check_req.get("dc"), 12)))
            res = resolve_skill_check(player, str(check_req["stat"]), dc, rng=rng)
            res["reason"] = str(check_req.get("reason", "Test de compétence"))
            mechanical_notes.append({"type": "skill_check", "result": res})
            outcome = "RÉUSSITE" if res["success"] else "ÉCHEC"
            db.add_history(
                turn_number=turn_number,
                entry_type="system",
                actor_name="Règles D&D",
                content=(
                    f"Test de {res['stat']} ({res['reason']}) : "
                    f"1d20({res['d20']}) {res['modifier']:+d} = {res['total']} vs DD {res['dc']} → {outcome}"
                ),
                mechanical_data=res,
            )

        # Gold delta (bounded)
        gold_delta = parse_int(sc.get("gold_delta"), 0)
        if gold_delta != 0:
            delta = max(-50, min(100, gold_delta))
            new_gold = max(0, int(player["gold"]) + delta)
            db.update_character(player["id"], gold=new_gold)
            mechanical_notes.append({"type": "gold", "delta": delta, "new_gold": new_gold})

        # Found items
        found_items = sc.get("found_items")
        if isinstance(found_items, list):
            for raw_item in found_items[:3]:
                if isinstance(raw_item, dict) and raw_item.get("name"):
                    itype = raw_item.get("item_type", "misc")
                    if itype not in ("weapon", "armor", "shield", "consumable", "relic", "misc"):
                        itype = "misc"
                    def _opt_str(val: Any, max_len: int) -> str:
                        if val is None:
                            return ""
                        s = str(val).strip()
                        return "" if s.lower() in ("none", "null") else s[:max_len]

                    added = db.add_item(
                        player["id"],
                        {
                            "name": _opt_str(raw_item["name"], 60),
                            "item_type": itype,
                            "description": _opt_str(raw_item.get("description"), 200),
                            "quantity": max(1, min(5, parse_int(raw_item.get("quantity"), 1))),
                            "damage_dice": _opt_str(raw_item.get("damage_dice"), 10),
                            "damage_type": _opt_str(raw_item.get("damage_type"), 20),
                            "attack_stat": raw_item.get("attack_stat", "str")
                            if raw_item.get("attack_stat") in ("str", "dex", "int", "wis")
                            else "str",
                            "ac_bonus": max(0, min(2, parse_int(raw_item.get("ac_bonus"), 0))),
                            "heal_dice": _opt_str(raw_item.get("heal_dice"), 10),
                            "value_gold": max(0, min(500, parse_int(raw_item.get("value_gold"), 10))),
                        },
                    )
                    mechanical_notes.append({"type": "item_found", "item": added["name"]})

        # Companion loyalty deltas
        loyalty_map = sc.get("loyalty_changes")
        if isinstance(loyalty_map, dict):
            companions = db.get_companions(only_in_party=True)
            for comp in companions:
                for k, v in loyalty_map.items():
                    delta_raw = parse_int(v, 0)
                    if str(k).lower() in comp["name"].lower() and delta_raw != 0:
                        delta = max(-10, min(10, delta_raw))
                        db.update_character(comp["id"], loyalty=int(comp["loyalty"]) + delta)
                        mechanical_notes.append(
                            {"type": "loyalty", "companion": comp["name"], "delta": delta}
                        )

    return mechanical_notes


def narrate_combat_events(
    db: GameDatabase,
    events: list[dict[str, Any]],
    status: str,
    rewards: dict[str, Any] | None,
    llm_config: LLMConfig,
    rng: random.Random | None = None,
) -> tuple[str, str | None]:
    """Ask the LLM to narrate immutable combat events calculated by the fixed rules engine."""
    meta = db.get_meta()
    env = db.get_environment()
    lang = meta.get("language", "fr")

    if llm_config.provider == "offline":
        return _offline_combat_narration(events, env, status, rewards, lang, rng=rng), None

    facts_lines = [
        f"Lieu actuel : {env.get('location_name')} ({env.get('weather')})",
        f"Statut du combat après cet échange : {status}",
        "",
        "FAITS MÉCANIQUES IMMUABLES (issus des lancers de dés) :",
    ]
    for idx, ev in enumerate(events, 1):
        line = f"{idx}. {ev.get('summary', '')}"
        if ev.get("flavor_note"):
            line += f" [Intention du joueur : {ev['flavor_note']}]"
        facts_lines.append(line)
    recent = db.get_recent_combats(limit=1)
    if recent:
        enemies_status = ", ".join(
            f"{e['name']}: {'VIVANT' if e['is_alive'] and e['hp'] > 0 else 'MORT / VAINCU'} ({e['hp']}/{e['max_hp']} PV)"
            for e in recent[0].get("enemies", [])
        )
        if enemies_status:
            facts_lines.append(f"État final des ennemis : {enemies_status}")
    if rewards:
        facts_lines.append(f"Récompenses de victoire : {rewards.get('summary', '')}")
        for lu in rewards.get("level_ups", []):
            feats = ", ".join(f["name"] for f in lu.get("unlocked_features", []))
            extra = f" (nouvelle capacité : {feats})" if feats else ""
            facts_lines.append(
                f"Montée de niveau : {lu['character_name']} atteint le niveau {lu['new_level']} (+{lu['hp_gain']} PV max){extra}"
            )

    try:
        narration = chat_completion(
            llm_config,
            system_prompt=_combat_narration_system_prompt(lang),
            user_prompt="\n".join(facts_lines),
            expect_json=False,
        )
        return narration.strip(), None
    except LLMError as exc:
        fallback = _offline_combat_narration(events, env, status, rewards, lang, rng=rng)
        return fallback, f"LLM indisponible ({exc}) — narration générée par le chroniqueur de secours."


def _normalize_gm_response(parsed: dict[str, Any]) -> dict[str, Any] | None:
    """Normalize a parsed LLM JSON response, tolerating key typos like 'narressation'."""
    lower_map = {str(k).strip().lower(): v for k, v in parsed.items()}

    # 1. Resolve narration text even if the model misspelled 'narration'
    narration: Any = lower_map.get("narration")
    if not isinstance(narration, str) or not narration.strip():
        for alias in ("narrative", "story", "description", "recit", "récit", "texte", "text", "scene", "scène"):
            val = lower_map.get(alias)
            if isinstance(val, str) and val.strip():
                narration = val
                break
    if not isinstance(narration, str) or not narration.strip():
        for k, val in lower_map.items():
            if k.startswith("narr") and isinstance(val, str) and val.strip():
                narration = val
                break
    if not isinstance(narration, str) or not narration.strip():
        # Pick longest top-level prose string if the JSON clearly contains one
        str_vals = [v.strip() for v in lower_map.values() if isinstance(v, str) and len(v.strip()) >= 20]
        if str_vals:
            narration = max(str_vals, key=len)

    if not isinstance(narration, str) or not narration.strip():
        return None

    def _pick(*names: str, default: Any = None) -> Any:
        for n in names:
            if n in lower_map and lower_map[n] is not None:
                return lower_map[n]
        return default

    return {
        "narration": narration.strip(),
        "companion_speech": _pick("companion_speech", "companions_speech", "dialogues", "dialogue", default=[]),
        "environment_updates": _pick("environment_updates", "environment", default={}),
        "state_changes": _pick("state_changes", "changes", default={}),
        "start_combat": _pick("start_combat", "combat", default=None),
        "suggested_actions": _pick("suggested_actions", "suggestions", "actions", default=[]),
    }


def _salvage_narration_from_broken_json(raw: str) -> str | None:
    """If the LLM emitted truncated/malformed JSON starting with '{', salvage the narration value instead of showing raw JSON."""
    stripped = raw.strip()
    if not stripped.startswith("{") and "```" not in stripped:
        return None
    m = re.search(
        r'"(?:narr[a-zA-Z_]*|story|description|recit|récit|texte|text)"\s*:\s*"((?:\\.|[^"\\])*)"',
        stripped,
        re.DOTALL | re.IGNORECASE,
    )
    if not m:
        return None
    try:
        return json.loads(f'"{m.group(1)}"').strip()
    except json.JSONDecodeError:
        return m.group(1).replace('\\n', '\n').replace('\\"', '"').strip()


_ACCEPT_QUEST_RE = re.compile(
    r"\b(?:j['’]accepte|accepter\s+la\s+qu[êe]te|accept(?:e|er)?\s+(?:cette\s+|la\s+)?(?:qu[êe]te|mission)|accept\s+(?:the\s+)?quest)\b",
    re.IGNORECASE,
)
_REFUSE_QUEST_RE = re.compile(
    r"\b(?:je\s+refuse|refuser\s+(?:cette\s+|la\s+)?(?:qu[êe]te|mission)|je\s+d[ée]cline|d[ée]cliner|decline\s+(?:the\s+)?quest|refuse\s+(?:the\s+)?quest)\b",
    re.IGNORECASE,
)


def _advance_mission_on_exploration_turn(
    db: GameDatabase,
    turn_number: int,
    player_input: str,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """Advance the site mission state machine for an exploration turn.

    Returns (mission_event_or_None, narrative_directive_for_llm).
    """
    mission = db.ensure_mission_initialized(rng=rng)
    status = mission.get("status", "exploring")

    if status == "quest_proposed":
        # Allow explicit natural-language accept/refuse in addition to the UI buttons
        if _ACCEPT_QUEST_RE.search(player_input):
            quest = mission.get("quest") or {}
            opp_delay = roll_opportunity_delay(rng=rng)
            db.update_site_mission(
                mission["id"],
                status="quest_active",
                turns_since_event=0,
                turns_until_opportunity=opp_delay,
                accepted_turn=turn_number,
            )
            if quest.get("title"):
                db.set_active_quests([f"{quest.get('icon', '📜')} {quest['title']} — {quest.get('objective', '')}"])
            directive = (
                f"Le joueur vient d'ACCEPTER la quête « {quest.get('title', '')} » "
                f"(Objectif : {quest.get('objective', '')}). "
                f"Décris la réaction enthousiaste du commanditaire ou des compagnons et le début de la recherche sur le site."
            )
            return {"type": "quest_accepted", "quest": quest}, directive

        if _REFUSE_QUEST_RE.search(player_input):
            quest = mission.get("quest") or {}
            refused = list(mission.get("refused_quests") or [])
            if quest.get("key") and quest["key"] not in refused:
                refused.append(quest["key"])
            next_delay = roll_proposal_delay(rng=rng)
            db.update_site_mission(
                mission["id"],
                status="exploring",
                quest={},
                refused_quests=refused,
                turns_since_event=0,
                turns_until_proposal=next_delay,
            )
            db.set_active_quests([])
            directive = (
                f"Le joueur vient de REFUSER la quête « {quest.get('title', '')} ». "
                f"Décris brièvement le refus et laisse le groupe poursuivre son exploration libre du site."
            )
            return {"type": "quest_refused", "quest": quest}, directive

        quest = mission.get("quest") or {}
        directive = (
            f"La quête « {quest.get('title', '')} » est toujours proposée au joueur et attend sa réponse "
            f"(accepter ou refuser). Rappelle-lui brièvement son choix sans forcer sa décision."
        )
        return None, directive

    if status == "exploring":
        turns_in_site = int(mission.get("turns_in_site", 0)) + 1
        turns_since = int(mission.get("turns_since_event", 0)) + 1
        target = max(1, int(mission.get("turns_until_proposal", 2)))
        if turns_since >= target:
            chosen = pick_quest_for_site(
                mission["site_key"],
                mission.get("refused_quests") or [],
                site_name=mission.get("site_name", ""),
                rng=rng,
            )
            db.update_site_mission(
                mission["id"],
                status="quest_proposed",
                turns_in_site=turns_in_site,
                turns_since_event=0,
                proposal_count=int(mission.get("proposal_count", 0)) + 1,
                quest=chosen,
            )
            directive = (
                f"PROPOSITION DE QUÊTE OBLIGATOIRE CE TOUR : "
                f"À la fin de la scène, introduis naturellement {chosen['giver']} qui propose la quête "
                f"« {chosen['title']} ». Accroche : {chosen['proposal_hook']} "
                f"Objectif : {chosen['objective']} "
                f"Termine en demandant au joueur s'il accepte ou refuse cette quête (ne déclenche PAS de combat ce tour)."
            )
            return {"type": "quest_proposed", "quest": chosen}, directive

        db.update_site_mission(
            mission["id"],
            turns_in_site=turns_in_site,
            turns_since_event=turns_since,
        )
        return None, ""

    if status == "quest_active":
        turns_in_site = int(mission.get("turns_in_site", 0)) + 1
        turns_since = int(mission.get("turns_since_event", 0)) + 1
        target = max(1, int(mission.get("turns_until_opportunity", 3)))
        quest = mission.get("quest") or {}
        if turns_since >= target:
            quest = dict(quest)
            if not quest.get("trial"):
                quest["trial"] = get_trial_for_quest(quest, rng=rng)
            trial = quest.get("trial") or {}
            db.update_site_mission(
                mission["id"],
                status="opportunity_ready",
                turns_in_site=turns_in_site,
                turns_since_event=0,
                opportunity_turn=turn_number,
                quest=quest,
            )
            directive = (
                f"OPPORTUNITÉ DÉCISIVE & ÉPREUVE FINALE DE MISSION CE TOUR : "
                f"Pour la quête « {quest.get('title', '')} » (Objectif : {quest.get('objective', '')}), "
                f"le joueur atteint enfin l'opportunité de conclure la mission ! "
                f"Situation : {quest.get('opportunity_hook', '')} "
                f"Épreuve finale à relever ({trial.get('badge', 'Épreuve finale')} — {trial.get('title', '')}) : "
                f"{trial.get('prompt', '')} "
                f"Décris cette découverte et cette épreuve de manière dramatique et laisse le joueur choisir comment la relever (ne déclenche PAS de combat automatique)."
            )
            return {"type": "opportunity_ready", "quest": quest}, directive

        db.update_site_mission(
            mission["id"],
            turns_in_site=turns_in_site,
            turns_since_event=turns_since,
        )
        directive = (
            f"Le groupe poursuit la quête « {quest.get('title', '')} » (Objectif : {quest.get('objective', '')}). "
            f"Fais progresser la piste avec des indices ou découvertes intermédiaires, sans conclure définitivement la quête ce tour."
        )
        return None, directive

    if status == "opportunity_ready":
        turns_in_site = int(mission.get("turns_in_site", 0)) + 1
        db.update_site_mission(mission["id"], turns_in_site=turns_in_site)
        quest = mission.get("quest") or {}
        directive = (
            f"L'opportunité de compléter la quête « {quest.get('title', '')} » est toujours immédiatement "
            f"à portée du joueur ({quest.get('opportunity_hook', '')}). Rappelle-lui qu'il peut accomplir l'objectif maintenant."
        )
        return None, directive

    return None, ""


def process_exploration_turn(
    db: GameDatabase,
    player_input: str,
    llm_config: LLMConfig,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Process a free-form player action during exploration."""
    if db.get_active_combat():
        raise ValueError("Un combat est en cours : utilisez les actions tactiques de combat.")
    meta = db.get_meta()
    if meta.get("mode") == "gameover":
        raise ValueError("Cette partie est terminée (héros tombé au combat).")
    if meta.get("mode") == "mission_complete":
        raise ValueError("La mission sur ce site est accomplie : choisissez un nouveau site à explorer.")

    player = db.get_player()
    turn_number = db.increment_turn()
    db.add_history(
        turn_number=turn_number,
        entry_type="player_action",
        actor_name=player["name"] if player else "Joueur",
        content=player_input.strip(),
    )

    # Advance deterministic site mission state machine before narration
    mission_event, mission_directive = _advance_mission_on_exploration_turn(
        db, turn_number, player_input.strip(), rng=rng
    )

    warning: str | None = None
    lang = meta.get("language", "fr")

    if llm_config.provider == "offline":
        gm_data = _offline_exploration_response(
            db, player_input, rng=rng, mission_event=mission_event
        )
    else:
        state_context = _format_state_for_prompt(db, mission_directive=mission_directive)
        user_prompt = (
            f"{state_context}\n\n"
            f"=== ACTION DU JOUEUR (Tour {turn_number}) ===\n"
            f"{player_input.strip()}\n\n"
            f"Réponds en JSON strict."
        )
        try:
            raw = chat_completion(
                llm_config,
                system_prompt=_exploration_system_prompt(lang),
                user_prompt=user_prompt,
                expect_json=True,
            )
            parsed = extract_json_object(raw)
            normalized = _normalize_gm_response(parsed) if parsed else None
            if normalized:
                gm_data = normalized
            else:
                salvaged = _salvage_narration_from_broken_json(raw)
                # Model returned plain prose or truncated JSON: never dump raw JSON into the chronicle
                gm_data = {
                    "narration": salvaged or raw.strip(),
                    "companion_speech": [],
                    "environment_updates": {},
                    "state_changes": {},
                    "start_combat": None,
                    "suggested_actions": [
                        "Observer les environs avec prudence",
                        "Avancer dans les ruines",
                        "Parler à vos compagnons",
                    ],
                }
        except LLMError as exc:
            warning = f"LLM indisponible ({exc}) — tour géré par le chroniqueur de secours."
            gm_data = _offline_exploration_response(
                db, player_input, rng=rng, mission_event=mission_event
            )

    # Avoid preempting a quest proposal or completion opportunity with a random LLM ambush on the exact same turn
    if mission_event and mission_event.get("type") in ("quest_proposed", "opportunity_ready"):
        gm_data["start_combat"] = None

    # Apply bounded mechanical effects (never allow a malformed optional field to drop the narration)
    try:
        mech_notes = _apply_exploration_effects(db, turn_number, gm_data, rng=rng)
    except Exception as exc:
        mech_notes = []
        warning = warning or f"Certains effets secondaires du LLM ont été ignorés ({exc})."

    # Log DM narration
    raw_suggested = gm_data.get("suggested_actions")
    suggested = (
        [str(s).strip() for s in raw_suggested if str(s).strip()]
        if isinstance(raw_suggested, list)
        else []
    )
    db.add_history(
        turn_number=turn_number,
        entry_type="narration",
        actor_name="Maître du Jeu",
        content=str(gm_data.get("narration", "")).strip(),
        mechanical_data={"effects": mech_notes, "suggested_actions": suggested[:4]},
    )

    # Log companion dialogue
    comp_speeches = gm_data.get("companion_speech")
    if isinstance(comp_speeches, list):
        for speech in comp_speeches[:2]:
            if isinstance(speech, dict) and speech.get("name") and speech.get("line"):
                db.add_history(
                    turn_number=turn_number,
                    entry_type="companion_dialogue",
                    actor_name=str(speech["name"]),
                    content=str(speech["line"]),
                )

    # Log structured mission milestones clearly in the chronicle
    if mission_event:
        mtype = mission_event.get("type")
        q = mission_event.get("quest") or {}
        if mtype == "quest_proposed":
            db.add_history(
                turn_number=turn_number,
                entry_type="system",
                actor_name="Quête Proposée",
                content=(
                    f"{q.get('icon', '📜')} **Nouvelle quête proposée — {q.get('title', '')}** : "
                    f"{q.get('objective', '')} (Acceptez ou refusez via le panneau de mission)."
                ),
                mechanical_data={"mission_event": "quest_proposed", "quest_key": q.get("key")},
            )
        elif mtype == "opportunity_ready":
            db.add_history(
                turn_number=turn_number,
                entry_type="system",
                actor_name="Opportunité de Mission",
                content=(
                    f"✨ **Opportunité de compléter la quête — {q.get('title', '')}** : "
                    f"{q.get('opportunity_hook', '')}"
                ),
                mechanical_data={"mission_event": "opportunity_ready", "quest_key": q.get("key")},
            )
        elif mtype == "quest_accepted":
            db.add_history(
                turn_number=turn_number,
                entry_type="system",
                actor_name="Quête Acceptée",
                content=f"✅ **Quête acceptée — {q.get('title', '')}** : {q.get('objective', '')}",
                mechanical_data={"mission_event": "quest_accepted", "quest_key": q.get("key")},
            )
        elif mtype == "quest_refused":
            db.add_history(
                turn_number=turn_number,
                entry_type="system",
                actor_name="Quête Refusée",
                content=f"❌ Vous refusez la quête « {q.get('title', '')} ». Une autre quête vous sera proposée plus tard.",
                mechanical_data={"mission_event": "quest_refused", "quest_key": q.get("key")},
            )

    # Trigger fixed-rule combat if requested by GM
    combat_trigger = gm_data.get("start_combat")
    if isinstance(combat_trigger, dict) and combat_trigger.get("enemies"):
        enemies_spec = combat_trigger["enemies"]
        if isinstance(enemies_spec, str):
            enemies_spec = [enemies_spec]
        if isinstance(enemies_spec, list) and enemies_spec:
            started = start_combat(db, enemies_spec, turn_number=turn_number, rng=rng)
            init_str = " → ".join(
                f"{e['name']} ({e['initiative']})" for e in started["initiative_order"]
            )
            db.add_history(
                turn_number=turn_number,
                entry_type="combat_mechanics",
                actor_name="Moteur de Combat",
                content=f"⚔️ Le combat s'engage ! Ordre d'initiative : {init_str}",
                mechanical_data={
                    "initiative_order": started["initiative_order"],
                    "events": started["events"],
                    "status": started["status"],
                },
            )
            if started["events"]:
                narration, warn2 = narrate_combat_events(
                    db,
                    started["events"],
                    started["status"],
                    started["rewards"],
                    llm_config,
                    rng=rng,
                )
                warning = warning or warn2
                db.add_history(
                    turn_number=turn_number,
                    entry_type="combat_narration",
                    actor_name="Maître du Jeu",
                    content=narration,
                )

    return {"state": db.get_full_state(), "warning": warning, "mission_event": mission_event}


def _complete_site_mission(
    db: GameDatabase,
    mission: dict[str, Any],
    turn_number: int,
    llm_config: LLMConfig,
    resolution_note: str = "",
    bonus_xp: int = 0,
    bonus_gold: int = 0,
    bonus_loyalty: int = 0,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], str | None]:
    """Finalize a site's quest objective, grant D&D rewards, and mark the site mission complete."""
    quest = mission.get("quest") or {}
    reward_xp = int(quest.get("reward_xp", 180)) + max(0, int(bonus_xp))
    reward_gold = max(0, int(quest.get("reward_gold", 45)) + int(bonus_gold))
    reward_item_spec = quest.get("reward_item")

    player = db.get_player()
    companions = db.get_companions(only_in_party=True)
    level_ups: list[dict[str, Any]] = []
    added_item_name = ""

    if player:
        db.update_character(
            player["id"],
            xp=int(player["xp"]) + reward_xp,
            gold=int(player["gold"]) + reward_gold,
        )
        lu = check_level_up(db, player["id"])
        if lu:
            level_ups.append(lu)
        if isinstance(reward_item_spec, dict) and reward_item_spec.get("name"):
            added = db.add_item(player["id"], dict(reward_item_spec))
            added_item_name = added["name"]

    loyalty_gain = 5 + int(bonus_loyalty)
    for comp in companions:
        if comp.get("is_alive"):
            db.update_character(
                comp["id"],
                xp=int(comp["xp"]) + reward_xp,
                loyalty=max(0, min(100, int(comp["loyalty"]) + loyalty_gain)),
            )
            lu = check_level_up(db, comp["id"])
            if lu:
                level_ups.append(lu)

    reward_bits = [f"+{reward_xp} XP", f"+{reward_gold} po"]
    if added_item_name:
        reward_bits.append(f"Objet : {added_item_name}")
    reward_summary = " • ".join(reward_bits)
    completion_summary = (
        f"Mission accomplie à {mission.get('site_name')} : {quest.get('title', 'Objectif du site')} "
        f"({reward_summary})."
    )

    db.update_site_mission(
        mission["id"],
        status="completed",
        awaiting_guardian_combat=False,
        completed_turn=turn_number,
        completion_summary=completion_summary,
    )
    db.set_active_quests([])
    db.update_meta(mode="mission_complete")

    # Narrate victorious mission conclusion
    meta = db.get_meta()
    lang = meta.get("language", "fr")
    warning: str | None = None
    fallback_epilogue = (
        f"Sous le ciel tourmenté de **{mission.get('site_name')}**, vous parvenez enfin au terme de "
        f"votre quête : **{quest.get('title', 'Objectif accompli')}** ! "
        f"{resolution_note + ' ' if resolution_note else ''}"
        f"Votre groupe reprend son souffle parmi les ruines conquises — cette expédition est désormais "
        f"inscrite dans les chroniques de Fractardom, et de nouveaux sites vous attendent au-delà des marches."
    )
    if llm_config.provider == "offline":
        epilogue = fallback_epilogue
    else:
        try:
            sys_p = (
                "Write a vivid, triumphant 2-paragraph dark-fantasy epilogue in English."
                if lang == "en"
                else "Écris un épilogue triomphant et immersif (2 paragraphes courts) en français sombre style Donjons et Dragons. Ne renvoie PAS de JSON."
            )
            usr_p = (
                f"Site : {mission.get('site_name')} ({mission.get('region')})\n"
                f"Quête accomplie : {quest.get('title')} — {quest.get('objective')}\n"
                f"Résolution : {resolution_note or 'Objectif sécurisé avec brio.'}\n"
                f"Récompenses : {reward_summary}\n"
                f"Décris la réussite finale de la mission et la satisfaction du groupe."
            )
            epilogue = chat_completion(
                llm_config,
                system_prompt=sys_p,
                user_prompt=usr_p,
                expect_json=False,
            ).strip() or fallback_epilogue
        except LLMError as exc:
            warning = f"LLM indisponible ({exc}) — épilogue généré par le chroniqueur de secours."
            epilogue = fallback_epilogue

    db.add_history(
        turn_number=turn_number,
        entry_type="narration",
        actor_name="Maître du Jeu",
        content=epilogue,
    )
    db.add_history(
        turn_number=turn_number,
        entry_type="system",
        actor_name="Mission Accomplie",
        content=f"🏆 **{completion_summary}**",
        mechanical_data={
            "mission_event": "mission_completed",
            "quest_key": quest.get("key"),
            "reward_xp": reward_xp,
            "reward_gold": reward_gold,
            "reward_item": added_item_name,
            "level_ups": level_ups,
        },
    )
    if level_ups:
        db.add_history(
            turn_number=turn_number,
            entry_type="system",
            actor_name="Montée de Niveau",
            content="\n".join(_format_level_up_line(lu) for lu in level_ups),
            mechanical_data={"level_ups": level_ups},
        )

    return {
        "completed": True,
        "quest_title": quest.get("title", ""),
        "reward_xp": reward_xp,
        "reward_gold": reward_gold,
        "reward_item": added_item_name,
        "level_ups": level_ups,
        "summary": completion_summary,
    }, warning


def respond_to_quest_proposal(
    db: GameDatabase,
    *,
    accept: bool,
    llm_config: LLMConfig,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Accept or refuse the currently proposed site quest."""
    if db.get_active_combat():
        raise ValueError("Impossible de répondre à une quête pendant un combat.")
    mission = db.ensure_mission_initialized(rng=rng)
    if mission.get("status") != "quest_proposed":
        raise ValueError("Aucune proposition de quête n'est actuellement en attente.")

    quest = mission.get("quest") or {}
    turn_number = int(db.get_meta().get("turn_number", 0))

    if accept:
        opp_delay = roll_opportunity_delay(rng=rng)
        db.update_site_mission(
            mission["id"],
            status="quest_active",
            turns_since_event=0,
            turns_until_opportunity=opp_delay,
            accepted_turn=turn_number,
        )
        db.set_active_quests([f"{quest.get('icon', '📜')} {quest.get('title', '')} — {quest.get('objective', '')}"])
        db.add_history(
            turn_number=turn_number,
            entry_type="system",
            actor_name="Quête Acceptée",
            content=(
                f"✅ **Quête acceptée — {quest.get('icon', '📜')} {quest.get('title', '')}** : "
                f"{quest.get('objective', '')}\n"
                f"Poursuivez votre exploration du site pour déceler une opportunité de compléter la mission."
            ),
            mechanical_data={
                "mission_event": "quest_accepted",
                "quest_key": quest.get("key"),
            },
        )
        decision = "accepted"
    else:
        refused = list(mission.get("refused_quests") or [])
        if quest.get("key") and quest["key"] not in refused:
            refused.append(quest["key"])
        next_delay = roll_proposal_delay(rng=rng)
        db.update_site_mission(
            mission["id"],
            status="exploring",
            quest={},
            refused_quests=refused,
            turns_since_event=0,
            turns_until_proposal=next_delay,
        )
        db.set_active_quests([])
        db.add_history(
            turn_number=turn_number,
            entry_type="system",
            actor_name="Quête Refusée",
            content=(
                f"❌ Vous déclinez la quête « **{quest.get('title', '')}** ». "
                f"Vous reprenez l'exploration libre — une autre quête vous sera proposée plus tard."
            ),
            mechanical_data={
                "mission_event": "quest_refused",
                "quest_key": quest.get("key"),
            },
        )
        decision = "refused"

    return {"state": db.get_full_state(), "decision": decision}


def attempt_quest_completion(
    db: GameDatabase,
    *,
    approach: str = "trial",
    choice_key: str = "",
    llm_config: LLMConfig,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve the climax final trial ('boss_combat', 'riddle', 'dilemma', 'gauntlet') before mission completion."""
    if db.get_active_combat():
        raise ValueError("Un combat est déjà en cours.")
    mission = db.ensure_mission_initialized(rng=rng)
    if mission.get("status") != "opportunity_ready":
        raise ValueError("Aucune opportunité de complétion de quête n'est disponible pour le moment.")

    quest = dict(mission.get("quest") or {})
    trial = get_trial_for_quest(quest, rng=rng)
    if not quest.get("trial"):
        quest["trial"] = trial
        db.update_site_mission(mission["id"], quest=quest)

    clean_approach = (approach or "trial").lower().strip()
    clean_choice = (choice_key or "").strip()

    if clean_approach == "defer":
        retry_delay = roll_retry_opportunity_delay(rng=rng)
        turn_number = int(db.get_meta().get("turn_number", 0))
        db.update_site_mission(
            mission["id"],
            status="quest_active",
            turns_since_event=0,
            turns_until_opportunity=retry_delay,
        )
        db.add_history(
            turn_number=turn_number,
            entry_type="system",
            actor_name="Mission Reportée",
            content=(
                f"⏳ Vous choisissez de ne pas affronter l'épreuve de « {quest.get('title', '')} » tout de suite. "
                f"Une nouvelle opportunité se présentera au fil de votre exploration."
            ),
            mechanical_data={"mission_event": "opportunity_deferred"},
        )
        return {"state": db.get_full_state(), "outcome": "deferred", "warning": None}

    turn_number = db.increment_turn()
    player = db.get_player()
    companions = [c for c in db.get_companions(only_in_party=True) if c.get("is_alive")]
    warning: str | None = None

    def _apply_safe_hp_cost(char: dict[str, Any], loss: int) -> int:
        if loss <= 0:
            return 0
        hp_before = int(char["hp"])
        hp_after = max(1, hp_before - loss)
        actual = hp_before - hp_after
        if actual > 0:
            db.update_character(char["id"], hp=hp_after)
        return actual

    def _launch_trial_combat(
        enemies_spec: list[Any],
        reason_text: str,
        *,
        bonus_xp: int = 0,
        bonus_loyalty: int = 0,
        outcome_label: str = "boss_combat",
    ) -> dict[str, Any]:
        nonlocal warning
        updated_q = dict(quest)
        updated_q["pending_trial_bonus"] = {
            "bonus_xp": int(bonus_xp),
            "bonus_loyalty": int(bonus_loyalty),
        }
        db.update_site_mission(mission["id"], awaiting_guardian_combat=True, quest=updated_q)
        started = start_combat(db, enemies_spec or ["orc_marauder"], turn_number=turn_number, rng=rng)
        init_str = " → ".join(
            f"{e['name']} ({e['initiative']})" for e in started["initiative_order"]
        )
        enemy_names = ", ".join(e["name"] for e in started["enemies"])
        db.add_history(
            turn_number=turn_number,
            entry_type="combat_mechanics",
            actor_name="Épreuve Finale — Boss",
            content=(
                f"⚔️ {reason_text} ({enemy_names}) ! "
                f"Triomphez de cet affrontement majeur pour accomplir « {quest.get('title', '')} » ! Initiative : {init_str}"
            ),
            mechanical_data={
                "initiative_order": started["initiative_order"],
                "events": started["events"],
                "status": started["status"],
                "mission_guardian": True,
            },
        )
        if started["events"]:
            narr, warn2 = narrate_combat_events(
                db,
                started["events"],
                started["status"],
                started["rewards"],
                llm_config,
                rng=rng,
            )
            warning = warning or warn2
        else:
            narr = (
                f"{reason_text} **{enemy_names}** se dresse devant l'objectif de « {quest.get('title', '')} » — "
                f"éliminez cette menace redoutable pour mener la mission à bien !"
            )
        db.add_history(
            turn_number=turn_number,
            entry_type="combat_narration",
            actor_name="Maître du Jeu",
            content=narr,
        )
        return {"state": db.get_full_state(), "outcome": outcome_label, "warning": warning}

    def _default_hard_enemies() -> list[Any]:
        if trial.get("enemies"):
            return list(trial["enemies"])
        if trial.get("fallback_enemies"):
            return list(trial["fallback_enemies"])
        for ch in trial.get("choices") or []:
            eff = ch.get("effect") or {}
            if eff.get("enemies"):
                return list(eff["enemies"])
        base = list(quest.get("guardian_enemies") or ["orc_marauder"])
        lead = base[0] if isinstance(base[0], str) else "orc_marauder"
        return [
            {"key": lead, "name": "Gardien d'Élite (Boss)", "hp": 26, "ac": 14},
            *(base[1:] or ["ruin_scavenger"]),
        ]

    # Explicit combat override (available on riddles/gauntlets/boss fights)
    if clean_approach == "fight":
        db.add_history(
            turn_number=turn_number,
            entry_type="player_action",
            actor_name=player["name"] if player else "Joueur",
            content=f"J'engage le combat final pour accomplir « {quest.get('title', '')} ».",
        )
        return _launch_trial_combat(
            _default_hard_enemies(),
            "Épreuve finale par les armes !",
            bonus_xp=int(trial.get("bonus_xp", 60)),
            outcome_label="boss_combat",
        )

    trial_type = str(trial.get("type") or "boss_combat")

    # 1. BOSS COMBAT TRIAL (harder-than-average climax fight required)
    if trial_type == "boss_combat":
        db.add_history(
            turn_number=turn_number,
            entry_type="player_action",
            actor_name=player["name"] if player else "Joueur",
            content=f"Je relève le combat de boss — {trial.get('title', quest.get('title', ''))}",
        )
        return _launch_trial_combat(
            _default_hard_enemies(),
            f"Épreuve finale — {trial.get('title', 'Combat de Boss')}",
            bonus_xp=int(trial.get("bonus_xp", 60)),
            outcome_label="boss_combat",
        )

    # 2. RIDDLE TRIAL (solve ancient enigma; wrong answer triggers trap + tough guardian combat)
    if trial_type == "riddle":
        choices = list(trial.get("choices") or [])
        chosen_opt = next((c for c in choices if c.get("key") == clean_choice), None)
        if not chosen_opt:
            raise ValueError("Choisissez une réponse à l'énigme pour relever l'épreuve.")
        db.add_history(
            turn_number=turn_number,
            entry_type="player_action",
            actor_name=player["name"] if player else "Joueur",
            content=f"Réponse à l'énigme ({trial.get('title', '')}) : « {chosen_opt['label']} »",
        )
        if chosen_opt["key"] == trial.get("correct_key"):
            bonus_xp = int(trial.get("bonus_xp", 50))
            db.add_history(
                turn_number=turn_number,
                entry_type="system",
                actor_name="Énigme Résolue",
                content=(
                    f"🧩 **Bonne réponse : « {chosen_opt['label']} » !** "
                    f"Le sceau ancien cède dans un cliquetis solennel (+{bonus_xp} XP bonus d'ingéniosité)."
                ),
                mechanical_data={"trial_type": "riddle", "solved": True, "choice": chosen_opt["key"]},
            )
            comp_res, warn = _complete_site_mission(
                db,
                mission,
                turn_number,
                llm_config,
                resolution_note=f"Énigme ancienne résolue du premier coup (« {chosen_opt['label']} »).",
                bonus_xp=bonus_xp,
                rng=rng,
            )
            return {
                "state": db.get_full_state(),
                "outcome": "completed",
                "trial_result": {"type": "riddle", "solved": True},
                "mission_result": comp_res,
                "warning": warn,
            }

        # Wrong answer -> trap damage + tough guardian combat!
        trap_roll = roll_dice(str(trial.get("trap_damage_dice") or "1d6"), rng=rng)
        hp_lost = _apply_safe_hp_cost(player, trap_roll["total"]) if player else 0
        db.add_history(
            turn_number=turn_number,
            entry_type="system",
            actor_name="Piège de l'Énigme",
            content=(
                f"💥 **Mauvaise réponse (« {chosen_opt['label']} ») !** "
                f"Une décharge du sceau vous inflige {hp_lost} PV de dégâts ({trap_roll['expression']}) "
                f"et réveille les gardiens de l'objectif !"
            ),
            mechanical_data={"trial_type": "riddle", "solved": False, "trap_damage": hp_lost},
        )
        res = _launch_trial_combat(
            _default_hard_enemies(),
            "L'échec à l'énigme réveille les gardiens d'élite",
            bonus_xp=30,
            outcome_label="riddle_failed_combat",
        )
        res["trial_result"] = {"type": "riddle", "solved": False, "trap_damage": hp_lost}
        return res

    # 3. HARD DILEMMA TRIAL (real mechanical trade-offs: HP, gold, companion loyalty, or boss fight)
    if trial_type == "dilemma":
        choices = list(trial.get("choices") or [])
        chosen_opt = next((c for c in choices if c.get("key") == clean_choice), None)
        if not chosen_opt:
            raise ValueError("Sélectionnez une décision pour résoudre ce dilemme.")
        effect = chosen_opt.get("effect") or {}
        if effect.get("kind") == "boss_combat":
            db.add_history(
                turn_number=turn_number,
                entry_type="player_action",
                actor_name=player["name"] if player else "Joueur",
                content=f"Décision finale : {chosen_opt['label']}",
            )
            return _launch_trial_combat(
                list(effect.get("enemies") or _default_hard_enemies()),
                f"Vous refusez tout compromis ({chosen_opt['label']})",
                bonus_xp=int(effect.get("bonus_xp", 70)),
                bonus_loyalty=int(effect.get("bonus_loyalty", 10)),
                outcome_label="boss_combat",
            )

        gold_delta = int(effect.get("gold_delta", 0))
        if gold_delta < 0 and player and int(player["gold"]) < abs(gold_delta):
            raise ValueError(
                f"Vous n'avez pas assez d'or ({player['gold']} po disponibles, {abs(gold_delta)} po requis). Choisissez une autre option."
            )

        db.add_history(
            turn_number=turn_number,
            entry_type="player_action",
            actor_name=player["name"] if player else "Joueur",
            content=f"Décision finale : {chosen_opt['label']}",
        )

        consequences: list[str] = []
        if player and int(effect.get("player_hp_delta", 0)) < 0:
            lost = _apply_safe_hp_cost(player, abs(int(effect["player_hp_delta"])))
            consequences.append(f"{player['name']} -{lost} PV")
        if int(effect.get("party_hp_delta", 0)) < 0:
            cost = abs(int(effect["party_hp_delta"]))
            if player:
                _apply_safe_hp_cost(player, cost)
            for c in companions:
                _apply_safe_hp_cost(c, cost)
            consequences.append(f"Groupe -{cost} PV")
        if gold_delta != 0 and player:
            new_gold = max(0, int(player["gold"]) + gold_delta)
            db.update_character(player["id"], gold=new_gold)
            consequences.append(f"{gold_delta:+d} po")

        loyalty_delta = int(effect.get("loyalty_delta", 0))
        if loyalty_delta != 0:
            for c in companions:
                db.update_character(c["id"], loyalty=max(0, min(100, int(c["loyalty"]) + loyalty_delta)))
            consequences.append(f"Loyauté compagnons {loyalty_delta:+d}")

        db.add_history(
            turn_number=turn_number,
            entry_type="system",
            actor_name="Décision Difficile",
            content=(
                f"⚖️ **{chosen_opt['label']}** — "
                f"{effect.get('resolution', '')}"
                + (f" ({' • '.join(consequences)})" if consequences else "")
            ),
            mechanical_data={"trial_type": "dilemma", "choice": chosen_opt["key"], "consequences": consequences},
        )
        # Skip the default +5 loyalty bump when the player chose a ruthless negative-loyalty option
        extra_loyalty = -5 if loyalty_delta < 0 else 0
        comp_res, warn = _complete_site_mission(
            db,
            mission,
            turn_number,
            llm_config,
            resolution_note=str(effect.get("resolution") or chosen_opt["label"]),
            bonus_loyalty=extra_loyalty,
            rng=rng,
        )
        return {
            "state": db.get_full_state(),
            "outcome": "completed",
            "trial_result": {"type": "dilemma", "choice": chosen_opt["key"], "consequences": consequences},
            "mission_result": comp_res,
            "warning": warn,
        }

    # 4. GAUNTLET TRIAL (high-DC multi-stat tactical challenge; failure triggers trap + tough guardian combat)
    options = list(trial.get("options") or [])
    chosen_opt = next((o for o in options if o.get("key") == clean_choice), options[0] if options else None)
    stat = str((chosen_opt or {}).get("stat") or quest.get("check_stat") or "wis")
    dc = int((chosen_opt or {}).get("dc") or max(13, int(quest.get("check_dc", 13))))
    opt_label = str((chosen_opt or {}).get("label") or quest.get("complete_action_label") or "Relever l'épreuve")

    db.add_history(
        turn_number=turn_number,
        entry_type="player_action",
        actor_name=player["name"] if player else "Joueur",
        content=f"{opt_label} — {quest.get('title', '')}",
    )
    assert player is not None
    check = resolve_skill_check(player, stat, dc, proficient=bool(companions), rng=rng)
    outcome_lbl = "RÉUSSITE" if check["success"] else "ÉCHEC"
    db.add_history(
        turn_number=turn_number,
        entry_type="system",
        actor_name="Épreuve Finale",
        content=(
            f"🎲 {opt_label} (Test de {check['stat']}) : "
            f"1d20({check['d20']}) {check['modifier']:+d} = {check['total']} vs DD {check['dc']} → {outcome_lbl}"
        ),
        mechanical_data=check,
    )

    if check["success"]:
        comp_res, warn = _complete_site_mission(
            db,
            mission,
            turn_number,
            llm_config,
            resolution_note=f"Épreuve périlleuse réussie ({opt_label}, {check['total']} vs DD {check['dc']}).",
            bonus_xp=40,
            rng=rng,
        )
        return {
            "state": db.get_full_state(),
            "outcome": "completed",
            "skill_check": check,
            "trial_result": {"type": "gauntlet", "success": True},
            "mission_result": comp_res,
            "warning": warn,
        }

    # Gauntlet check failed -> trap damage + tough guardian combat!
    trap_roll = roll_dice(str(trial.get("trap_damage_dice") or "1d6"), rng=rng)
    hp_lost = _apply_safe_hp_cost(player, trap_roll["total"])
    db.add_history(
        turn_number=turn_number,
        entry_type="system",
        actor_name="Piège Déclenché",
        content=(
            f"💥 L'épreuve échoue ! Un piège vous inflige {hp_lost} PV de dégâts ({trap_roll['expression']}) "
            f"et les gardiens d'élite fondent sur vous !"
        ),
        mechanical_data={"trial_type": "gauntlet", "success": False, "trap_damage": hp_lost},
    )
    res = _launch_trial_combat(
        _default_hard_enemies(),
        f"L'échec de l'épreuve ({check['total']} vs DD {check['dc']}) alerte les gardiens d'élite",
        bonus_xp=30,
        outcome_label="gauntlet_failed_combat",
    )
    res["skill_check"] = check
    res["trial_result"] = {"type": "gauntlet", "success": False, "trap_damage": hp_lost}
    return res


def depart_for_new_site(
    db: GameDatabase,
    *,
    site_key: str,
    llm_config: LLMConfig,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Start a fresh site exploration mission on another Fractardom site, keeping hero/companions/loot."""
    if db.get_active_combat():
        raise ValueError("Terminez le combat avant de partir vers un autre site.")
    meta = db.get_meta()
    if meta.get("mode") == "gameover":
        raise ValueError("Votre héros est tombé au combat.")

    site = get_site_template(site_key)
    prev_env = db.get_environment()
    next_day = int(prev_env.get("day_number", 1)) + 1
    turn_number = db.increment_turn()

    # Fresh day of travel: restore daily ability uses and update environment to the new site
    db.reset_party_ability_uses()
    new_env = {
        "region": site["region"],
        "location_name": site["location_name"],
        "location_description": site["location_description"],
        "weather": site["weather"],
        "time_of_day": site["time_of_day"],
        "day_number": next_day,
        "danger_level": int(site.get("danger_level", 2)),
        "active_quests": [],
        "world_flags": prev_env.get("world_flags", {}),
        "nearby_exits": site.get("nearby_exits", []),
        "notable_features": site.get("notable_features", []),
    }
    db.init_environment(new_env)
    db.record_map_location(
        name=site["location_name"],
        region=site["region"],
        description=site["location_description"],
        danger_level=int(site.get("danger_level", 2)),
        turn_number=turn_number,
        previous_location_name=prev_env.get("location_name", ""),
        nearby_exits=site.get("nearby_exits", []),
    )
    db.create_site_mission(
        site_key=site["key"],
        site_name=site["location_name"],
        region=site["region"],
        turns_until_proposal=roll_proposal_delay(rng=rng),
        started_turn=turn_number,
    )
    db.update_meta(mode="exploration")

    db.add_history(
        turn_number=turn_number,
        entry_type="system",
        actor_name="Nouvelle Expédition",
        content=(
            f"🗺️ **Jour {next_day} — Arrivée à {site['location_name']}** ({site['region']}). "
            f"Toutes vos capacités journalières ont été rechargées durant le voyage. "
            f"Explorez les lieux pour découvrir un nouvel objectif de mission."
        ),
        mechanical_data={"mission_event": "site_started", "site_key": site["key"]},
    )
    db.add_history(
        turn_number=turn_number,
        entry_type="narration",
        actor_name="Maître du Jeu",
        content=(
            f"Après une marche éprouvante à travers les terres fracturées, votre groupe atteint "
            f"**{site['location_name']}** ({site['region']}).\n\n"
            f"{site['location_description']}\n\n"
            f"Par où commencez-vous votre exploration ?"
        ),
        mechanical_data={
            "suggested_actions": [
                f"Examiner les abords de {site['location_name']}",
                f"Avancer vers {site['nearby_exits'][0]}" if site.get("nearby_exits") else "Avancer dans les ruines",
                "Consulter vos compagnons sur les dangers du lieu",
            ]
        },
    )
    return {"state": db.get_full_state()}


def _format_level_up_line(lu: dict[str, Any]) -> str:
    parts = [
        f"⭐ **{lu['character_name']}** passe au **niveau {lu['new_level']}** (+{lu['hp_gain']} PV max → {lu['new_max_hp']} PV)"
    ]
    if lu.get("new_level", 0) >= 5 and lu.get("new_proficiency_bonus"):
        parts.append(f"Maîtrise +{lu['new_proficiency_bonus']}")
    for feat in lu.get("unlocked_features", []):
        kind_lbl = "Capacité active" if feat.get("kind") == "active" else "Passif"
        parts.append(f"✨ {feat['name']} ({kind_lbl}) : {feat['description']}")
    return " — ".join(parts)


def process_combat_turn(
    db: GameDatabase,
    action_type: str,
    llm_config: LLMConfig,
    target_id: str | None = None,
    item_id: str | None = None,
    ability_key: str | None = None,
    flavor_note: str = "",
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Execute deterministic combat rules first, then ask the LLM to improvise narration."""
    turn_number = db.increment_turn()

    # 1. Fixed deterministic D&D combat rules
    result = resolve_player_combat_turn(
        db,
        action_type=action_type,
        turn_number=turn_number,
        target_id=target_id,
        item_id=item_id,
        ability_key=ability_key,
        flavor_note=flavor_note,
        rng=rng,
    )

    events = result["events"]
    status = result["status"]
    rewards = result["rewards"]

    # 2. Persist exact mechanical breakdown in SQLite history
    summary_lines = [ev.get("summary", "") for ev in events if ev.get("summary")]
    level_up_lines: list[str] = []
    if rewards and rewards.get("summary"):
        summary_lines.append(f"🏆 {rewards['summary']}")
        for lu in rewards.get("level_ups", []):
            line = _format_level_up_line(lu)
            summary_lines.append(line)
            level_up_lines.append(line)

    db.add_history(
        turn_number=turn_number,
        entry_type="combat_mechanics",
        actor_name="Règles de Combat",
        content="\n".join(summary_lines),
        mechanical_data={
            "events": events,
            "status": status,
            "rewards": rewards,
        },
    )

    # 3. LLM improvises vivid narration grounded strictly in the immutable rules result
    narration, warning = narrate_combat_events(
        db,
        events=events,
        status=status,
        rewards=rewards,
        llm_config=llm_config,
        rng=rng,
    )
    db.add_history(
        turn_number=turn_number,
        entry_type="combat_narration",
        actor_name="Maître du Jeu",
        content=narration,
    )

    if level_up_lines:
        db.add_history(
            turn_number=turn_number,
            entry_type="system",
            actor_name="Montée de Niveau",
            content="\n".join(level_up_lines),
            mechanical_data={"level_ups": rewards.get("level_ups", []) if rewards else []},
        )

    # Check if this combat was guarding the site's mission objective
    mission_result: dict[str, Any] | None = None
    active_mission = db.get_active_mission()
    if active_mission and active_mission.get("awaiting_guardian_combat"):
        if status == "victory":
            pending_bonus = (active_mission.get("quest") or {}).get("pending_trial_bonus") or {}
            mission_result, m_warn = _complete_site_mission(
                db,
                active_mission,
                turn_number,
                llm_config,
                resolution_note="Les gardiens de l'épreuve finale ont été vaincus au combat.",
                bonus_xp=int(pending_bonus.get("bonus_xp", 0)),
                bonus_loyalty=int(pending_bonus.get("bonus_loyalty", 0)),
                rng=rng,
            )
            warning = warning or m_warn
        elif status == "fled":
            db.update_site_mission(
                active_mission["id"],
                status="quest_active",
                awaiting_guardian_combat=False,
                turns_since_event=0,
                turns_until_opportunity=roll_retry_opportunity_delay(rng=rng),
            )
            db.add_history(
                turn_number=turn_number,
                entry_type="system",
                actor_name="Repli Tactique",
                content=(
                    "🏃 Vous battez en retraite face aux gardiens de l'objectif. "
                    "Une nouvelle opportunité d'accomplir la quête se présentera plus tard."
                ),
                mechanical_data={"mission_event": "guardian_fled"},
            )

    return {
        "state": db.get_full_state(),
        "combat_result": result,
        "mission_result": mission_result,
        "warning": warning,
    }


def trigger_encounter(
    db: GameDatabase,
    enemy_keys: list[str] | None,
    llm_config: LLMConfig,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Explicitly trigger a fixed-rule combat encounter based on danger level or chosen bestiary keys."""
    r = rng or random
    env = db.get_environment()
    danger = int(env.get("danger_level", 2))
    if not enemy_keys:
        if danger <= 1:
            enemy_keys = [r.choice(["ruin_scavenger", "orc_marauder"])]
        elif danger == 2:
            enemy_keys = [r.choice(["orc_marauder", "ruin_scavenger"]), r.choice(["ruin_scavenger", "skeletal_legionnaire"])]
        elif danger == 3:
            enemy_keys = [r.choice(["warlord_mercenary", "marsh_stalker"]), r.choice(["orc_shaman", "skeletal_legionnaire"])]
        else:
            enemy_keys = [r.choice(["drake_whelp", "elder_wyrmling"])]

    turn_number = db.increment_turn()
    started = start_combat(db, enemy_keys, turn_number=turn_number, rng=r)
    init_str = " → ".join(f"{e['name']} ({e['initiative']})" for e in started["initiative_order"])
    enemy_names = ", ".join(e["name"] for e in started["enemies"])

    db.add_history(
        turn_number=turn_number,
        entry_type="combat_mechanics",
        actor_name="Moteur de Combat",
        content=f"⚔️ Embuscade dans {env.get('location_name')} ({enemy_names}) ! Initiative : {init_str}",
        mechanical_data={
            "initiative_order": started["initiative_order"],
            "events": started["events"],
            "status": started["status"],
        },
    )

    warning = None
    if started["events"]:
        narration, warning = narrate_combat_events(
            db,
            started["events"],
            started["status"],
            started["rewards"],
            llm_config,
            rng=r,
        )
    else:
        narration = (
            f"Surgi des décombres de **{env.get('location_name')}**, le danger prend visage : "
            f"**{enemy_names}** vous barre la route ! Vos mains se crispent sur vos armes — vous avez l'initiative."
        )

    db.add_history(
        turn_number=turn_number,
        entry_type="combat_narration",
        actor_name="Maître du Jeu",
        content=narration,
    )
    return {"state": db.get_full_state(), "warning": warning}


def process_rest(
    db: GameDatabase,
    rest_type: str = "short",
    rng: random.Random | None = None,
) -> dict[str, Any]:
    turn_number = db.increment_turn()
    res = apply_rest(db, rest_type=rest_type, rng=rng)
    label = "Repos long (campement)" if rest_type == "long" else "Repos court (halte)"
    details = ", ".join(
        f"{p['name']} +{p['healed']} PV ({p['hp_after']}/{p['max_hp']})"
        for p in res["party_results"]
    )
    extra = (
        " ✨ Toutes les capacités et sorts du groupe sont rechargés pour la nouvelle journée."
        if res.get("abilities_restored")
        else ""
    )
    db.add_history(
        turn_number=turn_number,
        entry_type="system",
        actor_name=label,
        content=f"🔥 {label} : {details}.{extra}",
        mechanical_data=res,
    )
    return {"state": db.get_full_state(), "rest": res}


def process_out_of_combat_heal_ability(
    db: GameDatabase,
    caster_id: str,
    ability_key: str,
    target_id: str | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    ev = resolve_out_of_combat_heal_ability(
        db,
        caster_id=caster_id,
        ability_key=ability_key,
        target_id=target_id,
        rng=rng,
    )
    turn_number = db.increment_turn()
    db.add_history(
        turn_number=turn_number,
        entry_type="system",
        actor_name=ev["attacker_name"],
        content=f"💚 {ev['summary']}",
        mechanical_data=ev,
    )
    return {"state": db.get_full_state(), "event": ev}


def process_out_of_combat_consumable(
    db: GameDatabase,
    owner_id: str,
    item_id: str,
    target_id: str | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    ev = resolve_out_of_combat_consumable(
        db,
        owner_id=owner_id,
        item_id=item_id,
        target_id=target_id,
        rng=rng,
    )
    turn_number = db.increment_turn()
    db.add_history(
        turn_number=turn_number,
        entry_type="system",
        actor_name=ev["attacker_name"],
        content=f"🧪 {ev['summary']}",
        mechanical_data=ev,
    )
    return {"state": db.get_full_state(), "event": ev}
