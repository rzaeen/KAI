"""Error hierarchy for KAI."""
from __future__ import annotations


class KaiError(Exception):
    """Base error. `code` is stable and used by the UI i18n layer."""
    code = "kai_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class ProviderError(KaiError):
    code = "provider_error"


class ProviderNotFound(ProviderError):
    code = "provider_not_found"


class ToolError(KaiError):
    code = "tool_error"


class ToolNotFound(ToolError):
    code = "tool_not_found"


class ToolDenied(ToolError):
    code = "tool_denied"


class ApprovalDenied(ToolDenied):
    code = "approval_denied"


class BudgetExceeded(KaiError):
    code = "budget_exceeded"


class RunCancelled(KaiError):
    code = "cancelled"


class MemoryErrorKai(KaiError):
    code = "memory_error"


class SkillError(KaiError):
    code = "skill_error"
