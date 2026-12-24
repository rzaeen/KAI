"""OpenAI-compatible provider catalog presets (no secrets; documented defaults)."""
from __future__ import annotations

from typing import Any

PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "openai": {
        "id": "openai", "label": "OpenAI", "kind": "openai",
        "base_url": "https://api.openai.com/v1", "default_models": [],
        "docs_url": "https://platform.openai.com/docs/api-reference", "requires_key": True,
        "configurable": True, "notes": "Official OpenAI API endpoint.",
    },
    "openrouter": {
        "id": "openrouter", "label": "OpenRouter", "kind": "openrouter",
        "base_url": "https://openrouter.ai/api/v1", "default_models": [],
        "docs_url": "https://openrouter.ai/docs", "requires_key": True,
        "configurable": True, "notes": "OpenAI-compatible gateway with model routing.",
    },
    "deepseek": {
        "id": "deepseek", "label": "DeepSeek", "kind": "openai",
        "base_url": "https://api.deepseek.com/v1", "default_models": [],
        "docs_url": "https://api-docs.deepseek.com", "requires_key": True,
        "configurable": True, "notes": "DeepSeek OpenAI-compatible endpoint.",
    },
    "groq": {
        "id": "groq", "label": "Groq", "kind": "openai",
        "base_url": "https://api.groq.com/openai/v1", "default_models": [],
        "docs_url": "https://console.groq.com/docs", "requires_key": True,
        "configurable": True, "notes": "Groq OpenAI-compatible endpoint.",
    },
    "mistral": {
        "id": "mistral", "label": "Mistral", "kind": "openai",
        "base_url": "https://api.mistral.ai/v1", "default_models": [],
        "docs_url": "https://docs.mistral.ai", "requires_key": True,
        "configurable": True, "notes": "Mistral OpenAI-compatible endpoint.",
    },
    "xai": {
        "id": "xai", "label": "xAI", "kind": "openai",
        "base_url": "https://api.x.ai/v1", "default_models": [],
        "docs_url": "https://docs.x.ai", "requires_key": True,
        "configurable": True, "notes": "xAI OpenAI-compatible endpoint.",
    },
    "together": {
        "id": "together", "label": "Together AI", "kind": "openai",
        "base_url": "https://api.together.xyz/v1", "default_models": [],
        "docs_url": "https://docs.together.ai", "requires_key": True,
        "configurable": True, "notes": "Together OpenAI-compatible endpoint.",
    },
    "fireworks": {
        "id": "fireworks", "label": "Fireworks AI", "kind": "openai",
        "base_url": "https://api.fireworks.ai/inference/v1", "default_models": [],
        "docs_url": "https://docs.fireworks.ai", "requires_key": True,
        "configurable": True, "notes": "Fireworks OpenAI-compatible endpoint.",
    },
    "nous-portal": {
        "id": "nous-portal", "label": "Nous Portal", "kind": "openai",
        "base_url": "", "default_models": [],
        "docs_url": "", "requires_key": True, "configurable": True,
        "notes": "Endpoint is not assumed by KAI; set base_url explicitly from your Nous Portal account documentation.",
    },
    "ollama": {
        "id": "ollama", "label": "Ollama (Local)", "kind": "ollama",
        "base_url": "http://127.0.0.1:11434", "default_models": [],
        "docs_url": "https://ollama.com", "requires_key": False,
        "configurable": True, "notes": "Local Ollama endpoint; no API key required.",
    },
    "custom": {
        "id": "custom", "label": "Custom (OpenAI-compatible)", "kind": "custom",
        "base_url": "", "default_models": [],
        "docs_url": "", "requires_key": True, "configurable": True,
        "notes": "Any OpenAI-compatible /v1 base_url; base_url is required.",
    },
    "anthropic": {
        "id": "anthropic", "label": "Anthropic", "kind": "anthropic",
        "base_url": "https://api.anthropic.com", "default_models": [],
        "docs_url": "https://docs.anthropic.com", "requires_key": True,
        "configurable": True, "notes": "Native Anthropic Messages API.",
    },
}


def get_preset(provider_id: str) -> dict[str, Any] | None:
    preset = PROVIDER_PRESETS.get(str(provider_id or "").strip().lower())
    return dict(preset) if preset else None


def catalog_public(store: Any = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for pid, preset in PROVIDER_PRESETS.items():
        item = dict(preset)
        cfg = store.get(pid) if store is not None and hasattr(store, "get") else None
        has_key = False
        if cfg is not None:
            keys = cfg.key_list() if hasattr(cfg, "key_list") else ([cfg.api_key] if getattr(cfg, "api_key", "") else [])
            has_key = bool(keys)
        item["has_key"] = has_key
        item["configured"] = bool(has_key or (not item.get("requires_key") and cfg is not None))
        out.append(item)
    return out


__all__ = ["PROVIDER_PRESETS", "get_preset", "catalog_public"]
