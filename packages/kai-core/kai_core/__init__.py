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
from .compression import CompressionError, llm_summarize, plan_compression
from .effect_fence import EffectFence, fence_from_json
from .migrations import (
    MIGRATION_TABLE,
    Migration,
    MigrationError,
    applied_migrations,
    apply_migrations,
    ensure_migrations_table,
    get_schema_version,
    schema_version,
    table_exists,
)
from .evidence import (
    EVIDENCE_KINDS,
    VERIFICATION_KINDS,
    RUN_STATUSES,
    EvidenceEntry,
    EvidenceLedger,
    classify_tool_result,
    compute_run_status,
    run_status,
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
from .user_profile import UserProfileClient, UserProfileError
from .pricing import estimate_cost, validate_model_prices
from .prompt import (
    KAI_IDENTITY,
    SKILL_INSTRUCTIONS_CHAR_BUDGET,
    SKILLS_INDEX_TOKEN_BUDGET,
    build_system_prompt,
)
from .router import ModelRouter
from .skill_router import (
    RouteDecision,
    SkillCandidate,
    SkillRouter,
    normalize_arabic,
    route_skills,
    tokenize,
)
from .task_router import (
    TASK_CLASSES,
    RouteDecision as TaskRouteDecision,
    TaskRouter,
    classify,
    classify_text,
    default_routing_chains,
    parse_chain_entry,
    select_chain_entry,
    validate_routing_chains,
)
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
    "estimate_cost", "validate_model_prices",
    "KAI_IDENTITY", "SKILLS_INDEX_TOKEN_BUDGET", "SKILL_INSTRUCTIONS_CHAR_BUDGET",
    "build_system_prompt", "ModelRouter", "Tool", "ToolContext",
    "RouteDecision", "SkillCandidate", "SkillRouter", "normalize_arabic", "route_skills", "tokenize",
    "TASK_CLASSES", "TaskRouteDecision", "TaskRouter", "classify", "classify_text",
    "CompressionError", "llm_summarize", "plan_compression",
    "EffectFence", "fence_from_json", "UserProfileClient", "UserProfileError",
    "MIGRATION_TABLE", "Migration", "MigrationError", "applied_migrations", "apply_migrations",
    "ensure_migrations_table", "get_schema_version", "schema_version", "table_exists",
    "EVIDENCE_KINDS", "VERIFICATION_KINDS", "RUN_STATUSES", "EvidenceEntry", "EvidenceLedger",
    "classify_tool_result", "compute_run_status", "run_status",
    "default_routing_chains", "parse_chain_entry", "select_chain_entry", "validate_routing_chains",
    "Message", "ModelInfo", "ModelResponse", "ResponseDone", "TextDelta", "ToolCall", "ToolResult", "Usage",
]
