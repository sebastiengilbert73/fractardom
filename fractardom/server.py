"""Zero-dependency HTTP server and REST API for Fractardom."""

from __future__ import annotations

import argparse
import json
import mimetypes
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .db import DEFAULT_SAVES_DIR, delete_game, get_game_db, list_games
from .engine import (
    attempt_quest_completion,
    create_campaign,
    depart_for_new_site,
    process_combat_turn,
    process_exploration_turn,
    process_out_of_combat_consumable,
    process_out_of_combat_heal_ability,
    process_rest,
    respond_to_quest_proposal,
    trigger_encounter,
)
from .llm import (
    LLMConfig,
    LLMError,
    default_api_keys_path,
    list_ollama_models,
    list_openrouter_free_models,
    list_provider_models,
    load_saved_api_keys,
    persist_saved_api_keys,
    provider_requires_api_key,
    test_llm_connection,
)
from .world import (
    BESTIARY,
    FRACTARDOM_INTRO_EN,
    FRACTARDOM_INTRO_FR,
    PLAYER_CLASSES,
    STARTING_COMPANIONS,
    STARTING_LOCATIONS,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


class FractardomServer(ThreadingHTTPServer):
    """ThreadingHTTPServer holding saves directory, per-game locks, and locally persisted API keys."""

    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        saves_dir: Path = DEFAULT_SAVES_DIR,
        api_keys_path: Path | None = None,
    ):
        super().__init__(server_address, FractardomRequestHandler)
        self.saves_dir = Path(saves_dir)
        self.saves_dir.mkdir(parents=True, exist_ok=True)
        self._locks_guard = threading.Lock()
        self._keys_guard = threading.Lock()
        self._game_locks: dict[str, threading.Lock] = {}
        # API keys are persisted in a local user config file (never stored inside campaign .db files)
        self.api_keys_path = Path(api_keys_path) if api_keys_path is not None else default_api_keys_path()
        self.session_api_keys: dict[str, str] = load_saved_api_keys(self.api_keys_path)

    def get_api_key(self, provider: str) -> str:
        prov = (provider or "").lower().strip()
        with self._keys_guard:
            return self.session_api_keys.get(prov, "")

    def set_api_key(self, provider: str, api_key: str) -> None:
        prov = (provider or "").lower().strip()
        val = (api_key or "").strip()
        if not prov or not val:
            return
        with self._keys_guard:
            self.session_api_keys[prov] = val
            persist_saved_api_keys(self.session_api_keys, self.api_keys_path)

    def clear_api_key(self, provider: str) -> None:
        prov = (provider or "").lower().strip()
        if not prov:
            return
        with self._keys_guard:
            if prov in self.session_api_keys:
                del self.session_api_keys[prov]
                persist_saved_api_keys(self.session_api_keys, self.api_keys_path)

    def get_game_lock(self, game_id: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._game_locks.get(game_id)
            if lock is None:
                lock = threading.Lock()
                self._game_locks[game_id] = lock
            return lock


class FractardomRequestHandler(BaseHTTPRequestHandler):
    server: FractardomServer  # type: ignore[assignment]

    def log_message(self, format: str, *args: Any) -> None:
        # Keep console output concise
        pass

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message})

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        if length > 2_000_000:
            raise ValueError("Corps de requête trop volumineux.")
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        if not raw.strip():
            return {}
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("Le corps JSON doit être un objet.")
        return parsed

    def _get_stored_api_key(self, provider: str) -> str:
        prov = (provider or "").lower().strip()
        if hasattr(self.server, "get_api_key"):
            return self.server.get_api_key(prov)
        return self.server.session_api_keys.get(prov, "")

    def _store_api_key(self, provider: str, api_key: str) -> None:
        prov = (provider or "").lower().strip()
        val = (api_key or "").strip()
        if not prov or not val:
            return
        if hasattr(self.server, "set_api_key"):
            self.server.set_api_key(prov, val)
        else:
            self.server.session_api_keys[prov] = val

    def _clear_stored_api_key(self, provider: str) -> None:
        prov = (provider or "").lower().strip()
        if not prov:
            return
        if hasattr(self.server, "clear_api_key"):
            self.server.clear_api_key(prov)
        else:
            self.server.session_api_keys.pop(prov, None)

    def _build_llm_status(self, meta: dict[str, Any]) -> dict[str, Any]:
        provider = str(meta.get("llm_provider") or "ollama").lower().strip()
        model = str(meta.get("llm_model") or "")
        base_url = str(meta.get("llm_base_url") or "")
        requires_key = provider_requires_api_key(provider, base_url)
        stored = self._get_stored_api_key(provider)
        if stored:
            key_source = "saved"
            has_key = True
        elif LLMConfig(provider=provider).env_api_key():
            key_source = "env"
            has_key = True
        else:
            key_source = "none"
            has_key = False
        return {
            "provider": provider,
            "model": model,
            "requires_api_key": requires_key,
            "has_api_key": has_key,
            "key_source": key_source,
        }

    def _build_llm_config(self, game_meta: dict[str, Any], body_llm: dict[str, Any] | None) -> LLMConfig:
        override = body_llm if isinstance(body_llm, dict) else {}
        provider = str(override.get("provider") or game_meta.get("llm_provider") or "ollama").lower().strip()
        model = str(override.get("model") or game_meta.get("llm_model") or "llama3.1")
        base_url = str(override.get("base_url") or game_meta.get("llm_base_url") or "")
        api_key = str(override.get("api_key") or "").strip()
        if api_key:
            self._store_api_key(provider, api_key)
        else:
            api_key = self._get_stored_api_key(provider)
        return LLMConfig(
            provider=provider,
            model=model,
            base_url=base_url,
            api_key=api_key,
        )

    def _serve_static(self, rel_path: str) -> None:
        clean = rel_path.lstrip("/") or "index.html"
        if ".." in clean or clean.startswith("/"):
            self._send_error_json(HTTPStatus.BAD_REQUEST, "Chemin invalide.")
            return
        file_path = (STATIC_DIR / clean).resolve()
        if not str(file_path).startswith(str(STATIC_DIR.resolve())) or not file_path.is_file():
            self._send_error_json(HTTPStatus.NOT_FOUND, "Ressource introuvable.")
            return
        mime, _ = mimetypes.guess_type(str(file_path))
        content = file_path.read_bytes()
        mime_type = mime or "application/octet-stream"
        if mime_type.startswith("text/") or mime_type in ("application/javascript", "application/json", "image/svg+xml"):
            content_type = f"{mime_type}; charset=utf-8"
        else:
            content_type = mime_type
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "public, max-age=3600" if mime_type.startswith("image/") else "no-cache")
        self.end_headers()
        self.wfile.write(content)

    # ------------------------------------------------------------------
    # GET routes
    # ------------------------------------------------------------------
    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/" or not path.startswith("/api/"):
            self._serve_static("index.html" if path == "/" else path)
            return

        try:
            if path == "/api/health":
                self._send_json(HTTPStatus.OK, {"status": "ok"})
                return

            if path == "/api/catalog":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "intro_en": FRACTARDOM_INTRO_EN,
                        "intro_fr": FRACTARDOM_INTRO_FR,
                        "classes": list(PLAYER_CLASSES.values()),
                        "companions": list(STARTING_COMPANIONS.values()),
                        "locations": list(STARTING_LOCATIONS.values()),
                        "bestiary": [
                            {
                                "key": k,
                                "name": v["name"],
                                "level": v["level"],
                                "max_hp": v["max_hp"],
                                "base_ac": v["base_ac"],
                                "portrait_icon": v["portrait_icon"],
                            }
                            for k, v in BESTIARY.items()
                        ],
                    },
                )
                return

            if path == "/api/games":
                self._send_json(HTTPStatus.OK, {"games": list_games(self.server.saves_dir)})
                return

            if path == "/api/llm/ollama-models":
                base_url = (qs.get("base_url") or ["http://localhost:11434"])[0]
                try:
                    models = list_ollama_models(base_url)
                    self._send_json(HTTPStatus.OK, {"ok": True, "models": models})
                except LLMError as exc:
                    self._send_json(HTTPStatus.OK, {"ok": False, "models": [], "error": str(exc)})
                return

            if path == "/api/llm/openrouter-models":
                base_url = (qs.get("base_url") or ["https://openrouter.ai/api/v1"])[0]
                try:
                    models = list_openrouter_free_models(base_url)
                    self._send_json(HTTPStatus.OK, {"ok": True, "models": models})
                except LLMError as exc:
                    self._send_json(HTTPStatus.OK, {"ok": False, "models": ["openrouter/free"], "error": str(exc)})
                return

            parts = [p for p in path.split("/") if p]
            # /api/games/<id>
            if len(parts) == 3 and parts[0] == "api" and parts[1] == "games":
                game_id = parts[2]
                db = get_game_db(game_id, self.server.saves_dir)
                if not db:
                    self._send_error_json(HTTPStatus.NOT_FOUND, "Partie introuvable.")
                    return
                state = db.get_full_state()
                self._send_json(
                    HTTPStatus.OK,
                    {"state": state, "llm_status": self._build_llm_status(state["meta"])},
                )
                return

            # /api/games/<id>/db
            if len(parts) == 4 and parts[0] == "api" and parts[1] == "games" and parts[3] == "db":
                game_id = parts[2]
                db = get_game_db(game_id, self.server.saves_dir)
                if not db:
                    self._send_error_json(HTTPStatus.NOT_FOUND, "Partie introuvable.")
                    return
                self._send_json(HTTPStatus.OK, db.get_db_inspection())
                return

            self._send_error_json(HTTPStatus.NOT_FOUND, "Endpoint GET inconnu.")
        except Exception as exc:
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))

    # ------------------------------------------------------------------
    # DELETE routes
    # ------------------------------------------------------------------
    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]
        try:
            if len(parts) == 3 and parts[0] == "api" and parts[1] == "games":
                game_id = parts[2]
                deleted = delete_game(game_id, self.server.saves_dir)
                if not deleted:
                    self._send_error_json(HTTPStatus.NOT_FOUND, "Partie introuvable.")
                    return
                self._send_json(HTTPStatus.OK, {"deleted": True, "id": game_id})
                return
            self._send_error_json(HTTPStatus.NOT_FOUND, "Endpoint DELETE inconnu.")
        except Exception as exc:
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))

    # ------------------------------------------------------------------
    # POST routes
    # ------------------------------------------------------------------
    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        parts = [p for p in path.split("/") if p]

        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, f"JSON invalide : {exc}")
            return

        try:
            if path == "/api/llm/models":
                provider = str(body.get("provider") or "ollama").lower().strip()
                base_url = str(body.get("base_url") or "")
                input_key = str(body.get("api_key") or "").strip()
                stored_key = self._get_stored_api_key(provider)
                if input_key:
                    effective_key = input_key
                    key_source = "input"
                elif stored_key:
                    effective_key = stored_key
                    key_source = "saved"
                else:
                    effective_key = ""
                    key_source = "env" if LLMConfig(provider=provider).env_api_key() else "none"

                cfg = LLMConfig(
                    provider=provider,
                    model="",
                    base_url=base_url,
                    api_key=effective_key,
                )
                res = list_provider_models(cfg)
                if input_key and res.get("ok"):
                    self._store_api_key(provider, input_key)
                res["key_source"] = key_source
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/llm/keys/clear":
                provider = str(body.get("provider") or "").lower().strip()
                if not provider:
                    self._send_error_json(HTTPStatus.BAD_REQUEST, "provider requis.")
                    return
                self._clear_stored_api_key(provider)
                self._send_json(HTTPStatus.OK, {"ok": True, "provider": provider})
                return

            if path == "/api/llm/test":
                provider = str(body.get("provider") or "ollama").lower().strip()
                input_key = str(body.get("api_key") or "").strip()
                effective_key = input_key or self._get_stored_api_key(provider)
                cfg = LLMConfig(
                    provider=provider,
                    model=str(body.get("model") or ""),
                    base_url=str(body.get("base_url") or ""),
                    api_key=effective_key,
                )
                res = test_llm_connection(cfg)
                if input_key and res.get("ok"):
                    self._store_api_key(provider, input_key)
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/games":
                title = str(body.get("title") or "").strip()
                player_name = str(body.get("player_name") or "Kaelen").strip()
                class_key = str(body.get("class_key") or "legionnaire")
                companion_keys = body.get("companion_keys")
                if not isinstance(companion_keys, list):
                    companion_keys = ["aldric", "orin"]
                location_key = str(body.get("location_key") or "val_rouille")
                language = str(body.get("language") or "fr")
                llm_provider = str(body.get("llm_provider") or "ollama").lower().strip()
                llm_model = str(body.get("llm_model") or "llama3.1")
                llm_base_url = str(body.get("llm_base_url") or "")
                api_key = str(body.get("api_key") or "").strip()
                if api_key:
                    self._store_api_key(llm_provider, api_key)

                _, state = create_campaign(
                    title=title or f"Chronique de {player_name}",
                    player_name=player_name,
                    class_key=class_key,
                    companion_keys=[str(k) for k in companion_keys],
                    location_key=location_key,
                    language=language,
                    llm_provider=llm_provider,
                    llm_model=llm_model,
                    llm_base_url=llm_base_url,
                    saves_dir=self.server.saves_dir,
                )
                self._send_json(
                    HTTPStatus.CREATED,
                    {"state": state, "llm_status": self._build_llm_status(state["meta"])},
                )
                return

            # Routes scoped to /api/games/<id>/...
            if len(parts) >= 4 and parts[0] == "api" and parts[1] == "games":
                game_id = parts[2]
                subroute = "/".join(parts[3:])
                db = get_game_db(game_id, self.server.saves_dir)
                if not db:
                    self._send_error_json(HTTPStatus.NOT_FOUND, "Partie introuvable.")
                    return

                with self.server.get_game_lock(game_id):
                    meta = db.get_meta()

                    if subroute == "settings":
                        provider = str(body.get("llm_provider") or meta.get("llm_provider", "ollama")).lower().strip()
                        model = str(body.get("llm_model") or meta.get("llm_model", "llama3.1"))
                        base_url = str(body.get("llm_base_url") if "llm_base_url" in body else meta.get("llm_base_url", ""))
                        language = str(body.get("language") or meta.get("language", "fr"))
                        api_key = str(body.get("api_key") or "").strip()
                        if api_key:
                            self._store_api_key(provider, api_key)
                        db.update_meta(
                            llm_provider=provider,
                            llm_model=model,
                            llm_base_url=base_url,
                            language=language,
                        )
                        updated_state = db.get_full_state()
                        self._send_json(
                            HTTPStatus.OK,
                            {
                                "state": updated_state,
                                "llm_status": self._build_llm_status(updated_state["meta"]),
                            },
                        )
                        return

                    if subroute == "action":
                        player_input = str(body.get("input") or "").strip()
                        if not player_input:
                            self._send_error_json(HTTPStatus.BAD_REQUEST, "Action vide.")
                            return
                        cfg = self._build_llm_config(meta, body.get("llm"))
                        res = process_exploration_turn(db, player_input, cfg)
                        self._send_json(HTTPStatus.OK, res)
                        return

                    if subroute == "combat":
                        action_type = str(body.get("action_type") or "attack")
                        target_id = body.get("target_id")
                        item_id = body.get("item_id")
                        ability_key = body.get("ability_key")
                        flavor_note = str(body.get("flavor_note") or "").strip()
                        cfg = self._build_llm_config(meta, body.get("llm"))
                        res = process_combat_turn(
                            db,
                            action_type=action_type,
                            llm_config=cfg,
                            target_id=str(target_id) if target_id else None,
                            item_id=str(item_id) if item_id else None,
                            ability_key=str(ability_key) if ability_key else None,
                            flavor_note=flavor_note,
                        )
                        self._send_json(HTTPStatus.OK, res)
                        return

                    if subroute == "encounter":
                        enemies = body.get("enemies")
                        enemy_list = [str(e) for e in enemies] if isinstance(enemies, list) and enemies else None
                        cfg = self._build_llm_config(meta, body.get("llm"))
                        res = trigger_encounter(db, enemy_list, cfg)
                        self._send_json(HTTPStatus.OK, res)
                        return

                    if subroute == "rest":
                        rest_type = "long" if body.get("rest_type") == "long" else "short"
                        res = process_rest(db, rest_type=rest_type)
                        self._send_json(HTTPStatus.OK, res)
                        return

                    if subroute == "inventory/equip":
                        owner_id = str(body.get("owner_id") or "")
                        item_id = str(body.get("item_id") or "")
                        if not owner_id or not item_id:
                            self._send_error_json(HTTPStatus.BAD_REQUEST, "owner_id et item_id requis.")
                            return
                        updated = db.toggle_equip_item(owner_id, item_id)
                        if not updated:
                            self._send_error_json(HTTPStatus.NOT_FOUND, "Objet introuvable.")
                            return
                        self._send_json(HTTPStatus.OK, {"state": db.get_full_state(), "item": updated})
                        return

                    if subroute == "ability":
                        caster_id = str(body.get("caster_id") or "")
                        ability_key = str(body.get("ability_key") or "")
                        target_id = body.get("target_id")
                        if not caster_id or not ability_key:
                            self._send_error_json(HTTPStatus.BAD_REQUEST, "caster_id et ability_key requis.")
                            return
                        res = process_out_of_combat_heal_ability(
                            db,
                            caster_id=caster_id,
                            ability_key=ability_key,
                            target_id=str(target_id) if target_id else None,
                        )
                        self._send_json(HTTPStatus.OK, res)
                        return

                    if subroute == "inventory/use":
                        owner_id = str(body.get("owner_id") or "")
                        item_id = str(body.get("item_id") or "")
                        target_id = body.get("target_id")
                        if not owner_id or not item_id:
                            self._send_error_json(HTTPStatus.BAD_REQUEST, "owner_id et item_id requis.")
                            return
                        res = process_out_of_combat_consumable(
                            db,
                            owner_id=owner_id,
                            item_id=item_id,
                            target_id=str(target_id) if target_id else None,
                        )
                        self._send_json(HTTPStatus.OK, res)
                        return

                    if subroute == "mission/respond":
                        accept = bool(body.get("accept"))
                        cfg = self._build_llm_config(meta, body.get("llm"))
                        res = respond_to_quest_proposal(db, accept=accept, llm_config=cfg)
                        self._send_json(HTTPStatus.OK, res)
                        return

                    if subroute == "mission/complete":
                        approach = str(body.get("approach") or "trial")
                        choice_key = str(body.get("choice_key") or "")
                        cfg = self._build_llm_config(meta, body.get("llm"))
                        res = attempt_quest_completion(
                            db,
                            approach=approach,
                            choice_key=choice_key,
                            llm_config=cfg,
                        )
                        self._send_json(HTTPStatus.OK, res)
                        return

                    if subroute == "mission/depart":
                        site_key = str(body.get("site_key") or "").strip()
                        if not site_key:
                            self._send_error_json(HTTPStatus.BAD_REQUEST, "site_key requis.")
                            return
                        cfg = self._build_llm_config(meta, body.get("llm"))
                        res = depart_for_new_site(db, site_key=site_key, llm_config=cfg)
                        self._send_json(HTTPStatus.OK, res)
                        return

            self._send_error_json(HTTPStatus.NOT_FOUND, "Endpoint POST inconnu.")
        except ValueError as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))
        except Exception as exc:
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))


def run_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    saves_dir: Path = DEFAULT_SAVES_DIR,
    open_browser: bool = False,
) -> None:
    server = FractardomServer((host, port), saves_dir=saves_dir)
    url = f"http://{host}:{port}"
    print(f"=== Fractardom — Chroniques d'un Empire Brisé ===")
    print(f"Serveur actif sur : {url}")
    print(f"Dossier des bases de données SQLite : {server.saves_dir}")
    print("Appuyez sur Ctrl+C pour arrêter.")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt du serveur Fractardom.")
    finally:
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fractardom — Jeu d'aventure D&D géré par LLM avec règles de combat déterministes."
    )
    parser.add_argument("--host", default="127.0.0.1", help="Adresse d'écoute (défaut: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Port HTTP (défaut: 8000)")
    parser.add_argument(
        "--saves-dir",
        default=str(DEFAULT_SAVES_DIR),
        help="Répertoire contenant les bases de données SQLite par partie",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="Ouvre automatiquement l'interface dans le navigateur par défaut",
    )
    args = parser.parse_args()
    run_server(
        host=args.host,
        port=args.port,
        saves_dir=Path(args.saves_dir),
        open_browser=args.open,
    )


if __name__ == "__main__":
    main()
