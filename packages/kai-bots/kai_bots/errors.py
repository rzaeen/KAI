"""Errors for KAI bots (stable codes used by the API and CLI)."""
from __future__ import annotations

from kai_core.errors import KaiError


class BotError(KaiError):
    code = "bot_error"


class BotValidationError(BotError):
    code = "bot_validation_error"


class BotNotFoundError(BotError):
    code = "bot_not_found"


class BotConflictError(BotError):
    code = "bot_conflict"


class BotAccessDenied(BotError):
    code = "bot_access_denied"


class BotWorkspaceError(BotError):
    code = "bot_workspace_error"
