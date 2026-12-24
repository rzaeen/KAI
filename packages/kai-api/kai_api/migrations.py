"""Re-export KAI's native SQLite migration helpers for the API package."""
from __future__ import annotations

from kai_core.migrations import (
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

__all__ = [
    "MIGRATION_TABLE", "Migration", "MigrationError", "applied_migrations",
    "apply_migrations", "ensure_migrations_table", "get_schema_version",
    "schema_version", "table_exists",
]
