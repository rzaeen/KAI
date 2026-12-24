"""Telegram bridge configuration: env vars + local JSON file + CLI flags.

Token precedence: ``KAI_TELEGRAM_TOKEN`` > ``token`` in the local config file.
Allowlists are the union of the config file, environment and CLI flags; an empty
allowlist means the bot answers nobody.

Local config file (default ``<data_dir>/telegram.json``)::

    {
      "token": "123456789:ABC...",
      "allowed_users": [123456789],
      "allowed_chats": [-1001234567890],
      "poll_timeout": 30,
      "approval_timeout": 300
    }

Environment variables: ``KAI_TELEGRAM_TOKEN``, ``KAI_TELEGRAM_ALLOWED_USERS``,
``KAI_TELEGRAM_ALLOWED_CHATS`` (comma/space separated numeric ids). Config errors
never echo the token or the file content.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

TOKEN_ENV = "KAI_TELEGRAM_TOKEN"
USERS_ENV = "KAI_TELEGRAM_ALLOWED_USERS"
CHATS_ENV = "KAI_TELEGRAM_ALLOWED_CHATS"
CONFIG_FILENAME = "telegram.json"

_TOKEN_RE = re.compile(r"^[0-9A-Za-z:_-]{3,256}$")
_TELEGRAM_USER_ID_RE = re.compile(r"^-?\d+$")


class TelegramConfigError(ValueError):
    """Configuration problem; never contains the bot token or file content."""


@dataclass(frozen=True, repr=False)
class TelegramConfig:
    token: str
    allowed_users: frozenset[int] = frozenset()
    allowed_chats: frozenset[int] = frozenset()
    poll_timeout: float = 30.0
    approval_timeout: float = 300.0
    # Optional multi-bot identity and group/rate settings (defaults preserve legacy behaviour).
    bot_username: str = ""
    telegram_bot_id: int | None = None
    bot_profile_id: str | None = None
    rate_limit: int = 20
    rate_window: float = 60.0

    def __repr__(self) -> str:
        return (
            "TelegramConfig(token='[REDACTED]', "
            f"allowed_users={sorted(self.allowed_users)}, allowed_chats={sorted(self.allowed_chats)}, "
            f"poll_timeout={self.poll_timeout}, approval_timeout={self.approval_timeout})"
        )

    __str__ = __repr__

    @property
    def configured(self) -> bool:
        return bool(self.token)

    @property
    def allowlist_empty(self) -> bool:
        return not self.allowed_users and not self.allowed_chats


def _parse_ids(value: Any, where: str) -> set[int]:
    """Accept a list of ints/numeric strings or a comma/space separated string."""
    if value is None:
        return set()
    if isinstance(value, str):
        raw_items: Iterable[Any] = [p for p in re.split(r"[\s,]+", value.strip()) if p]
    elif isinstance(value, (list, tuple, set, frozenset)):
        raw_items = value
    else:
        raise TelegramConfigError(f"{where} must be a list of numeric ids")
    result: set[int] = set()
    for item in raw_items:
        if isinstance(item, bool):
            raise TelegramConfigError(f"{where} must contain numeric ids only")
        if isinstance(item, int):
            result.add(item)
            continue
        if isinstance(item, str) and _TELEGRAM_USER_ID_RE.match(item.strip()):
            result.add(int(item.strip()))
            continue
        raise TelegramConfigError(f"{where} must contain numeric ids only")
    return result


def _read_local_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    if not path.is_file():
        raise TelegramConfigError(f"Telegram config path '{path}' is not a file")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise TelegramConfigError(f"cannot read Telegram config '{path}': {type(exc).__name__}") from None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise TelegramConfigError(f"cannot read Telegram config '{path}': invalid JSON") from None
    if not isinstance(raw, dict):
        raise TelegramConfigError(f"Telegram config '{path}' must be a JSON object")
    return raw


def _positive_float(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TelegramConfigError(f"{where} must be a positive number")
    f = float(value)
    if not (0.0 < f <= 3600.0):
        raise TelegramConfigError(f"{where} must be between 0 and 3600 seconds")
    return f


def load_config(
    data_dir: str | Path,
    *,
    config_path: str | Path | None = None,
    allow_users: Iterable[int] | None = None,
    allow_chats: Iterable[int] | None = None,
    poll_timeout: float | None = None,
    approval_timeout: float | None = None,
    env: Mapping[str, str] | None = None,
) -> TelegramConfig:
    environ = os.environ if env is None else env
    path = Path(config_path).expanduser() if config_path else Path(data_dir) / CONFIG_FILENAME
    file_data = _read_local_file(path)

    token = str(environ.get(TOKEN_ENV) or "").strip()
    if not token:
        token = str(file_data.get("token") or "").strip()
    if not token:
        raise TelegramConfigError(
            f"Telegram bot token is not configured. Set {TOKEN_ENV} or add \"token\" to '{path}'."
        )
    if not _TOKEN_RE.match(token):
        raise TelegramConfigError(
            "Telegram bot token format is invalid (expected the digits:letters token from BotFather)."
        )

    users: set[int] = set()
    chats: set[int] = set()
    users |= _parse_ids(file_data.get("allowed_users"), f"'allowed_users' in '{path}'")
    chats |= _parse_ids(file_data.get("allowed_chats"), f"'allowed_chats' in '{path}'")
    if USERS_ENV in environ and str(environ.get(USERS_ENV)).strip():
        users |= _parse_ids(environ.get(USERS_ENV), USERS_ENV)
    if CHATS_ENV in environ and str(environ.get(CHATS_ENV)).strip():
        chats |= _parse_ids(environ.get(CHATS_ENV), CHATS_ENV)
    if allow_users:
        users |= _parse_ids([allow_users] if isinstance(allow_users, (int, str)) else list(allow_users), "--allow-user")
    if allow_chats:
        chats |= _parse_ids([allow_chats] if isinstance(allow_chats, (int, str)) else list(allow_chats), "--allow-chat")

    poll = float(file_data.get("poll_timeout", 30.0))
    poll = _positive_float(poll, f"'poll_timeout' in '{path}'")
    approval = float(file_data.get("approval_timeout", 300.0))
    approval = _positive_float(approval, f"'approval_timeout' in '{path}'")
    if poll_timeout is not None:
        poll = _positive_float(poll_timeout, "--poll-timeout")
    if approval_timeout is not None:
        approval = _positive_float(approval_timeout, "--approval-timeout")

    return TelegramConfig(
        token=token,
        allowed_users=frozenset(users),
        allowed_chats=frozenset(chats),
        poll_timeout=poll,
        approval_timeout=approval,
    )


def config_summary(data_dir: str | Path, *, config_path: str | Path | None = None,
                   env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Side-effect-free status for ``kai doctor`` (never includes the token)."""
    try:
        cfg = load_config(data_dir, config_path=config_path, env=env)
    except TelegramConfigError as exc:
        return {"configured": False, "error": str(exc), "allowed_users": 0, "allowed_chats": 0}
    return {
        "configured": True,
        "allowed_users": len(cfg.allowed_users),
        "allowed_chats": len(cfg.allowed_chats),
        "allowlist_empty": cfg.allowlist_empty,
    }
