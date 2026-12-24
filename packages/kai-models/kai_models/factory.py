"""Builds provider objects from stored configuration."""
from __future__ import annotations

from typing import Any

from .anthropic import AnthropicProvider
from .ollama import OllamaProvider
from .openai_compat import OpenAICompatProvider


def build_provider(cfg: Any) -> Any:
    """cfg is a ProviderConfig."""
    kind = cfg.kind
    if kind == "ollama":
        extra = cfg.extra or {}
        num_ctx = extra.get("num_ctx") if isinstance(extra, dict) else None
        try:
            num_ctx = int(num_ctx) if num_ctx else None
        except (TypeError, ValueError):
            num_ctx = None
        return OllamaProvider(name=cfg.id, base_url=cfg.base_url or "http://127.0.0.1:11434", api_key=cfg.api_key,
                              num_ctx=num_ctx)
    if kind == "anthropic":
        return AnthropicProvider(name=cfg.id, base_url=cfg.base_url or "https://api.anthropic.com",
                                 api_key=cfg.api_key, api_keys=cfg.key_list() if hasattr(cfg, "key_list") else None)
    if kind in ("openai", "openrouter", "custom"):
        base = cfg.base_url
        if not base:
            raise ValueError(f"provider '{cfg.id}' has no base_url")
        headers: dict[str, str] = {}
        if cfg.kind == "openrouter":
            headers["HTTP-Referer"] = "https://github.com/kai-framework/kai"
            headers["X-Title"] = "KAI"
        # Local OpenAI-compatible servers usually don't need a key.
        local = any(h in base for h in ("127.0.0.1", "localhost", "0.0.0.0"))
        return OpenAICompatProvider(
            name=cfg.id, base_url=base, api_key=cfg.api_key, default_models=list(cfg.models or []),
            require_key=not local, extra_headers=headers,
            api_keys=cfg.key_list() if hasattr(cfg, "key_list") else None,
            prompt_cache_key_enabled=bool((cfg.extra or {}).get("supports_prompt_cache_key") or (cfg.extra or {}).get("prompt_cache_key_enabled")),
        )
    raise ValueError(f"unknown provider kind '{kind}'")


def build_providers(store: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for cfg in store.all():
        if not cfg.enabled:
            continue
        try:
            out[cfg.id] = build_provider(cfg)
        except Exception:
            continue
    return out
