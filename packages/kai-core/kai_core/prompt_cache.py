"""Deterministic prompt-cache planning (stable prefix fingerprint + provider support).

The fingerprint covers the system prompt, tool specs and the stable message
prefix (all messages except the trailing current user turn) so consecutive turns
reuse the same cache prefix without exposing any content or secrets.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

SCHEMA = "kai.prompt_cache.v1"


def _msg_signature(message: Any) -> dict[str, Any]:
    if isinstance(message, dict):
        role = str(message.get("role") or "")
        content = str(message.get("content") or "")
        calls = message.get("tool_calls") or []
        call_id = message.get("tool_call_id")
        name = message.get("name")
    else:
        role = str(getattr(message, "role", "") or "")
        content = str(getattr(message, "content", "") or "")
        calls = []
        for tc in (getattr(message, "tool_calls", None) or []):
            if hasattr(tc, "to_dict"):
                calls.append(tc.to_dict())
            elif isinstance(tc, dict):
                calls.append(tc)
        call_id = getattr(message, "tool_call_id", None)
        name = getattr(message, "name", None)
    out: dict[str, Any] = {"role": role, "content": content}
    if calls:
        out["tool_calls"] = calls
    if call_id:
        out["tool_call_id"] = call_id
    if name:
        out["name"] = name
    return out


def compute_prefix_fingerprint(system: str, tools: list[dict[str, Any]] | None,
                               messages: list[Any] | None) -> dict[str, Any]:
    messages = list(messages or [])
    stable = messages
    if messages and str((messages[-1].get("role") if isinstance(messages[-1], dict)
                         else getattr(messages[-1], "role", "")) or "") == "user":
        stable = messages[:-1]
    canonical = {
        "schema": SCHEMA,
        "system": str(system or ""),
        "tools": tools or [],
        "messages": [_msg_signature(m) for m in stable],
    }
    raw = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    fingerprint = hashlib.sha256(raw).hexdigest()[:32]
    return {
        "fingerprint": fingerprint,
        "stable_messages": len(stable),
        "system_chars": len(str(system or "")),
        "tools_count": len(tools or []),
        "prefix_bytes": len(raw),
    }


def build_cache_plan(*, system: str, tools: list[dict[str, Any]] | None, messages: list[Any] | None,
                     enabled: bool, provider: str, model: str, kind: str = "",
                     supports_anthropic_cache: bool = False,
                     supports_openai_key: bool = False) -> dict[str, Any]:
    fp = compute_prefix_fingerprint(system, tools, messages)
    active = bool(enabled)
    anthropic_cache = bool(active and supports_anthropic_cache)
    cache_key = None
    if active and supports_openai_key:
        cache_key = f"kai-{fp['fingerprint'][:28]}"
    return {
        "schema": SCHEMA,
        "enabled": active,
        "provider": str(provider or ""),
        "model": str(model or ""),
        "kind": str(kind or ""),
        **fp,
        "anthropic_cache": anthropic_cache,
        "cache_key": cache_key,
        "cache_key_applied": bool(cache_key),
        "supported": bool(supports_anthropic_cache or supports_openai_key),
    }


__all__ = ["SCHEMA", "compute_prefix_fingerprint", "build_cache_plan"]
