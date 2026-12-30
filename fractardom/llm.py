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
from pathlib import Path
from typing import Any


_ENV_API_KEY_MAP: dict[str, tuple[str, ...]] = {
    "openai": ("OPENAI_API_KEY", "FRACTARDOM_API_KEY"),
    "groq": ("GROQ_API_KEY", "FRACTARDOM_API_KEY"),
    "openrouter": ("OPENROUTER_API_KEY", "FRACTARDOM_API_KEY"),
    "anthropic": ("ANTHROPIC_API_KEY", "FRACTARDOM_API_KEY"),
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY", "FRACTARDOM_API_KEY"),
}

_CLOUD_OPENAI_AUTH_HOSTS: frozenset[str] = frozenset(
    {
        "api.openai.com",
        "api.groq.com",
        "api.mistral.ai",
        "api.cerebras.ai",
        "api.deepseek.com",
        "api.together.xyz",
        "api.x.ai",
        "api.fireworks.ai",
        "api.perplexity.ai",
    }
)

_NON_CHAT_MODEL_TOKENS: tuple[str, ...] = (
    "whisper",
    "tts",
    "dall-e",
    "embedding",
    "moderation",
    "safeguard",
    "llama-guard",
    "prompt-guard",
    "transcribe",
    "realtime",
    "gpt-image",
    "chatgpt-image",
    "sora",
    "babbage",
    "davinci",
    "text-curie",
    "text-ada",
    "audio",
    "speech",
    "orpheus",
    "rerank",
    "text-search",
    "text-similarity",
    "code-search",
    "imagen",
    "veo",
    "lyria",
)


@dataclass
class LLMConfig:
    provider: str = "ollama"  # ollama | openai | groq | openrouter | anthropic | gemini | offline
    model: str = "llama3.1"
    base_url: str = "http://localhost:11434"
    api_key: str = ""
    temperature: float = 0.8
    timeout: int = 90

    def env_api_key(self) -> str:
        for env_name in _ENV_API_KEY_MAP.get(self.provider, ()):
            val = os.environ.get(env_name, "").strip()
            if val:
                return val
        return ""

    def resolved_api_key(self) -> str:
        if self.api_key and self.api_key.strip():
            return self.api_key.strip()
        return self.env_api_key()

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


def provider_requires_api_key(provider: str, base_url: str = "") -> bool:
    """Return True if sending chat completions to this provider/base_url requires an API key."""
    prov = (provider or "offline").lower().strip()
    if prov in ("offline", "ollama"):
        return False
    if prov in ("gemini", "groq", "anthropic", "openrouter"):
        return True
    if prov == "openai":
        resolved = LLMConfig(provider="openai", base_url=base_url).resolved_base_url()
        host = (urllib.parse.urlparse(resolved).hostname or "").lower()
        return host in _CLOUD_OPENAI_AUTH_HOSTS
    return False


def default_api_keys_path() -> Path:
    """Return the per-user local file path for saved API keys (never inside campaign .db files)."""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "Fractardom" / "api_keys.json"
    base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / "fractardom" / "api_keys.json"


def load_saved_api_keys(path: Path | None = None) -> dict[str, str]:
    """Load locally persisted provider API keys (outside campaign .db files)."""
    target = path or default_api_keys_path()
    try:
        if not target.is_file():
            return {}
        raw = target.read_text(encoding="utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            return {}
        cleaned: dict[str, str] = {}
        for k, v in data.items():
            prov = str(k).lower().strip()
            val = str(v).strip() if v is not None else ""
            if prov and val:
                cleaned[prov] = val
        return cleaned
    except (OSError, json.JSONDecodeError, TypeError):
        return {}


def persist_saved_api_keys(keys: dict[str, str], path: Path | None = None) -> None:
    """Persist provider API keys to the local user config file with restricted permissions."""
    target = path or default_api_keys_path()
    cleaned = {
        str(k).lower().strip(): str(v).strip()
        for k, v in keys.items()
        if str(k).strip() and str(v or "").strip()
    }
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(cleaned, ensure_ascii=False, indent=2), encoding="utf-8")
        if os.name != "nt":
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
        tmp_path.replace(target)
    except OSError:
        # Never crash gameplay if the user config directory is read-only
        pass


class LLMError(RuntimeError):
    """Raised when an LLM request fails."""


def _http_json(
    url: str,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 90,
    method: str | None = None,
) -> Any:
    req_headers = {
        "Accept": "application/json",
        "User-Agent": "Fractardom/0.1",
    }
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


def list_openrouter_free_models(
    base_url: str = "https://openrouter.ai/api/v1",
    api_key: str = "",
) -> list[str]:
    """Fetch currently available free models from OpenRouter, always placing 'openrouter/free' first."""
    url = f"{base_url.rstrip('/')}/models"
    headers: dict[str, str] = {}
    if api_key and api_key.strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"
        headers["HTTP-Referer"] = "http://localhost:8000"
        headers["X-Title"] = "Fractardom"
    data = _http_json(url, headers=headers or None, timeout=10, method="GET")
    items = data.get("data") or [] if isinstance(data, dict) else []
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
    if not api_key or not api_key.strip():
        return []
    headers = {"x-goog-api-key": api_key.strip()}
    base = base_url.rstrip("/")
    models: list[str] = []
    page_token = ""
    for _ in range(5):
        params = {"pageSize": "1000"}
        if page_token:
            params["pageToken"] = page_token
        url = f"{base}/models?{urllib.parse.urlencode(params)}"
        data = _http_json(url, headers=headers, timeout=10, method="GET")
        if not isinstance(data, dict):
            break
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
            lower = short.lower()
            if any(
                skip in lower
                for skip in (
                    "embedding",
                    "imagen",
                    "tts",
                    "audio",
                    "robotics",
                    "computer-use",
                    "veo",
                    "lyria",
                    "aqa",
                    "bisection",
                    "live",
                )
            ):
                continue
            if short not in models:
                models.append(short)
        next_token = str(data.get("nextPageToken") or "").strip()
        if not next_token or next_token == page_token:
            break
        page_token = next_token
    models.sort(reverse=True)
    return models


def list_openai_compatible_models(
    base_url: str,
    api_key: str = "",
    provider: str = "openai",
) -> list[str]:
    """Fetch live chat-capable models from an OpenAI-compatible /models endpoint (Groq, OpenAI, Mistral, LM Studio...)."""
    url = f"{base_url.rstrip('/')}/models"
    headers: dict[str, str] = {}
    if api_key and api_key.strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"
    if "openrouter.ai" in base_url.lower():
        headers["HTTP-Referer"] = "http://localhost:8000"
        headers["X-Title"] = "Fractardom"
    data = _http_json(url, headers=headers or None, timeout=10, method="GET")
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        items = data.get("data") or data.get("models") or []
    else:
        items = []

    all_active: list[str] = []
    chat_models: list[str] = []
    seen_all: set[str] = set()
    seen_chat: set[str] = set()

    for item in items:
        if isinstance(item, str):
            mid = item.strip()
        elif isinstance(item, dict):
            if item.get("active") is False:
                continue
            mid = str(item.get("id") or item.get("name") or "").strip()
        else:
            continue
        if not mid:
            continue
        if mid not in seen_all:
            seen_all.add(mid)
            all_active.append(mid)
        lower = mid.lower()
        if any(tok in lower for tok in _NON_CHAT_MODEL_TOKENS):
            continue
        if mid not in seen_chat:
            seen_chat.add(mid)
            chat_models.append(mid)

    chosen = chat_models if chat_models else all_active
    chosen.sort()
    return chosen


def list_anthropic_models(
    api_key: str,
    base_url: str = "https://api.anthropic.com/v1",
) -> list[str]:
    """Fetch live Claude models available for the given Anthropic API key."""
    if not api_key or not api_key.strip():
        return []
    headers = {
        "x-api-key": api_key.strip(),
        "anthropic-version": "2023-06-01",
    }
    base = base_url.rstrip("/")
    models: list[str] = []
    after_id = ""
    for _ in range(5):
        params = {"limit": "100"}
        if after_id:
            params["after_id"] = after_id
        url = f"{base}/models?{urllib.parse.urlencode(params)}"
        data = _http_json(url, headers=headers, timeout=10, method="GET")
        if not isinstance(data, dict):
            break
        for item in data.get("data") or []:
            if not isinstance(item, dict):
                continue
            mid = str(item.get("id") or "").strip()
            if mid and mid not in models:
                models.append(mid)
        if not data.get("has_more"):
            break
        next_id = str(data.get("last_id") or "").strip()
        if not next_id or next_id == after_id:
            break
        after_id = next_id
    return models


def list_provider_models(config: LLMConfig) -> dict[str, Any]:
    """Query the selected LLM provider's live API for models available to the user's account."""
    provider = (config.provider or "offline").lower().strip()
    if provider == "offline":
        return {
            "ok": True,
            "provider": "offline",
            "models": ["chroniqueur-local"],
            "requires_api_key": False,
        }

    base_url = config.resolved_base_url()
    api_key = config.resolved_api_key()

    if provider == "ollama":
        try:
            models = list_ollama_models(base_url)
            return {
                "ok": True,
                "provider": "ollama",
                "models": models,
                "requires_api_key": False,
            }
        except LLMError as exc:
            return {
                "ok": False,
                "provider": "ollama",
                "models": [],
                "requires_api_key": False,
                "error": str(exc),
            }

    if provider == "openrouter":
        try:
            models = list_openrouter_free_models(base_url, api_key=api_key)
            return {
                "ok": True,
                "provider": "openrouter",
                "models": models,
                "requires_api_key": False,
            }
        except LLMError as exc:
            return {
                "ok": False,
                "provider": "openrouter",
                "models": [],
                "requires_api_key": False,
                "error": str(exc),
            }

    if provider == "gemini":
        if not api_key:
            return {
                "ok": False,
                "provider": "gemini",
                "models": [],
                "requires_api_key": True,
                "error": "Renseignez votre clé API Gemini (ou variable GEMINI_API_KEY) pour charger automatiquement les modèles disponibles.",
            }
        try:
            models = list_gemini_models(api_key, base_url)
            return {
                "ok": True,
                "provider": "gemini",
                "models": models,
                "requires_api_key": False,
            }
        except LLMError as exc:
            return {
                "ok": False,
                "provider": "gemini",
                "models": [],
                "requires_api_key": False,
                "error": str(exc),
            }

    if provider == "groq":
        if not api_key:
            return {
                "ok": False,
                "provider": "groq",
                "models": [],
                "requires_api_key": True,
                "error": "Renseignez votre clé API Groq (ou variable GROQ_API_KEY) pour charger automatiquement les modèles disponibles.",
            }
        try:
            models = list_openai_compatible_models(base_url, api_key=api_key, provider="groq")
            return {
                "ok": True,
                "provider": "groq",
                "models": models,
                "requires_api_key": False,
            }
        except LLMError as exc:
            return {
                "ok": False,
                "provider": "groq",
                "models": [],
                "requires_api_key": False,
                "error": str(exc),
            }

    if provider == "anthropic":
        if not api_key:
            return {
                "ok": False,
                "provider": "anthropic",
                "models": [],
                "requires_api_key": True,
                "error": "Renseignez votre clé API Anthropic (ou variable ANTHROPIC_API_KEY) pour charger automatiquement les modèles disponibles.",
            }
        try:
            models = list_anthropic_models(api_key, base_url)
            return {
                "ok": True,
                "provider": "anthropic",
                "models": models,
                "requires_api_key": False,
            }
        except LLMError as exc:
            return {
                "ok": False,
                "provider": "anthropic",
                "models": [],
                "requires_api_key": False,
                "error": str(exc),
            }

    if provider == "openai":
        host = (urllib.parse.urlparse(base_url).hostname or "").lower()
        if not api_key and host in _CLOUD_OPENAI_AUTH_HOSTS:
            return {
                "ok": False,
                "provider": "openai",
                "models": [],
                "requires_api_key": True,
                "error": "Renseignez votre clé API (ou variable OPENAI_API_KEY) pour charger automatiquement les modèles disponibles.",
            }
        try:
            models = list_openai_compatible_models(base_url, api_key=api_key, provider="openai")
            return {
                "ok": True,
                "provider": "openai",
                "models": models,
                "requires_api_key": False,
            }
        except LLMError as exc:
            msg = str(exc)
            needs_key = (not api_key) and ("HTTP 401" in msg or "HTTP 403" in msg)
            return {
                "ok": False,
                "provider": "openai",
                "models": [],
                "requires_api_key": needs_key,
                "error": (
                    "Ce serveur exige une clé API pour lister les modèles disponibles."
                    if needs_key
                    else msg
                ),
            }

    return {
        "ok": False,
        "provider": provider,
        "models": [],
        "requires_api_key": False,
        "error": f"Fournisseur LLM non pris en charge : {provider}",
    }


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

    listed = list_provider_models(config)
    discovered_models: list[str] = listed.get("models") if listed.get("ok") else []

    if not (config.model or "").strip() and discovered_models:
        config = LLMConfig(
            provider=config.provider,
            model=discovered_models[0],
            base_url=config.base_url,
            api_key=config.api_key,
            temperature=config.temperature,
            timeout=config.timeout,
        )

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
            "model": config.model,
            "message": f"Connexion réussie ({config.model}) : {reply.strip()[:80]}",
        }
        if discovered_models:
            res["models"] = discovered_models
        return res
    except LLMError as exc:
        err_res: dict[str, Any] = {"ok": False, "provider": provider, "message": str(exc)}
        if discovered_models:
            err_res["models"] = discovered_models
        return err_res
