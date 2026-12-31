"""Automated tests for Fractardom: SQLite isolation, fixed D&D rules, LLM narration, and HTTP API."""

from __future__ import annotations

import io
import json
import random
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from fractardom.db import GameDatabase, get_game_db, list_games
from fractardom.engine import (
    attempt_quest_completion,
    create_campaign,
    depart_for_new_site,
    process_combat_turn,
    process_exploration_turn,
    process_rest,
    respond_to_quest_proposal,
    trigger_encounter,
)
from fractardom.llm import (
    LLMConfig,
    LLMError,
    _parse_ollama_list_output,
    extract_json_object,
    list_anthropic_models,
    list_gemini_models,
    list_ollama_models,
    list_openai_compatible_models,
    list_provider_models,
)
from fractardom.rules import DEFENDING_STATUS, get_effective_ac, roll_d20, roll_dice
from fractardom.server import FractardomRequestHandler


class TestFractardomCore(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.saves_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_per_game_sqlite_isolation_and_schema(self) -> None:
        db1, state1 = create_campaign(
            title="Campagne Nord",
            player_name="Kaelen",
            class_key="legionnaire",
            companion_keys=["aldric", "orin"],
            location_key="val_rouille",
            llm_provider="offline",
            saves_dir=self.saves_dir,
        )
        db2, state2 = create_campaign(
            title="Campagne Marbre",
            player_name="Sera",
            class_key="erudit",
            companion_keys=["lyra"],
            location_key="marbre_blanc",
            llm_provider="offline",
            saves_dir=self.saves_dir,
        )

        self.assertNotEqual(db1.db_path, db2.db_path)
        self.assertTrue(db1.db_path.exists())
        self.assertTrue(db2.db_path.exists())

        games = list_games(self.saves_dir)
        self.assertEqual(len(games), 2)

        # Verify player, companions, inventories, environment, and history
        self.assertEqual(state1["player"]["name"], "Kaelen")
        self.assertEqual(len(state1["companions"]), 2)
        self.assertTrue(len(state1["player"]["inventory"]) >= 3)
        self.assertTrue(len(state1["companions"][0]["inventory"]) >= 2)
        self.assertEqual(state1["environment"]["location_name"], "Les Aqueducs Eventrés de Val-Rouille")
        self.assertGreaterEqual(len(state1["history"]), 2)

        self.assertEqual(state2["player"]["name"], "Sera")
        self.assertEqual(len(state2["companions"]), 1)
        self.assertEqual(state2["companions"][0]["name"], "Lyra « Main-d'Ombre »")

        # Verify DB inspection returns all 6 tables
        insp = db1.get_db_inspection()
        for table in ("game_meta", "environment_state", "characters", "inventory_items", "combat_sessions", "history_log"):
            self.assertIn(table, insp["tables"])

    def test_equip_item_updates_ac(self) -> None:
        db, state = create_campaign(
            title="Test AC",
            player_name="Aldo",
            class_key="legionnaire",
            companion_keys=[],
            llm_provider="offline",
            saves_dir=self.saves_dir,
        )
        player = state["player"]
        initial_ac = player["ac"]
        # Legionnaire starts with shield equipped (+2 AC)
        shield = next(i for i in player["inventory"] if i["item_type"] == "shield")
        self.assertTrue(shield["equipped"])

        db.toggle_equip_item(player["id"], shield["id"])
        updated = db.get_player()
        assert updated is not None
        self.assertEqual(updated["ac"], initial_ac - 2)

        db.toggle_equip_item(player["id"], shield["id"])
        re_equipped = db.get_player()
        assert re_equipped is not None
        self.assertEqual(re_equipped["ac"], initial_ac)

    def test_dice_and_json_extractor(self) -> None:
        rng = random.Random(42)
        r = roll_dice("2d6+3", rng=rng)
        self.assertEqual(len(r["rolls"]), 2)
        self.assertEqual(r["total"], sum(r["rolls"]) + 3)

        crit = roll_dice("1d8", rng=random.Random(42), double_dice=True)
        self.assertEqual(len(crit["rolls"]), 2)

        d20_adv = roll_d20(rng=random.Random(7), advantage=True)
        self.assertEqual(d20_adv["roll"], max(d20_adv["all_rolls"]))

        parsed = extract_json_object('Voici la réponse :\n```json\n{"narration": "Test", "gold": 5}\n```')
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["narration"], "Test")

    def test_ollama_list_parsing_and_cli_fallback(self) -> None:
        sample = (
            "NAME                       ID              SIZE      MODIFIED\n"
            "gemma4:26b                 abc123def456    16 GB     2 days ago\n"
            "llama3.1:latest            999888777666    4.7 GB    5 days ago\n"
        )
        self.assertEqual(_parse_ollama_list_output(sample), ["gemma4:26b", "llama3.1:latest"])
        with patch("fractardom.llm._http_json", side_effect=LLMError("offline")), patch(
            "fractardom.llm._list_ollama_models_cli", return_value=["gemma4:26b"]
        ):
            self.assertEqual(list_ollama_models("http://localhost:11434"), ["gemma4:26b"])

        from fractardom.llm import list_openrouter_free_models

        fake_openrouter = {
            "data": [
                {"id": "openai/gpt-4o", "pricing": {"prompt": "0.000005", "completion": "0.000015"}},
                {"id": "google/gemma-3-27b-it:free", "pricing": {"prompt": "0", "completion": "0"}},
                {"id": "openrouter/free", "pricing": {"prompt": "0", "completion": "0"}},
                {"id": "qwen/qwen3-free-model", "pricing": {"prompt": "0", "completion": "0"}},
            ]
        }
        with patch("fractardom.llm._http_json", return_value=fake_openrouter):
            self.assertEqual(
                list_openrouter_free_models(),
                ["openrouter/free", "google/gemma-3-27b-it:free", "qwen/qwen3-free-model"],
            )

    def test_dynamic_external_provider_model_discovery(self) -> None:
        # 1. Groq (OpenAI-compatible) filters inactive and non-chat models, keeps live models dynamically
        fake_groq = {
            "data": [
                {"id": "llama-3.3-70b-versatile", "active": True},
                {"id": "brand-new-groq-model-2026", "active": True},
                {"id": "deprecated-model", "active": False},
                {"id": "whisper-large-v3", "active": True},
                {"id": "playai-tts", "active": True},
                {"id": "meta-llama/llama-guard-4-12b", "active": True},
            ]
        }
        with patch("fractardom.llm._http_json", return_value=fake_groq) as mock_http:
            groq_models = list_openai_compatible_models(
                "https://api.groq.com/openai/v1", api_key="gsk_test", provider="groq"
            )
            self.assertEqual(groq_models, ["brand-new-groq-model-2026", "llama-3.3-70b-versatile"])
            _, kwargs = mock_http.call_args
            self.assertEqual(kwargs["headers"]["Authorization"], "Bearer gsk_test")

        # 2. OpenAI filters embeddings/audio/image/moderation, falls back to unfiltered for custom servers
        fake_openai = {
            "data": [
                {"id": "gpt-5-mini"},
                {"id": "o4-mini"},
                {"id": "text-embedding-3-large"},
                {"id": "whisper-1"},
                {"id": "dall-e-3"},
                {"id": "omni-moderation-latest"},
                {"id": "gpt-4o-realtime-preview"},
            ]
        }
        with patch("fractardom.llm._http_json", return_value=fake_openai):
            self.assertEqual(
                list_openai_compatible_models("https://api.openai.com/v1", api_key="sk-test"),
                ["gpt-5-mini", "o4-mini"],
            )

        # 3. Anthropic paginates and preserves provider ordering
        anth_pages = [
            {"data": [{"id": "claude-sonnet-4-6"}, {"id": "claude-haiku-4-5"}], "has_more": True, "last_id": "claude-haiku-4-5"},
            {"data": [{"id": "claude-opus-4-6"}], "has_more": False},
        ]
        with patch("fractardom.llm._http_json", side_effect=anth_pages) as mock_anth:
            anth_models = list_anthropic_models("sk-ant-test")
            self.assertEqual(anth_models, ["claude-sonnet-4-6", "claude-haiku-4-5", "claude-opus-4-6"])
            self.assertEqual(mock_anth.call_count, 2)

        # 4. Gemini paginates, filters generateContent + non-chat families, no hardcoded model IDs
        gem_pages = [
            {
                "models": [
                    {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-embedding-001", "supportedGenerationMethods": ["embedContent"]},
                    {"name": "models/gemini-2.5-flash-tts", "supportedGenerationMethods": ["generateContent"]},
                ],
                "nextPageToken": "tok2",
            },
            {
                "models": [
                    {"name": "models/gemini-2.5-pro", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemma-3-27b-it", "supportedGenerationMethods": ["generateContent"]},
                ]
            },
        ]
        with patch("fractardom.llm._http_json", side_effect=gem_pages) as mock_gem:
            gem_models = list_gemini_models("AIza-test")
            self.assertEqual(gem_models, ["gemini-2.5-pro", "gemini-2.5-flash"])
            self.assertEqual(mock_gem.call_count, 2)

        # 5. Missing API keys for external cloud providers report requires_api_key=True without network calls
        with patch.dict("os.environ", {}, clear=True):
            for prov in ("groq", "gemini", "anthropic", "openai"):
                res = list_provider_models(LLMConfig(provider=prov, model="", base_url="", api_key=""))
                self.assertFalse(res["ok"])
                self.assertTrue(res["requires_api_key"], f"{prov} should require an API key")
                self.assertEqual(res["models"], [])

            # Local OpenAI-compatible server (e.g., LM Studio) does NOT require an API key
            with patch("fractardom.llm._http_json", return_value={"data": [{"id": "local-mistral-7b"}]}):
                local_res = list_provider_models(
                    LLMConfig(provider="openai", model="", base_url="http://localhost:1234/v1", api_key="")
                )
                self.assertTrue(local_res["ok"])
                self.assertFalse(local_res["requires_api_key"])
                self.assertEqual(local_res["models"], ["local-mistral-7b"])

    def test_fixed_combat_rules_and_llm_narration_separation(self) -> None:
        db, _ = create_campaign(
            title="Bataille Fixe",
            player_name="Taren",
            class_key="legionnaire",
            companion_keys=["orin"],
            llm_provider="openai",
            llm_model="mock-model",
            saves_dir=self.saves_dir,
        )

        # Mock LLM narration to verify it receives immutable facts without mutating HP
        captured_prompts: list[str] = []

        def fake_chat(config, system_prompt, user_prompt, expect_json=False):
            captured_prompts.append(user_prompt)
            return "L'acier s'entrechoque sous la pluie ; une entaille à la cuisse fait couler le sang."

        cfg = LLMConfig(provider="openai", model="mock-model", api_key="test")
        rng = random.Random(101)

        with patch("fractardom.engine.chat_completion", side_effect=fake_chat):
            enc = trigger_encounter(db, ["ruin_scavenger"], cfg, rng=rng)
            self.assertEqual(enc["state"]["meta"]["mode"], "combat")
            self.assertIsNotNone(enc["state"]["combat"])

            # 1. Defend action sets en_garde (+2 AC)
            def_res = process_combat_turn(db, "defend", cfg, flavor_note="Je lève mon pavois", rng=rng)
            events = def_res["combat_result"]["events"]
            self.assertEqual(events[0]["event_type"], "defend")
            self.assertTrue(any("FAITS MÉCANIQUES IMMUABLES" in p for p in captured_prompts))

            # Verify player status / HP matches DB state exactly
            if def_res["state"]["combat"]:
                # 2. Fight until combat finishes (attack repeatedly)
                for _ in range(15):
                    st = db.get_full_state()
                    if not st["combat"]:
                        break
                    living = [e for e in st["combat"]["enemies"] if e["is_alive"]]
                    if not living:
                        break
                    res = process_combat_turn(
                        db,
                        "attack",
                        cfg,
                        target_id=living[0]["id"],
                        flavor_note="Je frappe son flanc",
                        rng=rng,
                    )
                    if res["combat_result"]["status"] != "active":
                        break

        final_state = db.get_full_state()
        self.assertIn(final_state["meta"]["mode"], ("exploration", "gameover"))
        mech_entries = [h for h in final_state["history"] if h["entry_type"] == "combat_mechanics"]
        narr_entries = [h for h in final_state["history"] if h["entry_type"] == "combat_narration"]
        self.assertGreaterEqual(len(mech_entries), 2)
        self.assertGreaterEqual(len(narr_entries), 2)

    def test_consumable_and_rest_rules(self) -> None:
        db, _ = create_campaign(
            title="Test Soins",
            player_name="Bram",
            class_key="eclaireur",
            companion_keys=["aldric"],
            llm_provider="offline",
            saves_dir=self.saves_dir,
        )
        player = db.get_player()
        assert player is not None
        db.update_character(player["id"], hp=6)

        rest_res = process_rest(db, rest_type="short", rng=random.Random(5))
        healed_player = rest_res["state"]["player"]
        self.assertGreater(healed_player["hp"], 6)
        self.assertLessEqual(healed_player["hp"], healed_player["max_hp"])

        long_res = process_rest(db, rest_type="long")
        self.assertEqual(long_res["state"]["player"]["hp"], long_res["state"]["player"]["max_hp"])
        self.assertEqual(long_res["state"]["environment"]["day_number"], 2)

    def test_llm_quirky_json_types_do_not_crash_narration(self) -> None:
        db, _ = create_campaign(
            title="Test Gemma JSON",
            player_name="Kaelen",
            class_key="legionnaire",
            companion_keys=["aldric"],
            llm_provider="ollama",
            llm_model="gemma4:26b",
            saves_dir=self.saves_dir,
        )
        quirky_reply = json.dumps(
            {
                "narration": "Les empreintes dans la boue mènent vers la porte nord de la garnison.",
                "companion_speech": [{"name": "Ser Aldric de Vaelen", "line": "Ce sont des traces d'orcs."}],
                "environment_updates": {
                    "danger_level": "3/5",
                    "day_number": "Jour 2",
                    "nearby_exits": "Porte nord de la Garnison",
                },
                "state_changes": {
                    "skill_check": {"stat": "wis", "dc": "DD 12", "reason": "Pister les traces"},
                    "gold_delta": "+5 po",
                    "loyalty_changes": {"Aldric": "+2"},
                },
                "start_combat": None,
                "suggested_actions": ["Suivre les traces"],
            }
        )
        cfg = LLMConfig(provider="ollama", model="gemma4:26b")
        with patch("fractardom.engine.chat_completion", return_value=quirky_reply):
            res = process_exploration_turn(db, "J'inspecte les traces dans la boue", cfg)

        st = res["state"]
        self.assertEqual(st["environment"]["danger_level"], 3)
        self.assertEqual(st["environment"]["day_number"], 2)
        self.assertEqual(st["environment"]["nearby_exits"], ["Porte nord de la Garnison"])
        self.assertEqual(st["player"]["gold"], 30)
        self.assertTrue(
            any("empreintes dans la boue" in h["content"] for h in st["history"])
        )

    def test_post_combat_prompt_includes_defeated_enemies_without_truncation(self) -> None:
        db, _ = create_campaign(
            title="Test Post Combat",
            player_name="Kaelen",
            class_key="legionnaire",
            companion_keys=["aldric", "orin", "lyra"],
            llm_provider="ollama",
            llm_model="gemma4:26b",
            saves_dir=self.saves_dir,
        )
        cfg = LLMConfig(provider="offline")
        rng = random.Random(12)
        trigger_encounter(db, ["orc_marauder", "marsh_stalker"], cfg, rng=rng)

        # Defeat both enemies via combat rules
        st = db.get_full_state()
        assert st["combat"] is not None
        for enemy in st["combat"]["enemies"]:
            if enemy["is_alive"]:
                db.update_character(enemy["id"], hp=1)
        for _ in range(10):
            st = db.get_full_state()
            if not st["combat"]:
                break
            living = [e for e in st["combat"]["enemies"] if e["is_alive"]]
            if not living:
                break
            process_combat_turn(db, "attack", cfg, target_id=living[0]["id"], rng=rng)

        self.assertEqual(db.get_meta()["mode"], "exploration")

        captured: list[str] = []

        def fake_chat(config, system_prompt, user_prompt, expect_json=False):
            captured.append(user_prompt)
            return json.dumps(
                {
                    "narration": "Les deux ennemis gisent sans vie dans la boue.",
                    "companion_speech": [],
                    "environment_updates": {},
                    "state_changes": {},
                    "start_combat": None,
                    "suggested_actions": ["Continuer"],
                }
            )

        ollama_cfg = LLMConfig(provider="ollama", model="gemma4:26b")
        with patch("fractardom.engine.chat_completion", side_effect=fake_chat):
            process_exploration_turn(db, "J'inspecte l'insigne trouvée", ollama_cfg, rng=rng)

        self.assertEqual(len(captured), 1)
        prompt = captured[0]
        self.assertIn("AUCUN COMBAT EN COURS", prompt)
        self.assertIn("Maraudeur Orc (MORT / VAINCU, 0/", prompt)
        self.assertIn("Traqueur des Marais (MORT / VAINCU, 0/", prompt)
        self.assertIn("Victoire !", prompt)

    def test_level_up_unlocks_abilities_and_second_wind_works_in_combat(self) -> None:
        db, _ = create_campaign(
            title="Test Level Up",
            player_name="Kaelen",
            class_key="legionnaire",
            companion_keys=["aldric"],
            llm_provider="offline",
            saves_dir=self.saves_dir,
        )
        player = db.get_player()
        assert player is not None
        # Give Kaelen 250 XP so defeating a ruin_scavenger (+75 XP) triggers Level 2
        db.update_character(player["id"], xp=250)

        cfg = LLMConfig(provider="offline")
        rng = random.Random(9)
        trigger_encounter(db, ["ruin_scavenger"], cfg, rng=rng)
        st = db.get_full_state()
        assert st["combat"] is not None
        for enemy in st["combat"]["enemies"]:
            if enemy["is_alive"]:
                db.update_character(enemy["id"], hp=1)

        for _ in range(10):
            st = db.get_full_state()
            if not st["combat"]:
                break
            living = [e for e in st["combat"]["enemies"] if e["is_alive"]]
            if not living:
                break
            process_combat_turn(db, "attack", cfg, target_id=living[0]["id"], rng=rng)

        st = db.get_full_state()
        p = st["player"]
        self.assertEqual(p["level"], 2)
        ability_keys = [a["key"] for a in p["abilities"]]
        self.assertIn("power_strike", ability_keys)
        self.assertIn("second_wind", ability_keys)
        self.assertEqual(p["next_feature"]["level"], 3)
        self.assertTrue(any(h["actor_name"] == "Montée de Niveau" and "Second Souffle" in h["content"] for h in st["history"]))

        # Verify Second Souffle works as an active combat ability at Level 2
        db.update_character(p["id"], hp=10)
        trigger_encounter(db, ["orc_marauder"], cfg, rng=random.Random(3))
        before_hp = db.get_player()["hp"]  # type: ignore[index]
        res = process_combat_turn(db, "ability", cfg, ability_key="second_wind", rng=random.Random(3))
        first_ev = res["combat_result"]["events"][0]
        self.assertEqual(first_ev["event_type"], "heal")
        self.assertEqual(first_ev["action_label"], "Second Souffle")
        self.assertGreater(first_ev["target_hp_after"], before_hp)

    def test_llm_misspelled_narration_key_and_truncated_json_never_leak_raw_json(self) -> None:
        db, _ = create_campaign(
            title="Test Typo JSON",
            player_name="Kaelen",
            class_key="legionnaire",
            companion_keys=["lyra"],
            llm_provider="ollama",
            llm_model="gemma4:26b",
            saves_dir=self.saves_dir,
        )
        typo_reply = json.dumps(
            {
                "narressation": "Vous approchez le lambeau de parchemin de votre torche.",
                "companion_speech": [{"name": "Lyra « Main-d'Ombre »", "line": "C'est un piège."}],
                "environment_updates": {"danger_level": 4},
                "state_changes": {},
                "start_combat": None,
                "suggested_actions": ["Avancer vers les casernes"],
            }
        )
        cfg = LLMConfig(provider="ollama", model="gemma4:26b")
        with patch("fractardom.engine.chat_completion", return_value=typo_reply):
            res = process_exploration_turn(db, "Lire le rapport en détail", cfg)

        st = res["state"]
        narration_entries = [h for h in st["history"] if h["entry_type"] == "narration"]
        self.assertEqual(narration_entries[-1]["content"], "Vous approchez le lambeau de parchemin de votre torche.")
        self.assertEqual(st["environment"]["danger_level"], 4)
        self.assertTrue(any(h["entry_type"] == "companion_dialogue" and "piège" in h["content"] for h in st["history"]))

        # Also test truncated/malformed JSON salvage
        broken_reply = '{\n"narressation": "Un grincement monte des profondeurs de la caserne.",\n"companion_speech": ['
        with patch("fractardom.engine.chat_completion", return_value=broken_reply):
            res2 = process_exploration_turn(db, "Écouter à la porte", cfg)
        narration_entries2 = [h for h in res2["state"]["history"] if h["entry_type"] == "narration"]
        self.assertEqual(narration_entries2[-1]["content"], "Un grincement monte des profondeurs de la caserne.")
        self.assertFalse(narration_entries2[-1]["content"].startswith("{"))

    def test_out_of_combat_healing_spells_and_potions(self) -> None:
        from fractardom.engine import process_out_of_combat_consumable, process_out_of_combat_heal_ability

        db, _ = create_campaign(
            title="Test Soins Hors Combat",
            player_name="Kaelen",
            class_key="legionnaire",
            companion_keys=["orin", "aldric"],
            llm_provider="offline",
            saves_dir=self.saves_dir,
        )
        player = db.get_player()
        assert player is not None
        companions = {c["id"]: c for c in db.get_companions()}
        orin = companions["comp_orin"]

        # Injure both Kaelen and Frère Orin, set Kaelen to Level 2 (unlocks Second Souffle)
        db.update_character(player["id"], level=2, hp=12)
        db.update_character(orin["id"], hp=8)

        # 1. Frère Orin casts Mot de Guérison on himself out of combat
        res_spell = process_out_of_combat_heal_ability(
            db, caster_id=orin["id"], ability_key="healing_word", target_id=orin["id"], rng=random.Random(4)
        )
        orin_after = next(c for c in res_spell["state"]["companions"] if c["id"] == orin["id"])
        self.assertGreater(orin_after["hp"], 8)

        # 2. Kaelen cannot cast Second Souffle on Frère Orin (self-only)
        with self.assertRaises(ValueError):
            process_out_of_combat_heal_ability(
                db, caster_id=player["id"], ability_key="second_wind", target_id=orin["id"]
            )

        # 3. Kaelen casts Second Souffle on himself out of combat
        res_sw = process_out_of_combat_heal_ability(
            db, caster_id=player["id"], ability_key="second_wind", target_id=player["id"], rng=random.Random(4)
        )
        self.assertGreater(res_sw["state"]["player"]["hp"], 12)

        # 4. Kaelen gives his Potion de soins to an injured companion (Ser Aldric)
        aldric = companions["comp_aldric"]
        db.update_character(aldric["id"], hp=10)
        potion = next(i for i in res_sw["state"]["player"]["inventory"] if i["item_type"] == "consumable")
        res_pot = process_out_of_combat_consumable(
            db, owner_id=player["id"], item_id=potion["id"], target_id=aldric["id"], rng=random.Random(4)
        )
        aldric_after = next(c for c in res_pot["state"]["companions"] if c["id"] == aldric["id"])
        self.assertGreater(aldric_after["hp"], 10)

        # 5. Consumable with 'None' heal_dice is sanitized and still heals cleanly
        bad_item = db.add_item(
            player["id"],
            {"name": "Viande séchée", "item_type": "consumable", "heal_dice": "None"},
        )
        self.assertEqual(bad_item["heal_dice"], "")
        db.update_character(aldric["id"], hp=10)
        res_food = process_out_of_combat_consumable(
            db, owner_id=player["id"], item_id=bad_item["id"], target_id=aldric["id"], rng=random.Random(4)
        )
        self.assertGreater(res_food["event"]["healed"], 0)

    def test_cartographer_tracks_locations_edges_combats_and_backfill(self) -> None:
        db, state = create_campaign(
            title="Test Cartographe",
            player_name="Kaelen",
            class_key="legionnaire",
            companion_keys=["aldric"],
            location_key="val_rouille",
            llm_provider="ollama",
            llm_model="gemma4:26b",
            saves_dir=self.saves_dir,
        )
        m0 = state["map"]
        self.assertEqual(m0["stats"]["visited"], 1)
        self.assertGreaterEqual(m0["stats"]["rumored"], 2)
        val_lm = next(l for l in m0["landmarks"] if l["id"] == "landmark_val_rouille")
        self.assertTrue(val_lm["discovered"])

        # Move to a new room via LLM environment_updates with direction hint
        move_reply = json.dumps(
            {
                "narration": "Vous pénétrez dans la Grande Salle de la Garnison.",
                "companion_speech": [],
                "environment_updates": {
                    "location_name": "Grande Salle de la Garnison",
                    "location_description": "Une vaste salle aux dalles fissurées.",
                    "direction": "nord",
                    "danger_level": 3,
                    "nearby_exits": ["Couloir des Casernes", "Les Aqueducs Eventrés de Val-Rouille"],
                },
                "state_changes": {},
                "start_combat": None,
                "suggested_actions": ["Explorer les casernes"],
            }
        )
        cfg = LLMConfig(provider="ollama", model="gemma4:26b")
        with patch("fractardom.engine.chat_completion", return_value=move_reply):
            res = process_exploration_turn(db, "J'entre dans la garnison", cfg)

        m1 = res["state"]["map"]
        self.assertEqual(m1["stats"]["visited"], 2)
        self.assertEqual(m1["current_node_id"], "grande_salle_de_la_garnison")
        self.assertTrue(any(e["discovered"] for e in m1["edges"]))

        # Win a combat in this room -> increments combats_won on the map node
        rng = random.Random(7)
        off_cfg = LLMConfig(provider="offline")
        trigger_encounter(db, ["ruin_scavenger"], off_cfg, rng=rng)
        st = db.get_full_state()
        if st["combat"]:
            for e in st["combat"]["enemies"]:
                if e["is_alive"]:
                    db.update_character(e["id"], hp=1)
            for _ in range(8):
                st = db.get_full_state()
                if not st["combat"]:
                    break
                living = [e for e in st["combat"]["enemies"] if e["is_alive"]]
                if not living:
                    break
                process_combat_turn(db, "attack", off_cfg, target_id=living[0]["id"], rng=rng)

        cur_node = next(n for n in db.get_map_state()["nodes"] if n["id"] == "grande_salle_de_la_garnison")
        self.assertGreaterEqual(cur_node["combats_won"], 1)

        # Simulate legacy .db backfill (clear map_nodes & map_edges, ensure get_map_state rebuilds from history)
        with db._connect() as conn:
            conn.execute("DELETE FROM map_edges")
            conn.execute("DELETE FROM map_nodes")
        rebuilt = db.get_map_state()
        self.assertGreaterEqual(rebuilt["stats"]["visited"], 2)
        self.assertEqual(rebuilt["current_node_id"], "grande_salle_de_la_garnison")

    def test_cartographer_deduplicates_articles_prefixes_typos_and_preserves_distinct_rooms(self) -> None:
        from fractardom.cartographer import location_names_match

        # Positive matches
        self.assertEqual(location_names_match("Les Casernes de la Garnison", "Casernes de la Garnison"), "exact")
        self.assertEqual(location_names_match("Les Casernes de la Garnison", "Caserne de la Garnison"), "exact")
        self.assertEqual(location_names_match("Vers le Marais Profond", "Marais Profond"), "exact")
        self.assertEqual(location_names_match("Couloir des Officiers (Bloqué)", "Couloir des Officiers"), "exact")
        self.assertEqual(
            location_names_match("Couloir de la Garde, Garnison Rouillée", "Couloir de la Garde, Garnies Rouillée"),
            "typo",
        )
        self.assertEqual(location_names_match("Vers les Casernes", "Les Casernes de la Garnison"), "prefix")

        # Negative matches (must NEVER be merged)
        self.assertIsNone(location_names_match("Muraille Nord de la Garnison", "Muraille Sud de la Garnison"))
        self.assertIsNone(location_names_match("Couloir de la Garde", "Couloir de la Forge"))
        self.assertIsNone(location_names_match("Quartiers Supérieurs de la Garnison", "Quartiers Inférieurs de la Garnison"))
        self.assertIsNone(location_names_match("Tour (Nord)", "Tour (Sud)"))
        self.assertIsNone(location_names_match("Ancien Poste de Garde de l'Officier", "Couloir des Officiers (Bloqué)"))
        self.assertIsNone(location_names_match("Grande Salle de la Garnison", "Les Casernes de la Garnison"))

        # End-to-end live exploration deduplication
        db, _ = create_campaign(
            title="Test Dedup Carte",
            player_name="Kaelen",
            class_key="legionnaire",
            companion_keys=["aldric"],
            location_key="val_rouille",
            llm_provider="ollama",
            llm_model="gemma4:26b",
            saves_dir=self.saves_dir,
        )
        db.record_map_location(
            name="Les Casernes de la Garnison",
            region="Marches Noyées de Fractardom",
            description="Rangées de couchettes brisées.",
            danger_level=3,
            turn_number=2,
            previous_location_name="Les Aqueducs Eventrés de Val-Rouille",
            nearby_exits=["Ruines périphériques de la Garnison"],
        )
        db.record_map_location(
            name="Ruines périphériques de la Garnison",
            region="Marches Noyées de Fractardom",
            description="Piliers brisés dans la brume.",
            danger_level=2,
            turn_number=3,
            previous_location_name="Les Casernes de la Garnison",
            nearby_exits=[
                "Casernes de la Garnison",
                "Vers les Casernes",
                "Vers le Marais Profond",
                "Marais Profond",
            ],
        )

        m = db.get_map_state()
        node_names = [n["name"] for n in m["nodes"]]
        # Only one barracks node and one deep marsh node
        self.assertEqual(sum("caserne" in n.lower() for n in node_names), 1)
        self.assertEqual(sum("marais profond" in n.lower() for n in node_names), 1)
        self.assertIn("Les Casernes de la Garnison", node_names)
        self.assertIn("Marais Profond", node_names)

        # Revisiting via article-less variant updates the existing node instead of creating a duplicate
        revisit = db.record_map_location(
            name="Casernes de la Garnison",
            region="Marches Noyées de Fractardom",
            turn_number=4,
            previous_location_name="Ruines périphériques de la Garnison",
        )
        self.assertEqual(revisit["id"], "les_casernes_de_la_garnison")
        self.assertEqual(revisit["name"], "Les Casernes de la Garnison")
        self.assertEqual(revisit["visited_count"], 2)

        # Retroactive deduplication of legacy pre-existing duplicate rows + edge migration
        with db._connect() as conn:
            conn.execute(
                """
                INSERT INTO map_nodes (
                    id, name, region, description, biome, icon, landmark_id,
                    world_x, world_y, local_x, local_y, danger_level,
                    discovered, visited_count, combats_won, first_turn, last_turn
                ) VALUES
                ('casernes_de_la_garnison', 'Casernes de la Garnison', 'Marches', '', 'fortress', '🛡️', 'landmark_val_rouille', 34.0, 24.0, 4.0, 0.0, 2, 0, 0, 0, 5, 5),
                ('vers_les_casernes', 'Vers les Casernes', 'Marches', '', 'fortress', '🛡️', 'landmark_val_rouille', 34.0, 24.0, 5.0, 0.0, 2, 0, 0, 0, 5, 5),
                ('couloir_de_la_garde_garnison_rouillee', 'Couloir de la Garde, Garnison Rouillée', 'Marches', '', 'dungeon', '🕯️', 'landmark_val_rouille', 34.0, 24.0, 6.0, 0.0, 3, 1, 1, 1, 6, 6),
                ('couloir_de_la_garde_garnies_rouillee', 'Couloir de la Garde, Garnies Rouillée', 'Marches', '', 'dungeon', '🕯️', 'landmark_val_rouille', 34.0, 24.0, 7.0, 0.0, 3, 1, 1, 0, 7, 7)
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO map_edges (from_id, to_id, label, discovered) VALUES
                ('casernes_de_la_garnison', 'couloir_de_la_garde_garnies_rouillee', '', 0),
                ('couloir_de_la_garde_garnies_rouillee', 'couloir_de_la_garde_garnison_rouillee', '', 1)
                """
            )

        merged = db.deduplicate_map_nodes()
        self.assertGreaterEqual(merged, 3)
        after = db.get_map_state()
        after_ids = {n["id"] for n in after["nodes"]}
        self.assertIn("les_casernes_de_la_garnison", after_ids)
        self.assertNotIn("casernes_de_la_garnison", after_ids)
        self.assertNotIn("vers_les_casernes", after_ids)
        self.assertIn("couloir_de_la_garde_garnison_rouillee", after_ids)
        self.assertNotIn("couloir_de_la_garde_garnies_rouillee", after_ids)
        # Verify migrated edge now connects canonical barracks and canonical guard corridor
        edge_pairs = {(e["from_id"], e["to_id"]) for e in after["edges"]}
        self.assertIn(("couloir_de_la_garde_garnison_rouillee", "les_casernes_de_la_garnison"), edge_pairs)

    def test_daily_ability_limits_short_rest_and_long_rest_recovery(self) -> None:
        from fractardom.engine import process_out_of_combat_heal_ability

        db, state = create_campaign(
            title="Test Charges Journalieres",
            player_name="Kaelen",
            class_key="legionnaire",
            companion_keys=["aldric", "orin"],
            llm_provider="offline",
            saves_dir=self.saves_dir,
        )
        player = state["player"]
        ps = next(a for a in player["abilities"] if a["key"] == "power_strike")
        self.assertEqual(ps["max_uses"], 3)
        self.assertEqual(ps["uses_remaining"], 3)

        aldric = next(c for c in state["companions"] if c["id"] == "comp_aldric")
        loh = next(a for a in aldric["abilities"] if a["key"] == "lay_on_hands")
        self.assertEqual(loh["max_uses"], 2)
        self.assertEqual(loh["uses_remaining"], 2)

        # 1. Exhaust Aldric's Imposition des Mains (2/day) out of combat
        db.update_character(player["id"], hp=5)
        process_out_of_combat_heal_ability(
            db, caster_id=aldric["id"], ability_key="lay_on_hands", target_id=player["id"], rng=random.Random(1)
        )
        db.update_character(player["id"], hp=5)
        process_out_of_combat_heal_ability(
            db, caster_id=aldric["id"], ability_key="lay_on_hands", target_id=player["id"], rng=random.Random(2)
        )
        aldric_after = next(c for c in db.get_companions() if c["id"] == aldric["id"])
        loh_after = next(a for a in aldric_after["abilities"] if a["key"] == "lay_on_hands")
        self.assertEqual(loh_after["uses_remaining"], 0)

        # 3rd cast fails cleanly
        db.update_character(player["id"], hp=5)
        with self.assertRaises(ValueError):
            process_out_of_combat_heal_ability(
                db, caster_id=aldric["id"], ability_key="lay_on_hands", target_id=player["id"], rng=random.Random(3)
            )

        # 2. Short rest does NOT restore daily abilities
        short_res = process_rest(db, rest_type="short", rng=random.Random(4))
        self.assertFalse(short_res["rest"]["abilities_restored"])
        aldric_short = next(c for c in short_res["state"]["companions"] if c["id"] == aldric["id"])
        self.assertEqual(
            next(a for a in aldric_short["abilities"] if a["key"] == "lay_on_hands")["uses_remaining"],
            0,
        )

        # 3. Exhaust player's Frappe Impériale (3/day) in combat; 4th attempt raises ValueError
        cfg = LLMConfig(provider="offline")
        rng = random.Random(15)
        # Keep player healthy and spawn a durable enemy so we can test 3 uses in one combat
        db.update_character(player["id"], hp=player["max_hp"])
        trigger_encounter(db, ["elder_wyrmling"], cfg, rng=rng)
        st = db.get_full_state()
        assert st["combat"] is not None
        enemy_id = st["combat"]["enemies"][0]["id"]
        db.update_character(enemy_id, max_hp=200, hp=200)

        for expected_rem in (2, 1, 0):
            db.update_character(player["id"], hp=player["max_hp"])
            res = process_combat_turn(db, "ability", cfg, target_id=enemy_id, ability_key="power_strike", rng=rng)
            p_ab = next(a for a in res["state"]["player"]["abilities"] if a["key"] == "power_strike")
            self.assertEqual(p_ab["uses_remaining"], expected_rem)
            # Also verify companion AI (Aldric at 0 charges) did not cheat into negative uses
            aldric_cbt = next(c for c in res["state"]["companions"] if c["id"] == aldric["id"])
            self.assertEqual(
                next(a for a in aldric_cbt["abilities"] if a["key"] == "lay_on_hands")["uses_remaining"],
                0,
            )

        # 4th use of power_strike in combat is rejected
        with self.assertRaises(ValueError):
            process_combat_turn(db, "ability", cfg, target_id=enemy_id, ability_key="power_strike", rng=rng)

        # End combat by defeating the enemy
        db.update_character(enemy_id, hp=1)
        for _ in range(10):
            if not db.get_active_combat():
                break
            db.update_character(player["id"], hp=player["max_hp"])
            process_combat_turn(db, "attack", cfg, target_id=enemy_id, rng=rng)
        self.assertIsNone(db.get_active_combat())

        # 4. Long rest restores ALL daily ability/spell uses for player and companions
        long_res = process_rest(db, rest_type="long")
        self.assertTrue(long_res["rest"]["abilities_restored"])
        p_restored = next(a for a in long_res["state"]["player"]["abilities"] if a["key"] == "power_strike")
        self.assertEqual(p_restored["uses_remaining"], 3)
        aldric_restored = next(c for c in long_res["state"]["companions"] if c["id"] == aldric["id"])
        self.assertEqual(
            next(a for a in aldric_restored["abilities"] if a["key"] == "lay_on_hands")["uses_remaining"],
            2,
        )
        self.assertTrue(
            any("rechargés" in h["content"] for h in long_res["state"]["history"] if h["entry_type"] == "system")
        )

    def test_site_mission_proposal_refusal_acceptance_and_completion_lifecycle(self) -> None:
        rng = random.Random(42)
        db, state = create_campaign(
            title="Test Mission Site",
            player_name="Kaelen",
            class_key="legionnaire",
            companion_keys=["aldric", "orin"],
            location_key="val_rouille",
            llm_provider="offline",
            saves_dir=self.saves_dir,
            rng=rng,
        )
        cfg = LLMConfig(provider="offline")

        # 1. Starts in 'exploring' with random proposal delay in [5, 10] and no forced active quest
        m0 = state["mission"]["current"]
        self.assertEqual(m0["status"], "exploring")
        self.assertGreaterEqual(m0["turns_until_proposal"], 5)
        self.assertLessEqual(m0["turns_until_proposal"], 10)
        self.assertEqual(state["environment"]["active_quests"], [])

        # 2. Explore turns until first quest is proposed
        delay1 = m0["turns_until_proposal"]
        last_res = None
        for idx in range(delay1):
            last_res = process_exploration_turn(db, "J'observe les arches et les ruines.", cfg, rng=rng)
            cur = last_res["state"]["mission"]["current"]
            if idx < delay1 - 1:
                self.assertEqual(cur["status"], "exploring")
            else:
                self.assertEqual(cur["status"], "quest_proposed")
                self.assertEqual(last_res["mission_event"]["type"], "quest_proposed")

        q1_key = last_res["state"]["mission"]["current"]["quest"]["key"]  # type: ignore[index]

        # 3. Refuse first quest -> returns to 'exploring' with a new random delay in [5, 10], then proposes a DIFFERENT quest
        ref1 = respond_to_quest_proposal(db, accept=False, llm_config=cfg, rng=rng)
        self.assertEqual(ref1["decision"], "refused")
        m_after_ref1 = ref1["state"]["mission"]["current"]
        self.assertEqual(m_after_ref1["status"], "exploring")
        self.assertIn(q1_key, m_after_ref1["refused_quests"])
        delay2 = m_after_ref1["turns_until_proposal"]
        self.assertGreaterEqual(delay2, 5)
        self.assertLessEqual(delay2, 10)

        for _ in range(delay2):
            last_res = process_exploration_turn(db, "Je continue à explorer les décombres.", cfg, rng=rng)
        m_prop2 = last_res["state"]["mission"]["current"]  # type: ignore[index]
        self.assertEqual(m_prop2["status"], "quest_proposed")
        q2_key = m_prop2["quest"]["key"]
        self.assertNotEqual(q2_key, q1_key)

        # 4. Refuse second quest -> third quest is also distinct
        ref2 = respond_to_quest_proposal(db, accept=False, llm_config=cfg, rng=rng)
        delay3 = ref2["state"]["mission"]["current"]["turns_until_proposal"]
        for _ in range(delay3):
            last_res = process_exploration_turn(db, "Je poursuis mon repérage dans les ruines.", cfg, rng=rng)
        m_prop3 = last_res["state"]["mission"]["current"]  # type: ignore[index]
        self.assertEqual(m_prop3["status"], "quest_proposed")
        q3 = m_prop3["quest"]
        self.assertNotIn(q3["key"], (q1_key, q2_key))

        # 5. Accept third quest -> enters 'quest_active' with random opportunity delay in [10, 20]
        acc = respond_to_quest_proposal(db, accept=True, llm_config=cfg, rng=rng)
        self.assertEqual(acc["decision"], "accepted")
        m_act = acc["state"]["mission"]["current"]
        self.assertEqual(m_act["status"], "quest_active")
        opp_delay = m_act["turns_until_opportunity"]
        self.assertGreaterEqual(opp_delay, 10)
        self.assertLessEqual(opp_delay, 20)
        self.assertTrue(any(q3["title"] in line for line in acc["state"]["environment"]["active_quests"]))

        # 6. Explore until completion opportunity arrives (with a final trial attached)
        for idx in range(opp_delay):
            last_res = process_exploration_turn(db, "Je cherche des indices pour avancer vers l'objectif.", cfg, rng=rng)
            cur = last_res["state"]["mission"]["current"]
            if idx < opp_delay - 1:
                self.assertEqual(cur["status"], "quest_active")
            else:
                self.assertEqual(cur["status"], "opportunity_ready")
                self.assertEqual(last_res["mission_event"]["type"], "opportunity_ready")
                self.assertIn(cur["quest"]["trial"]["type"], ("boss_combat", "riddle", "dilemma", "gauntlet"))

        # 7. Defer once -> returns to 'quest_active' briefly, then opportunity reappears
        deferred = attempt_quest_completion(db, approach="defer", llm_config=cfg, rng=rng)
        self.assertEqual(deferred["outcome"], "deferred")
        retry_delay = deferred["state"]["mission"]["current"]["turns_until_opportunity"]
        self.assertIn(retry_delay, (1, 2, 3))
        for _ in range(retry_delay):
            last_res = process_exploration_turn(db, "Je me prépare avant de revenir vers l'objectif.", cfg, rng=rng)
        self.assertEqual(last_res["state"]["mission"]["current"]["status"], "opportunity_ready")  # type: ignore[index]

        # 8. Complete via boss fight override ('fight') and defeat the boss -> mission completes!
        xp_before = db.get_player()["xp"]  # type: ignore[index]
        gold_before = db.get_player()["gold"]  # type: ignore[index]
        fight_res = attempt_quest_completion(db, approach="fight", llm_config=cfg, rng=rng)
        self.assertEqual(fight_res["outcome"], "boss_combat")
        self.assertEqual(fight_res["state"]["meta"]["mode"], "combat")
        st = db.get_full_state()
        assert st["combat"] is not None
        # Verify the final trial combat is genuinely tougher (boosted Boss HP >= 25)
        self.assertTrue(any(e["max_hp"] >= 25 for e in st["combat"]["enemies"]))
        for enemy in st["combat"]["enemies"]:
            if enemy["is_alive"]:
                db.update_character(enemy["id"], hp=1)
        for _ in range(15):
            st = db.get_full_state()
            if not st["combat"]:
                break
            living = [e for e in st["combat"]["enemies"] if e["is_alive"]]
            if not living:
                break
            process_combat_turn(db, "attack", cfg, target_id=living[0]["id"], rng=rng)

        after_m1 = db.get_full_state()
        self.assertEqual(after_m1["meta"]["mode"], "mission_complete")
        self.assertEqual(after_m1["mission"]["current"]["status"], "completed")
        self.assertEqual(after_m1["mission"]["completed_count"], 1)
        self.assertGreater(after_m1["player"]["xp"], xp_before)
        self.assertGreater(after_m1["player"]["gold"], gold_before)

        # Cannot keep exploring finished site without departing to a new site
        with self.assertRaises(ValueError):
            process_exploration_turn(db, "Je continue d'errer ici.", cfg, rng=rng)

        # 9. Depart to a new site ('fer_brise') -> resets mission lifecycle & keeps hero progression
        dep = depart_for_new_site(db, site_key="fer_brise", llm_config=cfg, rng=rng)
        self.assertEqual(dep["state"]["meta"]["mode"], "exploration")
        self.assertEqual(dep["state"]["mission"]["current"]["site_key"], "fer_brise")
        self.assertEqual(dep["state"]["mission"]["current"]["status"], "exploring")
        val_entry = next(s for s in dep["state"]["mission"]["available_sites"] if s["key"] == "val_rouille")
        self.assertTrue(val_entry["completed"])

    def test_mission_final_trials_boss_riddle_dilemma_and_gauntlet(self) -> None:
        from fractardom.missions import QUEST_TRIALS, SITE_QUEST_TEMPLATES, get_trial_for_quest

        cfg = LLMConfig(provider="offline")
        rng = random.Random(7)

        def _setup_opportunity(quest_key: str) -> tuple[GameDatabase, dict]:
            db, _ = create_campaign(
                title=f"Trial {quest_key}",
                player_name="Kaelen",
                class_key="legionnaire",
                companion_keys=["aldric"],
                location_key="val_rouille",
                llm_provider="offline",
                saves_dir=self.saves_dir,
                rng=rng,
            )
            q_tmpl = next(q for q in SITE_QUEST_TEMPLATES if q["key"] == quest_key)
            quest = dict(q_tmpl)
            quest["trial"] = get_trial_for_quest(quest, rng=rng)
            m = db.ensure_mission_initialized(rng=rng)
            db.update_site_mission(m["id"], status="opportunity_ready", quest=quest)
            return db, quest

        # 1. RIDDLE TRIAL: secret correct_key is never leaked to client; wrong answer triggers trap + combat; right answer completes
        db_r_bad, _ = _setup_opportunity("val_rouille_aqueduct_relic")
        client_trial = db_r_bad.get_mission_state()["current"]["quest"]["trial"]
        self.assertNotIn("correct_key", client_trial)
        self.assertEqual(client_trial["type"], "riddle")
        hp_before = db_r_bad.get_player()["hp"]  # type: ignore[index]
        wrong_res = attempt_quest_completion(db_r_bad, approach="trial", choice_key="pluie", llm_config=cfg, rng=rng)
        self.assertEqual(wrong_res["outcome"], "riddle_failed_combat")
        self.assertEqual(wrong_res["state"]["meta"]["mode"], "combat")
        self.assertLess(wrong_res["state"]["player"]["hp"], hp_before)

        db_r_ok, _ = _setup_opportunity("val_rouille_aqueduct_relic")
        ok_res = attempt_quest_completion(db_r_ok, approach="trial", choice_key="rouille", llm_config=cfg, rng=rng)
        self.assertEqual(ok_res["outcome"], "completed")
        self.assertEqual(ok_res["state"]["meta"]["mode"], "mission_complete")
        self.assertTrue(ok_res["trial_result"]["solved"])

        # 2. DILEMMA TRIAL: ruthless choice grants gold & drops loyalty; boss choice triggers boss combat
        db_d, _ = _setup_opportunity("val_rouille_governor_seal")
        aldric_loy_before = db_d.get_companions()[0]["loyalty"]
        gold_before = db_d.get_player()["gold"]  # type: ignore[index]
        dil_res = attempt_quest_completion(db_d, approach="trial", choice_key="seize_ruthless", llm_config=cfg, rng=rng)
        self.assertEqual(dil_res["outcome"], "completed")
        self.assertEqual(dil_res["state"]["meta"]["mode"], "mission_complete")
        self.assertLess(dil_res["state"]["companions"][0]["loyalty"], aldric_loy_before)
        self.assertGreater(dil_res["state"]["player"]["gold"], gold_before + 30)

        # 3. GAUNTLET TRIAL: high-DC check (DD 13) completes on success and triggers trap + guardians on failure
        db_g_fail, _ = _setup_opportunity("fer_brise_sealed_armory")
        with patch("fractardom.rules.roll_d20", return_value={"roll": 2, "all_rolls": [2], "mode": "normal", "is_crit": False, "is_fumble": False}):
            g_fail = attempt_quest_completion(db_g_fail, approach="trial", choice_key="str_force", llm_config=cfg, rng=rng)
        self.assertEqual(g_fail["outcome"], "gauntlet_failed_combat")
        self.assertEqual(g_fail["state"]["meta"]["mode"], "combat")

        db_g_ok, _ = _setup_opportunity("fer_brise_sealed_armory")
        with patch("fractardom.rules.roll_d20", return_value={"roll": 18, "all_rolls": [18], "mode": "normal", "is_crit": False, "is_fumble": False}):
            g_ok = attempt_quest_completion(db_g_ok, approach="trial", choice_key="str_force", llm_config=cfg, rng=rng)
        self.assertEqual(g_ok["outcome"], "completed")
        self.assertEqual(g_ok["state"]["meta"]["mode"], "mission_complete")

        # 4. BOSS COMBAT TRIAL: spawns tough Boss + escort
        db_b, _ = _setup_opportunity("val_rouille_orc_totem")
        b_res = attempt_quest_completion(db_b, approach="trial", llm_config=cfg, rng=rng)
        self.assertEqual(b_res["outcome"], "boss_combat")
        self.assertEqual(b_res["state"]["meta"]["mode"], "combat")
        self.assertGreaterEqual(len(b_res["state"]["combat"]["enemies"]), 3)
        self.assertTrue(any("Boss" in e["name"] for e in b_res["state"]["combat"]["enemies"]))
        # Sanity: every quest template in catalog has a defined final trial
        for q in SITE_QUEST_TEMPLATES:
            self.assertIn(q["key"], QUEST_TRIALS)


class _DummyServer:
    def __init__(self, saves_dir: Path, api_keys_path: Path | None = None):
        from fractardom.llm import load_saved_api_keys, persist_saved_api_keys

        self.saves_dir = saves_dir
        self._locks_guard = threading.Lock()
        self._keys_guard = threading.Lock()
        self._game_locks: dict[str, threading.Lock] = {}
        self.api_keys_path = api_keys_path or (saves_dir / ".test_api_keys.json")
        self.session_api_keys: dict[str, str] = load_saved_api_keys(self.api_keys_path)
        self._persist_fn = persist_saved_api_keys

    def get_api_key(self, provider: str) -> str:
        with self._keys_guard:
            return self.session_api_keys.get((provider or "").lower().strip(), "")

    def set_api_key(self, provider: str, api_key: str) -> None:
        prov = (provider or "").lower().strip()
        val = (api_key or "").strip()
        if not prov or not val:
            return
        with self._keys_guard:
            self.session_api_keys[prov] = val
            self._persist_fn(self.session_api_keys, self.api_keys_path)

    def clear_api_key(self, provider: str) -> None:
        prov = (provider or "").lower().strip()
        with self._keys_guard:
            if prov in self.session_api_keys:
                del self.session_api_keys[prov]
                self._persist_fn(self.session_api_keys, self.api_keys_path)

    def get_game_lock(self, game_id: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._game_locks.get(game_id)
            if lock is None:
                lock = threading.Lock()
                self._game_locks[game_id] = lock
            return lock


class _FakeSocket:
    def __init__(self, raw_request: bytes):
        self._rfile = io.BytesIO(raw_request)
        self._wfile = io.BytesIO()

    def makefile(self, mode: str, *args, **kwargs):
        if "r" in mode:
            return self._rfile
        return self._wfile

    def sendall(self, data: bytes) -> None:
        self._wfile.write(data)

    def close(self) -> None:
        pass


class TestFractardomHTTPAPI(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.saves_dir = Path(self._tmp.name)
        self.server = _DummyServer(saves_dir=self.saves_dir)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _raw_req(self, method: str, path: str, body: dict | None = None) -> tuple[int, bytes]:
        payload = json.dumps(body).encode("utf-8") if body is not None else b""
        raw_http = (
            f"{method} {path} HTTP/1.1\r\n"
            f"Host: localhost\r\n"
            f"Content-Type: application/json\r\n"
            f"Content-Length: {len(payload)}\r\n"
            f"\r\n"
        ).encode("utf-8") + payload
        sock = _FakeSocket(raw_http)
        FractardomRequestHandler(sock, ("127.0.0.1", 0), self.server)  # type: ignore[arg-type]
        raw_resp = sock._wfile.getvalue()
        header_part, _, resp_body = raw_resp.partition(b"\r\n\r\n")
        status_line = header_part.split(b"\r\n")[0].decode("utf-8")
        status_code = int(status_line.split(" ")[1])
        return status_code, resp_body

    def _req(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        status, raw = self._raw_req(method, path, body)
        return status, json.loads(raw.decode("utf-8"))

    def test_full_http_gameplay_lifecycle(self) -> None:
        # 1. Static HTML & World Map image served
        status, html_bytes = self._raw_req("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("FRACTARDOM", html_bytes.decode("utf-8"))

        status, img_bytes = self._raw_req("GET", "/assets/fractardom_world_map.jpg")
        self.assertEqual(status, 200)
        self.assertTrue(img_bytes.startswith(b"\xff\xd8\xff"))

        # 2. Catalog
        status, cat = self._req("GET", "/api/catalog")
        self.assertEqual(status, 200)
        self.assertIn("Once, the paved roads of Fractardom", cat["intro_en"])
        self.assertGreaterEqual(len(cat["classes"]), 4)

        # 3. Create campaign
        status, created = self._req(
            "POST",
            "/api/games",
            {
                "title": "Test API",
                "player_name": "Elowen",
                "class_key": "pillard",
                "companion_keys": ["aldric", "lyra"],
                "location_key": "fer_brise",
                "llm_provider": "offline",
                "llm_model": "chroniqueur-local",
            },
        )
        self.assertEqual(status, 201)
        game_id = created["state"]["meta"]["id"]

        # 4. Exploration turn
        status, exp = self._req(
            "POST",
            f"/api/games/{game_id}/action",
            {"input": "Je fouille les décombres du bastion."},
        )
        self.assertEqual(status, 200)
        self.assertEqual(exp["state"]["meta"]["turn_number"], 1)

        # 5. Trigger encounter + execute combat attack
        status, enc = self._req(
            "POST",
            f"/api/games/{game_id}/encounter",
            {"enemies": ["orc_marauder", "drake_whelp"]},
        )
        self.assertEqual(status, 200)
        self.assertEqual(enc["state"]["meta"]["mode"], "combat")
        enemy_id = enc["state"]["combat"]["enemies"][0]["id"]

        status, cbt = self._req(
            "POST",
            f"/api/games/{game_id}/combat",
            {
                "action_type": "attack",
                "target_id": enemy_id,
                "flavor_note": "Je vise sa jambe",
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(len(cbt["combat_result"]["events"]) >= 1)

        # 6. Inspect SQLite DB via API
        status, db_info = self._req("GET", f"/api/games/{game_id}/db")
        self.assertEqual(status, 200)
        self.assertGreater(db_info["tables"]["history_log"]["count"], 3)
        self.assertGreater(db_info["tables"]["inventory_items"]["count"], 4)

        # 7. Delete campaign (also verifies Windows SQLite file handles are properly closed!)
        status, deleted = self._req("DELETE", f"/api/games/{game_id}")
        self.assertEqual(status, 200)
        self.assertTrue(deleted["deleted"])

    def test_http_llm_models_endpoint_session_and_env_keys(self) -> None:
        # 1. Missing API key returns requires_api_key=True and key_source='none'
        with patch.dict("os.environ", {}, clear=True):
            status, res = self._req(
                "POST",
                "/api/llm/models",
                {"provider": "groq", "base_url": "https://api.groq.com/openai/v1", "api_key": ""},
            )
            self.assertEqual(status, 200)
            self.assertFalse(res["ok"])
            self.assertTrue(res["requires_api_key"])
            self.assertEqual(res["key_source"], "none")
            self.assertEqual(res["models"], [])

        # 2. Providing a valid API key populates live models and caches the key in session memory
        fake_groq = {"data": [{"id": "llama-3.3-70b-versatile", "active": True}, {"id": "qwen-qwq-32b", "active": True}]}
        with patch("fractardom.llm._http_json", return_value=fake_groq):
            status, res = self._req(
                "POST",
                "/api/llm/models",
                {"provider": "groq", "base_url": "https://api.groq.com/openai/v1", "api_key": "gsk_valid"},
            )
            self.assertEqual(status, 200)
            self.assertTrue(res["ok"])
            self.assertEqual(res["key_source"], "input")
            self.assertEqual(res["models"], ["llama-3.3-70b-versatile", "qwen-qwq-32b"])
            self.assertEqual(self.server.session_api_keys.get("groq"), "gsk_valid")

        # 3. Failed fetch with an invalid key must NOT overwrite the valid session key
        with patch("fractardom.llm._http_json", side_effect=LLMError("Erreur HTTP 401")):
            status, bad = self._req(
                "POST",
                "/api/llm/models",
                {"provider": "groq", "base_url": "https://api.groq.com/openai/v1", "api_key": "gsk_bad"},
            )
            self.assertEqual(status, 200)
            self.assertFalse(bad["ok"])
            self.assertEqual(self.server.session_api_keys.get("groq"), "gsk_valid")

        # 4. Subsequent request without api_key automatically uses session key and reflects updated provider models
        updated_groq = {"data": [{"id": "llama-4-scout-17b", "active": True}]}
        with patch("fractardom.llm._http_json", return_value=updated_groq):
            status, res2 = self._req(
                "POST",
                "/api/llm/models",
                {"provider": "groq", "base_url": "https://api.groq.com/openai/v1", "api_key": ""},
            )
            self.assertEqual(status, 200)
            self.assertTrue(res2["ok"])
            self.assertEqual(res2["key_source"], "saved")
            self.assertEqual(res2["models"], ["llama-4-scout-17b"])

        # 5. Environment variable API key works automatically with no input/session key
        with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-ant-env"}, clear=True):
            with patch(
                "fractardom.llm._http_json",
                return_value={"data": [{"id": "claude-sonnet-4-6"}], "has_more": False},
            ):
                status, res3 = self._req(
                    "POST",
                    "/api/llm/models",
                    {"provider": "anthropic", "base_url": "https://api.anthropic.com/v1", "api_key": ""},
                )
                self.assertEqual(status, 200)
                self.assertTrue(res3["ok"])
                self.assertEqual(res3["key_source"], "env")
                self.assertEqual(res3["models"], ["claude-sonnet-4-6"])

    def test_http_mission_endpoints_end_to_end(self) -> None:
        status, created = self._req(
            "POST",
            "/api/games",
            {
                "title": "Test Mission HTTP",
                "player_name": "Vael",
                "class_key": "pillard",
                "companion_keys": ["aldric"],
                "location_key": "val_rouille",
                "llm_provider": "offline",
                "llm_model": "chroniqueur-local",
            },
        )
        self.assertEqual(status, 201)
        game_id = created["state"]["meta"]["id"]
        delay = created["state"]["mission"]["current"]["turns_until_proposal"]

        # Explore until quest proposed
        state = created["state"]
        for _ in range(delay):
            st_code, step = self._req("POST", f"/api/games/{game_id}/action", {"input": "J'explore prudemment les ruines."})
            self.assertEqual(st_code, 200)
            state = step["state"]
        self.assertEqual(state["mission"]["current"]["status"], "quest_proposed")

        # Accept via HTTP
        st_code, accepted = self._req("POST", f"/api/games/{game_id}/mission/respond", {"accept": True})
        self.assertEqual(st_code, 200)
        self.assertEqual(accepted["decision"], "accepted")
        opp_delay = accepted["state"]["mission"]["current"]["turns_until_opportunity"]

        # Explore until opportunity ready
        for _ in range(opp_delay):
            st_code, step = self._req("POST", f"/api/games/{game_id}/action", {"input": "Je cherche l'objectif du site."})
            self.assertEqual(st_code, 200)
            state = step["state"]
        self.assertEqual(state["mission"]["current"]["status"], "opportunity_ready")

        # Complete via HTTP (solve the active trial; if it launches a boss fight, defeat the boss)
        trial = state["mission"]["current"]["quest"]["trial"]
        self.assertIn(trial["type"], ("boss_combat", "riddle", "dilemma", "gauntlet"))
        payload = {"approach": "fight"}
        if trial["type"] == "dilemma":
            payload = {"approach": "trial", "choice_key": trial["choices"][0]["key"]}
        elif trial["type"] == "gauntlet":
            payload = {"approach": "trial", "choice_key": trial["options"][0]["key"]}

        with patch("fractardom.rules.roll_d20", return_value={"roll": 19, "all_rolls": [19], "mode": "normal", "is_crit": False, "is_fumble": False}):
            st_code, comp = self._req("POST", f"/api/games/{game_id}/mission/complete", payload)
        self.assertEqual(st_code, 200)
        if comp["outcome"] != "completed":
            # Boss combat path: defeat enemies to finish mission
            db = get_game_db(game_id, self.saves_dir)
            assert db is not None
            for enemy in comp["state"]["combat"]["enemies"]:
                if enemy["is_alive"]:
                    db.update_character(enemy["id"], hp=1)
            for _ in range(15):
                st = db.get_full_state()
                if not st["combat"]:
                    break
                living = [e for e in st["combat"]["enemies"] if e["is_alive"]]
                if not living:
                    break
                self._req("POST", f"/api/games/{game_id}/combat", {"action_type": "attack", "target_id": living[0]["id"]})
            _, reloaded = self._req("GET", f"/api/games/{game_id}")
            self.assertEqual(reloaded["state"]["meta"]["mode"], "mission_complete")
        else:
            self.assertEqual(comp["state"]["meta"]["mode"], "mission_complete")

        # Depart to a new site via HTTP
        st_code, dep = self._req("POST", f"/api/games/{game_id}/mission/depart", {"site_key": "marbre_blanc"})
        self.assertEqual(st_code, 200)
        self.assertEqual(dep["state"]["meta"]["mode"], "exploration")
        self.assertEqual(dep["state"]["mission"]["current"]["site_key"], "marbre_blanc")

        # Clean up
        self._req("DELETE", f"/api/games/{game_id}")

    def test_api_key_persists_across_server_restart_and_reports_llm_status_on_load(self) -> None:
        keys_file = self.saves_dir / "local_api_keys.json"
        self.server = _DummyServer(saves_dir=self.saves_dir, api_keys_path=keys_file)

        # 1. Create a Gemini game with an API key
        status, created = self._req(
            "POST",
            "/api/games",
            {
                "title": "Ruines Croulantes",
                "player_name": "Kaelen",
                "class_key": "erudit",
                "companion_keys": ["aldric"],
                "location_key": "fer_brise",
                "llm_provider": "gemini",
                "llm_model": "gemini-2.5-flash",
                "api_key": "AIza_test_secret_123",
            },
        )
        self.assertEqual(status, 201)
        game_id = created["state"]["meta"]["id"]
        self.assertTrue(created["llm_status"]["has_api_key"])
        self.assertEqual(created["llm_status"]["key_source"], "saved")

        # Verify the API key is NOT written inside the campaign .db file
        db_bytes = (self.saves_dir / f"{game_id}.db").read_bytes()
        self.assertNotIn(b"AIza_test_secret_123", db_bytes)
        self.assertTrue(keys_file.exists())

        # 2. Simulate full server restart (new server instance reloading persisted local keys)
        self.server = _DummyServer(saves_dir=self.saves_dir, api_keys_path=keys_file)

        # 3. Loading the saved game reports the Gemini key is still available
        status, loaded = self._req("GET", f"/api/games/{game_id}")
        self.assertEqual(status, 200)
        self.assertTrue(loaded["llm_status"]["requires_api_key"])
        self.assertTrue(loaded["llm_status"]["has_api_key"])
        self.assertEqual(loaded["llm_status"]["key_source"], "saved")

        # 4. Taking an exploration turn after restart uses the persisted Gemini key (no offline fallback!)
        captured_keys: list[str] = []

        def fake_chat(config, system_prompt, user_prompt, expect_json=False):
            captured_keys.append(config.resolved_api_key())
            return json.dumps(
                {
                    "narration": "Maître Goren lève les yeux au-dessus de ses balances.",
                    "companion_speech": [],
                    "environment_updates": {},
                    "state_changes": {},
                    "start_combat": None,
                    "suggested_actions": ["Lui parler"],
                }
            )

        with patch("fractardom.engine.chat_completion", side_effect=fake_chat):
            status, turn_res = self._req(
                "POST",
                f"/api/games/{game_id}/action",
                {"input": "J'aborde Maître Goren."},
            )
        self.assertEqual(status, 200)
        self.assertIsNone(turn_res["warning"])
        self.assertEqual(captured_keys, ["AIza_test_secret_123"])

        # 5. Clearing the saved key causes GET /api/games/<id> to warn proactively on load
        with patch.dict("os.environ", {}, clear=True):
            status, cleared = self._req("POST", "/api/llm/keys/clear", {"provider": "gemini"})
            self.assertEqual(status, 200)
            self.assertTrue(cleared["ok"])

            status, loaded_no_key = self._req("GET", f"/api/games/{game_id}")
            self.assertEqual(status, 200)
            self.assertTrue(loaded_no_key["llm_status"]["requires_api_key"])
            self.assertFalse(loaded_no_key["llm_status"]["has_api_key"])
            self.assertEqual(loaded_no_key["llm_status"]["key_source"], "none")

        self._req("DELETE", f"/api/games/{game_id}")


if __name__ == "__main__":
    unittest.main()
