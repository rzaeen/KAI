"""Temporary, revocable approval leases for write/execute tools."""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from kai_core.migrations import Migration, apply_migrations

LEASE_LEVELS = ("write", "execute")
MAX_LEASE_TTL = 86400.0


class LeaseError(ValueError):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ApprovalLeaseStore:
    """SQLite-backed lease store; dangerous actions can never be leased."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._migrate()

    def _migrate(self) -> None:
        def create_table(conn: sqlite3.Connection) -> None:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS approval_leases (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tool TEXT NOT NULL DEFAULT '*',
                    session_id TEXT NOT NULL DEFAULT '*',
                    level TEXT NOT NULL DEFAULT 'write',
                    reason TEXT NOT NULL DEFAULT '',
                    created_by TEXT NOT NULL DEFAULT 'user',
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    revoked_at REAL
                );
                CREATE INDEX IF NOT EXISTS idx_approval_leases_active
                    ON approval_leases(revoked_at, expires_at);
                """
            )

        apply_migrations(self._conn, [Migration(1, "approval_leases", create_table)])
        # Always ensure the table exists even when the shared kai.db already had
        # a schema_migrations row 1 from MemoryStore's baseline.
        create_table(self._conn)
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @staticmethod
    def _validate_level(level: Any, allow_any: bool = False) -> str:
        value = str(level or "write").strip().lower()
        if allow_any and value in ("*", "any", "all"):
            return "both"
        if value not in LEASE_LEVELS:
            raise LeaseError("lease level must be write or execute")
        return value

    def create_lease(self, *, tool: str = "*", session_id: str = "*", level: str = "write",
                     ttl_seconds: Any = 300, reason: str = "", created_by: str = "user",
                     now: float | None = None) -> dict[str, Any]:
        tool_value = str(tool or "*").strip()[:120] or "*"
        session_value = str(session_id or "*").strip()[:200] or "*"
        level_value = self._validate_level(level)
        if isinstance(ttl_seconds, bool):
            raise LeaseError("ttl_seconds must be a number")
        try:
            ttl = float(ttl_seconds)
        except (TypeError, ValueError, OverflowError):
            raise LeaseError("ttl_seconds must be a number") from None
        if not (1.0 <= ttl <= MAX_LEASE_TTL) or ttl != ttl:
            raise LeaseError(f"ttl_seconds must be between 1 and {int(MAX_LEASE_TTL)}")
        ts = float(now if now is not None else time.time())
        safe_reason = str(reason or "").strip()[:300]
        try:
            from kai_memory import redact_secrets
            safe_reason = redact_secrets(safe_reason)
        except Exception:
            pass
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO approval_leases(tool, session_id, level, reason, created_by,
                                               created_at, expires_at, revoked_at)
                   VALUES (?,?,?,?,?,?,?,NULL)""",
                (tool_value, session_value, level_value, safe_reason,
                 str(created_by or "user")[:100], ts, ts + ttl),
            )
            self._conn.commit()
            lid = int(cur.lastrowid)
        lease = self.get_lease(lid) or {}
        if lease:
            lease["active"] = lease.get("revoked_at") is None and float(lease.get("expires_at") or 0) > time.time()
        return lease

    def get_lease(self, lease_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM approval_leases WHERE id=?", (int(lease_id),)).fetchone()
            return dict(row) if row else None

    def list_leases(self, *, include_inactive: bool = False, now: float | None = None) -> list[dict[str, Any]]:
        ts = float(now if now is not None else time.time())
        with self._lock:
            if include_inactive:
                rows = self._conn.execute("SELECT * FROM approval_leases ORDER BY id DESC").fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM approval_leases WHERE revoked_at IS NULL AND expires_at > ? ORDER BY id DESC",
                    (ts,),
                ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["active"] = item.get("revoked_at") is None and float(item.get("expires_at") or 0) > ts
            out.append(item)
        return out

    def revoke_lease(self, lease_id: int, *, now: float | None = None) -> dict[str, Any] | None:
        ts = float(now if now is not None else time.time())
        with self._lock:
            row = self._conn.execute("SELECT * FROM approval_leases WHERE id=?", (int(lease_id),)).fetchone()
            if row is None:
                return None
            if row["revoked_at"] is None:
                self._conn.execute("UPDATE approval_leases SET revoked_at=? WHERE id=?", (ts, int(lease_id)))
                self._conn.commit()
        lease = self.get_lease(lease_id)
        if lease is not None:
            lease["active"] = lease.get("revoked_at") is None and float(lease.get("expires_at") or 0) > ts
        return lease

    def revoke_all(self, *, now: float | None = None, session_id: str | None = None) -> int:
        ts = float(now if now is not None else time.time())
        with self._lock:
            if session_id is not None:
                cur = self._conn.execute(
                    "UPDATE approval_leases SET revoked_at=? WHERE revoked_at IS NULL AND session_id=?",
                    (ts, str(session_id)),
                )
            else:
                cur = self._conn.execute(
                    "UPDATE approval_leases SET revoked_at=? WHERE revoked_at IS NULL", (ts,)
                )
            self._conn.commit()
            return int(cur.rowcount)

    def is_allowed(self, tool_name: str, session_id: str | None, level: str,
                   now: float | None = None) -> bool:
        """Return True only for non-dangerous write/execute levels matching an active lease."""
        lvl = str(level or "").strip().lower()
        if lvl not in LEASE_LEVELS:
            return False
        ts = float(now if now is not None else time.time())
        sid = str(session_id or "")
        with self._lock:
            rows = self._conn.execute(
                """SELECT tool, session_id, level FROM approval_leases
                   WHERE revoked_at IS NULL AND expires_at > ?""", (ts,)
            ).fetchall()
        for row in rows:
            if str(row["level"]) != lvl:
                continue
            lease_tool = str(row["tool"] or "*")
            if lease_tool not in ("*", str(tool_name or "")):
                continue
            lease_session = str(row["session_id"] or "*")
            if lease_session in ("*", "", sid) or (lease_session == "_any" and sid == ""):
                return True
        return False


__all__ = ["ApprovalLeaseStore", "LeaseError", "LEASE_LEVELS", "MAX_LEASE_TTL"]
