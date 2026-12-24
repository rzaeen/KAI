"""Secure JSON config store for messaging channels (atomic, 0600, optional encryption)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
from pathlib import Path
from typing import Any, Callable

from .base import ChannelConfigError

_URL_RE = re.compile(r"^https?://[^\s]+$")
_SECRET_MAX = 4096


def _last4(value: str) -> str:
    if not value:
        return ""
    return value[-4:] if len(value) >= 8 else "••••"


class SecureConfigStore:
    """Validated per-channel config with write-only secret fields."""

    def __init__(self, data_dir: str | Path, channel_id: str, defaults: dict[str, Any],
                 *, secret_fields: set[str], field_specs: dict[str, tuple[str, Any]],
                 validators: dict[str, Callable[[Any], Any]] | None = None) -> None:
        self.data_dir = Path(data_dir)
        self.channel_id = channel_id
        self.path = self.data_dir / f"{channel_id}.json"
        self.defaults = dict(defaults)
        self.secret_fields = set(secret_fields)
        self.field_specs = dict(field_specs)
        self.validators = dict(validators or {})

    # -- crypto (optional: active only when KAI_CHANNEL_KEY is set) ---------
    @staticmethod
    def _key() -> bytes | None:
        raw = os.environ.get("KAI_CHANNEL_KEY", "").strip()
        if not raw:
            return None
        return hashlib.sha256(raw.encode("utf-8")).digest()

    @classmethod
    def _encrypt(cls, data: bytes, key: bytes) -> dict[str, str]:
        nonce = os.urandom(16)
        ct = bytearray()
        counter = 0
        while len(ct) < len(data):
            block = hashlib.sha256(key + nonce + counter.to_bytes(8, "big")).digest()
            chunk = data[len(ct):len(ct) + len(block)]
            ct.extend(a ^ b for a, b in zip(chunk, block))
            counter += 1
        tag = hmac.new(key, nonce + bytes(ct), hashlib.sha256).hexdigest()
        return {"_enc": "kai.channel.v1", "nonce": nonce.hex(),
                "ciphertext": base64.b64encode(bytes(ct)).decode("ascii"), "tag": tag}

    @classmethod
    def _decrypt(cls, raw: dict[str, Any], key: bytes) -> bytes | None:
        try:
            nonce = bytes.fromhex(str(raw["nonce"]))
            ct = base64.b64decode(str(raw["ciphertext"]))
            tag = str(raw["tag"])
            expect = hmac.new(key, nonce + ct, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(tag, expect):
                return None
            out = bytearray()
            counter = 0
            while len(out) < len(ct):
                block = hashlib.sha256(key + nonce + counter.to_bytes(8, "big")).digest()
                chunk = ct[len(out):len(out) + len(block)]
                out.extend(a ^ b for a, b in zip(chunk, block))
                counter += 1
            return bytes(out)
        except Exception:
            return None

    # -- load / save --------------------------------------------------------
    def _defaults_copy(self) -> dict[str, Any]:
        return json.loads(json.dumps(self.defaults))

    def load(self) -> tuple[dict[str, Any], list[str]]:
        cfg = self._defaults_copy()
        errors: list[str] = []
        p = self.path
        if not p.exists():
            return cfg, errors
        if p.is_symlink() or not p.is_file():
            return cfg, [f"channel config '{p.name}' is not a regular file; ignored"]
        try:
            raw_bytes = p.read_bytes()
            raw = json.loads(raw_bytes.decode("utf-8"))
            if isinstance(raw, dict) and raw.get("_enc"):
                key = self._key()
                if key is None:
                    return cfg, [f"channel config '{p.name}' is encrypted but KAI_CHANNEL_KEY is not set; ignored"]
                plain = self._decrypt(raw, key)
                if plain is None:
                    return cfg, [f"channel config '{p.name}' could not be decrypted; ignored"]
                raw = json.loads(plain.decode("utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return cfg, [f"cannot read channel config '{p.name}': {type(exc).__name__}; ignored"]
        if not isinstance(raw, dict):
            return cfg, [f"channel config '{p.name}' must be a JSON object; ignored"]
        for key in self.defaults:
            if key not in raw:
                continue
            try:
                cfg[key] = self._validate_value(key, raw[key], current=cfg.get(key), loading=True)
            except ChannelConfigError as exc:
                errors.append(f"{key}: {exc}; ignored")
        return cfg, errors

    def save(self, cfg: dict[str, Any]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        payload = {k: cfg.get(k, self.defaults.get(k)) for k in self.defaults}
        data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        key = self._key()
        if key is not None:
            data = json.dumps(self._encrypt(data, key)).encode("utf-8")
        tmp = self.path.with_name(self.path.name + f".tmp-{os.getpid()}")
        tmp.write_bytes(data)
        try:
            os.chmod(tmp, 0o600)
        except Exception:
            pass
        os.replace(tmp, self.path)
        try:
            os.chmod(self.path, 0o600)
        except Exception:
            pass

    def delete(self) -> dict[str, Any]:
        try:
            if self.path.is_file() and not self.path.is_symlink():
                self.path.unlink()
        except OSError:
            pass
        return self._defaults_copy()

    # -- validation ---------------------------------------------------------
    def _validate_value(self, key: str, value: Any, *, current: Any = None, loading: bool = False) -> Any:
        if key in self.secret_fields:
            if value is None:
                return current if current is not None else ""
            if not isinstance(value, str):
                raise ChannelConfigError("must be a string")
            val = value.strip()
            if len(val) > _SECRET_MAX or any(ord(c) < 32 for c in val):
                raise ChannelConfigError("invalid secret value")
            if key == "webhook_secret" and val and len(val) < 8:
                raise ChannelConfigError("webhook_secret is too short (min 8 characters)")
            if not val and not loading:
                return current if current is not None else ""
            return val
        spec = self.field_specs.get(key)
        if spec is None:
            default_val = self.defaults.get(key)
            if isinstance(default_val, bool):
                spec = ("bool", None)
            elif isinstance(default_val, int):
                spec = ("int", None)
            elif isinstance(default_val, float):
                spec = ("float", None)
            elif isinstance(default_val, list):
                spec = ("str_list", None)
            else:
                spec = ("str", None)
        kind, arg = spec[0], (spec[1] if len(spec) > 1 else None)
        if key in self.validators:
            try:
                return self.validators[key](value)
            except ChannelConfigError:
                raise
            except Exception as exc:
                raise ChannelConfigError(str(exc) or type(exc).__name__) from None
        if kind == "bool":
            if not isinstance(value, bool):
                raise ChannelConfigError("must be a boolean")
            return value
        if kind == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise ChannelConfigError("must be an integer")
            low, high = (arg or (0, 10**9))
            if not (low <= value <= high):
                raise ChannelConfigError(f"must be between {low} and {high}")
            return value
        if kind == "float":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ChannelConfigError("must be a number")
            f = float(value)
            low, high = (arg or (0.0, 3600.0))
            if f != f or not (low <= f <= high):
                raise ChannelConfigError(f"must be between {low} and {high}")
            return f
        if kind == "choice":
            if not isinstance(value, str) or value.strip().lower() not in arg:
                raise ChannelConfigError("must be one of: " + ", ".join(sorted(arg)))
            return value.strip().lower()
        if kind == "url":
            if value is None:
                return ""
            if not isinstance(value, str):
                raise ChannelConfigError("must be a URL string")
            text = value.strip().rstrip("/")
            if not text:
                return ""
            if len(text) > 500 or any(ord(c) < 32 for c in text) or not _URL_RE.match(text):
                raise ChannelConfigError("must be an http(s) URL")
            if arg == "https" and not text.startswith("https://"):
                raise ChannelConfigError("must be an https URL")
            return text
        if kind == "str_list":
            if value is None:
                value = []
            if not isinstance(value, list):
                raise ChannelConfigError("must be a list of strings")
            if len(value) > 200:
                raise ChannelConfigError("too many entries (max 200)")
            out: list[str] = []
            for item in value:
                if not isinstance(item, str):
                    raise ChannelConfigError("must contain strings only")
                text = item.strip()
                if not text or len(text) > 200 or any(ord(c) < 32 for c in text):
                    raise ChannelConfigError("entries must be non-empty short strings")
                if not loading and arg and not re.match(arg, text):
                    raise ChannelConfigError("entry has an invalid format")
                if text not in out:
                    out.append(text)
            return out
        if kind == "str":
            if value is None:
                return ""
            if not isinstance(value, str):
                raise ChannelConfigError("must be a string")
            text = value.strip()
            if len(text) > 256 or any(ord(c) < 32 for c in text):
                raise ChannelConfigError("must be a short string")
            if arg and text and not re.match(arg, text):
                raise ChannelConfigError("has an invalid format")
            return text
        raise ChannelConfigError("unsupported field type")

    def update(self, patch: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        cfg, errors = self.load()
        if not isinstance(patch, dict):
            raise ChannelConfigError("config patch must be an object")
        for key, value in patch.items():
            if key not in self.defaults:
                continue
            if key in self.secret_fields and value in (None, ""):
                continue
            cfg[key] = self._validate_value(key, value, current=cfg.get(key))
        self.save(cfg)
        return cfg, errors

    def public(self, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = cfg if cfg is not None else self.load()[0]
        out: dict[str, Any] = {}
        secrets: dict[str, dict[str, Any]] = {}
        for key in self.defaults:
            value = cfg.get(key)
            if key in self.secret_fields:
                text = str(value or "")
                secrets[key] = {"set": bool(text), "last4": _last4(text)}
            else:
                out[key] = value
        out["secrets"] = secrets
        out["token_set"] = any(s["set"] for s in secrets.values())
        first_set = next((s["last4"] for s in secrets.values() if s["set"]), "")
        out["last4"] = first_set
        return out
