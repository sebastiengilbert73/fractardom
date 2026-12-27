"""Multi-provider LLM client supporting Ollama, OpenAI-compatible APIs, Anthropic, Gemini, and offline fallback."""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass
class LLMConfig:
    provider: str = "ollama"  # ollama | openai | anthropic | gemini | offline
    model: str = "llama3.1"
    base_url: str = "http://localhost:11434"
    api_key: str = ""
    temperature: float = 0.8
    timeout: int = 90

    def resolved_api_key(self) -> str:
        if self.api_key:
            return self.api_key.strip()
        env_map = {
            "openai": ("OPENAI_API_KEY", "FRACTARDOM_API_KEY"),
            "groq": ("GROQ_API_KEY", "FRACTARDOM_API_KEY"),
            "openrouter": ("OPENROUTER_API_KEY", "FRACTARDOM_API_KEY"),
            "anthropic": ("ANTHROPIC_API_KEY", "FRACTARDOM_API_KEY"),
            "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY", "FRACTARDOM_API_KEY"),
        }
        for env_name in env_map.get(self.provider, ()):
            val = os.environ.get(env_name, "").strip()
            if val:
                return val
        return ""

    def resolved_base_url(self) -> str:
        if self.base_url and self.base_url.strip():
            return self.base_url.strip().rstrip("/")
        defaults = {
            "ollama": "http://localhost:11434",
            "openai": "https://api.openai.com/v1",
            "groq": "https://api.groq.com/openai/v1",
            "openrouter": "https://openrouter.ai/api/v1",
            "anthropic": "https://api.anthropic.com/v1",
            "gemini": "https://generativelanguage.googleapis.com/v1beta",
            "offline": "",
        }
        return defaults.get(self.provider, "")


class LLMError(RuntimeError):
    """Raised when an LLM request fails."""


def _http_json(
    url: str,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 90,
    method: str | None = None,
) -> dict[str, Any]:
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(
        url,
        data=data,
        headers=req_headers,
        method=method or ("POST" if payload is not None else "GET"),
    )
    safe_url = url.split("?", 1)[0]
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:500]
        raise LLMError(f"Erreur HTTP {exc.code} ({safe_url}) : {body}") from exc
    except urllib.error.URLError as exc:
        raise LLMError(f"Impossible de joindre {safe_url} : {exc.reason}") from exc
    except TimeoutError as exc:
        raise LLMError(f"Délai d'attente dépassé pour {safe_url}.") from exc
    except json.JSONDecodeError as exc:
        raise LLMError(f"Réponse JSON invalide reçue de {safe_url}.") from exc


def _try_loads_dict(candidate: str) -> dict[str, Any] | None:
    for text_variant in (candidate, re.sub(r",\s*([}\]])", r"\1", candidate)):
        try:
            parsed = json.loads(text_variant, strict=False)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue
    return None


def extract_json_object(text: str) -> dict[str, Any] | None:
    """Extract a JSON object from LLM text, handling markdown fences, trailing commas, or surrounding prose."""
    if not text:
        return None
    stripped = text.strip()
    # 1. Direct parse
    parsed = _try_loads_dict(stripped)
    if parsed is not None:
        return parsed

    # 2. Markdown ```json ... ``` block
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", stripped, re.DOTALL | re.IGNORECASE)
    if fenced:
        parsed = _try_loads_dict(fenced.group(1))
        if parsed is not None:
            return parsed

    # 3. First balanced '{' ... '}' substring
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start != -1 and end > start:
        parsed = _try_loads_dict(stripped[start : end + 1])
        if parsed is not None:
            return parsed

    return None


def _parse_ollama_list_output(output: str) -> list[str]:
    models: list[str] = []
    for line in output.splitlines():
        stripped = line.strip()
        if not stripped or stripped.upper().startswith("NAME "):
            continue
        name = stripped.split()[0]
        if name and name not in models:
            models.append(name)
    return models


def _list_ollama_models_cli() -> list[str]:
    try:
        proc = subprocess.run(
            ["ollama", "list"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except (FileNotFoundError, OSError, subprocess.SubprocessError):
        return []
    if proc.returncode != 0:
        return []
    return _parse_ollama_list_output(proc.stdout or "")


def list_ollama_models(base_url: str = "http://localhost:11434") -> list[str]:
    url = f"{base_url.rstrip('/')}/api/tags"
    try:
        data = _http_json(url, timeout=8, method="GET")
        models = data.get("models", [])
        names = [m["name"] for m in models if isinstance(m, dict) and m.get("name")]
        if names:
            return names
    except LLMError as api_err:
        parsed = urllib.parse.urlparse(base_url)
        host = (parsed.hostname or "").lower()
        if host in ("localhost", "127.0.0.1", "::1", ""):
            cli_models = _list_ollama_models_cli()
            if cli_models:
                return cli_models
        raise api_err

    # API reachable but returned empty list; double-check local CLI if localhost
    parsed = urllib.parse.urlparse(base_url)
    if (parsed.hostname or "").lower() in ("localhost", "127.0.0.1", "::1", ""):
        return _list_ollama_models_cli()
    return []


def list_openrouter_free_models(base_url: str = "https://openrouter.ai/api/v1") -> list[str]:
    """Fetch currently available free models from OpenRouter, always placing 'openrouter/free' first."""
    url = f"{base_url.rstrip('/')}/models"
    data = _http_json(url, timeout=10, method="GET")
    items = data.get("data") or []
    free_ids: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        mid = str(item.get("id") or "").strip()
        if not mid or mid == "openrouter/free":
            continue
        pricing = item.get("pricing") or {}
        is_zero_price = (
            isinstance(pricing, dict)
            and str(pricing.get("prompt", "")).strip() in ("0", "0.0")
            and str(pricing.get("completion", "")).strip() in ("0", "0.0")
        )
        if mid.endswith(":free") or is_zero_price:
            free_ids.append(mid)
    free_ids.sort()
    return ["openrouter/free"] + free_ids


def list_gemini_models(
    api_key: str,
    base_url: str = "https://generativelanguage.googleapis.com/v1beta",
) -> list[str]:
    """Fetch available Gemini generateContent models for the given API key."""
    if not api_key:
        return []
    url = f"{base_url.rstrip('/')}/models"
    data = _http_json(url, headers={"x-goog-api-key": api_key}, timeout=10, method="GET")
    models: list[str] = []
    for item in data.get("models") or []:
        if not isinstance(item, dict):
            continue
        methods = item.get("supportedGenerationMethods") or []
        if "generateContent" not in methods:
            continue
        raw_name = str(item.get("name") or "").strip()
        short = raw_name.removeprefix("models/")
        if not short.startswith("gemini"):
            continue
        if any(skip in short for skip in ("embedding", "imagen", "tts", "audio", "robotics", "computer-use")):
            continue
        if short not in models:
            models.append(short)
    models.sort(reverse=True)
    # Put recommended lightweight flash models first if present
    for preferred in ("gemini-3.5-flash", "gemini-3.5-flash-lite"):
        if preferred in models:
            models.remove(preferred)
            models.insert(0, preferred)
    return models


def chat_completion(
    config: LLMConfig,
    system_prompt: str,
    user_prompt: str,
    expect_json: bool = False,
) -> str:
    """Send a system + user prompt to the configured LLM provider and return raw assistant text."""
    provider = (config.provider or "offline").lower().strip()
    if provider == "offline":
        raise LLMError("Mode hors-ligne actif.")

    base_url = config.resolved_base_url()
    model = (config.model or "").strip()
    if not model:
        raise LLMError("Aucun nom de modèle configuré.")

    if provider == "ollama":
        url = f"{base_url}/api/chat"
        payload: dict[str, Any] = {
            "model": model,
            "stream": False,
            "options": {"temperature": config.temperature},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if expect_json:
            payload["format"] = "json"
        data = _http_json(url, payload=payload, timeout=config.timeout)
        msg = data.get("message") or {}
        content = msg.get("content", "")
        if not content:
            raise LLMError("Réponse vide reçue d'Ollama.")
        return str(content)

    if provider in ("openai", "groq", "openrouter"):
        api_key = config.resolved_api_key()
        if not api_key and provider in ("groq", "openrouter"):
            env_hint = "GROQ_API_KEY" if provider == "groq" else "OPENROUTER_API_KEY"
            label = "Groq" if provider == "groq" else "OpenRouter"
            raise LLMError(f"Clé API {label} manquante (champ Clé API ou variable {env_hint}).")
        headers: dict[str, str] = {}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        if provider == "openrouter":
            headers["HTTP-Referer"] = "http://localhost:8000"
            headers["X-Title"] = "Fractardom"
        url = f"{base_url}/chat/completions"
        payload = {
            "model": model,
            "temperature": config.temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if expect_json and provider != "openrouter":
            payload["response_format"] = {"type": "json_object"}
        data = _http_json(url, payload=payload, headers=headers, timeout=config.timeout)
        choices = data.get("choices") or []
        if not choices:
            raise LLMError("Réponse vide de l'API OpenAI/compatible.")
        content = choices[0].get("message", {}).get("content", "")
        if not content:
            raise LLMError("Contenu vide dans la réponse OpenAI/compatible.")
        return str(content)

    if provider == "anthropic":
        api_key = config.resolved_api_key()
        if not api_key:
            raise LLMError("Clé API Anthropic manquante (champ API Key ou variable ANTHROPIC_API_KEY).")
        url = f"{base_url}/messages"
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        }
        payload = {
            "model": model,
            "max_tokens": 1200,
            "temperature": config.temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        data = _http_json(url, payload=payload, headers=headers, timeout=config.timeout)
        blocks = data.get("content") or []
        texts = [b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
        content = "\n".join(t for t in texts if t).strip()
        if not content:
            raise LLMError("Réponse vide d'Anthropic.")
        return content

    if provider == "gemini":
        api_key = config.resolved_api_key()
        if not api_key:
            raise LLMError("Clé API Gemini manquante (champ API Key ou variable GEMINI_API_KEY).")
        clean_model = model.removeprefix("models/")
        url = f"{base_url}/models/{clean_model}:generateContent"
        headers = {"x-goog-api-key": api_key}
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": config.temperature,
                **({"responseMimeType": "application/json"} if expect_json else {}),
            },
        }
        data = _http_json(url, payload=payload, headers=headers, timeout=config.timeout)
        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMError("Réponse vide de Gemini.")
        parts = candidates[0].get("content", {}).get("parts", [])
        content = "\n".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        if not content:
            raise LLMError("Texte vide dans la réponse Gemini.")
        return content

    raise LLMError(f"Fournisseur LLM non pris en charge : {provider}")


def test_llm_connection(config: LLMConfig) -> dict[str, Any]:
    """Quick connectivity check for the UI settings modal."""
    provider = (config.provider or "offline").lower().strip()
    if provider == "offline":
        return {
            "ok": True,
            "provider": "offline",
            "message": "Chroniqueur hors-ligne prêt (aucun serveur externe requis).",
        }
    if provider == "ollama":
        try:
            models = list_ollama_models(config.resolved_base_url())
            return {
                "ok": True,
                "provider": "ollama",
                "models": models,
                "message": (
                    f"Ollama joignable ({len(models)} modèle(s) trouvé(s))."
                    if models
                    else "Ollama joignable, mais aucun modèle téléchargé (exécutez `ollama pull llama3.1`)."
                ),
            }
        except LLMError as exc:
            return {"ok": False, "provider": "ollama", "message": str(exc), "models": []}

    gemini_models: list[str] = []
    if provider == "gemini":
        api_key = config.resolved_api_key()
        if api_key:
            try:
                gemini_models = list_gemini_models(api_key, config.resolved_base_url())
            except LLMError:
                gemini_models = []

    try:
        reply = chat_completion(
            config,
            system_prompt="Réponds uniquement par 'OK'.",
            user_prompt="Test de connexion Fractardom.",
            expect_json=False,
        )
        res: dict[str, Any] = {
            "ok": True,
            "provider": provider,
            "message": f"Connexion réussie ({config.model}) : {reply.strip()[:80]}",
        }
        if gemini_models:
            res["models"] = gemini_models
        return res
    except LLMError as exc:
        err_res: dict[str, Any] = {"ok": False, "provider": provider, "message": str(exc)}
        if gemini_models:
            err_res["models"] = gemini_models
        return err_res
