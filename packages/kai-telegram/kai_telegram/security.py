"""Secret redaction, display sanitising and message chunking for the Telegram bridge.

Nothing here depends on any other KAI package or on upstream code. The helpers are
deliberately conservative: anything that looks like a credential is masked before
it can reach a Telegram message, a log record or an exception text.
"""
from __future__ import annotations

import logging
import re
from typing import Any

REDACTED = "[REDACTED]"

# argument/field names whose value is always a secret
SENSITIVE_KEYS = (
    "authorization", "proxy-authorization", "api_key", "apikey", "api-key", "token",
    "bot_token", "access_token", "refresh_token", "id_token", "secret", "client_secret",
    "password", "passwd", "pwd", "cookie", "set-cookie", "credential", "credentials",
    "private_key", "session_key",
)

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{6,}"), f"Bearer {REDACTED}"),
    (re.compile(r"(?i)\bBasic\s+[A-Za-z0-9+/=]{8,}"), f"Basic {REDACTED}"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"), REDACTED),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}"), REDACTED),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat|xox[baprs])_[A-Za-z0-9_-]{10,}"), REDACTED),
    # BotFather-style tokens (digits:secret) appearing in free text
    (re.compile(r"\b\d{5,}:[A-Za-z0-9_-]{20,}\b"), REDACTED),
)

_KEY_NORMALISE_RE = re.compile(r"[^a-z0-9_]+")


def _key_is_sensitive(key: str) -> bool:
    norm = _KEY_NORMALISE_RE.sub("_", str(key).strip().lower()).strip("_")
    if not norm:
        return False
    # "max_tokens"/"tokens" are counts, not credentials
    if norm in ("max_tokens", "max_output_tokens", "tokens", "token_count", "input_tokens", "output_tokens"):
        return False
    return any(s in norm for s in SENSITIVE_KEYS)


def redact_text(text: str | None, secret: str = "") -> str:
    """Mask ``secret`` (if known), BotFather-style tokens and common credentials."""
    s = "" if text is None else str(text)
    if secret:
        # replace the exact token and its URL-encoded-friendly variants
        s = s.replace(secret, REDACTED)
        if secret.strip() != secret:
            s = s.replace(secret.strip(), REDACTED)
    for pattern, repl in _SECRET_PATTERNS:
        s = pattern.sub(repl, s)
    return s


def redact_value(value: Any, *, secret: str = "", depth: int = 0) -> Any:
    """Recursively return a copy of ``value`` safe to display or log."""
    if depth > 8:
        return REDACTED
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if _key_is_sensitive(str(k)):
                out[str(k)] = REDACTED
            else:
                out[str(k)] = redact_value(v, secret=secret, depth=depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [redact_value(v, secret=secret, depth=depth + 1) for v in value]
    if isinstance(value, str):
        return redact_text(value, secret)
    if value is None or isinstance(value, (int, float, bool)):
        return value
    return redact_text(str(value), secret)


def sanitize_display_text(
    text: str,
    *,
    secret: str = "",
    workspace: str = "",
    data_dir: str = "",
    home: str = "",
) -> str:
    """Redact secrets and replace private machine paths with readable placeholders."""
    s = redact_text(text, secret)
    replacements: list[tuple[str, str]] = []
    if data_dir:
        replacements.append((data_dir, "<data_dir>"))
        replacements.append((data_dir.replace("\\", "/"), "<data_dir>"))
    if workspace:
        replacements.append((workspace, "<workspace>"))
        replacements.append((workspace.replace("\\", "/"), "<workspace>"))
    if home:
        replacements.append((home, "~"))
        replacements.append((home.replace("\\", "/"), "~"))
    for old, new in sorted(replacements, key=lambda x: -len(x[0])):
        if old:
            s = s.replace(old, new)
    return s


def sanitize_display_value(
    value: Any,
    *,
    secret: str = "",
    workspace: str = "",
    data_dir: str = "",
    home: str = "",
    depth: int = 0,
) -> Any:
    """Combined deep redaction + path sanitising for approval arguments."""
    if depth > 8:
        return REDACTED
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if _key_is_sensitive(str(k)):
                out[str(k)] = REDACTED
            else:
                out[str(k)] = sanitize_display_value(
                    v, secret=secret, workspace=workspace, data_dir=data_dir, home=home, depth=depth + 1
                )
        return out
    if isinstance(value, (list, tuple)):
        return [
            sanitize_display_value(v, secret=secret, workspace=workspace, data_dir=data_dir, home=home, depth=depth + 1)
            for v in value
        ]
    if isinstance(value, str):
        return sanitize_display_text(
            value, secret=secret, workspace=workspace, data_dir=data_dir, home=home
        )
    if value is None or isinstance(value, (int, float, bool)):
        return value
    return sanitize_display_text(str(value), secret=secret, workspace=workspace, data_dir=data_dir, home=home)


class TokenLogFilter(logging.Filter):
    """Remove a bot token from any log record on the attached logger."""

    def __init__(self, secret: str) -> None:
        super().__init__()
        self._secret = secret

    def filter(self, record: logging.LogRecord) -> bool:
        if not self._secret:
            return True
        try:
            message = record.getMessage()
        except Exception:
            return True
        if self._secret in message:
            record.msg = redact_text(message, self._secret)
            record.args = ()
        return True


def utf16_len(text: str) -> int:
    """Length in UTF-16 code units, which is how Telegram counts message length."""
    return len(text.encode("utf-16-le")) // 2


DEFAULT_MESSAGE_LIMIT = 4096


def split_message(text: str, limit: int = DEFAULT_MESSAGE_LIMIT) -> list[str]:
    """Split text into chunks of at most ``limit`` UTF-16 code units.

    Concatenating the returned chunks reproduces the input exactly. Splits prefer
    newlines, then spaces, and never break a surrogate pair (emoji).
    """
    if not text:
        return []
    if limit < 2:
        limit = 2
    if utf16_len(text) <= limit:
        return [text]
    chunks: list[str] = []
    start = 0
    n = len(text)
    while start < n:
        units = 0
        end = start
        while end < n:
            u = 2 if ord(text[end]) > 0xFFFF else 1
            if units + u > limit:
                break
            units += u
            end += 1
        if end == start:
            # a single code unit wider than the limit cannot happen with limit >= 2
            end = start + 1
        if end < n:
            window_min = start + max(1, int((end - start) * 0.6))
            cut = text.rfind("\n", window_min, end)
            if cut != -1:
                end = cut + 1
            else:
                cut = text.rfind(" ", window_min, end)
                if cut != -1:
                    end = cut + 1
        chunks.append(text[start:end])
        start = end
    return chunks
