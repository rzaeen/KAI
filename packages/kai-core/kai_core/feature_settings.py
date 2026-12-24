"""Validation helpers for reliability, fallback and learning settings."""
from __future__ import annotations

import re
from typing import Any

PROVIDER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
PROFILE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,40}$")
ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,80}$")
MAX_FALLBACK = 5
MAX_SUBAGENT_PROFILES = 20
MAX_PROMPT_CHARS = 4000


def parse_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("1", "true", "yes", "on"):
            return True
        if text in ("0", "false", "no", "off"):
            return False
    return None


def validate_compression_ratio(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if number != number or not (0.3 <= number <= 0.8):
        return None
    return round(number, 4)


def validate_keep_recent(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if isinstance(value, float) and not value.is_integer():
        return None
    if not (2 <= number <= 20):
        return None
    return number


def parse_model_ref(value: Any) -> tuple[str, str] | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if ":" not in text:
        return None
    provider, model = text.split(":", 1)
    provider, model = provider.strip(), model.strip()
    if not provider or not model or len(provider) > 64 or len(model) > 200:
        return None
    if not PROVIDER_ID_RE.match(provider):
        return None
    if any(ord(c) < 32 for c in model):
        return None
    return provider, model


def validate_model_fallback(value: Any) -> list[str] | None:
    if not isinstance(value, (list, tuple)):
        return None
    if len(value) > MAX_FALLBACK:
        return None
    out: list[str] = []
    for item in value:
        if not isinstance(item, str):
            return None
        parsed = parse_model_ref(item)
        if parsed is None:
            return None
        ref = f"{parsed[0]}:{parsed[1]}"
        if ref not in out:
            out.append(ref)
    return out


def validate_subagent_profiles(value: Any) -> dict[str, dict[str, Any]] | None:
    if not isinstance(value, dict):
        return None
    if len(value) > MAX_SUBAGENT_PROFILES:
        return None
    out: dict[str, dict[str, Any]] = {}
    allowed = {
        "provider", "model", "max_steps", "max_seconds", "max_tool_calls",
        "max_tokens", "temperature", "max_output_tokens",
    }
    for raw_name, raw_cfg in value.items():
        if not isinstance(raw_name, str) or not PROFILE_ID_RE.match(raw_name.strip()):
            return None
        name = raw_name.strip()
        if not isinstance(raw_cfg, dict):
            return None
        cfg: dict[str, Any] = {}
        for key, item in raw_cfg.items():
            if key not in allowed:
                return None
            if item is None:
                continue
            if key in ("provider", "model"):
                if not isinstance(item, str) or not item.strip() or len(item.strip()) > 200:
                    return None
                cfg[key] = item.strip()
            elif key in ("max_steps", "max_tool_calls", "max_output_tokens"):
                if isinstance(item, bool):
                    return None
                try:
                    n = int(item)
                except (TypeError, ValueError, OverflowError):
                    return None
                low, high = (1, 24) if key == "max_steps" else ((1, 120) if key == "max_tool_calls" else (64, 32768))
                if not (low <= n <= high):
                    return None
                cfg[key] = n
            elif key == "max_tokens":
                if isinstance(item, bool):
                    return None
                try:
                    n = int(item)
                except (TypeError, ValueError, OverflowError):
                    return None
                if not (100 <= n <= 500000):
                    return None
                cfg[key] = n
            elif key == "max_seconds":
                if isinstance(item, bool):
                    return None
                try:
                    n = float(item)
                except (TypeError, ValueError, OverflowError):
                    return None
                if not (1.0 <= n <= 3600.0):
                    return None
                cfg[key] = n
            elif key == "temperature":
                if isinstance(item, bool):
                    return None
                try:
                    n = float(item)
                except (TypeError, ValueError, OverflowError):
                    return None
                if not (0.0 <= n <= 2.0):
                    return None
                cfg[key] = n
        if cfg.get("model") and not cfg.get("provider"):
            # A bare model follows the container's active provider; keep it.
            pass
        out[name] = cfg
    return out


def validate_user_profile_provider(value: Any) -> dict[str, Any] | None:
    default = {
        "enabled": False,
        "base_url": "",
        "api_key": "",
        "api_key_env": "KAI_USER_PROFILE_API_KEY",
        "user_id": "default",
        "timeout": 5.0,
    }
    if not isinstance(value, dict):
        return None
    out = dict(default)
    if "enabled" in value:
        parsed = parse_bool(value["enabled"])
        if parsed is None:
            return None
        out["enabled"] = parsed
    if "base_url" in value:
        url = str(value["base_url"] or "").strip()
        if len(url) > 500 or any(ord(c) < 32 for c in url):
            return None
        if url and not url.startswith(("http://", "https://")):
            return None
        out["base_url"] = url.rstrip("/")
    if "api_key" in value:
        key = value["api_key"]
        if key is None:
            key = ""
        if not isinstance(key, str) or len(key) > 500:
            return None
        out["api_key"] = key.strip()
    if "api_key_env" in value:
        env = str(value["api_key_env"] or "").strip()
        if not env or not ENV_NAME_RE.match(env):
            return None
        out["api_key_env"] = env
    if "user_id" in value:
        uid = str(value["user_id"] or "").strip()
        if not uid or len(uid) > 100:
            return None
        out["user_id"] = uid
    if "timeout" in value:
        if isinstance(value["timeout"], bool):
            return None
        try:
            timeout = float(value["timeout"])
        except (TypeError, ValueError, OverflowError):
            return None
        if not (1.0 <= timeout <= 60.0):
            return None
        out["timeout"] = timeout
    return out


def validate_nudge_interval(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        n = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not (60 <= n <= 604800):
        return None
    return n


def validate_media_providers(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    defaults = {
        "image": {"base_url": "", "api_key": "", "model": "gpt-image-1", "mime": "image/png",
                  "size": "1024x1024", "timeout": 120.0},
        "tts": {"base_url": "", "api_key": "", "model": "tts-1", "mime": "audio/mpeg",
                "voice": "alloy", "timeout": 60.0},
        "stt": {"base_url": "", "api_key": "", "model": "whisper-1", "mime": "",
                "language": "", "timeout": 60.0},
    }
    if len(value) > 3 or any(k not in defaults for k in value):
        return None
    out: dict[str, Any] = {}
    for cap, base in defaults.items():
        raw = value.get(cap)
        if raw is None:
            raw = {}
        if not isinstance(raw, dict):
            return None
        cfg = dict(base)
        for key, val in raw.items():
            if key not in base:
                return None
            if key in ("base_url",):
                if val is None:
                    val = ""
                if not isinstance(val, str) or len(val) > 500 or any(ord(c) < 32 for c in val):
                    return None
                val = val.strip().rstrip("/")
                if val and not val.startswith(("http://", "https://")):
                    return None
                cfg[key] = val
            elif key == "api_key":
                if val is None:
                    val = ""
                if not isinstance(val, str) or len(val) > 500:
                    return None
                cfg[key] = val.strip()
            elif key == "timeout":
                if isinstance(val, bool):
                    return None
                try:
                    num = float(val)
                except (TypeError, ValueError, OverflowError):
                    return None
                if not (1.0 <= num <= 600.0):
                    return None
                cfg[key] = num
            elif key in ("model", "mime", "voice", "language", "size"):
                if val is None:
                    val = ""
                if not isinstance(val, str) or len(val) > 120 or any(ord(c) < 32 for c in val):
                    return None
                if key == "model" and not val.strip():
                    return None
                cfg[key] = val.strip().lower() if key == "mime" else val.strip()
        out[cap] = cfg
    return out


def validate_learning_settings(patch: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in ("learning_loop_enabled", "memory_nudges", "session_summaries",
                "context_compression", "subagent_auto_resume", "prompt_cache"):
        if key in patch:
            parsed = parse_bool(patch[key])
            if parsed is not None:
                out[key] = parsed
    if "context_compression_ratio" in patch:
        v = validate_compression_ratio(patch["context_compression_ratio"])
        if v is not None:
            out["context_compression_ratio"] = v
    if "context_keep_recent" in patch:
        v = validate_keep_recent(patch["context_keep_recent"])
        if v is not None:
            out["context_keep_recent"] = v
    if "model_fallback" in patch:
        v = validate_model_fallback(patch["model_fallback"])
        if v is not None:
            out["model_fallback"] = v
    if "subagent_profiles" in patch:
        v = validate_subagent_profiles(patch["subagent_profiles"])
        if v is not None:
            out["subagent_profiles"] = v
    if "user_profile_provider" in patch:
        v = validate_user_profile_provider(patch["user_profile_provider"])
        if v is not None:
            out["user_profile_provider"] = v
    if "memory_nudge_interval" in patch:
        v = validate_nudge_interval(patch["memory_nudge_interval"])
        if v is not None:
            out["memory_nudge_interval"] = v
    if "media_providers" in patch:
        v = validate_media_providers(patch["media_providers"])
        if v is not None:
            out["media_providers"] = v
    for key in ("memory_hybrid_search", "memory_reflect_enabled", "memory_graph_enabled",
                "memory_blocks_enabled", "instincts_enabled"):
        if key in patch:
            v = parse_bool(patch[key])
            if v is not None:
                out[key] = v
    if "memory_embedding_model" in patch:
        val = patch["memory_embedding_model"]
        if val is None:
            val = ""
        if isinstance(val, str) and len(val) <= 120 and re.match(r"^[A-Za-z0-9._:/-]*$", val.strip()):
            out["memory_embedding_model"] = val.strip()
    if "memory_embedding_base_url" in patch:
        val = patch["memory_embedding_base_url"]
        if val is None:
            val = ""
        if isinstance(val, str) and len(val) <= 300 and (not val.strip() or val.strip().startswith(("http://", "https://"))):
            out["memory_embedding_base_url"] = val.strip().rstrip("/")
    for key, low, high in (("memory_vector_weight", 0.0, 1.0), ("memory_conflict_threshold", 0.5, 0.99)):
        if key in patch:
            val = patch[key]
            if isinstance(val, bool):
                continue
            try:
                num = float(val)
            except (TypeError, ValueError, OverflowError):
                continue
            if num == num and low <= num <= high:
                out[key] = round(num, 4)
    for key, low, high in (("memory_reflect_days", 1, 365), ("memory_reflect_limit", 1, 20),
                           ("instincts_max_tokens", 50, 4000)):
        if key in patch:
            val = patch[key]
            if isinstance(val, bool):
                continue
            try:
                num = int(val)
            except (TypeError, ValueError, OverflowError):
                continue
            if low <= num <= high:
                out[key] = num
    return out


def agent_feature_kwargs(settings: Any) -> dict[str, Any]:
    """Build validated AgentLoop feature kwargs from a container settings dict."""
    settings = settings if isinstance(settings, dict) else {}
    compression = parse_bool(settings.get("context_compression", True))
    ratio = validate_compression_ratio(settings.get("context_compression_ratio", 0.5))
    keep = validate_keep_recent(settings.get("context_keep_recent", 6))
    fallback = validate_model_fallback(settings.get("model_fallback") or [])
    learning = parse_bool(settings.get("learning_loop_enabled", False))
    nudges = parse_bool(settings.get("memory_nudges", False))
    interval = validate_nudge_interval(settings.get("memory_nudge_interval", 86400))
    summaries = parse_bool(settings.get("session_summaries", False))
    profile = validate_user_profile_provider(settings.get("user_profile_provider") or {"enabled": False})
    return {
        "prompt_cache": True if parse_bool(settings.get("prompt_cache", True)) is None else bool(parse_bool(settings.get("prompt_cache", True))),
        "context_compression": True if compression is None else compression,
        "context_compression_ratio": 0.5 if ratio is None else ratio,
        "context_keep_recent": 6 if keep is None else keep,
        "model_fallback": fallback or [],
        "learning_loop_enabled": False if learning is None else learning,
        "memory_nudges": False if nudges is None else nudges,
        "memory_nudge_interval": 86400 if interval is None else interval,
        "session_summaries": False if summaries is None else summaries,
        "user_profile_provider": profile or {"enabled": False},
        "memory_blocks_enabled": bool(parse_bool(settings.get("memory_blocks_enabled", False))),
        "instincts_enabled": bool(parse_bool(settings.get("instincts_enabled", False))),
        "instincts_max_tokens": int(settings.get("instincts_max_tokens", 500)) if isinstance(settings.get("instincts_max_tokens", 500), int) and 50 <= int(settings.get("instincts_max_tokens", 500)) <= 4000 else 500,
    }


__all__ = [
    "MAX_FALLBACK", "MAX_SUBAGENT_PROFILES", "parse_bool", "parse_model_ref",
    "validate_compression_ratio", "validate_keep_recent", "validate_model_fallback",
    "validate_subagent_profiles", "validate_user_profile_provider",
    "validate_nudge_interval", "validate_media_providers", "validate_learning_settings", "agent_feature_kwargs",
]
