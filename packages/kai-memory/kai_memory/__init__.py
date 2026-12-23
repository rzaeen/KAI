"""KAI memory package: SQLite + FTS5 store with secret protection."""
from .store import MemoryStore, contains_secret, redact_secrets, redact_tool_arguments

__version__ = "0.1.0"
__all__ = ["MemoryStore", "contains_secret", "redact_secrets", "redact_tool_arguments"]
