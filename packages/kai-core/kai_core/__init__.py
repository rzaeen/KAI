"""KAI core package: runtime types, agent loop, permissions, model router."""
from .agent import AgentLoop
from .budget import RunBudget
from .context import ContextManager, estimate_tokens
from .error_policy import (
    LocalProcessingError,
    classify_exception,
    is_local_exception,
    is_retryable_provider_error,
)
from .errors import (
    ApprovalDenied,
    BudgetExceeded,
    KaiError,
    ProviderError,
    ProviderNotFound,
    RunCancelled,
    ToolDenied,
    ToolError,
    ToolNotFound,
)
from .permissions import ApprovalRequest, PermissionDecision, PermissionEngine
from .prompt import KAI_IDENTITY, build_system_prompt
from .router import ModelRouter
from .tools import Tool, ToolContext
from .types import (
    Message,
    ModelInfo,
    ModelResponse,
    ResponseDone,
    TextDelta,
    ToolCall,
    ToolResult,
    Usage,
)

__version__ = "0.1.0"

__all__ = [
    "AgentLoop", "RunBudget", "ContextManager", "estimate_tokens",
    "ApprovalDenied", "BudgetExceeded", "KaiError", "ProviderError", "ProviderNotFound",
    "RunCancelled", "ToolDenied", "ToolError", "ToolNotFound",
    "LocalProcessingError", "classify_exception", "is_local_exception", "is_retryable_provider_error",
    "ApprovalRequest", "PermissionDecision", "PermissionEngine",
    "KAI_IDENTITY", "build_system_prompt", "ModelRouter", "Tool", "ToolContext",
    "Message", "ModelInfo", "ModelResponse", "ResponseDone", "TextDelta", "ToolCall", "ToolResult", "Usage",
]
