"""KAI long-term and short-term memory on SQLite + FTS5 (no extra dependencies)."""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from kai_core.types import Message

MEMORY_SCOPES = ("global", "project", "session")
REVIEW_DECISIONS = ("deferred", "admitted", "refused")
DEFAULT_PROPOSAL_REASON = "بانتظار المراجعة"


class MemoryValidationError(ValueError):
    """Invalid memory/review input (maps to HTTP 400)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class MemoryReviewNotFound(KeyError):
    """Unknown review id (maps to HTTP 404)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message

    def __str__(self) -> str:
        return self.message


class MemoryReviewConflict(RuntimeError):
    """Review is not in the deferred state (maps to HTTP 409)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def normalize_memory_scope(scope: Any) -> str:
    value = str(scope or "global").strip().lower()
    if value not in MEMORY_SCOPES:
        raise MemoryValidationError("scope must be one of: global, project, session")
    return value


SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{12,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{20,}"),
    re.compile(r"(?i)\b(?:password|passwd|pwd|secret|api[_ -]?key|access[_ -]?token|auth[_ -]?token|token)\s*[:=]\s*[\"']?[^\s\"']{8,}"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),
]

# Argument names whose values must never be persisted verbatim (tool-call arguments
# often carry auth headers, API keys or passwords copied from user requests).
_SENSITIVE_ARG_KEY = re.compile(
    r"(?i)(api[_\- ]?key|token|secret|password|passwd|pwd|authorization|cookie|credential|private[_\- ]?key)"
)


def contains_secret(text: str) -> bool:
    return any(p.search(text or "") for p in SECRET_PATTERNS)


def redact_secrets(text: str) -> str:
    out = text or ""
    for p in SECRET_PATTERNS:
        out = p.sub("[REDACTED]", out)
    return out


def _fts_query(q: str) -> str:
    terms = re.findall(r"\w+", q or "", flags=re.UNICODE)
    return " AND ".join(f'"{t}"' for t in terms)


def _like_pattern(term: str) -> str:
    """Escape LIKE wildcards so user input is matched literally."""
    escaped = (term or "").replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def redact_tool_arguments(value: Any, key: str | None = None) -> Any:
    """Deep-copy a JSON-like tool-call argument value with secrets masked.

    Sensitive keys are masked entirely (short secrets too) and every string is
    run through the generic secret patterns (Bearer tokens, sk-..., JWTs...).
    """
    if key is not None and _SENSITIVE_ARG_KEY.search(key):
        if value in (None, "", {}, []):
            return value
        if isinstance(value, dict):
            return {str(k): "[REDACTED]" for k in value}
        if isinstance(value, list):
            return ["[REDACTED]" for _ in value]
        return "[REDACTED]"
    if isinstance(value, dict):
        return {str(k): redact_tool_arguments(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_tool_arguments(v, None) for v in value]
    if isinstance(value, str):
        return redact_secrets(value)
    return value


class MemoryStore:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._migrate()

    # -- schema --------------------------------------------------------------
    def _migrate(self) -> None:
        from kai_core.migrations import Migration, apply_migrations

        def baseline(conn: sqlite3.Connection) -> None:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT 'New chat',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    source TEXT NOT NULL DEFAULT 'chat'
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL DEFAULT '',
                    tool_calls TEXT,
                    tool_call_id TEXT,
                    name TEXT,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL DEFAULT 'fact',
                    content TEXT NOT NULL,
                    tags TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    scope TEXT NOT NULL DEFAULT 'global',
                    reason TEXT NOT NULL DEFAULT '',
                    project_path TEXT NOT NULL DEFAULT '',
                    session_id TEXT NOT NULL DEFAULT '',
                    last_used_at REAL,
                    use_count INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS memory_reviews (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    candidate TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT 'fact',
                    tags TEXT NOT NULL DEFAULT '',
                    scope TEXT NOT NULL DEFAULT 'global',
                    project_path TEXT NOT NULL DEFAULT '',
                    session_id TEXT NOT NULL DEFAULT '',
                    decision TEXT NOT NULL DEFAULT 'deferred'
                        CHECK (decision IN ('deferred', 'admitted', 'refused')),
                    reason TEXT NOT NULL,
                    reviewer TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    decided_at REAL
                );
                CREATE INDEX IF NOT EXISTS idx_memory_reviews_decision ON memory_reviews(decision);
                CREATE INDEX IF NOT EXISTS idx_memory_reviews_scope ON memory_reviews(scope);
                CREATE TABLE IF NOT EXISTS summaries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS run_costs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL DEFAULT '',
                    session_id TEXT NOT NULL DEFAULT '',
                    provider TEXT NOT NULL DEFAULT '',
                    model TEXT NOT NULL DEFAULT '',
                    prompt_tokens INTEGER NOT NULL DEFAULT 0,
                    completion_tokens INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    cost_usd REAL,
                    cost_known INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_run_costs_session ON run_costs(session_id, id);
                CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(content, session_id UNINDEXED, role UNINDEXED, tokenize='unicode61');
                CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(content, kind UNINDEXED, tags UNINDEXED, tokenize='unicode61');
                CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
                    INSERT INTO messages_fts(rowid, content, session_id, role) VALUES (new.id, new.content, new.session_id, new.role);
                END;
                CREATE TRIGGER IF NOT EXISTS messages_ad AFTER DELETE ON messages BEGIN
                    DELETE FROM messages_fts WHERE rowid = old.id;
                END;
                CREATE TRIGGER IF NOT EXISTS messages_au AFTER UPDATE ON messages BEGIN
                    DELETE FROM messages_fts WHERE rowid = old.id;
                    INSERT INTO messages_fts(rowid, content, session_id, role) VALUES (new.id, new.content, new.session_id, new.role);
                END;
                CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
                    INSERT INTO memories_fts(rowid, content, kind, tags) VALUES (new.id, new.content, new.kind, new.tags);
                END;
                CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
                    DELETE FROM memories_fts WHERE rowid = old.id;
                END;
                CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
                    DELETE FROM memories_fts WHERE rowid = old.id;
                    INSERT INTO memories_fts(rowid, content, kind, tags) VALUES (new.id, new.content, new.kind, new.tags);
                END;
                """
            )

        def legacy_columns(conn: sqlite3.Connection) -> None:
            # migration for databases created before sessions.source existed
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)").fetchall()}
            if "source" not in cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN source TEXT NOT NULL DEFAULT 'chat'")
            # safe migration for v0.1 memories tables: add new columns only if absent
            memory_cols = {row["name"] for row in conn.execute("PRAGMA table_info(memories)").fetchall()}
            memory_additions = [
                ("scope", "TEXT NOT NULL DEFAULT 'global'"),
                ("reason", "TEXT NOT NULL DEFAULT ''"),
                ("project_path", "TEXT NOT NULL DEFAULT ''"),
                ("session_id", "TEXT NOT NULL DEFAULT ''"),
                ("last_used_at", "REAL"),
                ("use_count", "INTEGER NOT NULL DEFAULT 0"),
            ]
            for col_name, col_ddl in memory_additions:
                if col_name not in memory_cols:
                    conn.execute(f"ALTER TABLE memories ADD COLUMN {col_name} {col_ddl}")

        def evidence_table(conn: sqlite3.Connection) -> None:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS session_evidence (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    run_id TEXT NOT NULL DEFAULT '',
                    message_id INTEGER,
                    status TEXT NOT NULL DEFAULT 'answered',
                    entries TEXT NOT NULL DEFAULT '[]',
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_session_evidence_session
                    ON session_evidence(session_id, id);
                CREATE INDEX IF NOT EXISTS idx_session_evidence_message
                    ON session_evidence(message_id);
                """
            )

        def feature_tables(conn: sqlite3.Connection) -> None:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS context_checkpoints (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    message_count INTEGER NOT NULL DEFAULT 0,
                    through_message_id INTEGER,
                    tokens_before INTEGER NOT NULL DEFAULT 0,
                    tokens_after INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'compressed',
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_context_checkpoints_session
                    ON context_checkpoints(session_id, id);
                CREATE TABLE IF NOT EXISTS skill_drafts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    base_skill TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL DEFAULT 'new',
                    description TEXT NOT NULL DEFAULT '',
                    instructions TEXT NOT NULL DEFAULT '',
                    tags TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending','approved','refused')),
                    source_session_id TEXT NOT NULL DEFAULT '',
                    source_run_id TEXT NOT NULL DEFAULT '',
                    reason TEXT NOT NULL DEFAULT '',
                    reviewer TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    decided_at REAL
                );
                CREATE INDEX IF NOT EXISTS idx_skill_drafts_status ON skill_drafts(status);
                CREATE TABLE IF NOT EXISTS tool_usage (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL DEFAULT '',
                    tool TEXT NOT NULL,
                    ok INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_tool_usage_created ON tool_usage(created_at);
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
                CREATE TABLE IF NOT EXISTS learning_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL DEFAULT '',
                    updated_at REAL NOT NULL
                );
                """
            )
            # Extend existing summaries table safely for cross-session recall.
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(summaries)").fetchall()}
            for col, ddl in (
                ("title", "TEXT NOT NULL DEFAULT ''"),
                ("message_count", "INTEGER NOT NULL DEFAULT 0"),
                ("model", "TEXT NOT NULL DEFAULT ''"),
                ("provider", "TEXT NOT NULL DEFAULT ''"),
            ):
                if col not in cols:
                    conn.execute(f"ALTER TABLE summaries ADD COLUMN {col} {ddl}")
            conn.executescript(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS summaries_fts USING fts5(content, session_id UNINDEXED, tokenize='unicode61');
                CREATE TRIGGER IF NOT EXISTS summaries_ai AFTER INSERT ON summaries BEGIN
                    INSERT INTO summaries_fts(rowid, content, session_id) VALUES (new.id, new.content, new.session_id);
                END;
                CREATE TRIGGER IF NOT EXISTS summaries_ad AFTER DELETE ON summaries BEGIN
                    DELETE FROM summaries_fts WHERE rowid = old.id;
                END;
                CREATE TRIGGER IF NOT EXISTS summaries_au AFTER UPDATE ON summaries BEGIN
                    DELETE FROM summaries_fts WHERE rowid = old.id;
                    INSERT INTO summaries_fts(rowid, content, session_id) VALUES (new.id, new.content, new.session_id);
                END;
                """
            )
            # Safe one-time/rebuild population for pre-existing summaries rows.
            try:
                conn.execute(
                    "INSERT OR REPLACE INTO summaries_fts(rowid, content, session_id) "
                    "SELECT id, content, session_id FROM summaries"
                )
            except Exception:
                pass

        def receipt_preview_tables(conn: sqlite3.Connection) -> None:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS turn_receipts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    submission_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    run_id TEXT NOT NULL DEFAULT '',
                    attempt INTEGER NOT NULL DEFAULT 1,
                    status TEXT NOT NULL DEFAULT 'running',
                    user_text TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    effect_fence_json TEXT NOT NULL DEFAULT '{}',
                    tools_json TEXT NOT NULL DEFAULT '[]',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    finished_at REAL,
                    UNIQUE(submission_id, attempt)
                );
                CREATE INDEX IF NOT EXISTS idx_turn_receipts_session ON turn_receipts(session_id, id);
                CREATE TABLE IF NOT EXISTS session_previews (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    url TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL DEFAULT 'screenshot',
                    filename TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_session_previews_session ON session_previews(session_id, id);
                """
            )

        apply_migrations(
            self._conn,
            [
                Migration(1, "baseline_schema", baseline),
                Migration(2, "legacy_columns", legacy_columns),
                Migration(3, "session_evidence", evidence_table),
                Migration(4, "reliability_learning_tables", feature_tables),
                Migration(5, "turn_receipts_previews", receipt_preview_tables),
            ],
        )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- sessions ------------------------------------------------------------
    def ensure_session(self, session_id: str, title: str = "New chat", source: str = "chat") -> None:
        now = time.time()
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO sessions(id, title, created_at, updated_at, source) VALUES (?,?,?,?,?)",
                (session_id, title or "New chat", now, now, source or "chat"),
            )
            self._conn.commit()

    def set_title_if_empty(self, session_id: str, title: str) -> None:
        with self._lock:
            row = self._conn.execute("SELECT title FROM sessions WHERE id=?", (session_id,)).fetchone()
            if row and (not row["title"] or row["title"] in ("New chat", "محادثة جديدة")):
                self._conn.execute("UPDATE sessions SET title=? WHERE id=?", (title[:80], session_id))
                self._conn.commit()

    def rename_session(self, session_id: str, title: str) -> None:
        with self._lock:
            self._conn.execute("UPDATE sessions SET title=?, updated_at=? WHERE id=?", (title[:120], time.time(), session_id))
            self._conn.commit()

    def list_sessions(self, *, include_subagents: bool = False) -> list[dict[str, Any]]:
        where = "" if include_subagents else "WHERE s.source != 'subagent' "
        with self._lock:
            rows = self._conn.execute(
                f"""SELECT s.id, s.title, s.source, s.created_at, s.updated_at,
                          (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id) AS message_count,
                          (SELECT content FROM messages m WHERE m.session_id = s.id ORDER BY m.id DESC LIMIT 1) AS preview
                   FROM sessions s {where}ORDER BY s.updated_at DESC"""
            ).fetchall()
            return [dict(r) for r in rows]

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
            return dict(row) if row else None

    def delete_session(self, session_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM sessions WHERE id=?", (session_id,))
            self._conn.execute("DELETE FROM summaries WHERE session_id=?", (session_id,))
            self._conn.execute("DELETE FROM session_evidence WHERE session_id=?", (session_id,))
            self._conn.execute("DELETE FROM context_checkpoints WHERE session_id=?", (session_id,))
            self._conn.execute("DELETE FROM summaries WHERE session_id=?", (session_id,))
            self._conn.execute("DELETE FROM turn_receipts WHERE session_id=?", (session_id,))
            self._conn.execute("DELETE FROM session_previews WHERE session_id=?", (session_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def export_session(self, session_id: str, fmt: str = "markdown", *,
                       format: str | None = None) -> dict[str, Any] | str | None:
        from .export import export_session_for_store
        return export_session_for_store(self, session_id, fmt, format=format)

    def import_session(self, payload: Any, *, source: str = "import") -> dict[str, Any]:
        from .export import import_session_for_store
        return import_session_for_store(self, payload, source=source)

    # -- messages ------------------------------------------------------------
    @staticmethod
    def _redacted_tool_calls(message: Message) -> str | None:
        if not message.tool_calls:
            return None
        calls = []
        for tc in message.tool_calls:
            args = redact_tool_arguments(tc.arguments if isinstance(tc.arguments, dict) else {})
            calls.append({"id": redact_secrets(str(tc.id or "")), "name": tc.name, "arguments": args})
        return json.dumps(calls, ensure_ascii=False)

    def add_message(self, session_id: str, message: Message) -> int:
        now = time.time()
        content = redact_secrets(message.content or "")
        with self._lock:
            self.ensure_session(session_id)
            cur = self._conn.execute(
                "INSERT INTO messages(session_id, role, content, tool_calls, tool_call_id, name, created_at) VALUES (?,?,?,?,?,?,?)",
                (
                    session_id, message.role, content,
                    self._redacted_tool_calls(message),
                    message.tool_call_id, message.name, now,
                ),
            )
            self._conn.execute("UPDATE sessions SET updated_at=? WHERE id=?", (now, session_id))
            self._conn.commit()
            return int(cur.lastrowid)

    def get_messages_with_ids(self, session_id: str, limit: int | None = None) -> list[tuple[int, Message]]:
        with self._lock:
            if limit:
                rows = self._conn.execute(
                    "SELECT * FROM (SELECT * FROM messages WHERE session_id=? ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
                    (session_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM messages WHERE session_id=? ORDER BY id ASC", (session_id,)).fetchall()
        return [(int(r["id"]), Message.from_dict(dict(r))) for r in rows]

    def get_messages(self, session_id: str, limit: int | None = None) -> list[Message]:
        return [msg for _, msg in self.get_messages_with_ids(session_id, limit)]

    # -- evidence persistence ------------------------------------------------
    @staticmethod
    def _sanitize_evidence_entries(entries: Any) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if not isinstance(entries, (list, tuple)):
            return out
        for item in entries[:200]:
            if not isinstance(item, dict):
                continue
            try:
                ts = float(item.get("ts") or 0.0)
            except (TypeError, ValueError, OverflowError):
                ts = 0.0
            out.append({
                "kind": str(item.get("kind") or "")[:40],
                "source": redact_secrets(str(item.get("source") or ""))[:200],
                "ok": bool(item.get("ok")),
                "detail": redact_secrets(str(item.get("detail") or ""))[:400],
                "ts": ts,
            })
        return out

    def record_session_evidence(self, *, session_id: str, status: str, entries: Any,
                                run_id: str = "", message_id: int | None = None,
                                created_at: float | None = None) -> int | None:
        """Persist one run's evidence (redacted) linked to the session/message."""
        sid = str(session_id or "")
        if not sid:
            return None
        safe_entries = self._sanitize_evidence_entries(entries)
        safe_status = str(status or "answered").strip()[:32] or "answered"
        message_value: int | None = None
        if message_id is not None:
            try:
                message_value = int(message_id)
            except (TypeError, ValueError, OverflowError):
                message_value = None
        now = float(created_at if created_at is not None else time.time())
        with self._lock:
            if self._conn.execute("SELECT 1 FROM sessions WHERE id=?", (sid,)).fetchone() is None:
                return None
            cur = self._conn.execute(
                """INSERT INTO session_evidence(session_id, run_id, message_id, status, entries, created_at)
                   VALUES (?,?,?,?,?,?)""",
                (sid, str(run_id or "")[:64], message_value, safe_status,
                 json.dumps(safe_entries, ensure_ascii=False), now),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_session_evidence(self, session_id: str, limit: int | None = None) -> list[dict[str, Any]]:
        sid = str(session_id or "")
        with self._lock:
            if limit:
                rows = self._conn.execute(
                    "SELECT * FROM (SELECT * FROM session_evidence WHERE session_id=? ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
                    (sid, max(1, int(limit))),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM session_evidence WHERE session_id=? ORDER BY id ASC", (sid,)
                ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            try:
                entries = json.loads(row["entries"] or "[]")
                if not isinstance(entries, list):
                    entries = []
            except Exception:
                entries = []
            out.append({
                "id": int(row["id"]),
                "session_id": str(row["session_id"]),
                "run_id": str(row["run_id"] or ""),
                "message_id": row["message_id"],
                "status": str(row["status"] or "answered"),
                "evidence_status": str(row["status"] or "answered"),
                "entries": entries,
                "evidence": entries,
                "created_at": float(row["created_at"] or 0.0),
            })
        return out

    def latest_session_evidence(self, session_id: str) -> dict[str, Any] | None:
        runs = self.list_session_evidence(session_id)
        return runs[-1] if runs else None

    get_session_evidence = list_session_evidence

    def delete_message(self, message_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM messages WHERE id=?", (message_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def search_messages(self, query: str, limit: int = 20, session_id: str | None = None,
                        *, include_subagents: bool = False) -> list[dict[str, Any]]:
        q = _fts_query(query)
        if not q:
            return []
        hidden = "" if include_subagents else " AND (s.source IS NULL OR s.source != 'subagent')"
        with self._lock:
            try:
                sql = """SELECT m.id, m.session_id, m.role, m.content, m.created_at, s.title AS session_title
                         FROM messages_fts f JOIN messages m ON m.id = f.rowid
                         LEFT JOIN sessions s ON s.id = m.session_id
                         WHERE messages_fts MATCH ?"""
                params: list[Any] = [q]
                if session_id:
                    sql += " AND m.session_id = ?"
                    params.append(session_id)
                sql += hidden + " ORDER BY rank LIMIT ?"
                params.append(limit)
                rows = self._conn.execute(sql, params).fetchall()
            except sqlite3.OperationalError:
                rows = []
            if not rows:
                sql = "SELECT m.id, m.session_id, m.role, m.content, m.created_at, s.title AS session_title FROM messages m LEFT JOIN sessions s ON s.id=m.session_id WHERE m.content LIKE ? ESCAPE '\\'"
                params = [_like_pattern(query)]
                if session_id:
                    sql += " AND m.session_id = ?"
                    params.append(session_id)
                sql += hidden + " ORDER BY m.id DESC LIMIT ?"
                params.append(limit)
                rows = self._conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    # -- memories ------------------------------------------------------------
    @staticmethod
    def _clean_memory_content(content: Any) -> str:
        text = str(content or "").strip()
        if not text:
            raise MemoryValidationError("memory content is empty")
        if contains_secret(text):
            raise MemoryValidationError("refusing to store a secret (API key, token or password) in memory")
        return text

    @staticmethod
    def _clean_reason(reason: Any, *, required: bool = False, default: str = "") -> str:
        text = str(reason or "").strip()
        if not text:
            if required:
                raise MemoryValidationError("reason is required")
            return default
        if contains_secret(text):
            raise MemoryValidationError("refusing to store a secret in a memory reason")
        return text

    def add_memory(self, content: str, kind: str = "fact", tags: str = "",
                   scope: str = "global", reason: str = "", project_path: str = "",
                   session_id: str = "") -> int:
        text = self._clean_memory_content(content)
        scope_value = normalize_memory_scope(scope)
        reason_value = self._clean_reason(reason)
        project_value = str(project_path or "").strip()
        session_value = str(session_id or "").strip()
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO memories(kind, content, tags, created_at, updated_at,
                                        scope, reason, project_path, session_id, last_used_at, use_count)
                   VALUES (?,?,?,?,?,?,?,?,?,?,0)""",
                (kind or "fact", text, tags or "", now, now, scope_value, reason_value,
                 project_value, session_value, None),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_memories(self, kind: str | None = None, scope: str | None = None) -> list[dict[str, Any]]:
        where: list[str] = []
        params: list[Any] = []
        if kind:
            where.append("kind=?")
            params.append(kind)
        if scope is not None and str(scope).strip():
            where.append("scope=?")
            params.append(normalize_memory_scope(scope))
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM memories{clause} ORDER BY updated_at DESC, id DESC", params
            ).fetchall()
            return [dict(r) for r in rows]

    def memory_summary(self) -> dict[str, Any]:
        """Read-only aggregate of active memories, review states and usage."""
        with self._lock:
            total_active = int(self._conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0])
            pending_reviews = int(self._conn.execute(
                "SELECT COUNT(*) FROM memory_reviews WHERE decision='deferred'"
            ).fetchone()[0])
            refused_reviews = int(self._conn.execute(
                "SELECT COUNT(*) FROM memory_reviews WHERE decision='refused'"
            ).fetchone()[0])
            kind_rows = self._conn.execute(
                "SELECT kind, COUNT(*) AS n FROM memories GROUP BY kind"
            ).fetchall()
            scope_rows = self._conn.execute(
                "SELECT scope, COUNT(*) AS n FROM memories GROUP BY scope"
            ).fetchall()
            most_used = self._conn.execute(
                """SELECT id, content, kind, scope, use_count FROM memories
                   WHERE COALESCE(use_count, 0) > 0
                   ORDER BY use_count DESC, COALESCE(last_used_at, 0) DESC, id DESC LIMIT 5"""
            ).fetchall()
            recently_used = self._conn.execute(
                """SELECT id, content, kind, scope, last_used_at FROM memories
                   WHERE last_used_at IS NOT NULL
                   ORDER BY last_used_at DESC, id DESC LIMIT 5"""
            ).fetchall()
            unused_count = int(self._conn.execute(
                "SELECT COUNT(*) FROM memories WHERE COALESCE(use_count, 0) = 0"
            ).fetchone()[0])
        by_kind: dict[str, int] = {}
        for row in kind_rows:
            kind = str(row["kind"] or "fact")
            by_kind[kind] = by_kind.get(kind, 0) + int(row["n"])
        by_scope: dict[str, int] = {"global": 0, "project": 0, "session": 0}
        for row in scope_rows:
            scope = str(row["scope"] or "global")
            by_scope[scope] = by_scope.get(scope, 0) + int(row["n"])
        return {
            "total_active": total_active,
            "pending_reviews": pending_reviews,
            "refused_reviews": refused_reviews,
            "by_kind": by_kind,
            "by_scope": by_scope,
            "most_used": [
                {"id": int(r["id"]), "content": r["content"], "kind": r["kind"],
                 "scope": r["scope"], "use_count": int(r["use_count"] or 0)}
                for r in most_used
            ],
            "recently_used": [
                {"id": int(r["id"]), "content": r["content"], "kind": r["kind"],
                 "scope": r["scope"], "last_used_at": r["last_used_at"]}
                for r in recently_used
            ],
            "unused_count": unused_count,
        }

    def get_memory(self, memory_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
            return dict(row) if row else None

    def update_memory(self, memory_id: int, *, content: str | None = None, kind: str | None = None,
                      tags: str | None = None) -> dict[str, Any] | None:
        existing = self.get_memory(memory_id)
        if not existing:
            return None
        new_content = existing["content"] if content is None else content.strip()
        if content is not None and not new_content:
            raise MemoryValidationError("memory content is empty")
        if content is not None and contains_secret(new_content):
            raise MemoryValidationError("refusing to store a secret (API key, token or password) in memory")
        new_kind = existing["kind"] if kind is None else kind
        new_tags = existing["tags"] if tags is None else tags
        with self._lock:
            self._conn.execute(
                "UPDATE memories SET content=?, kind=?, tags=?, updated_at=? WHERE id=?",
                (new_content, new_kind, new_tags, time.time(), memory_id),
            )
            self._conn.commit()
        return self.get_memory(memory_id)

    def delete_memory(self, memory_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memories WHERE id=?", (memory_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def search_memories(self, query: str, limit: int = 5, kind: str | None = None,
                        scope: str | None = None) -> list[dict[str, Any]]:
        q = _fts_query(query)
        scope_value = normalize_memory_scope(scope) if scope is not None and str(scope).strip() else None
        if not q:
            return []
        terms = re.findall(r"\w+", query or "", flags=re.UNICODE)
        with self._lock:
            rows: list[sqlite3.Row] = []
            try:
                sql = """SELECT m.* FROM memories_fts f JOIN memories m ON m.id = f.rowid WHERE memories_fts MATCH ?"""
                params: list[Any] = [q]
                if kind:
                    sql += " AND m.kind = ?"
                    params.append(kind)
                if scope_value is not None:
                    sql += " AND m.scope = ?"
                    params.append(scope_value)
                sql += " ORDER BY rank LIMIT ?"
                params.append(limit)
                rows = self._conn.execute(sql, params).fetchall()
                if not rows and len(terms) > 1:
                    # fall back to OR so natural-language questions still recall relevant memories
                    or_q = " OR ".join(f'"{t}"' for t in terms)
                    rows = self._conn.execute(sql, [or_q] + params[1:]).fetchall()
            except sqlite3.OperationalError:
                rows = []
            if not rows:
                terms = [t for t in re.findall(r"\w+", query or "", flags=re.UNICODE)]
                if terms:
                    where = " AND ".join("content LIKE ? ESCAPE '\\'" for _ in terms)
                    params = [_like_pattern(t) for t in terms]
                    sql = f"SELECT * FROM memories WHERE {where}"
                    if kind:
                        sql += " AND kind=?"
                        params.append(kind)
                    if scope_value is not None:
                        sql += " AND scope=?"
                        params.append(scope_value)
                    sql += " ORDER BY updated_at DESC LIMIT ?"
                    params.append(limit)
                    rows = self._conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def touch_memories_used(self, memory_ids: list[int], used_at: float | None = None) -> int:
        ids = [int(x) for x in memory_ids if isinstance(x, int) or str(x).isdigit()]
        if not ids:
            return 0
        ts = float(used_at if used_at is not None else time.time())
        placeholders = ",".join("?" for _ in ids)
        with self._lock:
            cur = self._conn.execute(
                f"UPDATE memories SET last_used_at=?, use_count=COALESCE(use_count, 0)+1 WHERE id IN ({placeholders})",
                [ts, *ids],
            )
            self._conn.commit()
            return int(cur.rowcount)

    # -- priced cost telemetry ----------------------------------------------
    def record_run_cost(self, *, run_id: str = "", session_id: str = "", provider: str = "",
                        model: str = "", prompt_tokens: Any = 0, completion_tokens: Any = 0,
                        total_tokens: Any = 0, cost_usd: Any = None,
                        cost_known: bool = False) -> int:
        def to_int(value: Any) -> int:
            if isinstance(value, bool):
                return 0
            try:
                return max(0, int(value))
            except (TypeError, ValueError, OverflowError):
                return 0

        known = bool(cost_known)
        amount: float | None = None
        if known and not isinstance(cost_usd, bool) and isinstance(cost_usd, (int, float)):
            candidate = float(cost_usd)
            import math
            if math.isfinite(candidate) and candidate >= 0:
                amount = candidate
            else:
                known = False
        elif known:
            known = False
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO run_costs(run_id, session_id, provider, model, prompt_tokens,
                                         completion_tokens, total_tokens, cost_usd, cost_known, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (str(run_id or "")[:128], str(session_id or "")[:200], str(provider or "")[:200],
                 str(model or "")[:200], to_int(prompt_tokens), to_int(completion_tokens),
                 to_int(total_tokens), amount, 1 if known else 0, time.time()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def cost_summary(self, session_id: str | None = None) -> dict[str, Any]:
        """Aggregate recorded run costs; read-only and never invents prices."""
        where = ""
        params: list[Any] = []
        if session_id is not None and str(session_id).strip():
            where = " WHERE session_id=?"
            params.append(str(session_id).strip())
        with self._lock:
            rows = self._conn.execute(
                f"SELECT cost_usd, cost_known FROM run_costs{where}", params
            ).fetchall()
        import math
        total = 0.0
        known_runs = 0
        unknown_runs = 0
        for row in rows:
            known = bool(row["cost_known"])
            value = row["cost_usd"]
            if known and isinstance(value, (int, float)) and not isinstance(value, bool):
                amount = float(value)
                if math.isfinite(amount) and amount >= 0:
                    known_runs += 1
                    total += amount
                    continue
            unknown_runs += 1
        return {
            "total_known_usd": round(total, 10),
            "known_runs": known_runs,
            "unknown_runs": unknown_runs,
            "currency": "USD",
        }

    # -- memory proposals & reviews -----------------------------------------
    @staticmethod
    def _row_to_review(row: sqlite3.Row | None) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    def get_review(self, review_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM memory_reviews WHERE id=?", (int(review_id),)).fetchone()
            return self._row_to_review(row)

    def propose_memory(self, content: str, kind: str = "fact", tags: str = "", scope: str = "global",
                       reason: str | None = None, project_path: str = "", session_id: str = "") -> dict[str, Any]:
        text = self._clean_memory_content(content)
        scope_value = normalize_memory_scope(scope)
        reason_value = self._clean_reason(reason, default=DEFAULT_PROPOSAL_REASON)
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO memory_reviews(candidate, kind, tags, scope, project_path, session_id,
                                              decision, reason, reviewer, created_at, decided_at)
                   VALUES (?,?,?,?,?,?,'deferred',?,?,?,NULL)""",
                (text, kind or "fact", tags or "", scope_value, str(project_path or "").strip(),
                 str(session_id or "").strip(), reason_value, "", now),
            )
            self._conn.commit()
            review_id = int(cur.lastrowid)
        return self.get_review(review_id) or {"id": review_id}

    def admit_review(self, review_id: int, reason: str, reviewer: str = "user") -> tuple[dict[str, Any], dict[str, Any]]:
        reason_value = self._clean_reason(reason, required=True)
        reviewer_value = str(reviewer or "user").strip() or "user"
        with self._lock:
            row = self._conn.execute("SELECT * FROM memory_reviews WHERE id=?", (int(review_id),)).fetchone()
            if row is None:
                raise MemoryReviewNotFound(f"memory review '{review_id}' not found")
            if str(row["decision"]) != "deferred":
                raise MemoryReviewConflict(f"memory review '{review_id}' is already {row['decision']}")
            candidate = self._clean_memory_content(row["candidate"])
            now = time.time()
            try:
                cur = self._conn.execute(
                    """INSERT INTO memories(kind, content, tags, created_at, updated_at,
                                            scope, reason, project_path, session_id, last_used_at, use_count)
                       VALUES (?,?,?,?,?,?,?,?,?,?,0)""",
                    (str(row["kind"] or "fact"), candidate, str(row["tags"] or ""), now, now,
                     str(row["scope"] or "global"), reason_value,
                     str(row["project_path"] or ""), str(row["session_id"] or ""), None),
                )
                memory_id = int(cur.lastrowid)
                updated = self._conn.execute(
                    """UPDATE memory_reviews SET decision='admitted', reason=?, reviewer=?, decided_at=?
                       WHERE id=? AND decision='deferred'""",
                    (reason_value, reviewer_value, now, int(review_id)),
                )
                if updated.rowcount != 1:
                    raise MemoryReviewConflict(f"memory review '{review_id}' is no longer deferred")
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
            review = self._row_to_review(
                self._conn.execute("SELECT * FROM memory_reviews WHERE id=?", (int(review_id),)).fetchone()
            )
            memory = self.get_memory(memory_id)
        return review or {}, memory or {}

    def refuse_review(self, review_id: int, reason: str, reviewer: str = "user") -> dict[str, Any]:
        reason_value = self._clean_reason(reason, required=True)
        reviewer_value = str(reviewer or "user").strip() or "user"
        with self._lock:
            row = self._conn.execute("SELECT * FROM memory_reviews WHERE id=?", (int(review_id),)).fetchone()
            if row is None:
                raise MemoryReviewNotFound(f"memory review '{review_id}' not found")
            if str(row["decision"]) != "deferred":
                raise MemoryReviewConflict(f"memory review '{review_id}' is already {row['decision']}")
            now = time.time()
            self._conn.execute(
                """UPDATE memory_reviews SET decision='refused', reason=?, reviewer=?, decided_at=?
                   WHERE id=? AND decision='deferred'""",
                (reason_value, reviewer_value, now, int(review_id)),
            )
            self._conn.commit()
            review = self._row_to_review(
                self._conn.execute("SELECT * FROM memory_reviews WHERE id=?", (int(review_id),)).fetchone()
            )
        return review or {}

    def list_reviews(self, decision: str | None = None, scope: str | None = None) -> list[dict[str, Any]]:
        where: list[str] = []
        params: list[Any] = []
        if decision is not None and str(decision).strip():
            dec = str(decision).strip().lower()
            if dec not in REVIEW_DECISIONS:
                raise MemoryValidationError("decision must be one of: deferred, admitted, refused")
            where.append("decision=?")
            params.append(dec)
        if scope is not None and str(scope).strip():
            where.append("scope=?")
            params.append(normalize_memory_scope(scope))
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM memory_reviews{clause} ORDER BY created_at DESC, id DESC", params
            ).fetchall()
            return [dict(r) for r in rows]

    def build_recall_pack(self, query: str, *, token_budget: int = 600, session_id: str | None = None,
                          workspace: str | None = None, task_class: str | None = None, limit: int = 5,
                          scope: str | None = None, record_usage: bool = True) -> dict[str, Any]:
        from .recall import build_recall_pack_for_store
        return build_recall_pack_for_store(
            self, query, token_budget=token_budget, session_id=session_id, workspace=workspace,
            task_class=task_class, limit=limit, scope=scope, record_usage=record_usage,
        )

    # -- summaries -----------------------------------------------------------
    def add_summary(self, session_id: str, content: str) -> int:
        return self.add_session_summary(session_id, content)

    def add_session_summary(self, session_id: str, content: str, *, title: str = "",
                            message_count: int = 0, model: str = "", provider: str = "") -> int:
        raw_text = str(content or "").strip()
        if contains_secret(raw_text):
            raise MemoryValidationError("refusing to store a secret in a session summary")
        text = redact_secrets(raw_text)[:6000]
        if not text:
            raise ValueError("summary content is empty")
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO summaries(session_id, content, created_at, title, message_count, model, provider)
                   VALUES (?,?,?,?,?,?,?)""",
                (str(session_id or ""), text, time.time(), str(title or "")[:200],
                 max(0, int(message_count or 0)), str(model or "")[:200], str(provider or "")[:100]),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_summaries(self, session_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if session_id:
                rows = self._conn.execute(
                    "SELECT * FROM summaries WHERE session_id=? ORDER BY id DESC", (session_id,)
                ).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM summaries ORDER BY id DESC").fetchall()
            return [dict(r) for r in rows]

    def list_session_summaries(self, session_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.list_summaries(session_id)
        return rows[:max(1, min(200, int(limit or 50)))]

    def search_summaries(self, query: str, limit: int = 5, *,
                         exclude_session_id: str | None = None) -> list[dict[str, Any]]:
        q = _fts_query(query)
        terms = re.findall(r"\w+", query or "", flags=re.UNICODE)
        if not q:
            return []
        limit = max(1, min(50, int(limit or 5)))
        with self._lock:
            rows: list[sqlite3.Row] = []
            try:
                sql = ("SELECT s.*, s.title AS summary_title, COALESCE(s.title, '') AS title "
                       "FROM summaries_fts f JOIN summaries s ON s.id = f.rowid "
                       "WHERE summaries_fts MATCH ?")
                params: list[Any] = [q]
                if exclude_session_id:
                    sql += " AND s.session_id != ?"
                    params.append(str(exclude_session_id))
                sql += " ORDER BY rank LIMIT ?"
                params.append(limit * 2)
                rows = self._conn.execute(sql, params).fetchall()
                if not rows and len(terms) > 1:
                    or_q = " OR ".join(f'"{t}"' for t in terms)
                    rows = self._conn.execute(sql, [or_q] + params[1:]).fetchall()
            except sqlite3.OperationalError:
                rows = []
            if not rows and terms:
                where = " AND ".join("s.content LIKE ? ESCAPE '\\'" for _ in terms)
                params = [_like_pattern(t) for t in terms]
                sql = f"SELECT s.* FROM summaries s WHERE {where}"
                if exclude_session_id:
                    sql += " AND s.session_id != ?"
                    params.append(str(exclude_session_id))
                sql += " ORDER BY s.created_at DESC, s.id DESC LIMIT ?"
                params.append(limit * 2)
                rows = self._conn.execute(sql, params).fetchall()
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row in rows:
            item = dict(row)
            sid = str(item.get("session_id") or "")
            if exclude_session_id and sid == exclude_session_id:
                continue
            key = re.sub(r"\s+", " ", str(item.get("content") or "").strip()).casefold()
            if key in seen:
                continue
            seen.add(key)
            out.append(item)
            if len(out) >= limit:
                break
        return out

    def delete_summary(self, summary_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM summaries WHERE id=?", (summary_id,))
            self._conn.commit()
            return cur.rowcount > 0

    # -- context compression checkpoints ------------------------------------
    def save_context_checkpoint(self, session_id: str, summary: str, *,
                                message_count: int = 0,
                                through_message_id: int | None = None,
                                tokens_before: int = 0, tokens_after: int = 0,
                                status: str = "compressed") -> int:
        text = redact_secrets(str(summary or "").strip())[:4000]
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO context_checkpoints(session_id, summary, message_count,
                                                   through_message_id, tokens_before, tokens_after,
                                                   status, created_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (str(session_id or ""), text, max(0, int(message_count or 0)),
                 through_message_id, max(0, int(tokens_before or 0)),
                 max(0, int(tokens_after or 0)), str(status or "compressed")[:32], time.time()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def latest_context_checkpoint(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM context_checkpoints WHERE session_id=? ORDER BY id DESC LIMIT 1",
                (str(session_id or ""),),
            ).fetchone()
            return dict(row) if row else None

    def list_context_checkpoints(self, session_id: str, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM context_checkpoints WHERE session_id=? ORDER BY id DESC LIMIT ?",
                (str(session_id or ""), max(1, min(100, int(limit or 20)))),
            ).fetchall()
            return [dict(r) for r in rows]

    # -- learning loop: skill drafts & nudges --------------------------------
    def propose_skill_draft(self, name: str, *, base_skill: str = "", kind: str = "new",
                            description: str = "", instructions: str = "", tags: str = "",
                            source_session_id: str = "", source_run_id: str = "",
                            reason: str = "") -> dict[str, Any]:
        clean_name = str(name or "").strip()[:80]
        if not clean_name:
            raise MemoryValidationError("skill draft name is required")
        clean_kind = str(kind or "new").strip().lower()
        if clean_kind not in ("new", "improvement"):
            raise MemoryValidationError("skill draft kind must be new or improvement")
        clean_desc = redact_secrets(str(description or "").strip())[:500]
        clean_instr = redact_secrets(str(instructions or "").strip())[:20000]
        clean_reason = self._clean_reason(reason, default="")
        now = time.time()
        with self._lock:
            # Avoid duplicate pending drafts for the same base skill/session.
            existing = self._conn.execute(
                """SELECT * FROM skill_drafts WHERE status='pending' AND name=? AND base_skill=?
                   AND source_session_id=? ORDER BY id DESC LIMIT 1""",
                (clean_name, str(base_skill or "")[:80], str(source_session_id or "")[:200]),
            ).fetchone()
            if existing is not None:
                return dict(existing)
            cur = self._conn.execute(
                """INSERT INTO skill_drafts(name, base_skill, kind, description, instructions, tags,
                                             status, source_session_id, source_run_id, reason, reviewer,
                                             created_at, decided_at)
                   VALUES (?,?,?,?,?,?,'pending',?,?,?,'',?,NULL)""",
                (clean_name, str(base_skill or "")[:80], clean_kind, clean_desc, clean_instr,
                 str(tags or "")[:200], str(source_session_id or "")[:200],
                 str(source_run_id or "")[:100], clean_reason, now),
            )
            self._conn.commit()
            did = int(cur.lastrowid)
        return self.get_skill_draft(did) or {}

    def get_skill_draft(self, draft_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM skill_drafts WHERE id=?", (int(draft_id),)).fetchone()
            return dict(row) if row else None

    def list_skill_drafts(self, status: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if status is not None and str(status).strip():
                dec = str(status).strip().lower()
                if dec not in ("pending", "approved", "refused"):
                    raise MemoryValidationError("status must be pending, approved or refused")
                rows = self._conn.execute(
                    "SELECT * FROM skill_drafts WHERE status=? ORDER BY id DESC", (dec,)
                ).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM skill_drafts ORDER BY id DESC").fetchall()
            return [dict(r) for r in rows]

    def decide_skill_draft(self, draft_id: int, decision: str, *, reviewer: str = "user",
                           reason: str = "") -> dict[str, Any] | None:
        dec = str(decision or "").strip().lower()
        if dec not in ("approved", "refused"):
            raise MemoryValidationError("decision must be approved or refused")
        with self._lock:
            row = self._conn.execute("SELECT * FROM skill_drafts WHERE id=?", (int(draft_id),)).fetchone()
            if row is None:
                return None
            if str(row["status"]) != "pending":
                raise MemoryReviewConflict(f"skill draft '{draft_id}' is already {row['status']}")
            note = redact_secrets(str(reason or "").strip())[:500] or str(row["reason"] or "")
            self._conn.execute(
                "UPDATE skill_drafts SET status=?, reviewer=?, reason=?, decided_at=? WHERE id=?",
                (dec, str(reviewer or "user")[:100], note, time.time(), int(draft_id)),
            )
            self._conn.commit()
        return self.get_skill_draft(draft_id)

    # -- learning state / nudges --------------------------------------------
    def get_learning_state(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute("SELECT value FROM learning_state WHERE key=?", (str(key),)).fetchone()
            return str(row["value"]) if row else default

    def set_learning_state(self, key: str, value: Any) -> None:
        with self._lock:
            self._conn.execute(
                """INSERT INTO learning_state(key, value, updated_at) VALUES (?,?,?)
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at""",
                (str(key), str(value), time.time()),
            )
            self._conn.commit()

    # -- tool usage analytics ------------------------------------------------
    def record_tool_call(self, session_id: str, tool: str, ok: bool = True,
                         created_at: float | None = None) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO tool_usage(session_id, tool, ok, created_at) VALUES (?,?,?,?)",
                (str(session_id or "")[:200], str(tool or "unknown")[:120], 1 if ok else 0,
                 float(created_at if created_at is not None else time.time())),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def tool_usage_summary(self, *, since: float | None = None) -> list[dict[str, Any]]:
        where = " WHERE created_at >= ?" if since is not None else ""
        params = [float(since)] if since is not None else []
        with self._lock:
            rows = self._conn.execute(
                f"SELECT tool, COUNT(*) AS calls FROM tool_usage{where} GROUP BY tool ORDER BY calls DESC, tool ASC",
                params,
            ).fetchall()
        out = [{"tool": str(r["tool"]), "calls": int(r["calls"])} for r in rows]
        if out:
            return out
        # Fallback for older databases: derive tool sources from persisted evidence.
        try:
            with self._lock:
                ev_where = " WHERE created_at >= ?" if since is not None else ""
                ev_rows = self._conn.execute(
                    f"SELECT entries FROM session_evidence{ev_where}", params
                ).fetchall()
            counts: dict[str, int] = {}
            for row in ev_rows:
                try:
                    entries = json.loads(row["entries"] or "[]")
                except Exception:
                    entries = []
                for entry in entries if isinstance(entries, list) else []:
                    if not isinstance(entry, dict):
                        continue
                    if str(entry.get("kind") or "") not in ("tool_result", "command_exit", "test_summary"):
                        continue
                    source = str(entry.get("source") or "").strip()
                    if source:
                        counts[source] = counts.get(source, 0) + 1
            return [{"tool": k, "calls": v} for k, v in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]
        except Exception:
            return []



    # -- turn receipts (retry receipts + effect fence) ------------------------
    _RECEIPT_SECRET_KEY = re.compile(r"(?i)(api[_-]?key|token|secret|password|passwd|cookie|credential|authorization)")

    @classmethod
    def _clean_receipt_value(cls, value: Any, depth: int = 0) -> Any:
        if depth > 4:
            return "[truncated]"
        if isinstance(value, str):
            return redact_secrets(value)[:4000]
        if isinstance(value, (int, float, bool)) or value is None:
            return value
        if isinstance(value, dict):
            out: dict[str, Any] = {}
            for k, v in list(value.items())[:80]:
                key = str(k)[:100]
                if cls._RECEIPT_SECRET_KEY.search(key):
                    out[key] = "[REDACTED]"
                else:
                    out[key] = cls._clean_receipt_value(v, depth + 1)
            return out
        if isinstance(value, (list, tuple)):
            return [cls._clean_receipt_value(v, depth + 1) for v in list(value)[:80]]
        return redact_secrets(str(value))[:1000]

    @classmethod
    def _sanitize_receipt_fence(cls, raw: Any) -> str:
        data = raw
        if isinstance(raw, str):
            try:
                data = json.loads(raw or "{}")
            except Exception:
                data = {}
        out: dict[str, Any] = {}
        if isinstance(data, dict):
            items = list(data.items())[:200]
        elif isinstance(data, list):
            items = [(str((x or {}).get("call_id") or i), x) for i, x in enumerate(data[:200]) if isinstance(x, dict)]
        else:
            items = []
        for key, value in items:
            if not isinstance(value, dict):
                continue
            out[str(key)[:160]] = {
                "name": str(value.get("name") or "")[:120],
                "ok": bool(value.get("ok", False)),
                "output": redact_secrets(str(value.get("output") or ""))[:4000],
                "error": redact_secrets(str(value.get("error") or ""))[:1000],
                "metadata": cls._clean_receipt_value(value.get("metadata") or {}),
            }
        return json.dumps(out, ensure_ascii=False)

    @classmethod
    def _sanitize_receipt_tools(cls, raw: Any) -> str:
        data = raw
        if isinstance(raw, str):
            try:
                data = json.loads(raw or "[]")
            except Exception:
                data = []
        out = []
        for item in (data if isinstance(data, list) else [])[:200]:
            if not isinstance(item, dict):
                continue
            out.append({
                "call_id": str(item.get("call_id") or "")[:160],
                "name": str(item.get("name") or "")[:120],
                "ok": bool(item.get("ok", False)),
                "level": str(item.get("level") or "")[:20],
                "fenced": bool(item.get("fenced", False)),
            })
        return json.dumps(out, ensure_ascii=False)

    def _receipt_row(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        item = dict(row)
        try:
            item["effect_fence"] = json.loads(item.pop("effect_fence_json", "{}") or "{}")
        except Exception:
            item["effect_fence"] = {}
        try:
            item["tools"] = json.loads(item.pop("tools_json", "[]") or "[]")
        except Exception:
            item["tools"] = []
        return item

    def get_turn_receipt(self, submission_id: str, attempt: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM turn_receipts WHERE submission_id=? AND attempt=?",
                (str(submission_id), int(attempt)),
            ).fetchone()
            return self._receipt_row(row)

    def create_turn_receipt(self, submission_id: str, session_id: str, attempt: int,
                            user_text: str = "", run_id: str = "", status: str = "running") -> dict[str, Any]:
        now = time.time()
        safe_user = redact_secrets(str(user_text or ""))[:4000]
        with self._lock:
            self.ensure_session(session_id)
            self._conn.execute(
                """INSERT INTO turn_receipts(submission_id, session_id, run_id, attempt, status,
                                             user_text, error, effect_fence_json, tools_json,
                                             created_at, updated_at, finished_at)
                   VALUES (?,?,?,?,?,?,?,'{}','[]',?,?,NULL)
                   ON CONFLICT(submission_id, attempt) DO UPDATE SET
                       run_id=excluded.run_id, status=excluded.status, updated_at=excluded.updated_at""",
                (str(submission_id), str(session_id), str(run_id or ""), max(1, int(attempt)),
                 str(status or "running"), safe_user, "", now, now),
            )
            self._conn.commit()
        return self.get_turn_receipt(submission_id, attempt) or {}

    def update_turn_receipt(self, submission_id: str, attempt: int, *,
                            status: str | None = None, error: str | None = None,
                            effect_fence: Any = None, tools: Any = None,
                            finished: bool | None = None, run_id: str | None = None) -> dict[str, Any] | None:
        sets: list[str] = ["updated_at=?"]
        params: list[Any] = [time.time()]
        if status is not None:
            val = str(status).strip().lower()
            if val not in ("running", "succeeded", "failed", "cancelled", "interrupted"):
                val = "failed"
            sets.append("status=?")
            params.append(val)
            if finished is None:
                finished = val != "running"
        if error is not None:
            sets.append("error=?")
            params.append(redact_secrets(str(error or ""))[:1000])
        if effect_fence is not None:
            sets.append("effect_fence_json=?")
            params.append(self._sanitize_receipt_fence(effect_fence))
        if tools is not None:
            sets.append("tools_json=?")
            params.append(self._sanitize_receipt_tools(tools))
        if run_id is not None:
            sets.append("run_id=?")
            params.append(str(run_id or "")[:120])
        if finished:
            sets.append("finished_at=?")
            params.append(time.time())
        params.extend([str(submission_id), int(attempt)])
        with self._lock:
            self._conn.execute(
                f"UPDATE turn_receipts SET {', '.join(sets)} WHERE submission_id=? AND attempt=?",
                params,
            )
            self._conn.commit()
        return self.get_turn_receipt(submission_id, attempt)

    def list_turn_receipts(self, session_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM turn_receipts WHERE session_id=? ORDER BY id DESC LIMIT ?",
                (str(session_id), max(1, min(200, int(limit or 50)))),
            ).fetchall()
            return [self._receipt_row(r) for r in rows if r is not None]  # type: ignore[misc]

    def latest_turn_receipt(self, session_id: str, *, status: str | None = None) -> dict[str, Any] | None:
        with self._lock:
            if status:
                row = self._conn.execute(
                    "SELECT * FROM turn_receipts WHERE session_id=? AND status=? ORDER BY id DESC LIMIT 1",
                    (str(session_id), str(status)),
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT * FROM turn_receipts WHERE session_id=? ORDER BY id DESC LIMIT 1",
                    (str(session_id),),
                ).fetchone()
            return self._receipt_row(row)

    def next_turn_attempt(self, submission_id: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT MAX(attempt) AS m FROM turn_receipts WHERE submission_id=?",
                (str(submission_id),),
            ).fetchone()
            return int((row["m"] if row and row["m"] is not None else 0) or 0) + 1

    # -- session previews (browser/computer screenshots) ----------------------
    _PREVIEW_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")

    @staticmethod
    def _sanitize_preview_url(url: Any) -> str:
        from urllib.parse import urlsplit, urlunsplit
        raw = str(url or "").strip()
        if not raw:
            return ""
        try:
            parts = urlsplit(raw)
            if parts.scheme not in ("http", "https"):
                return ""
            host = parts.hostname or ""
            if not host:
                return ""
            if ":" in host and not host.startswith("["):
                host = f"[{host}]"
            netloc = host + (f":{parts.port}" if parts.port else "")
            return urlunsplit((parts.scheme, netloc, parts.path or "/", "", ""))[:1000]
        except Exception:
            return ""

    def add_session_preview(self, session_id: str, filename: str, *, url: str = "", title: str = "",
                            kind: str = "screenshot", limit: int = 50) -> dict[str, Any]:
        name = str(filename or "").strip()
        if not self._PREVIEW_FILENAME_RE.match(name) or ".." in name:
            raise MemoryValidationError("invalid preview filename")
        kind_val = str(kind or "screenshot").strip().lower()
        if kind_val not in ("screenshot", "browser", "computer"):
            kind_val = "screenshot"
        safe_title = redact_secrets(str(title or ""))[:200]
        safe_url = self._sanitize_preview_url(url)
        now = time.time()
        cap = max(1, min(100, int(limit or 50)))
        with self._lock:
            self.ensure_session(session_id)
            cur = self._conn.execute(
                "INSERT INTO session_previews(session_id, url, title, kind, filename, created_at) VALUES (?,?,?,?,?,?)",
                (str(session_id), safe_url, safe_title, "screenshot", name, now),
            )
            pid = int(cur.lastrowid)
            old = self._conn.execute(
                "SELECT id, filename FROM session_previews WHERE session_id=? ORDER BY id DESC LIMIT -1 OFFSET ?",
                (str(session_id), cap),
            ).fetchall()
            pruned = [str(r["filename"]) for r in old]
            if old:
                self._conn.executemany("DELETE FROM session_previews WHERE id=?", [(int(r["id"]),) for r in old])
            self._conn.commit()
        return {"id": pid, "session_id": str(session_id), "url": safe_url, "title": safe_title,
                "kind": "screenshot", "filename": name, "created_at": now, "pruned": pruned}

    def list_session_previews(self, session_id: str, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """SELECT id, url, title, kind, filename, created_at FROM session_previews
                   WHERE session_id=? ORDER BY id DESC LIMIT ?""",
                (str(session_id), max(1, min(200, int(limit or 100)))),
            ).fetchall()
            return [{
                "id": int(r["id"]), "url": str(r["url"] or ""), "title": str(r["title"] or ""),
                "kind": "screenshot", "created_at": float(r["created_at"] or 0.0),
                "filename": str(r["filename"] or ""),
            } for r in rows]

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "sessions": int(self._conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]),
                "messages": int(self._conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]),
                "memories": int(self._conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]),
                "summaries": int(self._conn.execute("SELECT COUNT(*) FROM summaries").fetchone()[0]),
            }
