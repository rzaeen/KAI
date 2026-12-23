"""Local channel configuration stores with atomic writes.

Telegram settings live in ``<data_dir>/telegram.json``::

    {
      "token": "123456789:ABC...",
      "allowed_users": [123456789],
      "allowed_chats": [-1001234567890],
      "enabled": true,
      "poll_timeout": 30.0,
      "approval_timeout": 300.0
    }

The token is never returned from status helpers, logged, or included in error
messages. Empty/absent token patches keep the stored token.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from .base import ChannelConfigError

CONFIG_FILENAME = "telegram.json"
DEFAULT_POLL_TIMEOUT = 30.0
DEFAULT_APPROVAL_TIMEOUT = 300.0
TOKEN_RE = re.compile(r"^[0-9A-Za-z:_-]{3,256}$")
_INT_RE = re.compile(r"^-?\d+$")


def _parse_id_list(value: Any, where: str) -> list[int]:
    if value is None:
        return []
    if not isinstance(value, (list, tuple, set, frozenset)):
        raise ChannelConfigError(f"{where} must be a list of numeric ids")
    out: set[int] = set()
    for item in value:
        if isinstance(item, bool):
            raise ChannelConfigError(f"{where} must contain numeric ids only")
        if isinstance(item, int):
            out.add(item)
            continue
        if isinstance(item, str) and _INT_RE.match(item.strip()):
            out.add(int(item.strip()))
            continue
        raise ChannelConfigError(f"{where} must contain numeric ids only")
    return sorted(out)


def _positive_timeout(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ChannelConfigError(f"{where} must be a positive number")
    f = float(value)
    if not (0.0 < f <= 3600.0):
        raise ChannelConfigError(f"{where} must be between 0 and 3600 seconds")
    return f


class ChannelConfigStore:
    """Reads and atomically updates ``telegram.json`` (never leaks the token)."""

    def __init__(self, data_dir: str | Path, filename: str = CONFIG_FILENAME) -> None:
        self.data_dir = Path(data_dir)
        self.path = self.data_dir / filename

    def _defaults(self) -> dict[str, Any]:
        return {
            "token": "",
            "allowed_users": [],
            "allowed_chats": [],
            "enabled": False,
            "poll_timeout": DEFAULT_POLL_TIMEOUT,
            "approval_timeout": DEFAULT_APPROVAL_TIMEOUT,
        }

    def load(self) -> tuple[dict[str, Any], list[str]]:
        """Return (config, errors). Never raises; errors never include file content."""
        cfg = self._defaults()
        errors: list[str] = []
        p = self.path
        if not p.exists() and not p.is_symlink():
            return cfg, errors
        if p.is_symlink() or not p.is_file():
            return cfg, [f"channel config '{p.name}' is not a regular file; ignored"]
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return cfg, [f"cannot read channel config '{p.name}': {type(exc).__name__}; ignored"]
        if not isinstance(raw, dict):
            return cfg, [f"channel config '{p.name}' must be a JSON object; ignored"]
        token = raw.get("token")
        if token is not None:
            if isinstance(token, str):
                tok = token.strip()
                if tok and TOKEN_RE.match(tok):
                    cfg["token"] = tok
                elif tok:
                    errors.append("stored Telegram bot token has an invalid format; ignored")
            else:
                errors.append("stored Telegram token must be a string; ignored")
        for key in ("allowed_users", "allowed_chats"):
            if key in raw and raw[key] is not None:
                try:
                    cfg[key] = _parse_id_list(raw[key], key)
                except ChannelConfigError as exc:
                    errors.append(str(exc) + "; ignored")
        if "enabled" in raw and raw["enabled"] is not None:
            if isinstance(raw["enabled"], bool):
                cfg["enabled"] = raw["enabled"]
            else:
                errors.append("'enabled' must be a boolean; ignored")
        for key, default in (("poll_timeout", DEFAULT_POLL_TIMEOUT), ("approval_timeout", DEFAULT_APPROVAL_TIMEOUT)):
            if key in raw and raw[key] is not None:
                try:
                    cfg[key] = _positive_timeout(raw[key], key)
                except ChannelConfigError as exc:
                    errors.append(str(exc) + "; ignored")
        return cfg, errors

    def save(self, config: dict[str, Any]) -> None:
        payload = {
            "token": str(config.get("token") or ""),
            "allowed_users": sorted({int(x) for x in (config.get("allowed_users") or [])}),
            "allowed_chats": sorted({int(x) for x in (config.get("allowed_chats") or [])}),
            "enabled": bool(config.get("enabled", False)),
            "poll_timeout": float(config.get("poll_timeout", DEFAULT_POLL_TIMEOUT)),
            "approval_timeout": float(config.get("approval_timeout", DEFAULT_APPROVAL_TIMEOUT)),
        }
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
            os.replace(tmp, self.path)
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass
        except OSError as exc:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
            raise ChannelConfigError(f"cannot save channel config ({type(exc).__name__})") from None

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        current, _ = self.load()
        if not isinstance(patch, dict):
            raise ChannelConfigError("config patch must be an object")
        token_patch = patch.get("token")
        if token_patch is not None:
            if not isinstance(token_patch, str):
                raise ChannelConfigError("token must be a string")
            token = token_patch.strip()
            if token:
                if not TOKEN_RE.match(token):
                    raise ChannelConfigError("Telegram bot token format is invalid")
                current["token"] = token
            # empty / whitespace keeps the stored token
        for key in ("allowed_users", "allowed_chats"):
            if key in patch and patch[key] is not None:
                current[key] = _parse_id_list(patch[key], key)
        if "enabled" in patch and patch["enabled"] is not None:
            if not isinstance(patch["enabled"], bool):
                raise ChannelConfigError("enabled must be a boolean")
            current["enabled"] = patch["enabled"]
        for key in ("poll_timeout", "approval_timeout"):
            if key in patch and patch[key] is not None:
                current[key] = _positive_timeout(patch[key], key)
        self.save(current)
        return current

    def add_allow(self, *, user_id: int | None = None, chat_id: int | None = None) -> dict[str, Any]:
        if user_id is None and chat_id is None:
            raise ChannelConfigError("user_id or chat_id is required")
        for value, label in ((user_id, "user_id"), (chat_id, "chat_id")):
            if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
                raise ChannelConfigError(f"{label} must be an integer")
        current, _ = self.load()
        if user_id is not None and user_id not in current["allowed_users"]:
            current["allowed_users"] = sorted(set(current["allowed_users"]) | {user_id})
        if chat_id is not None and chat_id not in current["allowed_chats"]:
            current["allowed_chats"] = sorted(set(current["allowed_chats"]) | {chat_id})
        self.save(current)
        return current

    def clear_token(self) -> dict[str, Any]:
        current, _ = self.load()
        current["token"] = ""
        current["enabled"] = False
        self.save(current)
        return current
