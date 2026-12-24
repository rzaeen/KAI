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
MAX_BOTS = 20
TOKEN_RE = re.compile(r"^[0-9A-Za-z:_-]{3,256}$")
_INT_RE = re.compile(r"^-?\d+$")
_BOT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,31}$")
_PROFILE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SESSION_PREFIX_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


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
            "bot_profile_id": "",
            "bots": [],
        }

    @staticmethod
    def _clean_profile_id(value: Any, where: str) -> str:
        if value is None:
            return ""
        if not isinstance(value, str):
            raise ChannelConfigError(f"{where} must be a string")
        text = value.strip()
        if not text:
            return ""
        if not _PROFILE_ID_RE.match(text):
            raise ChannelConfigError(f"{where} has an invalid format")
        return text

    @staticmethod
    def _normalize_bot(raw: Any, *, where: str = "bot", existing_token: str = "",
                       existing_id: str | None = None) -> dict[str, Any]:
        if not isinstance(raw, dict):
            raise ChannelConfigError(f"{where} must be an object")
        bot_id_raw = existing_id if existing_id is not None else raw.get("id")
        if not isinstance(bot_id_raw, str) or not _BOT_ID_RE.match(bot_id_raw.strip()):
            raise ChannelConfigError(f"{where} id is invalid (lowercase letters, digits, . _ -, max 32)")
        bot_id = bot_id_raw.strip()
        if bot_id == "default":
            raise ChannelConfigError("bot id 'default' is reserved for the legacy default bot")
        name_raw = raw.get("name")
        if name_raw is None:
            name = bot_id
        elif isinstance(name_raw, str):
            name = name_raw.strip()[:128] or bot_id
        else:
            raise ChannelConfigError(f"{where} name must be a string")
        token = existing_token
        if "token" in raw and raw.get("token") is not None:
            token_raw = raw.get("token")
            if not isinstance(token_raw, str):
                raise ChannelConfigError(f"{where} token must be a string")
            tok = token_raw.strip()
            if tok:
                if not TOKEN_RE.match(tok):
                    raise ChannelConfigError(f"{where} token format is invalid")
                token = tok
        users = _parse_id_list(raw.get("allowed_users", []), f"{where} allowed_users")
        chats = _parse_id_list(raw.get("allowed_chats", []), f"{where} allowed_chats")
        enabled_raw = raw.get("enabled", False)
        if not isinstance(enabled_raw, bool):
            raise ChannelConfigError(f"{where} enabled must be a boolean")
        poll = _positive_timeout(raw.get("poll_timeout", DEFAULT_POLL_TIMEOUT), f"{where} poll_timeout")
        approval = _positive_timeout(raw.get("approval_timeout", DEFAULT_APPROVAL_TIMEOUT), f"{where} approval_timeout")
        profile_raw = raw.get("bot_profile_id")
        profile = ChannelConfigStore._clean_profile_id(profile_raw, f"{where} bot_profile_id")
        prefix_raw = raw.get("session_prefix")
        if prefix_raw is None or (isinstance(prefix_raw, str) and not prefix_raw.strip()):
            prefix = f"telegram-{bot_id}"
        elif isinstance(prefix_raw, str) and _SESSION_PREFIX_RE.match(prefix_raw.strip()):
            prefix = prefix_raw.strip()
        else:
            raise ChannelConfigError(f"{where} session_prefix has an invalid format")
        return {
            "id": bot_id,
            "name": name,
            "token": token,
            "allowed_users": users,
            "allowed_chats": chats,
            "enabled": bool(enabled_raw),
            "poll_timeout": float(poll),
            "approval_timeout": float(approval),
            "bot_profile_id": profile,
            "session_prefix": prefix,
        }

    @staticmethod
    def _check_unique_token(cfg: dict[str, Any], token: str, *, bot_id: str = "") -> None:
        if not token:
            return
        if bot_id != "default" and str(cfg.get("token") or "") == token:
            raise ChannelConfigError("this Telegram token is already used by the default bot")
        for other in cfg.get("bots") or []:
            if not isinstance(other, dict) or other.get("id") == bot_id:
                continue
            if str(other.get("token") or "") == token:
                raise ChannelConfigError("this Telegram token is already used by another bot")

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
        if "bot_profile_id" in raw and raw["bot_profile_id"] is not None:
            try:
                cfg["bot_profile_id"] = self._clean_profile_id(raw["bot_profile_id"], "bot_profile_id")
            except ChannelConfigError as exc:
                errors.append(str(exc) + "; ignored")
        if "bots" in raw and raw["bots"] is not None:
            if not isinstance(raw["bots"], list):
                errors.append("'bots' must be a list; ignored")
            else:
                seen_ids: set[str] = set()
                for index, item in enumerate(raw["bots"]):
                    if len(cfg["bots"]) >= MAX_BOTS:
                        errors.append(f"too many bots (max {MAX_BOTS}); extra entries ignored")
                        break
                    try:
                        entry = self._normalize_bot(item, where=f"bots[{index}]")
                        if entry["id"] in seen_ids:
                            raise ChannelConfigError(f"duplicate bot id '{entry['id']}'")
                        if entry["token"]:
                            self._check_unique_token(cfg, entry["token"], bot_id=entry["id"])
                        seen_ids.add(entry["id"])
                        cfg["bots"].append(entry)
                    except ChannelConfigError as exc:
                        errors.append(f"bots[{index}]: {exc}; ignored")
        return cfg, errors

    def save(self, config: dict[str, Any]) -> None:
        bots: list[dict[str, Any]] = []
        for entry in config.get("bots") or []:
            if not isinstance(entry, dict):
                continue
            bots.append({
                "id": str(entry.get("id") or ""),
                "name": str(entry.get("name") or entry.get("id") or ""),
                "token": str(entry.get("token") or ""),
                "allowed_users": sorted({int(x) for x in (entry.get("allowed_users") or [])}),
                "allowed_chats": sorted({int(x) for x in (entry.get("allowed_chats") or [])}),
                "enabled": bool(entry.get("enabled", False)),
                "poll_timeout": float(entry.get("poll_timeout", DEFAULT_POLL_TIMEOUT)),
                "approval_timeout": float(entry.get("approval_timeout", DEFAULT_APPROVAL_TIMEOUT)),
                "bot_profile_id": str(entry.get("bot_profile_id") or ""),
                "session_prefix": str(entry.get("session_prefix") or f"telegram-{entry.get('id') or 'bot'}"),
            })
        payload = {
            "token": str(config.get("token") or ""),
            "allowed_users": sorted({int(x) for x in (config.get("allowed_users") or [])}),
            "allowed_chats": sorted({int(x) for x in (config.get("allowed_chats") or [])}),
            "enabled": bool(config.get("enabled", False)),
            "poll_timeout": float(config.get("poll_timeout", DEFAULT_POLL_TIMEOUT)),
            "approval_timeout": float(config.get("approval_timeout", DEFAULT_APPROVAL_TIMEOUT)),
            "bot_profile_id": str(config.get("bot_profile_id") or ""),
            "bots": bots,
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
        if "bot_profile_id" in patch and patch["bot_profile_id"] is not None:
            current["bot_profile_id"] = self._clean_profile_id(patch["bot_profile_id"], "bot_profile_id")
        self.save(current)
        return current

    # -- multi-bot registry (legacy top-level config remains the default bot) --
    def get_default_bot(self) -> dict[str, Any]:
        cfg, _ = self.load()
        return {
            "id": "default",
            "name": "Default",
            "token": cfg["token"],
            "allowed_users": list(cfg["allowed_users"]),
            "allowed_chats": list(cfg["allowed_chats"]),
            "enabled": bool(cfg["enabled"]),
            "poll_timeout": float(cfg["poll_timeout"]),
            "approval_timeout": float(cfg["approval_timeout"]),
            "bot_profile_id": str(cfg.get("bot_profile_id") or ""),
            "session_prefix": "telegram",
        }

    def list_extra_bots(self) -> list[dict[str, Any]]:
        cfg, _ = self.load()
        return [dict(b) for b in cfg.get("bots") or []]

    def get_bot(self, bot_id: str) -> dict[str, Any] | None:
        if bot_id == "default":
            return self.get_default_bot()
        for entry in self.list_extra_bots():
            if entry.get("id") == bot_id:
                return entry
        return None

    def add_bot(self, data: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(data, dict):
            raise ChannelConfigError("bot data must be an object")
        cfg, _ = self.load()
        if len(cfg.get("bots") or []) >= MAX_BOTS:
            raise ChannelConfigError(f"too many bots (max {MAX_BOTS})")
        entry = self._normalize_bot(data, where="bot")
        if not entry["token"]:
            raise ChannelConfigError("token is required")
        if any(b.get("id") == entry["id"] for b in cfg.get("bots") or []):
            raise ChannelConfigError(f"bot '{entry['id']}' already exists")
        self._check_unique_token(cfg, entry["token"], bot_id=entry["id"])
        cfg["bots"].append(entry)
        self.save(cfg)
        return entry

    def update_bot(self, bot_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        if bot_id == "default":
            raise ChannelConfigError("use update() for the default bot")
        if not isinstance(patch, dict):
            raise ChannelConfigError("bot patch must be an object")
        cfg, _ = self.load()
        bots = list(cfg.get("bots") or [])
        index = next((i for i, b in enumerate(bots) if b.get("id") == bot_id), None)
        if index is None:
            raise ChannelConfigError(f"bot '{bot_id}' not found")
        existing = dict(bots[index])
        merged = dict(existing)
        for key in ("name", "token", "allowed_users", "allowed_chats", "enabled",
                    "poll_timeout", "approval_timeout", "bot_profile_id", "session_prefix"):
            if key in patch and patch[key] is not None:
                if key == "token" and isinstance(patch[key], str) and not patch[key].strip():
                    continue  # empty/whitespace token keeps the stored token
                merged[key] = patch[key]
        normalized = self._normalize_bot(merged, where="bot", existing_token=str(existing.get("token") or ""),
                                         existing_id=bot_id)
        self._check_unique_token(cfg, normalized["token"], bot_id=bot_id)
        bots[index] = normalized
        cfg["bots"] = bots
        self.save(cfg)
        return normalized

    def delete_bot(self, bot_id: str) -> bool:
        if bot_id == "default":
            return False
        cfg, _ = self.load()
        bots = [b for b in cfg.get("bots") or [] if b.get("id") != bot_id]
        if len(bots) == len(cfg.get("bots") or []):
            return False
        cfg["bots"] = bots
        self.save(cfg)
        return True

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
