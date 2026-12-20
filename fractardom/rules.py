"""Fixed deterministic D&D 5e-inspired combat and skill check rules engine.

All attack rolls, defense modifiers, damage rolls, HP changes, status effects,
initiative order, healing, XP, and level-ups are computed strictly here.
The LLM receives these immutable mechanical results solely to improvise vivid narration.
"""

from __future__ import annotations

import random
import re
from typing import Any

from .db import GameDatabase, ability_modifier, parse_int
from .world import (
    BESTIARY,
    CLASS_PROGRESSION,
    get_ability_max_uses,
    get_character_progression,
    get_enemy_template,
)

DICE_RE = re.compile(r"^\s*(\d+)d(\d+)\s*([+-]\s*\d+)?\s*$", re.IGNORECASE)

XP_THRESHOLDS = {
    1: 0,
    2: 300,
    3: 900,
    4: 2700,
    5: 6500,
    6: 14000,
}

DEFENDING_STATUS = "en_garde"
HEALING_ABILITY_KEYS = {"lay_on_hands", "healing_word", "second_wind"}


def roll_dice(
    expression: str,
    rng: random.Random | None = None,
    double_dice: bool = False,
) -> dict[str, Any]:
    """Parse and roll a dice expression like '1d8+3' or '2d4+2'."""
    r = rng or random
    expr = (expression or "1d4").strip()
    m = DICE_RE.match(expr)
    if not m:
        # Fallback if a plain integer or malformed string is passed
        try:
            val = int(expr)
            return {
                "expression": expr,
                "rolls": [],
                "modifier": val,
                "total": val,
                "doubled": False,
            }
        except ValueError:
            count, sides, mod = 1, 4, 0
    else:
        count = max(1, min(20, int(m.group(1))))
        sides = max(2, min(100, int(m.group(2))))
        mod_str = m.group(3)
        mod = int(mod_str.replace(" ", "")) if mod_str else 0

    effective_count = count * 2 if double_dice else count
    rolls = [r.randint(1, sides) for _ in range(effective_count)]
    total = sum(rolls) + mod
    effective_expr = f"{effective_count}d{sides}" + (f"{mod:+d}" if mod else "")
    return {
        "expression": effective_expr,
        "base_expression": expr,
        "rolls": rolls,
        "modifier": mod,
        "total": total,
        "doubled": double_dice,
    }


def roll_d20(
    rng: random.Random | None = None,
    advantage: bool = False,
    disadvantage: bool = False,
) -> dict[str, Any]:
    """Roll 1d20 with optional advantage or disadvantage (they cancel out if both)."""
    r = rng or random
    if advantage and not disadvantage:
        a, b = r.randint(1, 20), r.randint(1, 20)
        chosen = max(a, b)
        all_rolls = [a, b]
        mode = "advantage"
    elif disadvantage and not advantage:
        a, b = r.randint(1, 20), r.randint(1, 20)
        chosen = min(a, b)
        all_rolls = [a, b]
        mode = "disadvantage"
    else:
        chosen = r.randint(1, 20)
        all_rolls = [chosen]
        mode = "normal"

    return {
        "roll": chosen,
        "all_rolls": all_rolls,
        "mode": mode,
        "is_crit": chosen == 20,
        "is_fumble": chosen == 1,
    }


def get_stat_mod(char: dict[str, Any], stat_key: str) -> int:
    key = f"{stat_key.lower()}_stat"
    score = int(char.get(key, 10))
    return ability_modifier(score)


def get_equipped_weapon(char: dict[str, Any]) -> dict[str, Any]:
    for item in char.get("inventory", []):
        if item.get("equipped") and item.get("item_type") == "weapon":
            return item
    return {
        "id": "unarmed",
        "name": "Coup à mains nues",
        "damage_dice": "1d4",
        "damage_type": "contondant",
        "attack_stat": "str",
        "attack_bonus": 0,
    }


def get_effective_ac(char: dict[str, Any]) -> tuple[int, bool]:
    """Return (effective_ac, is_defending)."""
    is_defending = DEFENDING_STATUS in char.get("status_effects", [])
    ac = int(char.get("ac", 10)) + (2 if is_defending else 0)
    return ac, is_defending


def clear_status(db: GameDatabase, char: dict[str, Any], status_name: str) -> dict[str, Any]:
    effects = list(char.get("status_effects", []))
    if status_name in effects:
        effects = [e for e in effects if e != status_name]
        updated = db.update_character(char["id"], status_effects=effects)
        return updated or char
    return char


def add_status(db: GameDatabase, char: dict[str, Any], status_name: str) -> dict[str, Any]:
    effects = list(char.get("status_effects", []))
    if status_name not in effects:
        effects.append(status_name)
        updated = db.update_character(char["id"], status_effects=effects)
        return updated or char
    return char


def apply_damage(db: GameDatabase, target: dict[str, Any], amount: int) -> dict[str, Any]:
    """Apply fixed damage to temp_hp then hp, clamping at 0."""
    dmg = max(0, int(amount))
    hp_before = int(target["hp"])
    temp_before = int(target.get("temp_hp", 0))

    absorbed = min(temp_before, dmg)
    temp_after = temp_before - absorbed
    remaining_dmg = dmg - absorbed
    hp_after = max(0, hp_before - remaining_dmg)
    is_alive = hp_after > 0

    effects = list(target.get("status_effects", []))
    if not is_alive and "inconscient" not in effects and target["role"] in ("player", "companion"):
        effects.append("inconscient")
    elif not is_alive and target["role"] == "enemy":
        effects = [e for e in effects if e != DEFENDING_STATUS]

    db.update_character(
        target["id"],
        hp=hp_after,
        temp_hp=temp_after,
        is_alive=is_alive,
        status_effects=effects,
    )
    return {
        "hp_before": hp_before,
        "hp_after": hp_after,
        "max_hp": int(target["max_hp"]),
        "temp_absorbed": absorbed,
        "hp_lost": hp_before - hp_after,
        "defeated": not is_alive,
    }


def apply_healing(db: GameDatabase, target: dict[str, Any], amount: int) -> dict[str, Any]:
    """Apply fixed healing, reviving downed allies if healed above 0."""
    heal = max(1, int(amount))
    hp_before = int(target["hp"])
    max_hp = int(target["max_hp"])
    hp_after = min(max_hp, hp_before + heal)
    actual_heal = hp_after - hp_before

    effects = [e for e in target.get("status_effects", []) if e != "inconscient"]
    db.update_character(
        target["id"],
        hp=hp_after,
        is_alive=hp_after > 0,
        status_effects=effects,
    )
    return {
        "hp_before": hp_before,
        "hp_after": hp_after,
        "max_hp": max_hp,
        "healed": actual_heal,
    }


def resolve_skill_check(
    character: dict[str, Any],
    stat: str,
    dc: int,
    proficient: bool = False,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Fixed D&D skill check: 1d20 + stat_mod (+ proficiency if proficient) vs DC."""
    stat_clean = stat.lower() if stat.lower() in ("str", "dex", "con", "int", "wis", "cha") else "wis"
    d20 = roll_d20(rng=rng)
    mod = get_stat_mod(character, stat_clean)
    prof = int(character.get("proficiency_bonus", 2)) if proficient else 0
    total = d20["roll"] + mod + prof
    success = d20["is_crit"] or (not d20["is_fumble"] and total >= dc)
    return {
        "actor_id": character["id"],
        "actor_name": character["name"],
        "stat": stat_clean.upper(),
        "dc": int(dc),
        "d20": d20["roll"],
        "modifier": mod + prof,
        "total": total,
        "is_crit": d20["is_crit"],
        "is_fumble": d20["is_fumble"],
        "success": success,
    }


def _unlocked_feature_keys(char: dict[str, Any]) -> set[str]:
    if char.get("role") not in ("player", "companion"):
        return set()
    return set(get_character_progression(char)["feature_keys"])


def get_ability_remaining_uses(char: dict[str, Any], ability_key: str) -> tuple[int, int]:
    """Return (uses_remaining, max_uses) for a character's active ability today."""
    key = (ability_key or "").strip()
    level = int(char.get("level", 1))
    max_uses = get_ability_max_uses(key, level)
    raw_uses = char.get("ability_uses")
    used = max(0, int(raw_uses.get(key, 0))) if isinstance(raw_uses, dict) else 0
    return max(0, max_uses - used), max_uses


def _resolve_attack_action(
    db: GameDatabase,
    attacker: dict[str, Any],
    target: dict[str, Any],
    *,
    weapon_override: dict[str, Any] | None = None,
    attack_bonus_mod: int = 0,
    bonus_damage_dice: str = "",
    force_advantage: bool = False,
    ignore_defend: bool = False,
    action_label: str = "Attaque",
    flavor_note: str = "",
    rng: random.Random | None = None,
) -> dict[str, Any]:
    weapon = weapon_override or get_equipped_weapon(attacker)
    stat_key = weapon.get("attack_stat", "str")
    stat_mod = get_stat_mod(attacker, stat_key)
    prof = int(attacker.get("proficiency_bonus", 2))
    weapon_bonus = int(weapon.get("attack_bonus", 0))
    total_attack_mod = stat_mod + prof + weapon_bonus + attack_bonus_mod

    unlocked = _unlocked_feature_keys(attacker)
    crit_threshold = 19 if unlocked.intersection({"improved_crit", "marsh_reflexes", "vicious_blade"}) else 20

    # Companion Level 2 passive radiant bonus on standard weapon attacks
    effective_bonus_dice = bonus_damage_dice
    if not effective_bonus_dice and unlocked.intersection({"radiant_smite", "sacred_flame"}):
        effective_bonus_dice = "1d4"

    target_ac, target_defending = get_effective_ac(target)
    if ignore_defend and target_defending:
        target_ac = int(target.get("ac", 10))
        target_defending = False

    d20 = roll_d20(
        rng=rng,
        advantage=force_advantage,
        disadvantage=target_defending,
    )
    is_crit = d20["roll"] >= crit_threshold
    attack_total = d20["roll"] + total_attack_mod

    if d20["is_fumble"]:
        hit = False
    elif is_crit:
        hit = True
    else:
        hit = attack_total >= target_ac

    event: dict[str, Any] = {
        "event_type": "attack",
        "action_label": action_label,
        "attacker_id": attacker["id"],
        "attacker_name": attacker["name"],
        "attacker_role": attacker["role"],
        "target_id": target["id"],
        "target_name": target["name"],
        "target_role": target["role"],
        "weapon_name": weapon.get("name", "Arme"),
        "damage_type": weapon.get("damage_type", "physique"),
        "d20": d20["roll"],
        "d20_all": d20["all_rolls"],
        "roll_mode": d20["mode"],
        "attack_modifier": total_attack_mod,
        "attack_total": attack_total,
        "target_ac": target_ac,
        "target_was_defending": target_defending,
        "hit": hit,
        "is_crit": is_crit,
        "is_fumble": d20["is_fumble"],
        "damage": 0,
        "damage_breakdown": None,
        "target_hp_before": int(target["hp"]),
        "target_hp_after": int(target["hp"]),
        "target_max_hp": int(target["max_hp"]),
        "target_defeated": False,
        "flavor_note": flavor_note,
    }

    if hit:
        base_dmg = roll_dice(
            weapon.get("damage_dice", "1d4"),
            rng=rng,
            double_dice=is_crit,
        )
        bonus_dmg = None
        extra_total = 0
        if effective_bonus_dice:
            bonus_dmg = roll_dice(effective_bonus_dice, rng=rng, double_dice=is_crit)
            extra_total = bonus_dmg["total"]
        total_damage = max(1, base_dmg["total"] + stat_mod + extra_total)
        dmg_result = apply_damage(db, target, total_damage)

        event["damage"] = total_damage
        event["damage_breakdown"] = {
            "base": base_dmg,
            "bonus": bonus_dmg,
            "stat_mod": stat_mod,
            "total": total_damage,
        }
        event["target_hp_before"] = dmg_result["hp_before"]
        event["target_hp_after"] = dmg_result["hp_after"]
        event["target_defeated"] = dmg_result["defeated"]
        crit_txt = " (COUP CRITIQUE !)" if is_crit else ""
        ko_txt = f" — {target['name']} s'effondre !" if dmg_result["defeated"] else ""
        event["summary"] = (
            f"{attacker['name']} utilise {action_label} ({weapon.get('name')}) sur {target['name']} : "
            f"1d20({d20['roll']}) {total_attack_mod:+d} = {attack_total} vs CA {target_ac} → "
            f"TOUCHÉ{crit_txt} ! {total_damage} dégâts ({event['damage_type']}), "
            f"{target['name']} passe à {dmg_result['hp_after']}/{dmg_result['max_hp']} PV{ko_txt}"
        )
    else:
        fumble_txt = " (ÉCHEC CRITIQUE !)" if d20["is_fumble"] else ""
        guard_txt = " [cible en garde]" if target_defending else ""
        event["summary"] = (
            f"{attacker['name']} attaque {target['name']} ({weapon.get('name')}) : "
            f"1d20({d20['roll']}) {total_attack_mod:+d} = {attack_total} vs CA {target_ac}{guard_txt} → "
            f"MANQUÉ{fumble_txt}."
        )

    return event


def _resolve_defend_action(db: GameDatabase, actor: dict[str, Any], flavor_note: str = "") -> dict[str, Any]:
    updated = add_status(db, actor, DEFENDING_STATUS)
    eff_ac, _ = get_effective_ac(updated)
    return {
        "event_type": "defend",
        "action_label": "Défense / Garde",
        "attacker_id": actor["id"],
        "attacker_name": actor["name"],
        "attacker_role": actor["role"],
        "new_effective_ac": eff_ac,
        "flavor_note": flavor_note,
        "summary": (
            f"{actor['name']} adopte une posture défensive (+2 CA → CA {eff_ac}, "
            f"désavantage aux attaques ennemies jusqu'au prochain tour)."
        ),
    }


def _resolve_ability_action(
    db: GameDatabase,
    actor: dict[str, Any],
    target: dict[str, Any] | None,
    allies: list[dict[str, Any]],
    flavor_note: str = "",
    ability_key_override: str | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    prog = get_character_progression(actor)
    unlocked_map = {a["key"]: a for a in prog["abilities"]}
    unlocked_keys = set(unlocked_map.keys())

    key = actor.get("ability_key", "")
    if ability_key_override and ability_key_override in unlocked_map and unlocked_map[ability_key_override]["kind"] == "active":
        key = ability_key_override
    ability_name = (
        unlocked_map[key]["name"] if key in unlocked_map else (actor.get("ability_name") or "Capacité")
    )

    is_party_actor = actor.get("role") in ("player", "companion") and bool(key)
    remaining_before = 0
    max_uses = 0
    if is_party_actor:
        remaining_before, max_uses = get_ability_remaining_uses(actor, key)
        if remaining_before <= 0:
            raise ValueError(
                f"{ability_name} n'a plus d'utilisation disponible aujourd'hui (0/{max_uses}). "
                f"Prenez un repos long pour récupérer vos capacités et sorts."
            )

    def _finalize_charge(ev: dict[str, Any]) -> dict[str, Any]:
        if not is_party_actor:
            return ev
        db.consume_ability_use(actor["id"], key)
        rem_after = max(0, remaining_before - 1)
        ev["ability_key"] = key
        ev["uses_remaining"] = rem_after
        ev["max_uses"] = max_uses
        charge_tag = (
            f" [{rem_after}/{max_uses} rest.]"
            if rem_after > 0
            else f" [0/{max_uses} — repos long requis]"
        )
        ev["summary"] = f"{ev.get('summary', '')}{charge_tag}"
        return ev

    if key == "second_wind":
        lvl = int(actor.get("level", 1))
        roll = roll_dice("1d10", rng=rng)
        total_heal = roll["total"] + lvl
        res = apply_healing(db, actor, total_heal)
        return _finalize_charge(
            {
                "event_type": "heal",
                "action_label": ability_name,
                "attacker_id": actor["id"],
                "attacker_name": actor["name"],
                "attacker_role": actor["role"],
                "target_id": actor["id"],
                "target_name": actor["name"],
                "heal_roll": roll,
                "heal_modifier": lvl,
                "healed": res["healed"],
                "target_hp_before": res["hp_before"],
                "target_hp_after": res["hp_after"],
                "target_max_hp": res["max_hp"],
                "flavor_note": flavor_note,
                "summary": (
                    f"{actor['name']} active {ability_name} : "
                    f"1d10({roll['total']}) +{lvl} = +{total_heal} PV → "
                    f"{actor['name']} remonte à {res['hp_after']}/{res['max_hp']} PV."
                ),
            }
        )

    if key in ("lay_on_hands", "healing_word"):
        stat = "cha" if key == "lay_on_hands" else "wis"
        heal_target = target
        if not heal_target or heal_target["role"] == "enemy":
            injured = sorted(
                allies,
                key=lambda c: (c["hp"] / max(1, c["max_hp"]), c["hp"]),
            )
            heal_target = injured[0] if injured else actor
        dice_expr = "2d8" if "greater_prayer" in unlocked_keys else "1d8"
        roll = roll_dice(dice_expr, rng=rng)
        lvl_bonus = int(actor.get("level", 1)) if unlocked_keys.intersection({"radiant_smite", "sacred_flame"}) else 0
        mod = max(1, get_stat_mod(actor, stat)) + lvl_bonus
        total_heal = max(2, roll["total"] + mod)
        res = apply_healing(db, heal_target, total_heal)
        return _finalize_charge(
            {
                "event_type": "heal",
                "action_label": ability_name,
                "attacker_id": actor["id"],
                "attacker_name": actor["name"],
                "attacker_role": actor["role"],
                "target_id": heal_target["id"],
                "target_name": heal_target["name"],
                "heal_roll": roll,
                "heal_modifier": mod,
                "healed": res["healed"],
                "target_hp_before": res["hp_before"],
                "target_hp_after": res["hp_after"],
                "target_max_hp": res["max_hp"],
                "flavor_note": flavor_note,
                "summary": (
                    f"{actor['name']} lance {ability_name} sur {heal_target['name']} : "
                    f"{dice_expr}({roll['total']}) +{mod} = +{total_heal} PV → "
                    f"{heal_target['name']} remonte à {res['hp_after']}/{res['max_hp']} PV."
                ),
            }
        )

    if not target:
        return _resolve_defend_action(db, actor, flavor_note=flavor_note)

    if key == "power_strike":
        return _finalize_charge(
            _resolve_attack_action(
                db,
                actor,
                target,
                attack_bonus_mod=-2,
                bonus_damage_dice="1d6",
                action_label=ability_name,
                flavor_note=flavor_note,
                rng=rng,
            )
        )
    if key == "precision_shot":
        return _finalize_charge(
            _resolve_attack_action(
                db,
                actor,
                target,
                attack_bonus_mod=2,
                bonus_damage_dice="1d4",
                action_label=ability_name,
                flavor_note=flavor_note,
                rng=rng,
            )
        )
    if key == "hunters_mark":
        return _finalize_charge(
            _resolve_attack_action(
                db,
                actor,
                target,
                attack_bonus_mod=2,
                bonus_damage_dice="1d6",
                ignore_defend=True,
                action_label=ability_name,
                flavor_note=flavor_note,
                rng=rng,
            )
        )
    if key == "fire_bolt":
        spell_weapon = {
            "name": ability_name,
            "damage_dice": "2d10" if "cataclysm_blaze" in unlocked_keys else "1d10",
            "damage_type": "feu",
            "attack_stat": "int",
            "attack_bonus": 0,
        }
        return _finalize_charge(
            _resolve_attack_action(
                db,
                actor,
                target,
                weapon_override=spell_weapon,
                action_label=ability_name,
                flavor_note=flavor_note,
                rng=rng,
            )
        )
    if key == "arcane_surge":
        spell_weapon = {
            "name": ability_name,
            "damage_dice": "2d6",
            "damage_type": "arcanique",
            "attack_stat": "int",
            "attack_bonus": 3,
        }
        return _finalize_charge(
            _resolve_attack_action(
                db,
                actor,
                target,
                weapon_override=spell_weapon,
                action_label=ability_name,
                flavor_note=flavor_note,
                rng=rng,
            )
        )
    if key == "sneak_strike":
        has_living_ally = any(a["id"] != actor["id"] and a["is_alive"] for a in allies)
        bonus_dice = "2d6" if "vicious_blade" in unlocked_keys else "1d6"
        return _finalize_charge(
            _resolve_attack_action(
                db,
                actor,
                target,
                bonus_damage_dice=bonus_dice,
                force_advantage=has_living_ally,
                action_label=ability_name,
                flavor_note=flavor_note,
                rng=rng,
            )
        )
    if key == "evasive_strike":
        ev = _resolve_attack_action(
            db,
            actor,
            target,
            weapon_override={
                "name": ability_name,
                "damage_dice": "1d6",
                "damage_type": "perforant",
                "attack_stat": "dex",
                "attack_bonus": 0,
            },
            action_label=ability_name,
            flavor_note=flavor_note,
            rng=rng,
        )
        updated_actor = add_status(db, actor, DEFENDING_STATUS)
        eff_ac, _ = get_effective_ac(updated_actor)
        ev["summary"] += f" (+ posture En Garde : CA {eff_ac})"
        return _finalize_charge(ev)

    # Default fallback: regular attack
    return _finalize_charge(
        _resolve_attack_action(
            db, actor, target, action_label=ability_name, flavor_note=flavor_note, rng=rng
        )
    )


def _resolve_use_item_action(
    db: GameDatabase,
    actor: dict[str, Any],
    item_id: str,
    target: dict[str, Any] | None = None,
    flavor_note: str = "",
    rng: random.Random | None = None,
) -> dict[str, Any]:
    item = db.get_item(item_id)
    if not item or item["owner_id"] != actor["id"] or item["item_type"] != "consumable":
        raise ValueError("Objet consommable introuvable dans l'inventaire.")

    heal_target = target if (target and target["role"] in ("player", "companion")) else actor
    db.consume_item(actor["id"], item_id)
    heal_dice = item.get("heal_dice") or "2d4+2"
    roll = roll_dice(heal_dice, rng=rng)
    res = apply_healing(db, heal_target, roll["total"])
    return {
        "event_type": "use_item",
        "action_label": f"Objet : {item['name']}",
        "attacker_id": actor["id"],
        "attacker_name": actor["name"],
        "attacker_role": actor["role"],
        "target_id": heal_target["id"],
        "target_name": heal_target["name"],
        "item_name": item["name"],
        "heal_roll": roll,
        "healed": res["healed"],
        "target_hp_before": res["hp_before"],
        "target_hp_after": res["hp_after"],
        "target_max_hp": res["max_hp"],
        "flavor_note": flavor_note,
        "summary": (
            f"{actor['name']} utilise {item['name']} sur {heal_target['name']} : "
            f"{heal_dice} = +{roll['total']} PV → "
            f"{heal_target['name']} passe à {res['hp_after']}/{res['max_hp']} PV."
        ),
    }


def _choose_ai_action(
    db: GameDatabase,
    actor: dict[str, Any],
    party: list[dict[str, Any]],
    enemies: list[dict[str, Any]],
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Fixed-rule tactical AI for NPC companions and enemies."""
    r = rng or random
    living_party = [c for c in party if c["is_alive"] and c["hp"] > 0]
    living_enemies = [c for c in enemies if c["is_alive"] and c["hp"] > 0]

    if actor["role"] == "companion":
        if not living_enemies:
            return _resolve_defend_action(db, actor)

        # Healer companion heals injured party member below 55% HP (or downed) if daily charges remain
        comp_ability = actor.get("ability_key", "")
        if comp_ability in ("lay_on_hands", "healing_word"):
            rem_heal, _ = get_ability_remaining_uses(actor, comp_ability)
            if rem_heal > 0:
                needs_heal = [
                    c
                    for c in party
                    if c["hp"] < c["max_hp"] * 0.55 or not c["is_alive"]
                ]
                if needs_heal:
                    target_ally = min(needs_heal, key=lambda c: c["hp"] / max(1, c["max_hp"]))
                    return _resolve_ability_action(db, actor, target_ally, party, rng=r)

        # Low HP companion uses own healing potion if available
        if actor["hp"] <= actor["max_hp"] * 0.35:
            potions = [
                it
                for it in actor.get("inventory", [])
                if it["item_type"] == "consumable" and it.get("heal_dice")
            ]
            if potions:
                return _resolve_use_item_action(db, actor, potions[0]["id"], actor, rng=r)

        # Otherwise attack lowest-HP enemy (sometimes with class skill if daily charges remain)
        target_enemy = min(living_enemies, key=lambda e: e["hp"])
        if comp_ability in ("precision_shot", "power_strike", "fire_bolt", "sneak_strike"):
            rem_skill, _ = get_ability_remaining_uses(actor, comp_ability)
            if rem_skill > 0 and r.random() < 0.45:
                return _resolve_ability_action(db, actor, target_enemy, party, rng=r)
        return _resolve_attack_action(db, actor, target_enemy, rng=r)

    # Enemy AI
    if not living_party:
        return _resolve_defend_action(db, actor)

    # Slightly bruised enemy occasionally defends (15% when <35% HP)
    if actor["hp"] <= actor["max_hp"] * 0.35 and r.random() < 0.15:
        return _resolve_defend_action(db, actor)

    # Weighted choice favoring front-liners / higher HP targets slightly, or random living party member
    target_hero = r.choice(living_party)
    return _resolve_attack_action(db, actor, target_hero, rng=r)


def check_level_up(db: GameDatabase, char_id: str) -> dict[str, Any] | None:
    char = db.get_character(char_id, include_inventory=False)
    if not char or char["role"] not in ("player", "companion"):
        return None
    level = int(char["level"])
    xp = int(char["xp"])
    next_level = level + 1
    threshold = XP_THRESHOLDS.get(next_level)
    if threshold is None or xp < threshold:
        return None

    con_mod = max(1, get_stat_mod(char, "con"))
    hp_gain = 5 + con_mod
    new_max_hp = int(char["max_hp"]) + hp_gain
    new_hp = min(new_max_hp, int(char["hp"]) + hp_gain)
    new_prof = 3 if next_level >= 5 else 2

    updates: dict[str, Any] = {
        "level": next_level,
        "max_hp": new_max_hp,
        "hp": new_hp,
        "proficiency_bonus": new_prof,
    }

    # Check newly unlocked class features & any stat bonuses for next_level
    base_key = str(char.get("ability_key") or "")
    unlocked_features: list[dict[str, Any]] = []
    applied_stat_bonuses: dict[str, int] = {}
    recalc_ac = False

    for feat in CLASS_PROGRESSION.get(base_key, []):
        if feat["level"] == next_level:
            unlocked_features.append(
                {
                    "level": feat["level"],
                    "key": feat["key"],
                    "name": feat["name"],
                    "kind": feat["kind"],
                    "description": feat["description"],
                }
            )
            for stat_col, delta in (feat.get("stat_bonuses") or {}).items():
                updates[stat_col] = int(char.get(stat_col, 10)) + int(delta)
                applied_stat_bonuses[stat_col] = int(delta)
                if stat_col == "dex_stat":
                    recalc_ac = True

    db.update_character(char_id, **updates)
    if recalc_ac:
        db.recalculate_ac(char_id)

    return {
        "character_id": char_id,
        "character_name": char["name"],
        "new_level": next_level,
        "hp_gain": hp_gain,
        "new_max_hp": new_max_hp,
        "new_proficiency_bonus": new_prof,
        "stat_bonuses": applied_stat_bonuses,
        "unlocked_features": unlocked_features,
    }


def _finalize_victory(
    db: GameDatabase,
    combat: dict[str, Any],
    turn_number: int,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    r = rng or random
    enemies = db.get_characters_by_ids(combat["enemy_ids"])
    player = db.get_player()
    companions = db.get_companions(only_in_party=True)

    total_xp = 0
    total_gold = 0
    loot_items: list[dict[str, Any]] = []

    for enemy in enemies:
        # Match template from bestiary by name prefix or key
        tmpl = None
        for b in BESTIARY.values():
            if enemy["name"].startswith(b["name"]):
                tmpl = b
                break
        if tmpl:
            total_xp += int(tmpl.get("xp_reward", 75))
            total_gold += r.randint(int(tmpl.get("gold_min", 2)), int(tmpl.get("gold_max", 10)))
            for loot in tmpl.get("loot_table", []):
                if r.random() <= float(loot.get("drop_chance", 0.3)):
                    item_copy = {k: v for k, v in loot.items() if k != "drop_chance"}
                    if player:
                        added = db.add_item(player["id"], item_copy)
                        loot_items.append(added)
        else:
            total_xp += 75 * max(1, int(enemy.get("level", 1)))
            total_gold += r.randint(4, 14)

    level_ups: list[dict[str, Any]] = []
    if player:
        # Clear defending status and award XP + gold
        clear_status(db, player, DEFENDING_STATUS)
        db.update_character(
            player["id"],
            xp=int(player["xp"]) + total_xp,
            gold=int(player["gold"]) + total_gold,
        )
        lu = check_level_up(db, player["id"])
        if lu:
            level_ups.append(lu)

    for comp in companions:
        clear_status(db, comp, DEFENDING_STATUS)
        # Downed companions stabilize at 1 HP after victory
        if not comp["is_alive"] or comp["hp"] <= 0:
            apply_healing(db, comp, 1)
        db.update_character(comp["id"], xp=int(comp["xp"]) + total_xp)
        lu = check_level_up(db, comp["id"])
        if lu:
            level_ups.append(lu)

    summary = f"Victoire ! +{total_xp} XP, +{total_gold} pièces d'or"
    if loot_items:
        summary += ", butin : " + ", ".join(it["name"] for it in loot_items)
    db.update_combat_session(
        combat["id"],
        status="victory",
        ended_turn=turn_number,
        summary=summary,
    )
    env = db.get_environment()
    if env and env.get("location_name"):
        db.record_map_combat_victory(env["location_name"])
    db.update_meta(mode="exploration")
    return {
        "xp_gained": total_xp,
        "gold_gained": total_gold,
        "loot": [it["name"] for it in loot_items],
        "level_ups": level_ups,
        "summary": summary,
    }


def _advance_ai_turns_until_player(
    db: GameDatabase,
    combat: dict[str, Any],
    turn_number: int,
    rng: random.Random | None = None,
) -> tuple[list[dict[str, Any]], str, dict[str, Any] | None]:
    """Run all NPC/enemy turns in initiative order until it is the player's turn or combat ends."""
    events: list[dict[str, Any]] = []
    order = combat["initiative_order"]
    idx = int(combat["current_turn_index"])
    round_num = int(combat["round_number"])
    combat_log = list(combat.get("combat_log", []))

    player = db.get_player()
    if not player:
        return events, "defeat", None

    # Safety cap prevents infinite loops
    for _ in range(max(1, len(order) * 2 + 2)):
        player = db.get_player()
        companions = db.get_companions(only_in_party=True)
        party = ([player] if player else []) + companions
        enemies = db.get_characters_by_ids(combat["enemy_ids"])

        living_enemies = [e for e in enemies if e["is_alive"] and e["hp"] > 0]
        if not living_enemies:
            rewards = _finalize_victory(db, combat, turn_number, rng=rng)
            db.update_combat_session(
                combat["id"],
                round_number=round_num,
                current_turn_index=idx,
                combat_log=combat_log + events,
            )
            return events, "victory", rewards

        if not player or not player["is_alive"] or player["hp"] <= 0:
            db.update_combat_session(
                combat["id"],
                status="defeat",
                ended_turn=turn_number,
                round_number=round_num,
                current_turn_index=idx,
                combat_log=combat_log + events,
                summary=f"{player['name'] if player else 'Le héros'} est tombé au combat.",
            )
            db.update_meta(mode="gameover")
            return events, "defeat", None

        entry = order[idx]
        if entry["id"] == player["id"]:
            # Player's turn reached!
            db.update_combat_session(
                combat["id"],
                round_number=round_num,
                current_turn_index=idx,
                combat_log=combat_log + events,
            )
            return events, "active", None

        actor = db.get_character(entry["id"], include_inventory=True)
        if actor and actor["is_alive"] and actor["hp"] > 0:
            actor = clear_status(db, actor, DEFENDING_STATUS)
            ev = _choose_ai_action(db, actor, party, enemies, rng=rng)
            ev["round"] = round_num
            events.append(ev)

        idx += 1
        if idx >= len(order):
            idx = 0
            round_num += 1

    db.update_combat_session(
        combat["id"],
        round_number=round_num,
        current_turn_index=idx,
        combat_log=combat_log + events,
    )
    return events, "active", None


def start_combat(
    db: GameDatabase,
    enemy_specs: list[str | dict[str, Any]],
    turn_number: int,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Spawn enemies, roll initiative for all combatants, and advance to player's first turn."""
    r = rng or random
    if db.get_active_combat():
        raise ValueError("Un combat est déjà en cours.")

    player = db.get_player()
    if not player:
        raise ValueError("Personnage joueur introuvable.")
    companions = db.get_companions(only_in_party=True)

    # Spawn enemy instances into SQLite
    name_counts: dict[str, int] = {}
    spawned_enemies: list[dict[str, Any]] = []
    specs = enemy_specs[:4] if enemy_specs else ["orc_marauder"]

    for spec in specs:
        if isinstance(spec, str):
            tmpl = get_enemy_template(spec)
        else:
            key = spec.get("key") or "orc_marauder"
            tmpl = get_enemy_template(key)
            if spec.get("name"):
                tmpl["name"] = str(spec["name"])[:50]
            if spec.get("hp"):
                hp_val = max(6, min(60, parse_int(spec["hp"], tmpl.get("max_hp", 12))))
                tmpl["max_hp"] = hp_val
            if spec.get("ac"):
                tmpl["base_ac"] = max(10, min(18, parse_int(spec["ac"], tmpl.get("base_ac", 12))))

        base_name = tmpl["name"]
        name_counts[base_name] = name_counts.get(base_name, 0) + 1
        display_name = (
            f"{base_name} #{name_counts[base_name]}" if name_counts[base_name] > 1 else base_name
        )

        enemy_char = db.create_character(
            {
                "name": display_name,
                "role": "enemy",
                "race": tmpl.get("race", "Monstre"),
                "char_class": tmpl.get("char_class", "Adversaire"),
                "level": tmpl.get("level", 1),
                "max_hp": tmpl.get("max_hp", 12),
                "hp": tmpl.get("max_hp", 12),
                "base_ac": tmpl.get("base_ac", 12),
                "str_stat": tmpl.get("str_stat", 12),
                "dex_stat": tmpl.get("dex_stat", 12),
                "con_stat": tmpl.get("con_stat", 12),
                "int_stat": tmpl.get("int_stat", 8),
                "wis_stat": tmpl.get("wis_stat", 10),
                "cha_stat": tmpl.get("cha_stat", 8),
                "proficiency_bonus": tmpl.get("proficiency_bonus", 2),
                "is_in_party": False,
                "portrait_icon": tmpl.get("portrait_icon", "👹"),
                "starting_items": [tmpl["weapon"]] if tmpl.get("weapon") else [],
            }
        )
        spawned_enemies.append(enemy_char)

    # Apply passive start-of-combat shields (e.g. Égide Runique / Bénédiction Protectrice)
    for hero in [player] + [c for c in companions if c["is_alive"]]:
        if "arcane_aegis" in _unlocked_feature_keys(hero):
            db.update_character(hero["id"], temp_hp=max(int(hero.get("temp_hp", 0)), 5))

    # Roll initiative for everyone
    combatants = [player] + [c for c in companions if c["is_alive"]] + spawned_enemies
    initiative_order: list[dict[str, Any]] = []
    for c in combatants:
        d20 = r.randint(1, 20)
        dex_mod = get_stat_mod(c, "dex")
        init_bonus = int(c.get("initiative_bonus", 0))
        total = d20 + dex_mod + init_bonus
        initiative_order.append(
            {
                "id": c["id"],
                "name": c["name"],
                "role": c["role"],
                "d20": d20,
                "bonus": dex_mod + init_bonus,
                "initiative": total,
                "dex_stat": c["dex_stat"],
            }
        )
    initiative_order.sort(key=lambda x: (x["initiative"], x["dex_stat"]), reverse=True)

    combat = db.create_combat_session(
        started_turn=turn_number,
        initiative_order=initiative_order,
        enemy_ids=[e["id"] for e in spawned_enemies],
    )

    opening_events, status, rewards = _advance_ai_turns_until_player(
        db, combat, turn_number, rng=r
    )
    return {
        "combat": db.get_active_combat() or combat,
        "initiative_order": initiative_order,
        "enemies": spawned_enemies,
        "events": opening_events,
        "status": status,
        "rewards": rewards,
    }


def resolve_player_combat_turn(
    db: GameDatabase,
    action_type: str,
    turn_number: int,
    target_id: str | None = None,
    item_id: str | None = None,
    ability_key: str | None = None,
    flavor_note: str = "",
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Execute the player's fixed-rule combat action, then run AI turns until the player's next turn."""
    r = rng or random
    combat = db.get_active_combat()
    if not combat:
        raise ValueError("Aucun combat actif.")

    player = db.get_player()
    if not player or not player["is_alive"] or player["hp"] <= 0:
        raise ValueError("Le joueur ne peut plus agir.")

    action = action_type.lower().strip()
    # Validate daily ability charges before mutating defending status or turn state
    if action == "ability":
        chosen_key_pre = (ability_key or player.get("ability_key") or "").strip()
        prog_pre = get_character_progression(player)
        unlocked_active = {a["key"]: a for a in prog_pre["abilities"] if a.get("kind") == "active"}
        resolved_key = chosen_key_pre if chosen_key_pre in unlocked_active else (player.get("ability_key") or "")
        if resolved_key:
            rem_pre, max_pre = get_ability_remaining_uses(player, resolved_key)
            if rem_pre <= 0:
                ab_lbl = unlocked_active.get(resolved_key, {}).get("name") or player.get("ability_name") or "Cette capacité"
                raise ValueError(
                    f"{ab_lbl} n'a plus d'utilisation disponible aujourd'hui (0/{max_pre}). "
                    f"Prenez un repos long pour récupérer vos capacités et sorts."
                )

    # Clear player's defending status at the start of their own turn
    player = clear_status(db, player, DEFENDING_STATUS)
    companions = db.get_companions(only_in_party=True)
    party = [player] + companions
    enemies = db.get_characters_by_ids(combat["enemy_ids"])
    living_enemies = [e for e in enemies if e["is_alive"] and e["hp"] > 0]

    round_num = int(combat["round_number"])
    events: list[dict[str, Any]] = []

    def _pick_enemy_target(current_living: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        pool = current_living if current_living is not None else living_enemies
        if target_id:
            for e in pool:
                if e["id"] == target_id:
                    return e
        if not pool:
            raise ValueError("Aucun ennemi vivant à cibler.")
        return pool[0]

    def _pick_ally_target() -> dict[str, Any]:
        if target_id:
            for a in party:
                if a["id"] == target_id:
                    return a
        return player

    if action == "attack":
        attacks_count = 2 if "extra_attack" in _unlocked_feature_keys(player) else 1
        for strike_idx in range(attacks_count):
            fresh_enemies = db.get_characters_by_ids(combat["enemy_ids"])
            fresh_living = [e for e in fresh_enemies if e["is_alive"] and e["hp"] > 0]
            if not fresh_living:
                break
            target = _pick_enemy_target(fresh_living)
            label = "Attaque" if strike_idx == 0 else "Attaque Supplémentaire"
            ev = _resolve_attack_action(
                db, player, target, action_label=label, flavor_note=flavor_note, rng=r
            )
            ev["round"] = round_num
            events.append(ev)

    elif action == "defend":
        ev = _resolve_defend_action(db, player, flavor_note=flavor_note)
        ev["round"] = round_num
        events.append(ev)

    elif action == "ability":
        chosen_key = (ability_key or player.get("ability_key") or "").strip()
        if chosen_key in ("lay_on_hands", "healing_word", "second_wind"):
            target = _pick_ally_target() if chosen_key != "second_wind" else player
        else:
            target = _pick_enemy_target()
        ev = _resolve_ability_action(
            db,
            player,
            target,
            party,
            flavor_note=flavor_note,
            ability_key_override=chosen_key,
            rng=r,
        )
        ev["round"] = round_num
        events.append(ev)

    elif action == "use_item":
        if not item_id:
            raise ValueError("Veuillez sélectionner un objet consommable.")
        target = _pick_ally_target()
        ev = _resolve_use_item_action(
            db, player, item_id, target=target, flavor_note=flavor_note, rng=r
        )
        ev["round"] = round_num
        events.append(ev)

    elif action == "flee":
        env = db.get_environment()
        danger = int(env.get("danger_level", 2))
        max_enemy_dex = max((get_stat_mod(e, "dex") for e in living_enemies), default=0)
        dc = 10 + danger + max(0, max_enemy_dex)
        check = resolve_skill_check(player, "dex", dc, rng=r)
        ev = {
            "event_type": "flee",
            "action_label": "Tentative de fuite",
            "attacker_id": player["id"],
            "attacker_name": player["name"],
            "attacker_role": "player",
            "check": check,
            "success": check["success"],
            "round": round_num,
            "flavor_note": flavor_note,
            "summary": (
                f"{player['name']} tente de rompre le combat (DEX : 1d20({check['d20']}) "
                f"{check['modifier']:+d} = {check['total']} vs DD {dc}) → "
                + ("FUITE RÉUSSIE !" if check["success"] else "ÉCHEC, les ennemis bloquent l'issue !")
            ),
        }
        events.append(ev)
        if check["success"]:
            for member in party:
                clear_status(db, member, DEFENDING_STATUS)
            updated_log = list(combat.get("combat_log", [])) + events
            db.update_combat_session(
                combat["id"],
                status="fled",
                ended_turn=turn_number,
                combat_log=updated_log,
                summary=f"{player['name']} et son groupe ont réussi à fuir le combat.",
            )
            db.update_meta(mode="exploration")
            return {
                "events": events,
                "status": "fled",
                "rewards": None,
                "combat": None,
            }
    else:
        raise ValueError(f"Action de combat inconnue : {action_type}")

    # Advance turn index past player
    order = combat["initiative_order"]
    next_idx = int(combat["current_turn_index"]) + 1
    next_round = round_num
    if next_idx >= len(order):
        next_idx = 0
        next_round += 1

    updated_combat = db.update_combat_session(
        combat["id"],
        round_number=next_round,
        current_turn_index=next_idx,
        combat_log=list(combat.get("combat_log", [])) + events,
    )
    assert updated_combat is not None

    ai_events, status, rewards = _advance_ai_turns_until_player(
        db, updated_combat, turn_number, rng=r
    )
    all_events = events + ai_events
    return {
        "events": all_events,
        "status": status,
        "rewards": rewards,
        "combat": db.get_active_combat(),
    }


def apply_rest(
    db: GameDatabase,
    rest_type: str = "short",
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Fixed D&D rest rules: short rest heals 1d8 + CON mod; long rest restores full HP."""
    r = rng or random
    if db.get_active_combat():
        raise ValueError("Impossible de se reposer pendant un combat !")

    player = db.get_player()
    companions = db.get_companions(only_in_party=True)
    party = ([player] if player else []) + companions
    results: list[dict[str, Any]] = []

    for member in party:
        if rest_type == "long":
            res = apply_healing(db, member, int(member["max_hp"]))
            results.append(
                {
                    "name": member["name"],
                    "healed": res["healed"],
                    "hp_after": res["hp_after"],
                    "max_hp": res["max_hp"],
                }
            )
        else:
            roll = roll_dice("1d8", rng=r)
            con_mod = max(0, get_stat_mod(member, "con"))
            amount = max(1, roll["total"] + con_mod)
            res = apply_healing(db, member, amount)
            results.append(
                {
                    "name": member["name"],
                    "roll": roll["total"],
                    "con_mod": con_mod,
                    "healed": res["healed"],
                    "hp_after": res["hp_after"],
                    "max_hp": res["max_hp"],
                }
            )

    abilities_restored = False
    if rest_type == "long":
        db.reset_party_ability_uses()
        abilities_restored = True
        env = db.get_environment()
        db.update_environment(
            {
                "day_number": int(env.get("day_number", 1)) + 1,
                "time_of_day": "Aube brumeuse",
            }
        )

    return {
        "rest_type": rest_type,
        "party_results": results,
        "abilities_restored": abilities_restored,
    }


def resolve_out_of_combat_heal_ability(
    db: GameDatabase,
    caster_id: str,
    ability_key: str,
    target_id: str | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Cast a fixed-rule healing ability (Mot de Guérison, Imposition des Mains, Second Souffle) outside combat."""
    if db.get_active_combat():
        raise ValueError("En combat, utilisez le panneau de combat.")

    player = db.get_player()
    companions = db.get_companions(only_in_party=True)
    party = ([player] if player else []) + companions
    party_by_id = {c["id"]: c for c in party}

    caster = party_by_id.get(caster_id)
    if not caster or not caster["is_alive"] or caster["hp"] <= 0:
        raise ValueError("Lanceur invalide ou inconscient.")

    key = (ability_key or "").strip()
    if key not in HEALING_ABILITY_KEYS:
        raise ValueError("Cette capacité n'est pas une capacité de soin utilisable hors combat.")

    unlocked = _unlocked_feature_keys(caster)
    if key not in unlocked:
        raise ValueError(f"{caster['name']} n'a pas encore débloqué cette capacité.")

    rem, max_uses = get_ability_remaining_uses(caster, key)
    if rem <= 0:
        raise ValueError(
            f"{caster['name']} n'a plus d'utilisation disponible aujourd'hui pour cette capacité (0/{max_uses}). "
            f"Prenez un repos long pour la récupérer."
        )

    if key == "second_wind":
        if target_id and target_id != caster["id"]:
            raise ValueError("Second Souffle est une capacité personnelle et ne peut soigner que son lanceur.")
        target = caster
    else:
        if target_id:
            target = party_by_id.get(target_id)
            if not target:
                raise ValueError("Cible invalide : choisissez le héros ou un compagnon du groupe.")
        else:
            target = min(party, key=lambda c: c["hp"] / max(1, c["max_hp"]))

    return _resolve_ability_action(
        db,
        caster,
        target,
        party,
        ability_key_override=key,
        rng=rng,
    )


def resolve_out_of_combat_consumable(
    db: GameDatabase,
    owner_id: str,
    item_id: str,
    target_id: str | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Use a healing potion or consumable from any party member's inventory on any party member outside combat."""
    if db.get_active_combat():
        raise ValueError("En combat, utilisez un objet via le panneau de combat.")

    player = db.get_player()
    companions = db.get_companions(only_in_party=True)
    party = ([player] if player else []) + companions
    party_by_id = {c["id"]: c for c in party}

    owner = party_by_id.get(owner_id)
    target = party_by_id.get(target_id or owner_id)
    item = db.get_item(item_id)
    if not owner or not target or not item or item["owner_id"] != owner_id or item["item_type"] != "consumable":
        raise ValueError("Objet consommable ou cible invalide.")

    db.consume_item(owner_id, item_id)
    heal_dice = item.get("heal_dice") or ""
    if not heal_dice:
        name_l = item["name"].lower()
        heal_dice = "2d4+2" if any(w in name_l for w in ("potion", "élixir", "elixir", "fiole", "baume")) else "1d4+2"

    rolled = roll_dice(heal_dice, rng=rng)
    healed = apply_healing(db, target, rolled["total"])
    return {
        "event_type": "use_item",
        "action_label": f"Objet : {item['name']}",
        "attacker_id": owner["id"],
        "attacker_name": owner["name"],
        "target_id": target["id"],
        "target_name": target["name"],
        "item_name": item["name"],
        "heal_dice": heal_dice,
        "heal_roll": rolled,
        "healed": healed["healed"],
        "target_hp_before": healed["hp_before"],
        "target_hp_after": healed["hp_after"],
        "target_max_hp": healed["max_hp"],
        "summary": (
            f"{owner['name']} utilise {item['name']} sur {target['name']} : "
            f"{heal_dice} = +{rolled['total']} PV → "
            f"{target['name']} passe à {healed['hp_after']}/{healed['max_hp']} PV."
        ),
    }
