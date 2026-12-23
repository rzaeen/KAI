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
    "MemoryStore", "contains_secret", "redact_secrets", "redact_tool_arguments",
    "MEMORY_SCOPES", "REVIEW_DECISIONS", "DEFAULT_PROPOSAL_REASON",
    "MemoryValidationError", "MemoryReviewNotFound", "MemoryReviewConflict", "normalize_memory_scope",
    "DEFAULT_RECALL_TOKENS", "MIN_RECALL_TOKENS", "MAX_RECALL_TOKENS",
    "clamp_recall_tokens", "estimate_recall_tokens", "build_recall_pack", "build_recall_pack_for_store",
]
