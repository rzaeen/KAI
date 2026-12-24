"""Idempotency fence for resumed agent runs and subagents.

A fence maps a stable tool-call id to the recorded ToolResult so a resumed
agent that re-emits the same tool call reuses the previous result instead of
executing the side effect a second time.
"""
from __future__ import annotations

import json
from typing import Any


class EffectFence:
    def __init__(self, entries: dict[str, dict[str, Any]] | None = None,
                 on_change: Any = None) -> None:
        self._entries: dict[str, dict[str, Any]] = {}
        self._on_change = on_change
        if isinstance(entries, (dict, list)):
            self.load(entries)

    def load(self, raw: Any) -> None:
        entries: dict[str, dict[str, Any]] = {}
        if isinstance(raw, str):
            try:
                raw = json.loads(raw or "{}")
            except Exception:
                raw = {}
        if isinstance(raw, dict):
            items = raw.items()
        elif isinstance(raw, list):
            items = []
            for item in raw:
                if isinstance(item, dict) and item.get("call_id"):
                    items.append((str(item["call_id"]), item))
        else:
            items = []
        for key, value in items:
            if not isinstance(value, dict):
                continue
            entries[str(key)] = {
                "ok": bool(value.get("ok", False)),
                "output": str(value.get("output") or ""),
                "error": str(value.get("error") or ""),
                "metadata": dict(value.get("metadata") or {}) if isinstance(value.get("metadata"), dict) else {},
            }
        self._entries = entries

    def snapshot(self) -> dict[str, dict[str, Any]]:
        return {k: dict(v) for k, v in self._entries.items()}

    def to_json(self) -> str:
        return json.dumps(self._entries, ensure_ascii=False)

    def get(self, call_id: str, name: str = "") -> dict[str, Any] | None:
        key = str(call_id or "")
        if not key or key not in self._entries:
            return None
        item = dict(self._entries[key])
        meta = dict(item.get("metadata") or {})
        meta["fenced"] = True
        return {
            "ok": bool(item.get("ok")),
            "output": str(item.get("output") or ""),
            "error": str(item.get("error") or ""),
            "metadata": meta,
        }

    def record_result(self, call_id: str, name: str, result: Any) -> None:
        key = str(call_id or "")
        if not key:
            return
        self._entries[key] = {
            "name": str(name or ""),
            "ok": bool(getattr(result, "ok", False)),
            "output": str(getattr(result, "output", "") or "")[:20000],
            "error": str(getattr(result, "error", "") or "")[:4000],
            "metadata": dict(getattr(result, "metadata", {}) or {}),
        }
        if callable(self._on_change):
            try:
                self._on_change(self)
            except Exception:
                pass

    @property
    def size(self) -> int:
        return len(self._entries)


def fence_from_json(raw: Any, on_change: Any = None) -> EffectFence:
    return EffectFence(raw if isinstance(raw, (dict, list, str)) else None, on_change=on_change)


__all__ = ["EffectFence", "fence_from_json"]
