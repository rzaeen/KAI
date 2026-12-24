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
    api_keys: list[str] = field(default_factory=list)
    models: list[str] = field(default_factory=list)
    enabled: bool = True
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def requires_key(self) -> bool:
        return self.kind in ("openai", "openrouter", "anthropic", "custom") and "127.0.0.1" not in self.base_url and "localhost" not in self.base_url

    def public(self) -> dict[str, Any]:
        d = asdict(self)
        key = d.pop("api_key") or ""
        keys = d.pop("api_keys", None) or ([key] if key else [])
        keys = [str(k) for k in keys if str(k)]
        if not keys and key:
            keys = [key]
        key = keys[0] if keys else key
        d["has_key"] = bool(keys)
        d["key_count"] = len(keys)
        d["last4"] = [(k[-4:] if len(k) >= 8 else "••••") for k in keys]
        # Never reveal key prefixes: only the last 4 chars of a long key (or nothing).
        d["key_hint"] = ("••••" + key[-4:]) if len(key) >= 12 else ("••••" if key else "")
        d["requires_key"] = self.requires_key
        return d

    def key_list(self) -> list[str]:
        keys = [str(k).strip() for k in (self.api_keys or []) if str(k).strip()]
        if not keys and self.api_key:
            keys = [self.api_key]
        if self.api_key and self.api_key not in keys:
            keys.insert(0, self.api_key)
        # preserve order, drop duplicates
        seen: set[str] = set()
        out: list[str] = []
        for k in keys:
            if k not in seen:
                seen.add(k)
                out.append(k)
        return out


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
            raw_keys = raw.get("api_keys") if isinstance(raw.get("api_keys"), list) else []
            keys = []
            for k in ([raw.get("api_key")] + list(raw_keys)):
                if isinstance(k, str) and k.strip() and k.strip() not in keys:
                    keys.append(k.strip())
            self._configs[pid] = ProviderConfig(
                id=pid,
                kind=str(raw.get("kind") or "custom"),
                label=str(raw.get("label") or pid),
                base_url=str(raw.get("base_url") or ""),
                api_key=keys[0] if keys else "",
                api_keys=keys,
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
        preset = None
        try:
            from .catalog import get_preset
            preset = get_preset(pid)
        except Exception:
            preset = None
        keys = existing.key_list() if existing else []
        if "api_keys" in data:
            incoming = data.get("api_keys")
            if incoming is None:
                incoming = []
            if not isinstance(incoming, list):
                raise ValueError("api_keys must be a list of strings")
            parsed: list[str] = []
            for item in incoming:
                if not isinstance(item, str):
                    raise ValueError("api_keys must be a list of strings")
                val = item.strip()
                if val and val not in parsed:
                    parsed.append(val)
            keys = parsed[:20]
        elif isinstance(data.get("api_key"), str) and data.get("api_key").strip():
            new_key = data["api_key"].strip()
            keys = [new_key] if existing is None else [new_key] + [k for k in keys if k != new_key]
            keys = keys[:20]
        preset_kind = str(preset.get("kind") or "custom") if preset else "custom"
        preset_label = str(preset.get("label") or pid) if preset else pid
        preset_base = str(preset.get("base_url") or "") if preset else ""
        preset_models = list(preset.get("default_models") or []) if preset else []
        cfg = ProviderConfig(
            id=pid,
            kind=str(data.get("kind") or (existing.kind if existing else preset_kind)),
            label=str(data.get("label") or (existing.label if existing else preset_label)),
            base_url=str(data.get("base_url") or (existing.base_url if existing else preset_base)).rstrip("/"),
            api_key=keys[0] if keys else "",
            api_keys=keys,
            models=list(data.get("models") or (existing.models if existing else preset_models) or []),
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
        val = str(key or "").strip()
        keys = cfg.key_list()
        cfg.api_keys = ([val] + [k for k in keys if k != val])[:20] if val else []
        cfg.api_key = cfg.api_keys[0] if cfg.api_keys else ""
        self.save()

    def set_keys(self, pid: str, keys: list[str]) -> None:
        cfg = self._configs.get(pid)
        if not cfg:
            raise KeyError(pid)
        if not isinstance(keys, list):
            raise ValueError("keys must be a list of strings")
        parsed: list[str] = []
        for item in keys:
            if not isinstance(item, str):
                raise ValueError("keys must be a list of strings")
            val = item.strip()
            if val and val not in parsed:
                parsed.append(val)
        cfg.api_keys = parsed[:20]
        cfg.api_key = cfg.api_keys[0] if cfg.api_keys else ""
        self.save()

    def add_key(self, pid: str, key: str) -> ProviderConfig:
        cfg = self._configs.get(pid)
        if not cfg:
            raise KeyError(pid)
        val = str(key or "").strip()
        if not val:
            raise ValueError("key must not be empty")
        keys = cfg.key_list()
        if val not in keys:
            keys.append(val)
        if len(keys) > 20:
            raise ValueError("too many API keys (max 20)")
        cfg.api_keys = keys
        cfg.api_key = keys[0]
        self.save()
        return cfg

    def remove_key(self, pid: str, index: int) -> ProviderConfig:
        cfg = self._configs.get(pid)
        if not cfg:
            raise KeyError(pid)
        keys = cfg.key_list()
        if not isinstance(index, int) or isinstance(index, bool) or not (0 <= index < len(keys)):
            raise ValueError("invalid key index")
        keys.pop(index)
        cfg.api_keys = keys
        cfg.api_key = keys[0] if keys else ""
        self.save()
        return cfg

    def delete(self, pid: str) -> bool:
        if pid in DEFAULT_PROVIDERS:
            return False
        return self._configs.pop(pid, None) is not None and (self.save() or True)

    def export_public(self) -> list[dict[str, Any]]:
        return [c.public() for c in self._configs.values()]
