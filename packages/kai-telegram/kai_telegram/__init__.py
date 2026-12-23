"""KAI native Telegram Bot API bridge (long polling, allowlisted, approval-gated)."""
from .bridge import PendingApproval, TelegramBridge, run_bridge
from .client import TelegramClient, TelegramError, TelegramFatalError
from .config import (
    CHATS_ENV,
    CONFIG_FILENAME,
    TOKEN_ENV,
    USERS_ENV,
    TelegramConfig,
    TelegramConfigError,
    config_summary,
    load_config,
)
from .security import (
    DEFAULT_MESSAGE_LIMIT,
    REDACTED,
    redact_text,
    redact_value,
    sanitize_display_text,
    sanitize_display_value,
    split_message,
    utf16_len,
)

__version__ = "0.1.0"

__all__ = [
    "TelegramBridge", "PendingApproval", "run_bridge",
    "TelegramClient", "TelegramError", "TelegramFatalError",
    "TelegramConfig", "TelegramConfigError", "load_config", "config_summary",
    "TOKEN_ENV", "USERS_ENV", "CHATS_ENV", "CONFIG_FILENAME",
    "split_message", "utf16_len", "redact_text", "redact_value",
    "sanitize_display_text", "sanitize_display_value", "REDACTED", "DEFAULT_MESSAGE_LIMIT",
]
