"""Small, native SQLite schema-migration helper for KAI databases.

Each database keeps an ordered list of applied migrations in a
``schema_migrations`` table (one row per version). Migrations are plain
callables that only use idempotent DDL/``ALTER TABLE`` statements so old
databases without the bookkeeping table upgrade safely without losing rows.
"""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Sequence

MIGRATION_TABLE = "schema_migrations"


class MigrationError(RuntimeError):
    """A migration failed; the message contains no user data or secrets."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    up: Callable[[sqlite3.Connection], None]


def table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (str(name),)
    ).fetchone()
    return row is not None


def ensure_migrations_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS schema_migrations (
               version INTEGER PRIMARY KEY,
               name TEXT NOT NULL DEFAULT '',
               applied_at REAL NOT NULL
           )"""
    )


def applied_migrations(conn: sqlite3.Connection) -> list[dict[str, object]]:
    if not table_exists(conn, MIGRATION_TABLE):
        return []
    rows = conn.execute(
        "SELECT version, name, applied_at FROM schema_migrations ORDER BY version ASC"
    ).fetchall()
    out: list[dict[str, object]] = []
    for row in rows:
        out.append({
            "version": int(row[0]),
            "name": str(row[1] or ""),
            "applied_at": float(row[2] or 0.0),
        })
    return out


def get_schema_version(conn: sqlite3.Connection) -> int:
    """Return the highest applied version (0 when no migrations were applied)."""
    if not table_exists(conn, MIGRATION_TABLE):
        return 0
    row = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()
    return int(row[0] or 0) if row else 0


def schema_version(db_path: str | Path) -> int:
    """Read-only convenience for another connection/backup checks."""
    path = Path(db_path)
    if not path.exists():
        return 0
    conn = sqlite3.connect(str(path))
    try:
        return get_schema_version(conn)
    finally:
        conn.close()


def _normalize(migrations: Iterable[Migration]) -> list[Migration]:
    items = list(migrations)
    versions = [m.version for m in items]
    if any(isinstance(v, bool) or not isinstance(v, int) or v < 1 for v in versions):
        raise MigrationError("migration versions must be positive integers")
    if len(set(versions)) != len(versions):
        raise MigrationError("duplicate migration version")
    return sorted(items, key=lambda m: m.version)


def apply_migrations(conn: sqlite3.Connection, migrations: Sequence[Migration]) -> list[int]:
    """Apply pending migrations in version order and return the versions applied.

    Idempotent: already recorded versions are skipped. Existing data is never
    deleted by this helper; each migration is responsible for safe DDL. If a
    migration raises, its bookkeeping row is not written and MigrationError is
    raised (without embedding the original exception text).
    """
    ordered = _normalize(migrations)
    ensure_migrations_table(conn)
    conn.commit()
    existing = {int(row[0]) for row in conn.execute("SELECT version FROM schema_migrations")}
    applied: list[int] = []
    for migration in ordered:
        if migration.version in existing:
            continue
        try:
            migration.up(conn)
            conn.execute(
                "INSERT OR REPLACE INTO schema_migrations(version, name, applied_at) VALUES (?,?,?)",
                (migration.version, migration.name, time.time()),
            )
            conn.commit()
        except Exception as exc:
            try:
                conn.rollback()
            except Exception:
                pass
            raise MigrationError(
                f"migration {migration.version} ({migration.name}) failed: {type(exc).__name__}"
            ) from None
        applied.append(migration.version)
    return applied


__all__ = [
    "MIGRATION_TABLE", "Migration", "MigrationError",
    "table_exists", "ensure_migrations_table", "applied_migrations",
    "get_schema_version", "schema_version", "apply_migrations",
]
