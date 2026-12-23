"""Provider settings store. API keys live in the user data dir, never in the repo."""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_PROVIDERS: dict[str, dict[str, Any]] = {
    "ollama": {
        "kind": "ollama", "label": "Ollama (Local)", "base_url": "http://127.0.0.1:11434",
        "api_key": "", "models": [], "enabled": True, "extra": {},
    },
    "openai": {
        "kind": "openai", "label": "OpenAI", "base_url": "https://api.openai.com/v1",
        "api_key": "", "models": [], "enabled": True, "extra": {},
    },
    "openrouter": {
        "kind": "openrouter", "label": "OpenRouter", "base_url": "https://openrouter.ai/api/v1",
        "api_key": "", "models": [], "enabled": True, "extra": {},
    },
    "anthropic": {
        "kind": "anthropic", "label": "Anthropic", "base_url": "https://api.anthropic.com",
        "api_key": "", "models": [], "enabled": True, "extra": {},
    },
}


@dataclass
class ProviderConfig:
    id: str
    kind: str = "custom"
    label: str = ""
    base_url: str = ""
    api_key: str = ""
    models: list[str] = field(default_factory=list)
    enabled: bool = True
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def requires_key(self) -> bool:
        return self.kind in ("openai", "openrouter", "anthropic", "custom") and "127.0.0.1" not in self.base_url and "localhost" not in self.base_url

    def public(self) -> dict[str, Any]:
        d = asdict(self)
        key = d.pop("api_key") or ""
        d["has_key"] = bool(key)
        # Never reveal key prefixes: only the last 4 chars of a long key (or nothing).
        d["key_hint"] = ("••••" + key[-4:]) if len(key) >= 12 else ("••••" if key else "")
        d["requires_key"] = self.requires_key
        return d


class ProviderStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._configs: dict[str, ProviderConfig] = {}
        self.load()

    def load(self) -> None:
        self._configs = {}
        data: dict[str, Any] = {}
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        merged = {**DEFAULT_PROVIDERS, **{k: v for k, v in data.items() if isinstance(v, dict)}}
        for pid, raw in merged.items():
            if not isinstance(raw, dict):
                continue
            self._configs[pid] = ProviderConfig(
                id=pid,
                kind=str(raw.get("kind") or "custom"),
                label=str(raw.get("label") or pid),
                base_url=str(raw.get("base_url") or ""),
                api_key=str(raw.get("api_key") or ""),
                models=list(raw.get("models") or []),
                enabled=bool(raw.get("enabled", True)),
                extra=dict(raw.get("extra") or {}),
            )

    def save(self) -> None:
        payload = {pid: asdict(cfg) for pid, cfg in self._configs.items()}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except Exception:
            pass
        os.replace(tmp, self.path)

    def all(self) -> list[ProviderConfig]:
        return list(self._configs.values())

    def get(self, pid: str) -> ProviderConfig | None:
        return self._configs.get(pid)

    def upsert(self, data: dict[str, Any]) -> ProviderConfig:
        pid = str(data.get("id") or "").strip().lower().replace(" ", "-")
        if not pid or not all(c.isalnum() or c in "-_" for c in pid):
            raise ValueError("invalid provider id")
        existing = self._configs.get(pid)
        cfg = ProviderConfig(
            id=pid,
            kind=str(data.get("kind") or (existing.kind if existing else "custom")),
            label=str(data.get("label") or (existing.label if existing else pid)),
            base_url=str(data.get("base_url") or (existing.base_url if existing else "")).rstrip("/"),
            # never overwrite an existing key with an empty value (the UI only sends a new key)
            api_key=str(data.get("api_key") or (existing.api_key if existing else "")),
            models=list(data.get("models") or (existing.models if existing else []) or []),
            enabled=bool(data.get("enabled", existing.enabled if existing else True)),
            extra=dict(data.get("extra") or (existing.extra if existing else {})),
        )
        self._configs[pid] = cfg
        self.save()
        return cfg

    def set_key(self, pid: str, key: str) -> None:
        cfg = self._configs.get(pid)
        if not cfg:
            raise KeyError(pid)
        cfg.api_key = key.strip()
        self.save()

    def delete(self, pid: str) -> bool:
        if pid in DEFAULT_PROVIDERS:
            return False
        return self._configs.pop(pid, None) is not None and (self.save() or True)

    def export_public(self) -> list[dict[str, Any]]:
        return [c.public() for c in self._configs.values()]
