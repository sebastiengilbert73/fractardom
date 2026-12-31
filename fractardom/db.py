"""Per-game SQLite database management for Fractardom."""

from __future__ import annotations

import contextlib
import json
import math
import re
import sqlite3
import uuid
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_SAVES_DIR = Path(__file__).resolve().parent.parent / "saves"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ability_modifier(score: int) -> int:
    return math.floor((score - 10) / 2)


def sanitize_game_id(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", name.strip().lower()).strip("_")
    slug = slug[:36] or "campagne"
    suffix = uuid.uuid4().hex[:6]
    return f"{slug}_{suffix}"


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS game_meta (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'fr',
    turn_number INTEGER NOT NULL DEFAULT 0,
    mode TEXT NOT NULL DEFAULT 'exploration',
    llm_provider TEXT NOT NULL DEFAULT 'ollama',
    llm_model TEXT NOT NULL DEFAULT 'llama3.1',
    llm_base_url TEXT NOT NULL DEFAULT 'http://localhost:11434',
    lore_intro TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS environment_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    region TEXT NOT NULL,
    location_name TEXT NOT NULL,
    location_description TEXT NOT NULL,
    weather TEXT NOT NULL,
    time_of_day TEXT NOT NULL,
    day_number INTEGER NOT NULL DEFAULT 1,
    danger_level INTEGER NOT NULL DEFAULT 1,
    active_quests_json TEXT NOT NULL DEFAULT '[]',
    world_flags_json TEXT NOT NULL DEFAULT '{}',
    nearby_exits_json TEXT NOT NULL DEFAULT '[]',
    notable_features_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS characters (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('player', 'companion', 'enemy', 'npc')),
    race TEXT NOT NULL DEFAULT 'Humain',
    char_class TEXT NOT NULL DEFAULT 'Aventurier',
    level INTEGER NOT NULL DEFAULT 1,
    xp INTEGER NOT NULL DEFAULT 0,
    hp INTEGER NOT NULL,
    max_hp INTEGER NOT NULL,
    temp_hp INTEGER NOT NULL DEFAULT 0,
    base_ac INTEGER NOT NULL DEFAULT 10,
    ac INTEGER NOT NULL DEFAULT 10,
    initiative_bonus INTEGER NOT NULL DEFAULT 0,
    speed INTEGER NOT NULL DEFAULT 30,
    str_stat INTEGER NOT NULL DEFAULT 10,
    dex_stat INTEGER NOT NULL DEFAULT 10,
    con_stat INTEGER NOT NULL DEFAULT 10,
    int_stat INTEGER NOT NULL DEFAULT 10,
    wis_stat INTEGER NOT NULL DEFAULT 10,
    cha_stat INTEGER NOT NULL DEFAULT 10,
    proficiency_bonus INTEGER NOT NULL DEFAULT 2,
    gold INTEGER NOT NULL DEFAULT 0,
    status_effects_json TEXT NOT NULL DEFAULT '[]',
    personality TEXT NOT NULL DEFAULT '',
    backstory TEXT NOT NULL DEFAULT '',
    loyalty INTEGER NOT NULL DEFAULT 75,
    is_alive INTEGER NOT NULL DEFAULT 1,
    is_in_party INTEGER NOT NULL DEFAULT 1,
    portrait_icon TEXT NOT NULL DEFAULT '⚔️',
    ability_name TEXT NOT NULL DEFAULT '',
    ability_description TEXT NOT NULL DEFAULT '',
    ability_key TEXT NOT NULL DEFAULT '',
    ability_uses_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS inventory_items (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    name TEXT NOT NULL,
    item_type TEXT NOT NULL CHECK (item_type IN ('weapon', 'armor', 'shield', 'consumable', 'relic', 'misc')),
    description TEXT NOT NULL DEFAULT '',
    quantity INTEGER NOT NULL DEFAULT 1,
    equipped INTEGER NOT NULL DEFAULT 0,
    damage_dice TEXT NOT NULL DEFAULT '',
    damage_type TEXT NOT NULL DEFAULT '',
    attack_stat TEXT NOT NULL DEFAULT 'str',
    attack_bonus INTEGER NOT NULL DEFAULT 0,
    ac_bonus INTEGER NOT NULL DEFAULT 0,
    armor_base_ac INTEGER NOT NULL DEFAULT 0,
    armor_dex_cap INTEGER NOT NULL DEFAULT 99,
    heal_dice TEXT NOT NULL DEFAULT '',
    value_gold INTEGER NOT NULL DEFAULT 0,
    properties_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (owner_id) REFERENCES characters(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS combat_sessions (
    id TEXT PRIMARY KEY,
    started_turn INTEGER NOT NULL,
    ended_turn INTEGER,
    status TEXT NOT NULL CHECK (status IN ('active', 'victory', 'defeat', 'fled')),
    round_number INTEGER NOT NULL DEFAULT 1,
    current_turn_index INTEGER NOT NULL DEFAULT 0,
    initiative_order_json TEXT NOT NULL DEFAULT '[]',
    enemy_ids_json TEXT NOT NULL DEFAULT '[]',
    combat_log_json TEXT NOT NULL DEFAULT '[]',
    summary TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS history_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_number INTEGER NOT NULL,
    timestamp TEXT NOT NULL,
    entry_type TEXT NOT NULL,
    actor_name TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL,
    mechanical_data_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS map_nodes (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    region TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    biome TEXT NOT NULL DEFAULT 'ruins',
    icon TEXT NOT NULL DEFAULT '🏚️',
    landmark_id TEXT NOT NULL DEFAULT '',
    world_x REAL NOT NULL DEFAULT 50.0,
    world_y REAL NOT NULL DEFAULT 50.0,
    local_x REAL NOT NULL DEFAULT 0.0,
    local_y REAL NOT NULL DEFAULT 0.0,
    danger_level INTEGER NOT NULL DEFAULT 1,
    discovered INTEGER NOT NULL DEFAULT 1,
    visited_count INTEGER NOT NULL DEFAULT 1,
    combats_won INTEGER NOT NULL DEFAULT 0,
    first_turn INTEGER NOT NULL DEFAULT 0,
    last_turn INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS map_edges (
    from_id TEXT NOT NULL,
    to_id TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    discovered INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (from_id, to_id),
    FOREIGN KEY (from_id) REFERENCES map_nodes(id) ON DELETE CASCADE,
    FOREIGN KEY (to_id) REFERENCES map_nodes(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS site_missions (
    id TEXT PRIMARY KEY,
    site_key TEXT NOT NULL,
    site_name TEXT NOT NULL,
    region TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (status IN ('exploring', 'quest_proposed', 'quest_active', 'opportunity_ready', 'completed')),
    turns_in_site INTEGER NOT NULL DEFAULT 0,
    turns_since_event INTEGER NOT NULL DEFAULT 0,
    turns_until_proposal INTEGER NOT NULL DEFAULT 2,
    turns_until_opportunity INTEGER NOT NULL DEFAULT 3,
    proposal_count INTEGER NOT NULL DEFAULT 0,
    refused_quests_json TEXT NOT NULL DEFAULT '[]',
    quest_json TEXT NOT NULL DEFAULT '{}',
    awaiting_guardian_combat INTEGER NOT NULL DEFAULT 0,
    started_turn INTEGER NOT NULL DEFAULT 0,
    accepted_turn INTEGER,
    opportunity_turn INTEGER,
    completed_turn INTEGER,
    completion_summary TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_inventory_owner ON inventory_items(owner_id);
CREATE INDEX IF NOT EXISTS idx_history_turn ON history_log(turn_number);
"""


def _safe_json_loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return default


def parse_int(value: Any, default: int = 0) -> int:
    """Safely parse integers even when an LLM returns strings like '2/5', '+10 po', or 'DD 14'."""
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        m = re.search(r"[+-]?\d+", value.strip())
        if m:
            try:
                return int(m.group(0))
            except ValueError:
                return default
    return default


class GameDatabase:
    """Manages a single campaign's SQLite database file."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)
            # Auto-migrate existing campaign databases missing newer columns
            char_cols = {row["name"] for row in conn.execute("PRAGMA table_info(characters)").fetchall()}
            if "ability_uses_json" not in char_cols:
                conn.execute("ALTER TABLE characters ADD COLUMN ability_uses_json TEXT NOT NULL DEFAULT '{}'")

    # ------------------------------------------------------------------
    # Game metadata
    # ------------------------------------------------------------------
    def init_meta(
        self,
        game_id: str,
        title: str,
        language: str,
        llm_provider: str,
        llm_model: str,
        llm_base_url: str,
        lore_intro: str,
    ) -> None:
        now = utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO game_meta (
                    id, title, created_at, updated_at, language,
                    turn_number, mode, llm_provider, llm_model, llm_base_url, lore_intro
                ) VALUES (?, ?, ?, ?, ?, 0, 'exploration', ?, ?, ?, ?)
                """,
                (
                    game_id,
                    title,
                    now,
                    now,
                    language,
                    llm_provider,
                    llm_model,
                    llm_base_url,
                    lore_intro,
                ),
            )

    def get_meta(self) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM game_meta LIMIT 1").fetchone()
            if not row:
                return {}
            data = dict(row)
            data["db_file"] = self.db_path.name
            data["db_path"] = str(self.db_path)
            return data

    def update_meta(self, **fields: Any) -> dict[str, Any]:
        allowed = {
            "title",
            "language",
            "turn_number",
            "mode",
            "llm_provider",
            "llm_model",
            "llm_base_url",
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        updates["updated_at"] = utc_now()
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values())
        with self._connect() as conn:
            conn.execute(f"UPDATE game_meta SET {set_clause}", values)
        return self.get_meta()

    def increment_turn(self) -> int:
        meta = self.get_meta()
        next_turn = int(meta.get("turn_number", 0)) + 1
        self.update_meta(turn_number=next_turn)
        return next_turn

    # ------------------------------------------------------------------
    # Environment state
    # ------------------------------------------------------------------
    def init_environment(self, env: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO environment_state (
                    id, region, location_name, location_description, weather,
                    time_of_day, day_number, danger_level, active_quests_json,
                    world_flags_json, nearby_exits_json, notable_features_json
                ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    env.get("region", "Marches de Fractardom"),
                    env.get("location_name", "Ruines de Val-Rouille"),
                    env.get("location_description", ""),
                    env.get("weather", "Pluie battante"),
                    env.get("time_of_day", "Crépuscule"),
                    int(env.get("day_number", 1)),
                    int(env.get("danger_level", 1)),
                    json.dumps(env.get("active_quests", []), ensure_ascii=False),
                    json.dumps(env.get("world_flags", {}), ensure_ascii=False),
                    json.dumps(env.get("nearby_exits", []), ensure_ascii=False),
                    json.dumps(env.get("notable_features", []), ensure_ascii=False),
                ),
            )

    def get_environment(self) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM environment_state WHERE id = 1").fetchone()
            if not row:
                return {}
            d = dict(row)
            return {
                "region": d["region"],
                "location_name": d["location_name"],
                "location_description": d["location_description"],
                "weather": d["weather"],
                "time_of_day": d["time_of_day"],
                "day_number": d["day_number"],
                "danger_level": d["danger_level"],
                "active_quests": _safe_json_loads(d["active_quests_json"], []),
                "world_flags": _safe_json_loads(d["world_flags_json"], {}),
                "nearby_exits": _safe_json_loads(d["nearby_exits_json"], []),
                "notable_features": _safe_json_loads(d["notable_features_json"], []),
            }

    def update_environment(self, updates: dict[str, Any]) -> dict[str, Any]:
        current = self.get_environment()
        if not current:
            return {}
        str_fields = ("region", "location_name", "location_description", "weather", "time_of_day")
        list_fields = ("active_quests", "nearby_exits", "notable_features")
        for key in (
            *str_fields,
            "day_number",
            "danger_level",
            *list_fields,
            "world_flags",
        ):
            if key not in updates or updates[key] is None:
                continue
            val = updates[key]
            if key == "danger_level":
                parsed = parse_int(val, current.get("danger_level", 1))
                current[key] = max(1, min(5, parsed))
            elif key == "day_number":
                parsed = parse_int(val, current.get("day_number", 1))
                current[key] = max(1, parsed)
            elif key == "world_flags":
                if isinstance(val, dict):
                    merged = dict(current.get("world_flags", {}))
                    merged.update(val)
                    current[key] = merged
            elif key in list_fields:
                if isinstance(val, list):
                    cleaned = [str(item).strip() for item in val if str(item).strip()]
                    if cleaned:
                        current[key] = cleaned
                elif isinstance(val, str) and val.strip():
                    current[key] = [val.strip()]
            elif key in str_fields:
                s = str(val).strip()
                if s:
                    current[key] = s
        self.init_environment(current)
        self.update_meta()
        return self.get_environment()

    def set_active_quests(self, quests: list[str]) -> dict[str, Any]:
        """Authoritatively replace active_quests (including clearing to empty list)."""
        current = self.get_environment()
        if not current:
            return {}
        current["active_quests"] = [str(q).strip() for q in quests if str(q).strip()]
        self.init_environment(current)
        self.update_meta()
        return self.get_environment()

    # ------------------------------------------------------------------
    # Characters & inventories
    # ------------------------------------------------------------------
    def _deserialize_character(self, row: sqlite3.Row, include_inventory: bool = True) -> dict[str, Any]:
        d = dict(row)
        d["status_effects"] = _safe_json_loads(d.pop("status_effects_json", "[]"), [])
        raw_uses = _safe_json_loads(d.pop("ability_uses_json", "{}"), {})
        d["ability_uses"] = {
            str(k): max(0, int(v))
            for k, v in raw_uses.items()
            if isinstance(v, (int, float))
        } if isinstance(raw_uses, dict) else {}
        d["is_alive"] = bool(d["is_alive"])
        d["is_in_party"] = bool(d["is_in_party"])
        d["modifiers"] = {
            "str": ability_modifier(d["str_stat"]),
            "dex": ability_modifier(d["dex_stat"]),
            "con": ability_modifier(d["con_stat"]),
            "int": ability_modifier(d["int_stat"]),
            "wis": ability_modifier(d["wis_stat"]),
            "cha": ability_modifier(d["cha_stat"]),
        }
        if include_inventory:
            d["inventory"] = self.get_inventory(d["id"])
        if d["role"] in ("player", "companion"):
            from .world import get_character_progression

            prog = get_character_progression(d)
            d["abilities"] = prog["abilities"]
            d["next_feature"] = prog["next_feature"]
        return d

    def _deserialize_item(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["equipped"] = bool(d["equipped"])
        for field in ("damage_dice", "damage_type", "heal_dice", "description"):
            val = d.get(field)
            if val is None or str(val).strip().lower() in ("none", "null"):
                d[field] = ""
        d["properties"] = _safe_json_loads(d.pop("properties_json", "{}"), {})
        return d

    def create_character(self, char: dict[str, Any]) -> dict[str, Any]:
        char_id = char.get("id") or f"{char.get('role', 'char')}_{uuid.uuid4().hex[:8]}"
        max_hp = int(char.get("max_hp", 12))
        hp = int(char.get("hp", max_hp))
        dex_stat = int(char.get("dex_stat", 10))
        base_ac = int(char.get("base_ac", 10))
        ac = int(char.get("ac", base_ac + ability_modifier(dex_stat)))
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO characters (
                    id, name, role, race, char_class, level, xp, hp, max_hp, temp_hp,
                    base_ac, ac, initiative_bonus, speed,
                    str_stat, dex_stat, con_stat, int_stat, wis_stat, cha_stat,
                    proficiency_bonus, gold, status_effects_json, personality, backstory,
                    loyalty, is_alive, is_in_party, portrait_icon,
                    ability_name, ability_description, ability_key
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    char_id,
                    char["name"],
                    char.get("role", "npc"),
                    char.get("race", "Humain"),
                    char.get("char_class", "Aventurier"),
                    int(char.get("level", 1)),
                    int(char.get("xp", 0)),
                    hp,
                    max_hp,
                    int(char.get("temp_hp", 0)),
                    base_ac,
                    ac,
                    int(char.get("initiative_bonus", 0)),
                    int(char.get("speed", 30)),
                    int(char.get("str_stat", 10)),
                    dex_stat,
                    int(char.get("con_stat", 10)),
                    int(char.get("int_stat", 10)),
                    int(char.get("wis_stat", 10)),
                    int(char.get("cha_stat", 10)),
                    int(char.get("proficiency_bonus", 2)),
                    int(char.get("gold", 0)),
                    json.dumps(char.get("status_effects", []), ensure_ascii=False),
                    char.get("personality", ""),
                    char.get("backstory", ""),
                    int(char.get("loyalty", 75)),
                    1 if char.get("is_alive", True) and hp > 0 else 0,
                    1 if char.get("is_in_party", True) else 0,
                    char.get("portrait_icon", "⚔️"),
                    char.get("ability_name", ""),
                    char.get("ability_description", ""),
                    char.get("ability_key", ""),
                ),
            )
        for item in char.get("starting_items", []):
            self.add_item(char_id, item)
        self.recalculate_ac(char_id)
        return self.get_character(char_id)  # type: ignore[return-value]

    def get_character(self, char_id: str, include_inventory: bool = True) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM characters WHERE id = ?", (char_id,)).fetchone()
            if not row:
                return None
            return self._deserialize_character(row, include_inventory=include_inventory)

    def get_player(self) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM characters WHERE role = 'player' LIMIT 1").fetchone()
            if not row:
                return None
            return self._deserialize_character(row, include_inventory=True)

    def get_companions(self, only_in_party: bool = True) -> list[dict[str, Any]]:
        query = "SELECT * FROM characters WHERE role = 'companion'"
        if only_in_party:
            query += " AND is_in_party = 1"
        query += " ORDER BY name ASC"
        with self._connect() as conn:
            rows = conn.execute(query).fetchall()
            return [self._deserialize_character(r, include_inventory=True) for r in rows]

    def get_characters_by_ids(self, char_ids: list[str]) -> list[dict[str, Any]]:
        if not char_ids:
            return []
        placeholders = ",".join("?" for _ in char_ids)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM characters WHERE id IN ({placeholders})", char_ids
            ).fetchall()
            by_id = {r["id"]: self._deserialize_character(r, include_inventory=True) for r in rows}
            return [by_id[cid] for cid in char_ids if cid in by_id]

    def update_character(self, char_id: str, **fields: Any) -> dict[str, Any] | None:
        allowed = {
            "name",
            "level",
            "xp",
            "hp",
            "max_hp",
            "temp_hp",
            "base_ac",
            "ac",
            "initiative_bonus",
            "speed",
            "str_stat",
            "dex_stat",
            "con_stat",
            "int_stat",
            "wis_stat",
            "cha_stat",
            "proficiency_bonus",
            "gold",
            "personality",
            "backstory",
            "loyalty",
            "is_alive",
            "is_in_party",
        }
        updates: dict[str, Any] = {}
        for k, v in fields.items():
            if k == "status_effects":
                updates["status_effects_json"] = json.dumps(v, ensure_ascii=False)
            elif k == "ability_uses":
                updates["ability_uses_json"] = json.dumps(v if isinstance(v, dict) else {}, ensure_ascii=False)
            elif k in allowed:
                if k in ("is_alive", "is_in_party"):
                    updates[k] = 1 if v else 0
                elif k == "loyalty":
                    updates[k] = max(0, min(100, int(v)))
                elif k == "gold":
                    updates[k] = max(0, int(v))
                else:
                    updates[k] = v
        if not updates:
            return self.get_character(char_id)
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [char_id]
        with self._connect() as conn:
            conn.execute(f"UPDATE characters SET {set_clause} WHERE id = ?", values)
        return self.get_character(char_id)

    def consume_ability_use(self, char_id: str, ability_key: str) -> dict[str, int]:
        char = self.get_character(char_id, include_inventory=False)
        if not char or not ability_key:
            return {}
        uses = dict(char.get("ability_uses") or {})
        uses[ability_key] = max(0, int(uses.get(ability_key, 0))) + 1
        self.update_character(char_id, ability_uses=uses)
        return uses

    def reset_party_ability_uses(self) -> None:
        """Restore all daily ability/spell uses for the player and in-party companions (on Long Rest)."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE characters SET ability_uses_json = '{}' WHERE role = 'player' OR (role = 'companion' AND is_in_party = 1)"
            )

    def recalculate_ac(self, char_id: str) -> int:
        char = self.get_character(char_id, include_inventory=True)
        if not char:
            return 10
        dex_mod = ability_modifier(char["dex_stat"])
        equipped_armor = [
            it for it in char["inventory"] if it["equipped"] and it["item_type"] == "armor"
        ]
        equipped_shields = [
            it for it in char["inventory"] if it["equipped"] and it["item_type"] == "shield"
        ]
        if equipped_armor:
            armor = equipped_armor[0]
            base = armor["armor_base_ac"] or 10
            dex_cap = armor["armor_dex_cap"]
            ac = base + min(dex_mod, dex_cap) + armor["ac_bonus"]
        else:
            ac = char["base_ac"] + dex_mod
        for shield in equipped_shields:
            ac += shield["ac_bonus"] or 2
        # Any misc/relic items with passive ac_bonus while equipped
        for item in char["inventory"]:
            if item["equipped"] and item["item_type"] in ("relic", "misc") and item["ac_bonus"]:
                ac += item["ac_bonus"]
        ac = max(8, ac)
        self.update_character(char_id, ac=ac)
        return ac

    def add_item(self, owner_id: str, item: dict[str, Any]) -> dict[str, Any]:
        # Stack identical consumables/misc items by name if unequipped
        name = item["name"]
        item_type = item.get("item_type", "misc")
        quantity = max(1, int(item.get("quantity", 1)))
        if item_type in ("consumable", "misc"):
            with self._connect() as conn:
                existing = conn.execute(
                    "SELECT * FROM inventory_items WHERE owner_id = ? AND name = ? AND item_type = ?",
                    (owner_id, name, item_type),
                ).fetchone()
                if existing:
                    new_qty = existing["quantity"] + quantity
                    conn.execute(
                        "UPDATE inventory_items SET quantity = ? WHERE id = ?",
                        (new_qty, existing["id"]),
                    )
                    updated = conn.execute(
                        "SELECT * FROM inventory_items WHERE id = ?", (existing["id"],)
                    ).fetchone()
                    return self._deserialize_item(updated)

        item_id = item.get("id") or f"item_{uuid.uuid4().hex[:8]}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO inventory_items (
                    id, owner_id, name, item_type, description, quantity, equipped,
                    damage_dice, damage_type, attack_stat, attack_bonus, ac_bonus,
                    armor_base_ac, armor_dex_cap, heal_dice, value_gold, properties_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item_id,
                    owner_id,
                    name,
                    item_type,
                    item.get("description", ""),
                    quantity,
                    1 if item.get("equipped", False) else 0,
                    item.get("damage_dice", ""),
                    item.get("damage_type", ""),
                    item.get("attack_stat", "str"),
                    int(item.get("attack_bonus", 0)),
                    int(item.get("ac_bonus", 0)),
                    int(item.get("armor_base_ac", 0)),
                    int(item.get("armor_dex_cap", 99)),
                    item.get("heal_dice", ""),
                    int(item.get("value_gold", 0)),
                    json.dumps(item.get("properties", {}), ensure_ascii=False),
                ),
            )
            row = conn.execute("SELECT * FROM inventory_items WHERE id = ?", (item_id,)).fetchone()
        if item.get("equipped", False):
            self.recalculate_ac(owner_id)
        return self._deserialize_item(row)

    def get_inventory(self, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM inventory_items
                WHERE owner_id = ?
                ORDER BY equipped DESC, item_type ASC, name ASC
                """,
                (owner_id,),
            ).fetchall()
            return [self._deserialize_item(r) for r in rows]

    def get_item(self, item_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM inventory_items WHERE id = ?", (item_id,)).fetchone()
            return self._deserialize_item(row) if row else None

    def toggle_equip_item(self, owner_id: str, item_id: str) -> dict[str, Any] | None:
        item = self.get_item(item_id)
        if not item or item["owner_id"] != owner_id:
            return None
        if item["item_type"] not in ("weapon", "armor", "shield", "relic"):
            return item
        new_state = 0 if item["equipped"] else 1
        with self._connect() as conn:
            if new_state == 1 and item["item_type"] in ("weapon", "armor", "shield"):
                conn.execute(
                    "UPDATE inventory_items SET equipped = 0 WHERE owner_id = ? AND item_type = ?",
                    (owner_id, item["item_type"]),
                )
            conn.execute(
                "UPDATE inventory_items SET equipped = ? WHERE id = ?",
                (new_state, item_id),
            )
        self.recalculate_ac(owner_id)
        return self.get_item(item_id)

    def consume_item(self, owner_id: str, item_id: str) -> dict[str, Any] | None:
        item = self.get_item(item_id)
        if not item or item["owner_id"] != owner_id:
            return None
        with self._connect() as conn:
            if item["quantity"] > 1:
                conn.execute(
                    "UPDATE inventory_items SET quantity = quantity - 1 WHERE id = ?",
                    (item_id,),
                )
            else:
                conn.execute("DELETE FROM inventory_items WHERE id = ?", (item_id,))
        return item

    # ------------------------------------------------------------------
    # Combat sessions
    # ------------------------------------------------------------------
    def create_combat_session(
        self,
        started_turn: int,
        initiative_order: list[dict[str, Any]],
        enemy_ids: list[str],
    ) -> dict[str, Any]:
        combat_id = f"combat_{uuid.uuid4().hex[:8]}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO combat_sessions (
                    id, started_turn, ended_turn, status, round_number,
                    current_turn_index, initiative_order_json, enemy_ids_json,
                    combat_log_json, summary
                ) VALUES (?, ?, NULL, 'active', 1, 0, ?, ?, '[]', '')
                """,
                (
                    combat_id,
                    started_turn,
                    json.dumps(initiative_order, ensure_ascii=False),
                    json.dumps(enemy_ids, ensure_ascii=False),
                ),
            )
        self.update_meta(mode="combat")
        return self.get_active_combat()  # type: ignore[return-value]

    def _deserialize_combat(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["initiative_order"] = _safe_json_loads(d.pop("initiative_order_json", "[]"), [])
        d["enemy_ids"] = _safe_json_loads(d.pop("enemy_ids_json", "[]"), [])
        d["combat_log"] = _safe_json_loads(d.pop("combat_log_json", "[]"), [])
        d["enemies"] = self.get_characters_by_ids(d["enemy_ids"])
        return d

    def get_active_combat(self) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM combat_sessions WHERE status = 'active' ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            return self._deserialize_combat(row) if row else None

    def get_recent_combats(self, limit: int = 3) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM combat_sessions ORDER BY rowid DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [self._deserialize_combat(r) for r in rows]

    def update_combat_session(self, combat_id: str, **fields: Any) -> dict[str, Any] | None:
        updates: dict[str, Any] = {}
        for k, v in fields.items():
            if k == "initiative_order":
                updates["initiative_order_json"] = json.dumps(v, ensure_ascii=False)
            elif k == "enemy_ids":
                updates["enemy_ids_json"] = json.dumps(v, ensure_ascii=False)
            elif k == "combat_log":
                updates["combat_log_json"] = json.dumps(v, ensure_ascii=False)
            elif k in ("ended_turn", "status", "round_number", "current_turn_index", "summary"):
                updates[k] = v
        if not updates:
            return self.get_active_combat()
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [combat_id]
        with self._connect() as conn:
            conn.execute(f"UPDATE combat_sessions SET {set_clause} WHERE id = ?", values)
            row = conn.execute("SELECT * FROM combat_sessions WHERE id = ?", (combat_id,)).fetchone()
            return self._deserialize_combat(row) if row else None

    # ------------------------------------------------------------------
    # History log
    # ------------------------------------------------------------------
    def add_history(
        self,
        turn_number: int,
        entry_type: str,
        actor_name: str,
        content: str,
        mechanical_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ts = utc_now()
        mech_json = json.dumps(mechanical_data or {}, ensure_ascii=False)
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO history_log (turn_number, timestamp, entry_type, actor_name, content, mechanical_data_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (turn_number, ts, entry_type, actor_name, content, mech_json),
            )
            row_id = cur.lastrowid
            row = conn.execute("SELECT * FROM history_log WHERE id = ?", (row_id,)).fetchone()
        return self._deserialize_history(row)

    def _deserialize_history(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["mechanical_data"] = _safe_json_loads(d.pop("mechanical_data_json", "{}"), {})
        return d

    def get_history(self, limit: int = 80) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM (
                    SELECT * FROM history_log ORDER BY id DESC LIMIT ?
                ) ORDER BY id ASC
                """,
                (limit,),
            ).fetchall()
            return [self._deserialize_history(r) for r in rows]

    # ------------------------------------------------------------------
    # Cartographer (World map + Local dungeon graph)
    # ------------------------------------------------------------------
    def _get_raw_map_nodes(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM map_nodes ORDER BY discovered DESC, first_turn ASC, name ASC"
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["discovered"] = bool(d["discovered"])
                out.append(d)
            return out

    def _get_raw_map_edges(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM map_edges").fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["discovered"] = bool(d["discovered"])
                out.append(d)
            return out

    def _upsert_map_edge(self, from_id: str, to_id: str, discovered: bool = True, label: str = "") -> None:
        if not from_id or not to_id or from_id == to_id:
            return
        a, b = (from_id, to_id) if from_id < to_id else (to_id, from_id)
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT discovered FROM map_edges WHERE from_id = ? AND to_id = ?", (a, b)
            ).fetchone()
            if existing:
                new_disc = 1 if (existing["discovered"] or discovered) else 0
                conn.execute(
                    "UPDATE map_edges SET discovered = ? WHERE from_id = ? AND to_id = ?",
                    (new_disc, a, b),
                )
            else:
                conn.execute(
                    "INSERT INTO map_edges (from_id, to_id, label, discovered) VALUES (?, ?, ?, ?)",
                    (a, b, label, 1 if discovered else 0),
                )

    def record_map_location(
        self,
        *,
        name: str,
        region: str = "",
        description: str = "",
        danger_level: int = 1,
        turn_number: int = 0,
        previous_location_name: str = "",
        direction_hint: str = "",
        nearby_exits: list[str] | None = None,
    ) -> dict[str, Any]:
        """Record a visited location on both the Kingdom world map and the local dungeon graph."""
        from .cartographer import (
            choose_preferred_location_name,
            clean_location_display_name,
            compute_local_coords,
            compute_world_coords,
            find_matching_map_node,
            infer_biome_and_icon,
            slugify_location,
        )

        raw_name = (name or "").strip()
        if not raw_name:
            return {}
        clean_name = clean_location_display_name(raw_name) or raw_name

        existing_nodes = self._get_raw_map_nodes()
        matched_node = find_matching_map_node(clean_name, existing_nodes)
        node_id = matched_node["id"] if matched_node else slugify_location(clean_name)

        prev_match = (
            find_matching_map_node(previous_location_name, existing_nodes)
            if previous_location_name
            else None
        )
        prev_id = prev_match["id"] if prev_match else (slugify_location(previous_location_name) if previous_location_name else "")
        parent_node = prev_match if (prev_match and prev_match["id"] != node_id) else None
        if parent_node is None and existing_nodes:
            # Fallback to most recently visited node as parent
            visited = [n for n in existing_nodes if n["discovered"] and n["id"] != node_id]
            if visited:
                parent_node = max(visited, key=lambda n: (n["last_turn"], n["visited_count"]))

        if matched_node is not None:
            node = matched_node
            final_name = choose_preferred_location_name(
                node["name"],
                clean_name,
                existing_discovered=bool(node["discovered"]),
                new_discovered=True,
            )
            biome, icon = infer_biome_and_icon(final_name, region or node.get("region", ""), description or node.get("description", ""))
            new_visits = int(node["visited_count"]) + (1 if not node["discovered"] or prev_id != node_id else 0)
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE map_nodes
                    SET name = ?, region = COALESCE(NULLIF(?, ''), region),
                        description = COALESCE(NULLIF(?, ''), description),
                        biome = ?, icon = ?, danger_level = ?,
                        discovered = 1, visited_count = ?, last_turn = ?
                    WHERE id = ?
                    """,
                    (
                        final_name,
                        region,
                        description,
                        biome,
                        icon,
                        max(1, min(5, int(danger_level))),
                        max(1, new_visits),
                        int(turn_number),
                        node_id,
                    ),
                )
        else:
            biome, icon = infer_biome_and_icon(clean_name, region, description)
            wx, wy, lm_id = compute_world_coords(clean_name, region, description, existing_nodes)
            lx, ly = compute_local_coords(parent_node, existing_nodes, direction_hint=direction_hint)
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO map_nodes (
                        id, name, region, description, biome, icon, landmark_id,
                        world_x, world_y, local_x, local_y, danger_level,
                        discovered, visited_count, combats_won, first_turn, last_turn
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, 0, ?, ?)
                    """,
                    (
                        node_id,
                        clean_name,
                        region,
                        description,
                        biome,
                        icon,
                        lm_id,
                        wx,
                        wy,
                        lx,
                        ly,
                        max(1, min(5, int(danger_level))),
                        int(turn_number),
                        int(turn_number),
                    ),
                )

        if parent_node:
            self._upsert_map_edge(parent_node["id"], node_id, discovered=True)

        # Register nearby exits as rumored (unexplored) connected nodes on the local graph
        if nearby_exits:
            cur_nodes = self._get_raw_map_nodes()
            cur_by_id = {n["id"]: n for n in cur_nodes}
            cur_node = cur_by_id.get(node_id)
            for raw_exit in nearby_exits[:5]:
                # Split comma-joined strings gracefully if an LLM lumped exits together
                parts = [p.strip() for p in str(raw_exit).split(",") if p.strip()]
                for exit_name in parts[:3]:
                    clean_exit = clean_location_display_name(exit_name)
                    if len(clean_exit) < 3:
                        continue
                    exit_match = find_matching_map_node(clean_exit, cur_nodes)
                    if exit_match is not None:
                        exit_id = exit_match["id"]
                        if exit_id == node_id:
                            continue
                        self._upsert_map_edge(node_id, exit_id, discovered=bool(exit_match.get("discovered")))
                        continue

                    exit_id = slugify_location(clean_exit)
                    if exit_id == node_id:
                        continue
                    if exit_id not in cur_by_id:
                        eb, ei = infer_biome_and_icon(clean_exit, region, "")
                        ewx, ewy, elm_id = compute_world_coords(clean_exit, region, "", cur_nodes)
                        elx, ely = compute_local_coords(cur_node, cur_nodes)
                        with self._connect() as conn:
                            conn.execute(
                                """
                                INSERT OR IGNORE INTO map_nodes (
                                    id, name, region, description, biome, icon, landmark_id,
                                    world_x, world_y, local_x, local_y, danger_level,
                                    discovered, visited_count, combats_won, first_turn, last_turn
                                ) VALUES (?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, ?, ?)
                                """,
                                (
                                    exit_id,
                                    clean_exit[:70],
                                    region,
                                    eb,
                                    ei,
                                    elm_id,
                                    ewx,
                                    ewy,
                                    elx,
                                    ely,
                                    max(1, min(5, int(danger_level))),
                                    int(turn_number),
                                    int(turn_number),
                                ),
                            )
                        new_exit_dict = {
                            "id": exit_id,
                            "name": clean_exit[:70],
                            "world_x": ewx,
                            "world_y": ewy,
                            "local_x": elx,
                            "local_y": ely,
                            "discovered": False,
                            "visited_count": 0,
                            "first_turn": int(turn_number),
                        }
                        cur_nodes.append(new_exit_dict)
                        cur_by_id[exit_id] = new_exit_dict
                    self._upsert_map_edge(node_id, exit_id, discovered=bool(cur_by_id[exit_id].get("discovered")))

        updated = {n["id"]: n for n in self._get_raw_map_nodes()}.get(node_id, {})
        return updated

    def deduplicate_map_nodes(self) -> int:
        """Merge duplicate map nodes (e.g. 'Casernes de la Garnison' and 'Les Casernes de la Garnison') in place."""
        from .cartographer import (
            canonical_location_tokens,
            choose_preferred_location_name,
            clean_location_display_name,
            has_travel_prefix,
            infer_biome_and_icon,
            location_names_match,
        )

        merged_count = 0

        def _rank(node: dict[str, Any]) -> tuple[int, int, int, int, int]:
            return (
                1 if node.get("discovered") else 0,
                int(node.get("visited_count", 0)),
                -int(node.get("first_turn", 0)),
                0 if has_travel_prefix(str(node.get("name", ""))) else 1,
                len(canonical_location_tokens(str(node.get("name", "")))),
            )

        def _merge_pair(keep: dict[str, Any], dup: dict[str, Any]) -> None:
            keep_id = keep["id"]
            dup_id = dup["id"]
            keep_disc = bool(keep["discovered"])
            dup_disc = bool(dup["discovered"])
            merged_disc = keep_disc or dup_disc
            merged_name = choose_preferred_location_name(
                str(keep["name"]),
                str(dup["name"]),
                existing_discovered=keep_disc,
                new_discovered=dup_disc,
            )
            merged_region = keep.get("region") or dup.get("region") or ""
            merged_desc = keep.get("description") or dup.get("description") or ""
            biome, icon = infer_biome_and_icon(merged_name, merged_region, merged_desc)
            merged_visits = int(keep.get("visited_count", 0)) + int(dup.get("visited_count", 0))
            if merged_disc and merged_visits < 1:
                merged_visits = 1
            merged_combats = int(keep.get("combats_won", 0)) + int(dup.get("combats_won", 0))
            merged_first = min(int(keep.get("first_turn", 0)), int(dup.get("first_turn", 0)))
            merged_last = max(int(keep.get("last_turn", 0)), int(dup.get("last_turn", 0)))
            merged_danger = (
                int(keep.get("danger_level", 1))
                if keep_disc and not dup_disc
                else max(int(keep.get("danger_level", 1)), int(dup.get("danger_level", 1)))
            )

            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE map_nodes
                    SET name = ?, region = ?, description = ?, biome = ?, icon = ?,
                        danger_level = ?, discovered = ?, visited_count = ?,
                        combats_won = ?, first_turn = ?, last_turn = ?
                    WHERE id = ?
                    """,
                    (
                        merged_name,
                        merged_region,
                        merged_desc,
                        biome,
                        icon,
                        max(1, min(5, merged_danger)),
                        1 if merged_disc else 0,
                        merged_visits,
                        merged_combats,
                        merged_first,
                        merged_last,
                        keep_id,
                    ),
                )

                # Migrate all edges pointing to dup_id over to keep_id
                dup_edges = conn.execute(
                    "SELECT from_id, to_id, label, discovered FROM map_edges WHERE from_id = ? OR to_id = ?",
                    (dup_id, dup_id),
                ).fetchall()
                for e in dup_edges:
                    other_id = e["to_id"] if e["from_id"] == dup_id else e["from_id"]
                    if not other_id or other_id == keep_id or other_id == dup_id:
                        continue
                    a, b = (keep_id, other_id) if keep_id < other_id else (other_id, keep_id)
                    other_row = conn.execute(
                        "SELECT discovered FROM map_nodes WHERE id = ?", (other_id,)
                    ).fetchone()
                    other_disc = bool(other_row["discovered"]) if other_row else False
                    edge_disc = 1 if (e["discovered"] or (merged_disc and other_disc)) else 0
                    existing_edge = conn.execute(
                        "SELECT discovered FROM map_edges WHERE from_id = ? AND to_id = ?",
                        (a, b),
                    ).fetchone()
                    if existing_edge:
                        new_disc = 1 if (existing_edge["discovered"] or edge_disc) else 0
                        conn.execute(
                            "UPDATE map_edges SET discovered = ? WHERE from_id = ? AND to_id = ?",
                            (new_disc, a, b),
                        )
                    else:
                        conn.execute(
                            "INSERT INTO map_edges (from_id, to_id, label, discovered) VALUES (?, ?, ?, ?)",
                            (a, b, e["label"] or "", edge_disc),
                        )

                conn.execute("DELETE FROM map_nodes WHERE id = ?", (dup_id,))

        # Pass 1: exact and typo duplicates; Pass 2: unambiguous prefix/short-alias duplicates
        for allowed_kinds in (("exact", "typo"), ("prefix",)):
            while True:
                nodes = sorted(self._get_raw_map_nodes(), key=_rank, reverse=True)
                pair_to_merge: tuple[dict[str, Any], dict[str, Any]] | None = None
                for idx, candidate in enumerate(nodes):
                    if allowed_kinds == ("prefix",):
                        # Only merge via prefix if candidate matches a SINGLE higher-ranked node unambiguously
                        matches = [
                            other
                            for other in nodes[:idx]
                            if location_names_match(str(candidate["name"]), str(other["name"])) == "prefix"
                        ]
                        if len(matches) == 1:
                            pair_to_merge = (matches[0], candidate)
                            break
                    else:
                        for other in nodes[:idx]:
                            if location_names_match(str(candidate["name"]), str(other["name"])) in allowed_kinds:
                                pair_to_merge = (other, candidate)
                                break
                        if pair_to_merge is not None:
                            break
                if pair_to_merge is None:
                    break
                _merge_pair(pair_to_merge[0], pair_to_merge[1])
                merged_count += 1

        # Clean any remaining leading travel prefixes (e.g. 'Vers le Marais Profond' -> 'Marais Profond')
        for node in self._get_raw_map_nodes():
            raw_name = str(node.get("name", ""))
            if has_travel_prefix(raw_name):
                cleaned = clean_location_display_name(raw_name)
                if cleaned and cleaned != raw_name:
                    with self._connect() as conn:
                        conn.execute("UPDATE map_nodes SET name = ? WHERE id = ?", (cleaned, node["id"]))

        return merged_count

    def record_map_combat_victory(self, location_name: str) -> None:
        from .cartographer import find_matching_map_node, slugify_location

        if not location_name:
            return
        matched = find_matching_map_node(location_name, self._get_raw_map_nodes())
        node_id = matched["id"] if matched else slugify_location(location_name)
        with self._connect() as conn:
            conn.execute(
                "UPDATE map_nodes SET combats_won = combats_won + 1 WHERE id = ?",
                (node_id,),
            )

    def ensure_map_seeded(self) -> None:
        """Backfill map_nodes for existing campaigns created before the Cartographer existed."""
        if self._get_raw_map_nodes():
            return
        env = self.get_environment()
        if not env or not env.get("location_name"):
            return

        region = env.get("region", "Fractardom")
        prev_name = ""

        # Replay historical location changes recorded in history_log
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT turn_number, entry_type, content, mechanical_data_json FROM history_log ORDER BY id ASC"
            ).fetchall()

        for row in rows:
            mech = _safe_json_loads(row["mechanical_data_json"], {})
            turn_num = int(row["turn_number"])
            if row["entry_type"] == "narration" and turn_num == 0:
                m = re.search(r"\*\*(.+?)\*\*", row["content"] or "")
                if m:
                    start_loc = m.group(1).strip()
                    self.record_map_location(
                        name=start_loc,
                        region=region,
                        danger_level=int(env.get("danger_level", 2)),
                        turn_number=0,
                    )
                    prev_name = start_loc
            effects = mech.get("effects") if isinstance(mech, dict) else None
            if isinstance(effects, list):
                for eff in effects:
                    if isinstance(eff, dict) and eff.get("type") == "environment":
                        upd = eff.get("updates") or {}
                        loc = upd.get("location_name")
                        if loc:
                            self.record_map_location(
                                name=str(loc),
                                region=str(upd.get("region") or region),
                                description=str(upd.get("location_description") or ""),
                                danger_level=parse_int(upd.get("danger_level"), int(env.get("danger_level", 2))),
                                turn_number=turn_num,
                                previous_location_name=prev_name,
                            )
                            prev_name = str(loc)

        # Ensure current environment location & its exits are recorded
        meta = self.get_meta()
        self.record_map_location(
            name=env["location_name"],
            region=region,
            description=env.get("location_description", ""),
            danger_level=int(env.get("danger_level", 2)),
            turn_number=int(meta.get("turn_number", 0)),
            previous_location_name=prev_name,
            nearby_exits=env.get("nearby_exits", []),
        )

    def get_map_state(self) -> dict[str, Any]:
        from .cartographer import KINGDOM_LANDMARKS, find_matching_map_node, slugify_location

        self.ensure_map_seeded()
        self.deduplicate_map_nodes()
        env = self.get_environment()
        nodes = self._get_raw_map_nodes()
        edges = self._get_raw_map_edges()
        cur_name = env.get("location_name", "") if env else ""
        cur_match = find_matching_map_node(cur_name, nodes) if cur_name else None
        current_id = cur_match["id"] if cur_match else (slugify_location(cur_name) if cur_name else "")

        discovered_landmarks = {n["landmark_id"] for n in nodes if n["discovered"] and n.get("landmark_id")}
        landmarks = []
        for lm in KINGDOM_LANDMARKS:
            landmarks.append(
                {
                    "id": lm["id"],
                    "key": lm["key"],
                    "name": lm["name"],
                    "region": lm["region"],
                    "description": lm["description"],
                    "biome": lm["biome"],
                    "icon": lm["icon"],
                    "world_x": lm["world_x"],
                    "world_y": lm["world_y"],
                    "danger_level": lm["danger_level"],
                    "discovered": lm["id"] in discovered_landmarks,
                }
            )

        visited_count = sum(1 for n in nodes if n["discovered"])
        rumored_count = sum(1 for n in nodes if not n["discovered"])
        return {
            "world_image": "/assets/fractardom_world_map.jpg",
            "current_node_id": current_id,
            "nodes": nodes,
            "edges": edges,
            "landmarks": landmarks,
            "stats": {
                "visited": visited_count,
                "rumored": rumored_count,
                "landmarks_discovered": len(discovered_landmarks),
                "landmarks_total": len(KINGDOM_LANDMARKS),
            },
        }

    # ------------------------------------------------------------------
    # Site missions & quest lifecycle
    # ------------------------------------------------------------------
    def _deserialize_mission(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["refused_quests"] = _safe_json_loads(d.pop("refused_quests_json", "[]"), [])
        d["quest"] = _safe_json_loads(d.pop("quest_json", "{}"), {})
        d["awaiting_guardian_combat"] = bool(d.get("awaiting_guardian_combat", 0))
        return d

    def create_site_mission(
        self,
        *,
        site_key: str,
        site_name: str,
        region: str = "",
        turns_until_proposal: int = 2,
        started_turn: int = 0,
    ) -> dict[str, Any]:
        mission_id = f"msn_{uuid.uuid4().hex[:8]}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO site_missions (
                    id, site_key, site_name, region, status,
                    turns_in_site, turns_since_event, turns_until_proposal, turns_until_opportunity,
                    proposal_count, refused_quests_json, quest_json, awaiting_guardian_combat,
                    started_turn
                ) VALUES (?, ?, ?, ?, 'exploring', 0, 0, ?, 0, 0, '[]', '{}', 0, ?)
                """,
                (
                    mission_id,
                    site_key,
                    site_name,
                    region,
                    max(1, int(turns_until_proposal)),
                    int(started_turn),
                ),
            )
            row = conn.execute("SELECT * FROM site_missions WHERE id = ?", (mission_id,)).fetchone()
        return self._deserialize_mission(row)

    def get_latest_mission(self) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM site_missions ORDER BY rowid DESC LIMIT 1").fetchone()
        return self._deserialize_mission(row) if row else None

    def get_active_mission(self) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM site_missions WHERE status != 'completed' ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
        return self._deserialize_mission(row) if row else None

    def ensure_mission_initialized(self, rng: Any = None) -> dict[str, Any]:
        """Ensure at least one site mission exists (backfills legacy campaign saves)."""
        latest = self.get_latest_mission()
        if latest is not None:
            return latest
        from .missions import infer_site_key, roll_proposal_delay

        env = self.get_environment()
        meta = self.get_meta()
        loc_name = env.get("location_name", "Les Aqueducs Eventrés de Val-Rouille")
        region = env.get("region", "Fractardom")
        site_key = infer_site_key(loc_name, region)
        return self.create_site_mission(
            site_key=site_key,
            site_name=loc_name,
            region=region,
            turns_until_proposal=roll_proposal_delay(rng=rng),
            started_turn=int(meta.get("turn_number", 0)),
        )

    def update_site_mission(self, mission_id: str, **fields: Any) -> dict[str, Any] | None:
        allowed = {
            "site_key",
            "site_name",
            "region",
            "status",
            "turns_in_site",
            "turns_since_event",
            "turns_until_proposal",
            "turns_until_opportunity",
            "proposal_count",
            "awaiting_guardian_combat",
            "accepted_turn",
            "opportunity_turn",
            "completed_turn",
            "completion_summary",
        }
        updates: dict[str, Any] = {}
        for k, v in fields.items():
            if k == "refused_quests":
                updates["refused_quests_json"] = json.dumps(v, ensure_ascii=False)
            elif k == "quest":
                updates["quest_json"] = json.dumps(v or {}, ensure_ascii=False)
            elif k == "awaiting_guardian_combat":
                updates[k] = 1 if v else 0
            elif k in allowed:
                updates[k] = v
        if not updates:
            return self.get_latest_mission()
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [mission_id]
        with self._connect() as conn:
            conn.execute(f"UPDATE site_missions SET {set_clause} WHERE id = ?", values)
            row = conn.execute("SELECT * FROM site_missions WHERE id = ?", (mission_id,)).fetchone()
        self.update_meta()
        return self._deserialize_mission(row) if row else None

    def get_completed_missions(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM site_missions WHERE status = 'completed' ORDER BY rowid DESC"
            ).fetchall()
        return [self._deserialize_mission(r) for r in rows]

    def get_mission_state(self) -> dict[str, Any]:
        from .missions import get_trial_for_quest, list_site_catalog, sanitize_trial_for_client

        current = self.ensure_mission_initialized()
        if current and isinstance(current.get("quest"), dict) and current["quest"].get("title"):
            q_copy = dict(current["quest"])
            raw_trial = q_copy.get("trial") or get_trial_for_quest(q_copy)
            q_copy["trial"] = sanitize_trial_for_client(raw_trial)
            current = {**current, "quest": q_copy}
        completed = self.get_completed_missions()
        completed_keys = {m["site_key"] for m in completed}
        sites = list_site_catalog()
        for s in sites:
            s["completed"] = s["key"] in completed_keys
            s["is_current"] = bool(current and current.get("site_key") == s["key"])
        return {
            "current": current,
            "completed": completed,
            "completed_count": len(completed),
            "available_sites": sites,
        }

    # ------------------------------------------------------------------
    # Composite snapshots & DB inspection
    # ------------------------------------------------------------------
    def get_full_state(self, history_limit: int = 80) -> dict[str, Any]:
        return {
            "meta": self.get_meta(),
            "environment": self.get_environment(),
            "player": self.get_player(),
            "companions": self.get_companions(only_in_party=True),
            "combat": self.get_active_combat(),
            "map": self.get_map_state(),
            "mission": self.get_mission_state(),
            "history": self.get_history(limit=history_limit),
        }

    def get_db_inspection(self) -> dict[str, Any]:
        tables = [
            "game_meta",
            "environment_state",
            "characters",
            "inventory_items",
            "combat_sessions",
            "site_missions",
            "map_nodes",
            "map_edges",
            "history_log",
        ]
        result: dict[str, Any] = {
            "db_file": self.db_path.name,
            "db_path": str(self.db_path),
            "size_bytes": self.db_path.stat().st_size if self.db_path.exists() else 0,
            "tables": {},
        }
        with self._connect() as conn:
            for table in tables:
                count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                rows = [
                    dict(r)
                    for r in conn.execute(
                        f"SELECT * FROM {table} ORDER BY rowid DESC LIMIT 30"
                    ).fetchall()
                ]
                result["tables"][table] = {"count": count, "rows": rows}
        return result


# ----------------------------------------------------------------------
# Multi-save helpers
# ----------------------------------------------------------------------
def list_games(saves_dir: Path = DEFAULT_SAVES_DIR) -> list[dict[str, Any]]:
    saves_dir = Path(saves_dir)
    if not saves_dir.exists():
        return []
    games: list[dict[str, Any]] = []
    for db_file in sorted(saves_dir.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            db = GameDatabase(db_file)
            meta = db.get_meta()
            player = db.get_player()
            env = db.get_environment()
            if not meta:
                continue
            games.append(
                {
                    "id": meta["id"],
                    "title": meta["title"],
                    "db_file": db_file.name,
                    "updated_at": meta["updated_at"],
                    "turn_number": meta["turn_number"],
                    "mode": meta["mode"],
                    "language": meta["language"],
                    "llm_provider": meta["llm_provider"],
                    "llm_model": meta["llm_model"],
                    "player_name": player["name"] if player else "",
                    "player_class": player["char_class"] if player else "",
                    "player_hp": f"{player['hp']}/{player['max_hp']}" if player else "",
                    "location": env.get("location_name", ""),
                }
            )
        except Exception:
            continue
    return games


def get_game_db(game_id: str, saves_dir: Path = DEFAULT_SAVES_DIR) -> GameDatabase | None:
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", game_id)
    if not safe_id:
        return None
    db_path = Path(saves_dir) / f"{safe_id}.db"
    if not db_path.exists():
        return None
    return GameDatabase(db_path)


def delete_game(game_id: str, saves_dir: Path = DEFAULT_SAVES_DIR) -> bool:
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", game_id)
    if not safe_id:
        return False
    db_path = Path(saves_dir) / f"{safe_id}.db"
    if db_path.exists():
        db_path.unlink()
        return True
    return False
