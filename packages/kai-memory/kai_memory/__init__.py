"""KAI memory package: SQLite + FTS5 store with reviews, recall packs and secret protection."""
from .recall import (
    DEFAULT_RECALL_TOKENS,
    MAX_RECALL_TOKENS,
    MIN_RECALL_TOKENS,
    MEMORY_SCOPES,
    build_recall_pack,
    build_recall_pack_for_store,
    clamp_recall_tokens,
    estimate_recall_tokens,
)
from .export import (
    MAX_IMPORT_BYTES,
    MAX_IMPORT_CONTENT,
    MAX_IMPORT_MESSAGES,
    MAX_IMPORT_TITLE,
    SESSION_SCHEMA,
    export_session,
    import_session,
    sanitize_tool_calls,
    validate_import_payload,
)
from .leases import ApprovalLeaseStore, LeaseError, LEASE_LEVELS, MAX_LEASE_TTL
from .insights import ALLOWED_DAYS, compute_insights
from .store import (
    DEFAULT_PROPOSAL_REASON,
    REVIEW_DECISIONS,
    MemoryReviewConflict,
    MemoryReviewNotFound,
    MemoryStore,
    MemoryValidationError,
    contains_secret,
    normalize_memory_scope,
    redact_secrets,
    redact_tool_arguments,
)

__version__ = "0.2.0"
__all__ = [
    "ApprovalLeaseStore", "LeaseError", "LEASE_LEVELS", "MAX_LEASE_TTL",
    "ALLOWED_DAYS", "compute_insights",
    "MemoryStore", "contains_secret", "redact_secrets", "redact_tool_arguments",
    "MEMORY_SCOPES", "REVIEW_DECISIONS", "DEFAULT_PROPOSAL_REASON",
    "MemoryValidationError", "MemoryReviewNotFound", "MemoryReviewConflict", "normalize_memory_scope",
    "DEFAULT_RECALL_TOKENS", "MIN_RECALL_TOKENS", "MAX_RECALL_TOKENS",
    "clamp_recall_tokens", "estimate_recall_tokens", "build_recall_pack", "build_recall_pack_for_store",
    "SESSION_SCHEMA", "MAX_IMPORT_BYTES", "MAX_IMPORT_TITLE", "MAX_IMPORT_MESSAGES",
    "MAX_IMPORT_CONTENT", "sanitize_tool_calls", "validate_import_payload",
    "export_session", "import_session",
]
