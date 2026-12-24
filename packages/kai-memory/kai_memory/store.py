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
from .arabic import normalize_arabic, normalize_for_fts
from .embeddings import cosine, embed_text, pack_vector, unpack_vector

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


class RoomRevisionConflict(RuntimeError):
    """Room revision mismatch (maps to HTTP 409)."""

    def __init__(self, message: str = "room revision conflict") -> None:
        super().__init__(message)
        self.message = message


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
    terms = re.findall(r"\w+", normalize_arabic(q or ""), flags=re.UNICODE)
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
        self._conn.create_function("kai_norm", 1, normalize_arabic)
        self.embedding_model = ""
        self.hybrid_search = True
        self.vector_weight = 0.55
        self.conflict_threshold = 0.86
        self.embedding_base_url = ""
        self.embedding_timeout = 0.35
        self._embed_cooldown_until = 0.0
        self.memory_reflect_enabled = False
        self.memory_graph_enabled = False
        self.memory_blocks_enabled = False
        self.instincts_enabled = False
        self.instincts_max_tokens = 500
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

        def workspace_tables(conn: sqlite3.Connection) -> None:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS bot_threads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    bot_id TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT 'Thread',
                    session_id TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'done'
                        CHECK (state IN ('running','needs','done','failed','archived')),
                    archived INTEGER NOT NULL DEFAULT 0,
                    parent_thread_id INTEGER,
                    last_activity_at REAL NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    meta_json TEXT NOT NULL DEFAULT '{}'
                );
                CREATE INDEX IF NOT EXISTS idx_bot_threads_bot ON bot_threads(bot_id, last_activity_at);
                CREATE INDEX IF NOT EXISTS idx_bot_threads_session ON bot_threads(session_id);
                CREATE TABLE IF NOT EXISTS rooms (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL DEFAULT 'Room',
                    revision INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS room_members (
                    room_id INTEGER NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
                    bot_id TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'member',
                    joined_at REAL NOT NULL,
                    PRIMARY KEY (room_id, bot_id)
                );
                CREATE TABLE IF NOT EXISTS room_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    room_id INTEGER NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
                    sender_type TEXT NOT NULL DEFAULT 'user',
                    sender_id TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL DEFAULT '',
                    mentions_json TEXT NOT NULL DEFAULT '[]',
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_room_messages_room ON room_messages(room_id, id);
                CREATE TABLE IF NOT EXISTS room_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    room_id INTEGER NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
                    content TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT 'fact',
                    tags TEXT NOT NULL DEFAULT '',
                    created_by TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_room_memory_room ON room_memory(room_id, id);
                """
            )

        def intelligence_tables(conn: sqlite3.Connection) -> None:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS memory_embeddings (
                    memory_id INTEGER PRIMARY KEY REFERENCES memories(id) ON DELETE CASCADE,
                    model TEXT NOT NULL,
                    dim INTEGER NOT NULL DEFAULT 0,
                    vector BLOB NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_memory_embeddings_model ON memory_embeddings(model);
                CREATE TABLE IF NOT EXISTS memory_conflicts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL DEFAULT 'supersede',
                    old_memory_id INTEGER NOT NULL,
                    new_memory_id INTEGER NOT NULL,
                    similarity REAL NOT NULL DEFAULT 0.0,
                    method TEXT NOT NULL DEFAULT 'embedding',
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending','resolved')),
                    resolution TEXT,
                    resolved_memory_id INTEGER,
                    reason TEXT NOT NULL DEFAULT '',
                    evidence_json TEXT NOT NULL DEFAULT '{}',
                    review_id INTEGER,
                    created_at REAL NOT NULL,
                    resolved_at REAL
                );
                CREATE INDEX IF NOT EXISTS idx_memory_conflicts_status ON memory_conflicts(status);
                CREATE TABLE IF NOT EXISTS memory_lineage (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    new_memory_id INTEGER NOT NULL,
                    old_memory_id INTEGER NOT NULL,
                    relation TEXT NOT NULL DEFAULT 'supersedes',
                    created_at REAL NOT NULL,
                    UNIQUE(new_memory_id, old_memory_id, relation)
                );
                CREATE TABLE IF NOT EXISTS memory_entities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    normalized_name TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT 'thing',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    UNIQUE(normalized_name, kind)
                );
                CREATE TABLE IF NOT EXISTS memory_relations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_entity_id INTEGER NOT NULL REFERENCES memory_entities(id) ON DELETE CASCADE,
                    target_entity_id INTEGER NOT NULL REFERENCES memory_entities(id) ON DELETE CASCADE,
                    relation_type TEXT NOT NULL DEFAULT 'related_to',
                    source_memory_id INTEGER,
                    valid_from REAL NOT NULL,
                    valid_to REAL,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_memory_relations_entities ON memory_relations(source_entity_id, target_entity_id);
                CREATE TABLE IF NOT EXISTS memory_blocks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL DEFAULT 'project'
                        CHECK (kind IN ('persona','project','user')),
                    title TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS agent_instincts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    tags TEXT NOT NULL DEFAULT '',
                    scope TEXT NOT NULL DEFAULT 'global',
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending','active','rejected')),
                    confidence REAL NOT NULL DEFAULT 0.5,
                    evidence_json TEXT NOT NULL DEFAULT '[]',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS bench_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    suite TEXT NOT NULL,
                    model TEXT NOT NULL DEFAULT '',
                    score REAL NOT NULL DEFAULT 0.0,
                    passed INTEGER NOT NULL DEFAULT 0,
                    total INTEGER NOT NULL DEFAULT 0,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    cost_usd REAL,
                    results_json TEXT NOT NULL DEFAULT '[]',
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS skill_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    skill_name TEXT NOT NULL,
                    version TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    instructions TEXT NOT NULL DEFAULT '',
                    source_draft_id INTEGER,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_skill_versions_name ON skill_versions(skill_name, id);
                """
            )
            # Arabic-normalized FTS indexing + rebuild existing index safely.
            try:
                conn.executescript(
                    """
                    DROP TRIGGER IF EXISTS memories_ai;
                    DROP TRIGGER IF EXISTS memories_ad;
                    DROP TRIGGER IF EXISTS memories_au;
                    CREATE TRIGGER memories_ai AFTER INSERT ON memories BEGIN
                        INSERT INTO memories_fts(rowid, content, kind, tags)
                        VALUES (new.id, kai_norm(new.content), new.kind, new.tags);
                    END;
                    CREATE TRIGGER memories_ad AFTER DELETE ON memories BEGIN
                        DELETE FROM memories_fts WHERE rowid = old.id;
                    END;
                    CREATE TRIGGER memories_au AFTER UPDATE ON memories BEGIN
                        DELETE FROM memories_fts WHERE rowid = old.id;
                        INSERT INTO memories_fts(rowid, content, kind, tags)
                        VALUES (new.id, kai_norm(new.content), new.kind, new.tags);
                    END;
                    DELETE FROM memories_fts;
                    """
                )
                rows = conn.execute("SELECT id, content, kind, tags FROM memories").fetchall()
                for row in rows:
                    conn.execute(
                        "INSERT INTO memories_fts(rowid, content, kind, tags) VALUES (?,?,?,?)",
                        (int(row["id"]), normalize_arabic(row["content"] or ""), row["kind"] or "fact", row["tags"] or ""),
                    )
            except Exception:
                pass

        apply_migrations(
            self._conn,
            [
                Migration(1, "baseline_schema", baseline),
                Migration(2, "legacy_columns", legacy_columns),
                Migration(3, "session_evidence", evidence_table),
                Migration(4, "reliability_learning_tables", feature_tables),
                Migration(5, "turn_receipts_previews", receipt_preview_tables),
                Migration(6, "workspace_threads_rooms", workspace_tables),
                Migration(7, "memory_intelligence_skills_bench", intelligence_tables),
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

    def configure_memory_settings(self, settings: Any) -> None:
        settings = settings if isinstance(settings, dict) else {}
        old_model = self.embedding_model
        old_base = self.embedding_base_url
        model = str(settings.get("memory_embedding_model") or "").strip()[:120]
        self.embedding_model = model
        self.hybrid_search = bool(settings.get("memory_hybrid_search", True))
        try:
            self.vector_weight = max(0.0, min(1.0, float(settings.get("memory_vector_weight", 0.55))))
        except (TypeError, ValueError, OverflowError):
            self.vector_weight = 0.55
        try:
            self.conflict_threshold = max(0.5, min(0.99, float(settings.get("memory_conflict_threshold", 0.86))))
        except (TypeError, ValueError, OverflowError):
            self.conflict_threshold = 0.86
        self.embedding_base_url = str(settings.get("memory_embedding_base_url") or settings.get("memory_embedding_url") or "").strip()[:300]
        self.memory_reflect_enabled = bool(settings.get("memory_reflect_enabled", False))
        self.memory_graph_enabled = bool(settings.get("memory_graph_enabled", False))
        self.memory_blocks_enabled = bool(settings.get("memory_blocks_enabled", False))
        self.instincts_enabled = bool(settings.get("instincts_enabled", False))
        try:
            self.instincts_max_tokens = max(50, min(4000, int(settings.get("instincts_max_tokens", 500))))
        except (TypeError, ValueError, OverflowError):
            self.instincts_max_tokens = 500
        if model != old_model or self.embedding_base_url != old_base:
            self._embed_cooldown_until = 0.0

    def _embed(self, text: str) -> list[float] | None:
        if not self.embedding_model:
            return None
        now = time.time()
        if now < self._embed_cooldown_until:
            return None
        vec = embed_text(text, self.embedding_model, base_url=self.embedding_base_url, timeout=self.embedding_timeout)
        if vec is None:
            self._embed_cooldown_until = now + 30.0
        else:
            self._embed_cooldown_until = 0.0
        return vec

    def save_memory_embedding(self, memory_id: int, vector: list[float], model: str | None = None) -> bool:
        if not vector:
            return False
        mdl = str(model or self.embedding_model or "unknown")[:120]
        with self._lock:
            self._conn.execute(
                """INSERT INTO memory_embeddings(memory_id, model, dim, vector, updated_at) VALUES (?,?,?,?,?)
                   ON CONFLICT(memory_id) DO UPDATE SET model=excluded.model, dim=excluded.dim,
                       vector=excluded.vector, updated_at=excluded.updated_at""",
                (int(memory_id), mdl, len(vector), pack_vector(vector), time.time()),
            )
            self._conn.commit()
        return True

    def get_memory_embedding(self, memory_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM memory_embeddings WHERE memory_id=?", (int(memory_id),)).fetchone()
        if row is None:
            return None
        return {"memory_id": int(row["memory_id"]), "model": row["model"], "dim": int(row["dim"]),
                "vector": unpack_vector(row["vector"]), "updated_at": float(row["updated_at"] or 0.0)}

    def memory_embedding_status(self) -> dict[str, Any]:
        with self._lock:
            total = int(self._conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0])
            embedded = int(self._conn.execute(
                "SELECT COUNT(*) FROM memory_embeddings WHERE model=?", (self.embedding_model,)
            ).fetchone()[0]) if self.embedding_model else 0
        return {"model": self.embedding_model, "hybrid_search": self.hybrid_search,
                "vector_weight": self.vector_weight, "total_memories": total, "embedded": embedded,
                "missing": max(0, total - embedded), "available": bool(self.embedding_model and time.time() >= self._embed_cooldown_until)}

    def _try_embed_memory(self, memory_id: int, content: str) -> list[float] | None:
        vec = self._embed(content)
        if vec:
            try:
                self.save_memory_embedding(memory_id, vec)
            except Exception:
                pass
        return vec

    def backfill_memory_embeddings(self, limit: int = 50) -> dict[str, Any]:
        result = {"model": self.embedding_model, "total": 0, "embedded": 0, "skipped": 0, "failed": 0, "available": bool(self.embedding_model)}
        if not self.embedding_model:
            result["available"] = False
            return result
        with self._lock:
            rows = self._conn.execute(
                """SELECT m.id, m.content FROM memories m
                   LEFT JOIN memory_embeddings e ON e.memory_id=m.id AND e.model=?
                   WHERE e.memory_id IS NULL ORDER BY m.id ASC LIMIT ?""",
                (self.embedding_model, max(1, min(500, int(limit or 50)))),
            ).fetchall()
        result["total"] = len(rows)
        for row in rows:
            vec = self._embed(row["content"] or "")
            if vec is None:
                result["failed"] += 1
                if self._embed_cooldown_until > time.time():
                    result["skipped"] = len(rows) - result["failed"] - result["embedded"]
                    break
                continue
            if self.save_memory_embedding(int(row["id"]), vec):
                result["embedded"] += 1
            else:
                result["failed"] += 1
        result["available"] = time.time() >= self._embed_cooldown_until
        return result

    def _feedback_conflict(self, new_id: int, content: str, *, kind: str, tags: str, scope: str,
                           project_path: str, session_id: str, vec: list[float] | None) -> dict[str, Any] | None:
        if not vec or not self.embedding_model:
            return None
        with self._lock:
            rows = self._conn.execute(
                """SELECT m.id, m.content, e.vector FROM memory_embeddings e
                   JOIN memories m ON m.id=e.memory_id
                   WHERE e.model=? AND m.id <> ?""",
                (self.embedding_model, int(new_id)),
            ).fetchall()
        best = None
        best_sim = 0.0
        for row in rows:
            other = unpack_vector(row["vector"])
            sim = cosine(vec, other)
            if sim > best_sim:
                best_sim = sim
                best = dict(row)
        if best is None or best_sim < self.conflict_threshold:
            return None
        old_id = int(best["id"])
        proposal = "merge" if best_sim >= min(0.97, self.conflict_threshold + 0.06) else "supersede"
        reason = f"تشابه دلالي {best_sim:.3f} بين الذكرى #{old_id} والجديدة #{new_id} — مراجعة {proposal} مطلوبة"
        evidence = self._clean_receipt_value({
            "old_memory_id": old_id, "new_memory_id": int(new_id), "similarity": round(best_sim, 4),
            "old_content": str(best.get("content") or "")[:500], "new_content": content[:500],
            "method": "embedding", "source": "add_memory", "session_id": session_id,
        })
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO memory_reviews(candidate, kind, tags, scope, project_path, session_id,
                                              decision, reason, reviewer, created_at, decided_at)
                   VALUES (?,?,?,?,?,?,'deferred',?,'',?,NULL)""",
                (content, kind or "fact", (tags + ",conflict," + proposal).strip(","), scope,
                 project_path, session_id, reason[:500], now),
            )
            review_id = int(cur.lastrowid)
            cur2 = self._conn.execute(
                """INSERT INTO memory_conflicts(kind, old_memory_id, new_memory_id, similarity, method,
                                                status, reason, evidence_json, review_id, created_at)
                   VALUES (?,?,?,?,?,'pending',?,?,?,?)""",
                (proposal, old_id, int(new_id), round(best_sim, 4), "embedding", reason[:500],
                 json.dumps(evidence, ensure_ascii=False), review_id, now),
            )
            cid = int(cur2.lastrowid)
            self._conn.commit()
        return self.get_memory_conflict(cid)

    def add_memory_smart(self, content: str, kind: str = "fact", tags: str = "",
                         scope: str = "global", reason: str = "", project_path: str = "",
                         session_id: str = "") -> dict[str, Any]:
        text = self._clean_memory_content(content)
        scope_value = normalize_memory_scope(scope)
        reason_value = self._clean_reason(reason)
        project_value = str(project_path or "").strip()
        session_value = str(session_id or "").strip()
        norm_key = normalize_arabic(text)
        existing = None
        if self.embedding_model:
            with self._lock:
                rows = self._conn.execute(
                    "SELECT id, content, scope, project_path, session_id FROM memories ORDER BY id ASC"
                ).fetchall()
                for row in rows:
                    if normalize_arabic(row["content"] or "") != norm_key:
                        continue
                    if str(row["scope"] or "global") == scope_value and str(row["project_path"] or "") == project_value and str(row["session_id"] or "") == session_value:
                        existing = dict(row)
                        break
        if existing is not None:
            mem = self.get_memory(int(existing["id"])) or existing
            return {"action": "duplicate", "memory_id": int(existing["id"]), "memory": mem,
                    "deduplicated": True, "conflict": None}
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
            memory_id = int(cur.lastrowid)
        vec = self._try_embed_memory(memory_id, text)
        conflict = None
        try:
            conflict = self._feedback_conflict(memory_id, text, kind=kind or "fact", tags=tags or "",
                                               scope=scope_value, project_path=project_value,
                                               session_id=session_value, vec=vec)
        except Exception:
            conflict = None
        memory = self.get_memory(memory_id)
        return {"action": "conflict" if conflict else "created", "memory_id": memory_id,
                "memory": memory, "deduplicated": False, "conflict": conflict,
                "embedding_stored": bool(vec)}

    def add_memory(self, content: str, kind: str = "fact", tags: str = "",
                   scope: str = "global", reason: str = "", project_path: str = "",
                   session_id: str = "") -> int:
        return int(self.add_memory_smart(content, kind, tags, scope, reason, project_path, session_id)["memory_id"])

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
        if content is not None:
            try:
                if self.embedding_model:
                    vec = self._embed(new_content)
                    if vec:
                        self.save_memory_embedding(memory_id, vec)
            except Exception:
                pass
        return self.get_memory(memory_id)

    def delete_memory(self, memory_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memories WHERE id=?", (memory_id,))
            self._conn.execute("DELETE FROM memory_lineage WHERE new_memory_id=? OR old_memory_id=?", (int(memory_id), int(memory_id)))
            self._conn.execute("DELETE FROM memory_conflicts WHERE old_memory_id=? OR new_memory_id=?", (int(memory_id), int(memory_id)))
            self._conn.commit()
            return cur.rowcount > 0

    def search_memories_explained(self, query: str, limit: int = 5, kind: str | None = None,
                                  scope: str | None = None) -> list[dict[str, Any]]:
        raw_query = str(query or "")
        norm_query = normalize_arabic(raw_query)
        scope_value = normalize_memory_scope(scope) if scope is not None and str(scope).strip() else None
        if not norm_query:
            return []
        terms = re.findall(r"\w+", norm_query, flags=re.UNICODE)
        keyword_rows: list[dict[str, Any]] = []
        with self._lock:
            try:
                sql = """SELECT m.* FROM memories_fts f JOIN memories m ON m.id = f.rowid WHERE memories_fts MATCH ?"""
                params: list[Any] = [_fts_query(norm_query)]
                if kind:
                    sql += " AND m.kind = ?"
                    params.append(kind)
                if scope_value is not None:
                    sql += " AND m.scope = ?"
                    params.append(scope_value)
                sql += " ORDER BY rank"
                keyword_rows = [dict(r) for r in self._conn.execute(sql, params).fetchall()]
                if not keyword_rows and len(terms) > 1:
                    or_q = " OR ".join(f'"{t}"' for t in terms)
                    keyword_rows = [dict(r) for r in self._conn.execute(sql, [or_q] + params[1:]).fetchall()]
            except sqlite3.OperationalError:
                keyword_rows = []
            if not keyword_rows:
                where = " AND ".join("kai_norm(content) LIKE ? ESCAPE '\\'" for _ in terms)
                params = [_like_pattern(t) for t in terms]
                sql = f"SELECT * FROM memories WHERE {where}"
                if kind:
                    sql += " AND kind=?"
                    params.append(kind)
                if scope_value is not None:
                    sql += " AND scope=?"
                    params.append(scope_value)
                sql += " ORDER BY updated_at DESC LIMIT ?"
                params.append(max(1, int(limit or 5)))
                keyword_rows = [dict(r) for r in self._conn.execute(sql, params).fetchall()]
        keyword_map: dict[int, float] = {}
        for idx, row in enumerate(keyword_rows[:max(1, len(keyword_rows))]):
            try:
                keyword_map[int(row["id"])] = max(0.2, 1.0 - idx * 0.05)
            except Exception:
                continue
        hybrid_active = bool(self.embedding_model and self.hybrid_search and keyword_rows is not None)
        qvec = self._embed(norm_query) if hybrid_active else None
        if not qvec:
            out = []
            for row in keyword_rows[:max(1, int(limit or 5))]:
                item = dict(row)
                kw = keyword_map.get(int(item["id"]), 0.0) if str(item.get("id", "")).isdigit() else 0.0
                item["score"] = round(kw, 4)
                item["scores"] = {"vector": 0.0, "keyword": round(kw, 4), "combined": round(kw, 4), "vector_weight": self.vector_weight}
                item["match_type"] = "keyword"
                out.append(item)
            return out
        with self._lock:
            all_rows_sql = "SELECT m.* FROM memories m"
            clauses: list[str] = []
            params2: list[Any] = [self.embedding_model]
            if kind:
                clauses.append("m.kind = ?")
                params2.append(kind)
            if scope_value is not None:
                clauses.append("m.scope = ?")
                params2.append(scope_value)
            where2 = (" WHERE " + " AND ".join(clauses)) if clauses else ""
            all_rows = self._conn.execute(
                f"""SELECT m.*, e.vector AS _vec FROM memories m
                    JOIN memory_embeddings e ON e.memory_id=m.id AND e.model=?{(' AND ' + ' AND '.join(clauses)) if clauses else ''}""",
                params2,
            ).fetchall()
        w = max(0.0, min(1.0, float(self.vector_weight)))
        scored: list[dict[str, Any]] = []
        seen_ids: set[int] = set()
        for row in all_rows:
            mid = int(row["id"])
            vec = unpack_vector(row["_vec"])
            vsim = max(0.0, cosine(qvec, vec))
            kw = keyword_map.get(mid, 0.0)
            combined = w * vsim + (1.0 - w) * kw
            if kw <= 0.0 and vsim < 0.15:
                continue
            item = {k: v for k, v in dict(row).items() if k != "_vec"}
            item["score"] = round(combined, 4)
            item["scores"] = {"vector": round(vsim, 4), "keyword": round(kw, 4),
                              "combined": round(combined, 4), "vector_weight": w}
            item["match_type"] = "hybrid" if kw > 0 and vsim > 0 else ("vector" if vsim > 0 else "keyword")
            scored.append(item)
            seen_ids.add(mid)
        for row in keyword_rows:
            mid = int(row["id"]) if str(row.get("id", "")).isdigit() else None
            if mid is None or mid in seen_ids:
                continue
            kw = keyword_map.get(mid, 0.0)
            item = dict(row)
            item["score"] = round((1.0 - w) * kw, 4)
            item["scores"] = {"vector": 0.0, "keyword": round(kw, 4), "combined": item["score"], "vector_weight": w}
            item["match_type"] = "keyword"
            scored.append(item)
        scored.sort(key=lambda r: (-float(r.get("score") or 0.0), -float(r.get("updated_at") or 0.0), -int(r.get("id") or 0)))
        return scored[:max(1, min(50, int(limit or 5)))]

    def search_memories(self, query: str, limit: int = 5, kind: str | None = None,
                        scope: str | None = None) -> list[dict[str, Any]]:
        return self.search_memories_explained(query, limit=limit, kind=kind, scope=scope)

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



    # -- workspace threads ----------------------------------------------------
    THREAD_STATES = ("running", "needs", "done", "failed", "archived")

    def _thread_dict(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        data = dict(row)
        try:
            meta = json.loads(data.get("meta_json") or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except Exception:
            meta = {}
        data["meta"] = meta
        data["archived"] = bool(data.get("archived"))
        data["parent_thread_id"] = int(data["parent_thread_id"]) if data.get("parent_thread_id") is not None else None
        data["id"] = int(data["id"])
        return data

    def create_thread(self, bot_id: str, title: str, session_id: str, *,
                      parent_thread_id: int | None = None, state: str = "done",
                      meta: dict[str, Any] | None = None, now: float | None = None) -> dict[str, Any]:
        bid = str(bot_id or "").strip()
        if not bid:
            raise MemoryValidationError("bot_id is required")
        sid = str(session_id or "").strip()
        if not sid:
            raise MemoryValidationError("session_id is required")
        st = str(state or "done").strip().lower()
        if st not in self.THREAD_STATES:
            raise MemoryValidationError("invalid thread state")
        if st == "archived":
            st = "archived"
        safe_title = redact_secrets(str(title or "Thread").strip())[:200] or "Thread"
        ts = float(now if now is not None else time.time())
        safe_meta = self._clean_receipt_value(meta or {}) if isinstance(meta, dict) else {}
        with self._lock:
            self.ensure_session(sid, title=safe_title, source="thread")
            cur = self._conn.execute(
                """INSERT INTO bot_threads(bot_id, title, session_id, state, archived, parent_thread_id,
                                           last_activity_at, created_at, updated_at, meta_json)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (bid, safe_title, sid, st, 1 if st == "archived" else 0,
                 int(parent_thread_id) if parent_thread_id is not None else None,
                 ts, ts, ts, json.dumps(safe_meta, ensure_ascii=False)),
            )
            self._conn.commit()
            return self._thread_dict(self._conn.execute("SELECT * FROM bot_threads WHERE id=?", (int(cur.lastrowid),)).fetchone()) or {}

    def get_thread(self, thread_id: int) -> dict[str, Any] | None:
        with self._lock:
            return self._thread_dict(self._conn.execute("SELECT * FROM bot_threads WHERE id=?", (int(thread_id),)).fetchone())

    def get_thread_by_session(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM bot_threads WHERE session_id=? ORDER BY id DESC", (str(session_id),)
            ).fetchall()
            return self._thread_dict(rows[0]) if rows else None

    def list_threads(self, bot_id: str | None = None, *, include_archived: bool = True,
                     limit: int = 200) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if bot_id:
            clauses.append("bot_id=?")
            params.append(str(bot_id))
        if not include_archived:
            clauses.append("archived=0")
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(max(1, min(500, int(limit or 200))))
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM bot_threads {where} ORDER BY last_activity_at DESC, id DESC LIMIT ?", params
            ).fetchall()
            return [self._thread_dict(r) for r in rows if r is not None]  # type: ignore[misc]

    def update_thread(self, thread_id: int, *, title: str | None = None, state: str | None = None,
                      archived: bool | None = None, meta: dict[str, Any] | None = None,
                      bot_id: str | None = None, touch: bool = True) -> dict[str, Any] | None:
        current = self.get_thread(thread_id)
        if current is None:
            return None
        new_title = current["title"] if title is None else (redact_secrets(str(title).strip())[:200] or "Thread")
        new_state = current["state"] if state is None else str(state).strip().lower()
        if new_state not in self.THREAD_STATES:
            raise MemoryValidationError("invalid thread state")
        new_archived = current["archived"] if archived is None else bool(archived)
        if archived is True:
            new_archived = True
            if state is None:
                new_state = "archived"
        elif archived is False:
            new_archived = False
            if new_state == "archived":
                new_state = "done"
        elif new_state == "archived":
            new_archived = True
        new_meta = current["meta"] if meta is None else (self._clean_receipt_value(meta) if isinstance(meta, dict) else current["meta"])
        new_bot = current["bot_id"] if bot_id is None else str(bot_id).strip()[:120]
        now = time.time()
        with self._lock:
            self._conn.execute(
                """UPDATE bot_threads SET bot_id=?, title=?, state=?, archived=?, meta_json=?,
                                          last_activity_at=?, updated_at=? WHERE id=?""",
                (new_bot, new_title, new_state, 1 if new_archived else 0, json.dumps(new_meta, ensure_ascii=False),
                 now if touch else current["last_activity_at"], now, int(thread_id)),
            )
            if title is not None:
                self._conn.execute("UPDATE sessions SET title=?, updated_at=? WHERE id=?",
                                   (new_title, now, current["session_id"]))
            self._conn.commit()
        return self.get_thread(thread_id)

    def touch_thread_by_session(self, session_id: str, state: str | None = None) -> dict[str, Any] | None:
        thread = self.get_thread_by_session(session_id)
        if thread is None:
            return None
        try:
            return self.update_thread(thread["id"], state=state)
        except Exception:
            return thread

    def archive_thread(self, thread_id: int) -> dict[str, Any] | None:
        return self.update_thread(thread_id, state="archived", archived=True)

    def delete_thread_permanent(self, thread_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM bot_threads WHERE id=?", (int(thread_id),))
            self._conn.commit()
            return cur.rowcount > 0

    # -- workspace rooms ------------------------------------------------------
    def _room_members(self, room_id: int) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT bot_id, role, joined_at FROM room_members WHERE room_id=? ORDER BY joined_at ASC, bot_id ASC",
            (int(room_id),),
        ).fetchall()
        return [{"bot_id": str(r["bot_id"]), "role": str(r["role"] or "member"),
                 "joined_at": float(r["joined_at"] or 0.0)} for r in rows]

    def _room_dict(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        data = dict(row)
        data["id"] = int(data["id"])
        data["revision"] = int(data.get("revision") or 1)
        members = self._room_members(data["id"])
        data["members"] = [m["bot_id"] for m in members]
        data["member_details"] = members
        return data

    def create_room(self, title: str, member_ids: list[str] | None = None, *, now: float | None = None) -> dict[str, Any]:
        safe_title = redact_secrets(str(title or "Room").strip())[:200] or "Room"
        ts = float(now if now is not None else time.time())
        members: list[str] = []
        for m in member_ids or []:
            if isinstance(m, str) and m.strip() and m.strip() not in members:
                members.append(m.strip()[:120])
        if len(members) > 20:
            raise MemoryValidationError("too many room members (max 20)")
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO rooms(title, revision, created_at, updated_at) VALUES (?,?,?,?)",
                (safe_title, 1, ts, ts),
            )
            rid = int(cur.lastrowid)
            for bid in members:
                self._conn.execute(
                    "INSERT OR IGNORE INTO room_members(room_id, bot_id, role, joined_at) VALUES (?,?,?,?)",
                    (rid, bid, "member", ts),
                )
            self._conn.commit()
        return self.get_room(rid) or {}

    def get_room(self, room_id: int) -> dict[str, Any] | None:
        with self._lock:
            return self._room_dict(self._conn.execute("SELECT * FROM rooms WHERE id=?", (int(room_id),)).fetchone())

    def list_rooms(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM rooms ORDER BY updated_at DESC, id DESC LIMIT ?", (max(1, min(200, int(limit or 100))),)
            ).fetchall()
            out = []
            for row in rows:
                item = self._room_dict(row) or {}
                item["memory_count"] = int(self._conn.execute(
                    "SELECT COUNT(*) FROM room_memory WHERE room_id=?", (item["id"],)).fetchone()[0])
                item["last_message_at"] = self._conn.execute(
                    "SELECT MAX(created_at) FROM room_messages WHERE room_id=?", (item["id"],)).fetchone()[0]
                item["message_count"] = int(self._conn.execute(
                    "SELECT COUNT(*) FROM room_messages WHERE room_id=?", (item["id"],)).fetchone()[0])
                out.append(item)
            return out

    def _check_room_revision(self, room_id: int, expected_revision: int | None) -> dict[str, Any]:
        room = self.get_room(room_id)
        if room is None:
            raise KeyError(f"room '{room_id}' not found")
        if expected_revision is not None and int(expected_revision) != int(room["revision"]):
            raise RoomRevisionConflict(f"room revision conflict (expected {expected_revision}, current {room['revision']})")
        return room

    def update_room(self, room_id: int, *, title: str | None = None,
                    expected_revision: int | None = None) -> dict[str, Any]:
        with self._lock:
            room = self._check_room_revision(room_id, expected_revision)
            new_title = room["title"] if title is None else (redact_secrets(str(title).strip())[:200] or room["title"])
            now = time.time()
            self._conn.execute("UPDATE rooms SET title=?, revision=revision+1, updated_at=? WHERE id=?",
                               (new_title, now, int(room_id)))
            self._conn.commit()
        return self.get_room(room_id) or {}

    def add_room_member(self, room_id: int, bot_id: str, *, role: str = "member",
                        expected_revision: int | None = None) -> dict[str, Any]:
        bid = str(bot_id or "").strip()[:120]
        if not bid:
            raise MemoryValidationError("bot_id is required")
        with self._lock:
            self._check_room_revision(room_id, expected_revision)
            count = int(self._conn.execute("SELECT COUNT(*) FROM room_members WHERE room_id=?", (int(room_id),)).fetchone()[0])
            exists = self._conn.execute("SELECT 1 FROM room_members WHERE room_id=? AND bot_id=?", (int(room_id), bid)).fetchone()
            if exists is not None:
                return self.get_room(room_id) or {}
            if count >= 20:
                raise MemoryValidationError("too many room members (max 20)")
            now = time.time()
            self._conn.execute("INSERT INTO room_members(room_id, bot_id, role, joined_at) VALUES (?,?,?,?)",
                               (int(room_id), bid, str(role or "member")[:32], now))
            self._conn.execute("UPDATE rooms SET revision=revision+1, updated_at=? WHERE id=?", (now, int(room_id)))
            self._conn.commit()
        return self.get_room(room_id) or {}

    def remove_room_member(self, room_id: int, bot_id: str, *, expected_revision: int | None = None) -> dict[str, Any]:
        with self._lock:
            self._check_room_revision(room_id, expected_revision)
            cur = self._conn.execute("DELETE FROM room_members WHERE room_id=? AND bot_id=?",
                                     (int(room_id), str(bot_id or "").strip()))
            if cur.rowcount:
                self._conn.execute("UPDATE rooms SET revision=revision+1, updated_at=? WHERE id=?",
                                   (time.time(), int(room_id)))
                self._conn.commit()
        return self.get_room(room_id) or {}

    def add_room_message(self, room_id: int, sender_type: str, sender_id: str, content: str,
                         mentions: list[str] | None = None, *, now: float | None = None) -> dict[str, Any]:
        room = self.get_room(room_id)
        if room is None:
            raise KeyError(f"room '{room_id}' not found")
        text = redact_secrets(str(content or "").strip())
        if not text:
            raise MemoryValidationError("message content is required")
        if len(text) > 4000:
            raise MemoryValidationError("message is too long (max 4000 characters)")
        stype = str(sender_type or "user").strip().lower()
        if stype not in ("user", "bot", "system"):
            raise MemoryValidationError("invalid sender_type")
        safe_mentions = []
        for m in mentions or []:
            s_m = str(m or "").strip()[:120]
            if s_m and s_m not in safe_mentions:
                safe_mentions.append(s_m)
        ts = float(now if now is not None else time.time())
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO room_messages(room_id, sender_type, sender_id, content, mentions_json, created_at) VALUES (?,?,?,?,?,?)",
                (int(room_id), stype, str(sender_id or "")[:120], text,
                 json.dumps(safe_mentions, ensure_ascii=False), ts),
            )
            self._conn.execute("UPDATE rooms SET updated_at=? WHERE id=?", (ts, int(room_id)))
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM room_messages WHERE id=?", (int(cur.lastrowid),)).fetchone()
            return self._message_dict(row) or {}

    @staticmethod
    def _message_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        try:
            mentions = json.loads(row["mentions_json"] or "[]")
            if not isinstance(mentions, list):
                mentions = []
        except Exception:
            mentions = []
        return {"id": int(row["id"]), "room_id": int(row["room_id"]), "sender_type": row["sender_type"],
                "sender_id": str(row["sender_id"] or ""), "content": str(row["content"] or ""),
                "mentions": mentions, "created_at": float(row["created_at"] or 0.0)}

    def list_room_messages(self, room_id: int, *, limit: int = 100, after_id: int | None = None) -> list[dict[str, Any]]:
        limit_val = max(1, min(500, int(limit or 100)))
        with self._lock:
            if after_id is not None:
                rows = self._conn.execute(
                    "SELECT * FROM room_messages WHERE room_id=? AND id>? ORDER BY id ASC LIMIT ?",
                    (int(room_id), int(after_id), limit_val),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM (SELECT * FROM room_messages WHERE room_id=? ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
                    (int(room_id), limit_val),
                ).fetchall()
            return [self._message_dict(r) for r in rows if r is not None]  # type: ignore[misc]

    def add_room_memory(self, room_id: int, content: str, *, kind: str = "fact", tags: str = "",
                        created_by: str = "", now: float | None = None) -> dict[str, Any]:
        if self.get_room(room_id) is None:
            raise KeyError(f"room '{room_id}' not found")
        text = redact_secrets(str(content or "").strip())
        if not text:
            raise MemoryValidationError("memory content is required")
        if len(text) > 2000:
            raise MemoryValidationError("memory content is too long (max 2000 characters)")
        if contains_secret(str(content or "")):
            raise MemoryValidationError("refusing to store a secret in room memory")
        safe_kind = str(kind or "fact").strip()[:32] or "fact"
        ts = float(now if now is not None else time.time())
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO room_memory(room_id, content, kind, tags, created_by, created_at) VALUES (?,?,?,?,?,?)",
                (int(room_id), text, safe_kind, str(tags or "")[:120], str(created_by or "")[:120], ts),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM room_memory WHERE id=?", (int(cur.lastrowid),)).fetchone()
            return {"id": int(row["id"]), "room_id": int(row["room_id"]), "content": str(row["content"]),
                    "kind": str(row["kind"]), "tags": str(row["tags"]), "created_by": str(row["created_by"]),
                    "created_at": float(row["created_at"] or 0.0)}

    def list_room_memory(self, room_id: int, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM room_memory WHERE room_id=? ORDER BY id DESC LIMIT ?",
                (int(room_id), max(1, min(500, int(limit or 200)))),
            ).fetchall()
            return [{"id": int(r["id"]), "room_id": int(r["room_id"]), "content": str(r["content"]),
                     "kind": str(r["kind"]), "tags": str(r["tags"]), "created_by": str(r["created_by"]),
                     "created_at": float(r["created_at"] or 0.0)} for r in rows]

    def delete_room_memory(self, room_id: int, memory_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM room_memory WHERE id=? AND room_id=?",
                                     (int(memory_id), int(room_id)))
            self._conn.commit()
            return cur.rowcount > 0



    # -- memory conflicts / lineage ------------------------------------------
    def get_memory_conflict(self, conflict_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM memory_conflicts WHERE id=?", (int(conflict_id),)).fetchone()
        if row is None:
            return None
        data = dict(row)
        try:
            data["evidence"] = json.loads(data.pop("evidence_json", "{}") or "{}")
        except Exception:
            data["evidence"] = {}
        return data

    def list_memory_conflicts(self, status: str | None = "pending") -> list[dict[str, Any]]:
        with self._lock:
            if status and str(status).lower() != "all":
                rows = self._conn.execute(
                    "SELECT id FROM memory_conflicts WHERE status=? ORDER BY id DESC", (str(status).lower(),)
                ).fetchall()
            else:
                rows = self._conn.execute("SELECT id FROM memory_conflicts ORDER BY id DESC").fetchall()
        return [c for c in (self.get_memory_conflict(int(r["id"])) for r in rows) if c is not None]

    def memory_lineage_for(self, memory_id: int) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM memory_lineage WHERE new_memory_id=? OR old_memory_id=? ORDER BY id DESC",
                (int(memory_id), int(memory_id)),
            ).fetchall()
        return [dict(r) for r in rows]

    def resolve_memory_conflict(self, conflict_id: int, action: str, *, merged_content: str = "",
                                reviewer: str = "user") -> dict[str, Any]:
        act = str(action or "").strip().lower()
        if act not in ("keep_old", "use_new", "merge"):
            raise MemoryValidationError("action must be keep_old, use_new or merge")
        conflict = self.get_memory_conflict(conflict_id)
        if conflict is None:
            raise MemoryReviewNotFound(f"memory conflict '{conflict_id}' not found")
        if str(conflict.get("status")) != "pending":
            raise MemoryReviewConflict(f"memory conflict '{conflict_id}' is already resolved")
        old = self.get_memory(int(conflict["old_memory_id"]))
        new = self.get_memory(int(conflict["new_memory_id"]))
        if old is None or new is None:
            with self._lock:
                self._conn.execute(
                    "UPDATE memory_conflicts SET status='resolved', resolution=?, resolved_at=? WHERE id=?",
                    (act, time.time(), int(conflict_id)),
                )
                self._conn.commit()
            raise MemoryReviewConflict("linked memory no longer exists")
        now = time.time()
        resolved_memory_id = int(old["id"])
        reviewer_v = str(reviewer or "user").strip()[:100] or "user"
        if act == "keep_old":
            self.delete_memory(int(new["id"]))
            resolved_memory_id = int(old["id"])
        elif act == "use_new":
            with self._lock:
                self._conn.execute(
                    "INSERT OR IGNORE INTO memory_lineage(new_memory_id, old_memory_id, relation, created_at) VALUES (?,?,?,?)",
                    (int(new["id"]), int(old["id"]), "supersedes", now),
                )
                self._conn.commit()
            resolved_memory_id = int(new["id"])
        else:
            content = str(merged_content or "").strip() or (str(old["content"] or "").strip() + "\n" + str(new["content"] or "").strip())
            if contains_secret(content):
                raise MemoryValidationError("refusing to store a secret in merged memory")
            if len(content) > 8000:
                raise MemoryValidationError("merged memory is too long (max 8000 characters)")
            self.update_memory(int(new["id"]), content=content)
            with self._lock:
                self._conn.execute(
                    "INSERT OR IGNORE INTO memory_lineage(new_memory_id, old_memory_id, relation, created_at) VALUES (?,?,?,?)",
                    (int(new["id"]), int(old["id"]), "merged_from", now),
                )
                self._conn.commit()
            resolved_memory_id = int(new["id"])
        with self._lock:
            self._conn.execute(
                "UPDATE memory_conflicts SET status='resolved', resolution=?, resolved_memory_id=?, resolved_at=? WHERE id=?",
                (act, resolved_memory_id, now, int(conflict_id)),
            )
            review_id = conflict.get("review_id")
            if review_id:
                self._conn.execute(
                    "UPDATE memory_reviews SET decision=?, reason=?, reviewer=?, decided_at=? WHERE id=?",
                    ("admitted" if act in ("use_new", "merge") else "refused",
                     f"resolved conflict by {act}", reviewer_v, now, int(review_id)),
                )
            self._conn.commit()
        memory = self.get_memory(resolved_memory_id)
        return {"conflict": self.get_memory_conflict(conflict_id), "action": act,
                "memory": memory, "old_memory": self.get_memory(int(old["id"])),
                "lineage": self.memory_lineage_for(resolved_memory_id)}

    # -- graph (entities/relations with validity) -----------------------------
    def upsert_entity(self, name: str, kind: str = "thing") -> dict[str, Any]:
        raw = str(name or "").strip()
        if not raw or len(raw) > 120:
            raise MemoryValidationError("entity name is required (max 120)")
        norm = normalize_arabic(raw)
        k = str(kind or "thing").strip().lower()[:40] or "thing"
        now = time.time()
        with self._lock:
            row = self._conn.execute("SELECT * FROM memory_entities WHERE normalized_name=? AND kind=?", (norm, k)).fetchone()
            if row is None:
                cur = self._conn.execute(
                    "INSERT INTO memory_entities(name, normalized_name, kind, created_at, updated_at) VALUES (?,?,?,?,?)",
                    (raw[:120], norm, k, now, now),
                )
                self._conn.commit()
                eid = int(cur.lastrowid)
            else:
                eid = int(row["id"])
                self._conn.execute("UPDATE memory_entities SET updated_at=? WHERE id=?", (now, eid))
                self._conn.commit()
            row = self._conn.execute("SELECT * FROM memory_entities WHERE id=?", (eid,)).fetchone()
        return {"id": int(row["id"]), "name": str(row["name"]), "kind": str(row["kind"]),
                "normalized_name": str(row["normalized_name"]), "created_at": float(row["created_at"]),
                "updated_at": float(row["updated_at"])}

    def add_memory_relation(self, source: Any, target: Any, relation_type: str = "related_to", *,
                            source_memory_id: int | None = None, valid_from: float | None = None,
                            valid_to: float | None = None, source_kind: str = "thing",
                            target_kind: str = "thing") -> dict[str, Any]:
        src = source if isinstance(source, dict) else self.upsert_entity(str(source), source_kind)
        dst = target if isinstance(target, dict) else self.upsert_entity(str(target), target_kind)
        rel = str(relation_type or "related_to").strip().lower()[:60] or "related_to"
        now = time.time()
        vf = float(valid_from if valid_from is not None else now)
        vt = float(valid_to) if valid_to is not None else None
        if vt is not None and vt <= vf:
            raise MemoryValidationError("valid_to must be after valid_from")
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO memory_relations(source_entity_id, target_entity_id, relation_type,
                                                 source_memory_id, valid_from, valid_to, created_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (int(src["id"]), int(dst["id"]), rel, int(source_memory_id) if source_memory_id is not None else None,
                 vf, vt, now),
            )
            self._conn.commit()
            rid = int(cur.lastrowid)
        return self.get_memory_relation(rid) or {}

    def get_memory_relation(self, relation_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """SELECT r.*, s.name AS source_name, s.kind AS source_kind,
                          t.name AS target_name, t.kind AS target_kind
                   FROM memory_relations r JOIN memory_entities s ON s.id=r.source_entity_id
                   JOIN memory_entities t ON t.id=r.target_entity_id WHERE r.id=?""",
                (int(relation_id),),
            ).fetchone()
        if row is None:
            return None
        d = dict(row)
        return {"id": int(d["id"]), "source_entity_id": int(d["source_entity_id"]),
                "target_entity_id": int(d["target_entity_id"]), "source": d["source_name"],
                "target": d["target_name"], "relation_type": str(d["relation_type"]),
                "source_memory_id": d["source_memory_id"],
                "valid_from": float(d["valid_from"]), "valid_to": float(d["valid_to"]) if d["valid_to"] is not None else None,
                "created_at": float(d["created_at"])}

    def delete_memory_relation(self, relation_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memory_relations WHERE id=?", (int(relation_id),))
            self._conn.commit()
            return cur.rowcount > 0

    def list_entities(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM memory_entities ORDER BY id DESC LIMIT ?",
                                      (max(1, min(1000, int(limit or 200))),)).fetchall()
        return [{"id": int(r["id"]), "name": str(r["name"]), "kind": str(r["kind"]),
                 "normalized_name": str(r["normalized_name"]), "created_at": float(r["created_at"]),
                 "updated_at": float(r["updated_at"])} for r in rows]

    def delete_entity(self, entity_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memory_entities WHERE id=?", (int(entity_id),))
            self._conn.commit()
            return cur.rowcount > 0

    def get_memory_graph(self, query: str | None = None, *, valid_at: float | None = None,
                         limit: int = 100) -> dict[str, Any]:
        ts = float(valid_at if valid_at is not None else time.time())
        q = normalize_arabic(query or "") if query else ""
        with self._lock:
            ent_rows = self._conn.execute("SELECT * FROM memory_entities ORDER BY id DESC LIMIT ?",
                                          (max(1, min(500, int(limit or 100))),)).fetchall()
            rel_rows = self._conn.execute(
                """SELECT r.*, s.name AS source_name, t.name AS target_name
                   FROM memory_relations r JOIN memory_entities s ON s.id=r.source_entity_id
                   JOIN memory_entities t ON t.id=r.target_entity_id
                   WHERE r.valid_from <= ? AND (r.valid_to IS NULL OR r.valid_to > ?)
                   ORDER BY r.id DESC LIMIT ?""",
                (ts, ts, max(1, min(1000, int(limit or 100) * 5))),
            ).fetchall()
        entities = [{"id": int(r["id"]), "name": str(r["name"]), "kind": str(r["kind"])} for r in ent_rows]
        relations = []
        for r in rel_rows:
            src = str(r["source_name"]); dst = str(r["target_name"])
            if q and q not in normalize_arabic(src) and q not in normalize_arabic(dst) and q not in normalize_arabic(r["relation_type"]):
                continue
            relations.append({"id": int(r["id"]), "source_entity_id": int(r["source_entity_id"]),
                              "target_entity_id": int(r["target_entity_id"]), "source": src, "target": dst,
                              "relation_type": str(r["relation_type"]),
                              "source_memory_id": r["source_memory_id"],
                              "valid_from": float(r["valid_from"]),
                              "valid_to": float(r["valid_to"]) if r["valid_to"] is not None else None})
        if q and not relations:
            entities = [e for e in entities if q in normalize_arabic(e["name"])]
        elif not q:
            pass
        return {"query": query or "", "valid_at": ts, "entities": entities[:limit], "relations": relations[:limit]}

    def graph_relations_for_memories(self, memory_ids: list[int], *, valid_at: float | None = None) -> list[dict[str, Any]]:
        ids = [int(x) for x in memory_ids if str(x).isdigit()][:100]
        if not ids:
            return []
        ts = float(valid_at if valid_at is not None else time.time())
        placeholders = ",".join("?" for _ in ids)
        with self._lock:
            rows = self._conn.execute(
                f"""SELECT r.*, s.name AS source_name, t.name AS target_name
                    FROM memory_relations r JOIN memory_entities s ON s.id=r.source_entity_id
                    JOIN memory_entities t ON t.id=r.target_entity_id
                    WHERE r.source_memory_id IN ({placeholders}) AND r.valid_from <= ?
                      AND (r.valid_to IS NULL OR r.valid_to > ?) ORDER BY r.id DESC LIMIT 50""",
                (*ids, ts, ts),
            ).fetchall()
        return [{"id": int(r["id"]), "source": str(r["source_name"]), "target": str(r["target_name"]),
                 "relation_type": str(r["relation_type"]), "source_memory_id": r["source_memory_id"],
                 "valid_from": float(r["valid_from"]), "valid_to": float(r["valid_to"]) if r["valid_to"] is not None else None}
                for r in rows]

    # -- memory blocks --------------------------------------------------------
    MAX_MEMORY_BLOCK_CHARS = 2000

    @staticmethod
    def _block_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        return {"id": int(row["id"]), "kind": row["kind"], "title": str(row["title"]),
                "content": str(row["content"]), "created_at": float(row["created_at"]),
                "updated_at": float(row["updated_at"])}

    def list_memory_blocks(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM memory_blocks ORDER BY kind, id").fetchall()
        return [self._block_dict(r) for r in rows if r is not None]  # type: ignore[misc]

    def get_memory_block(self, block_id: int) -> dict[str, Any] | None:
        with self._lock:
            return self._block_dict(self._conn.execute("SELECT * FROM memory_blocks WHERE id=?", (int(block_id),)).fetchone())

    def create_memory_block(self, kind: str, title: str, content: str) -> dict[str, Any]:
        k = str(kind or "project").strip().lower()
        if k not in ("persona", "project", "user"):
            raise MemoryValidationError("kind must be persona, project or user")
        title_v = redact_secrets(str(title or "").strip())[:120] or k
        text = str(content or "").strip()
        if not text:
            raise MemoryValidationError("content is required")
        if len(text) > self.MAX_MEMORY_BLOCK_CHARS:
            raise MemoryValidationError(f"block content is too long (max {self.MAX_MEMORY_BLOCK_CHARS})")
        if contains_secret(text):
            raise MemoryValidationError("refusing to store a secret in a memory block")
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO memory_blocks(kind, title, content, created_at, updated_at) VALUES (?,?,?,?,?)",
                (k, title_v, text, now, now),
            )
            self._conn.commit()
            return self._block_dict(self._conn.execute("SELECT * FROM memory_blocks WHERE id=?", (int(cur.lastrowid),)).fetchone()) or {}

    def update_memory_block(self, block_id: int, *, kind: str | None = None, title: str | None = None,
                            content: str | None = None) -> dict[str, Any] | None:
        existing = self.get_memory_block(block_id)
        if existing is None:
            return None
        new_kind = existing["kind"] if kind is None else str(kind).strip().lower()
        if new_kind not in ("persona", "project", "user"):
            raise MemoryValidationError("kind must be persona, project or user")
        new_title = existing["title"] if title is None else (redact_secrets(str(title).strip())[:120] or existing["title"])
        new_content = existing["content"] if content is None else str(content).strip()
        if not new_content:
            raise MemoryValidationError("content is required")
        if len(new_content) > self.MAX_MEMORY_BLOCK_CHARS:
            raise MemoryValidationError(f"block content is too long (max {self.MAX_MEMORY_BLOCK_CHARS})")
        if contains_secret(new_content):
            raise MemoryValidationError("refusing to store a secret in a memory block")
        with self._lock:
            self._conn.execute(
                "UPDATE memory_blocks SET kind=?, title=?, content=?, updated_at=? WHERE id=?",
                (new_kind, new_title, new_content, time.time(), int(block_id)),
            )
            self._conn.commit()
        return self.get_memory_block(block_id)

    def delete_memory_block(self, block_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memory_blocks WHERE id=?", (int(block_id),))
            self._conn.commit()
            return cur.rowcount > 0

    # -- instincts ------------------------------------------------------------
    @staticmethod
    def _instinct_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        try:
            evidence = json.loads(row["evidence_json"] or "[]")
            if not isinstance(evidence, list):
                evidence = []
        except Exception:
            evidence = []
        tags = [t.strip() for t in str(row["tags"] or "").split(",") if t.strip()]
        return {"id": int(row["id"]), "text": str(row["text"]), "tags": tags,
                "scope": str(row["scope"] or "global"), "status": str(row["status"]),
                "confidence": float(row["confidence"] or 0.5), "evidence": evidence,
                "created_at": float(row["created_at"]), "updated_at": float(row["updated_at"])}

    def create_instinct(self, text: str, *, tags: Any = "", scope: str = "global", status: str = "pending",
                        confidence: float = 0.5, evidence: Any = None) -> dict[str, Any]:
        body = redact_secrets(str(text or "").strip())
        if not body:
            raise MemoryValidationError("instinct text is required")
        if len(body) > 1000:
            raise MemoryValidationError("instinct text is too long (max 1000)")
        if contains_secret(str(text or "")):
            raise MemoryValidationError("refusing to store a secret in an instinct")
        if status not in ("pending", "active", "rejected"):
            raise MemoryValidationError("invalid instinct status")
        if isinstance(tags, list):
            tag_text = ",".join(str(t).strip()[:40] for t in tags if str(t).strip())
        else:
            tag_text = ",".join(t.strip()[:40] for t in str(tags or "").split(",") if t.strip())[:400]
        scope_v = str(scope or "global").strip().lower()
        if scope_v not in MEMORY_SCOPES:
            raise MemoryValidationError("invalid instinct scope")
        try:
            conf = max(0.0, min(1.0, float(confidence)))
        except (TypeError, ValueError, OverflowError):
            conf = 0.5
        safe_evidence = self._clean_receipt_value(evidence if isinstance(evidence, list) else [])
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO agent_instincts(text, tags, scope, status, confidence, evidence_json, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (body, tag_text, scope_v, status, conf, json.dumps(safe_evidence, ensure_ascii=False), now, now),
            )
            self._conn.commit()
            return self._instinct_dict(self._conn.execute("SELECT * FROM agent_instincts WHERE id=?", (int(cur.lastrowid),)).fetchone()) or {}

    def get_instinct(self, instinct_id: int) -> dict[str, Any] | None:
        with self._lock:
            return self._instinct_dict(self._conn.execute("SELECT * FROM agent_instincts WHERE id=?", (int(instinct_id),)).fetchone())

    def list_instincts(self, status: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            if status:
                rows = self._conn.execute(
                    "SELECT * FROM agent_instincts WHERE status=? ORDER BY id DESC LIMIT ?",
                    (str(status), max(1, min(500, int(limit or 200)))),
                ).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM agent_instincts ORDER BY id DESC LIMIT ?",
                                          (max(1, min(500, int(limit or 200))),)).fetchall()
        return [self._instinct_dict(r) for r in rows if r is not None]  # type: ignore[misc]

    def review_instinct(self, instinct_id: int, decision: str) -> dict[str, Any] | None:
        dec = str(decision or "").strip().lower()
        if dec not in ("active", "rejected", "pending"):
            raise MemoryValidationError("decision must be active, rejected or pending")
        if self.get_instinct(instinct_id) is None:
            return None
        with self._lock:
            self._conn.execute("UPDATE agent_instincts SET status=?, updated_at=? WHERE id=?",
                               (dec, time.time(), int(instinct_id)))
            self._conn.commit()
        return self.get_instinct(instinct_id)

    def update_instinct(self, instinct_id: int, *, text: str | None = None, tags: Any = None,
                        scope: str | None = None, confidence: float | None = None) -> dict[str, Any] | None:
        current = self.get_instinct(instinct_id)
        if current is None:
            return None
        body = current["text"] if text is None else redact_secrets(str(text).strip())
        if not body or len(body) > 1000:
            raise MemoryValidationError("instinct text is required (max 1000)")
        if contains_secret(str(text or "")):
            raise MemoryValidationError("refusing to store a secret in an instinct")
        if tags is None:
            tag_text = ",".join(current["tags"])
        elif isinstance(tags, list):
            tag_text = ",".join(str(t).strip()[:40] for t in tags if str(t).strip())
        else:
            tag_text = ",".join(t.strip()[:40] for t in str(tags).split(",") if t.strip())[:400]
        scope_v = current["scope"] if scope is None else str(scope).strip().lower()
        if scope_v not in MEMORY_SCOPES:
            raise MemoryValidationError("invalid instinct scope")
        try:
            conf = current["confidence"] if confidence is None else max(0.0, min(1.0, float(confidence)))
        except (TypeError, ValueError, OverflowError):
            conf = current["confidence"]
        with self._lock:
            self._conn.execute(
                "UPDATE agent_instincts SET text=?, tags=?, scope=?, confidence=?, updated_at=? WHERE id=?",
                (body, tag_text, scope_v, conf, time.time(), int(instinct_id)),
            )
            self._conn.commit()
        return self.get_instinct(instinct_id)

    def delete_instinct(self, instinct_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM agent_instincts WHERE id=?", (int(instinct_id),))
            self._conn.commit()
            return cur.rowcount > 0

    def match_instincts(self, query: str, *, tags: Any = None, limit: int = 5) -> list[dict[str, Any]]:
        q = normalize_arabic(query or "")
        tokens = set(re.findall(r"\w+", q))
        extra_tags = set()
        if isinstance(tags, list):
            extra_tags = {normalize_arabic(str(t)) for t in tags if str(t).strip()}
        elif isinstance(tags, str):
            extra_tags = {normalize_arabic(t) for t in tags.split(",") if t.strip()}
        out: list[dict[str, Any]] = []
        for inst in self.list_instincts("active", limit=200):
            inst_tags = [normalize_arabic(t) for t in inst.get("tags") or []]
            if not inst_tags:
                matched = True
            else:
                matched = any(t in extra_tags or (t and t in q) or (t and t in tokens) for t in inst_tags)
            if matched:
                out.append(inst)
            if len(out) >= max(1, min(20, int(limit or 5))):
                break
        return out

    # -- bench / skill versions / reflect material ----------------------------
    def save_bench_run(self, suite: str, *, model: str = "", score: float = 0.0, passed: int = 0,
                       total: int = 0, duration_ms: int = 0, cost_usd: float | None = None,
                       results: Any = None) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO bench_runs(suite, model, score, passed, total, duration_ms, cost_usd, results_json, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (str(suite or "local")[:80], str(model or "")[:160], float(score), int(passed), int(total),
                 int(duration_ms), float(cost_usd) if cost_usd is not None else None,
                 json.dumps(self._clean_receipt_value(results if isinstance(results, list) else []), ensure_ascii=False),
                 now),
            )
            self._conn.commit()
            rid = int(cur.lastrowid)
        return self.get_bench_run(rid) or {}

    def get_bench_run(self, run_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM bench_runs WHERE id=?", (int(run_id),)).fetchone()
        if row is None:
            return None
        d = dict(row)
        try:
            d["results"] = json.loads(d.pop("results_json", "[]") or "[]")
        except Exception:
            d["results"] = []
        return d

    def list_bench_runs(self, limit: int = 20, suite: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if suite:
                rows = self._conn.execute(
                    "SELECT id FROM bench_runs WHERE suite=? ORDER BY id DESC LIMIT ?",
                    (str(suite), max(1, min(100, int(limit or 20)))),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT id FROM bench_runs ORDER BY id DESC LIMIT ?",
                    (max(1, min(100, int(limit or 20))),),
                ).fetchall()
        return [r for r in (self.get_bench_run(int(x["id"])) for x in rows) if r is not None]

    def save_skill_version(self, skill_name: str, *, version: str = "", description: str = "",
                           instructions: str = "", source_draft_id: int | None = None) -> int:
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO skill_versions(skill_name, version, description, instructions, source_draft_id, created_at)
                   VALUES (?,?,?,?,?,?)""",
                (str(skill_name)[:80], str(version or "")[:40], str(description or "")[:1000],
                 str(instructions or ""), int(source_draft_id) if source_draft_id is not None else None, time.time()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_skill_versions(self, skill_name: str, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM skill_versions WHERE skill_name=? ORDER BY id DESC LIMIT ?",
                (str(skill_name)[:80], max(1, min(100, int(limit or 20)))),
            ).fetchall()
        return [dict(r) for r in rows]

    def recent_reflection_material(self, days: int = 7, limit: int = 20) -> dict[str, Any]:
        since = time.time() - max(1, min(365, int(days or 7))) * 86400
        limit_v = max(1, min(100, int(limit or 20)))
        with self._lock:
            memories = self._conn.execute(
                "SELECT id, content, kind, tags, created_at FROM memories WHERE updated_at >= ? ORDER BY updated_at DESC LIMIT ?",
                (since, limit_v),
            ).fetchall()
            summaries = self._conn.execute(
                "SELECT id, session_id, content, title, created_at FROM summaries WHERE created_at >= ? ORDER BY created_at DESC LIMIT ?",
                (since, limit_v),
            ).fetchall()
            receipts = self._conn.execute(
                "SELECT id, session_id, status, user_text, error, tools_json, created_at FROM turn_receipts WHERE created_at >= ? ORDER BY id DESC LIMIT ?",
                (since, limit_v),
            ).fetchall()
        return {"memories": [dict(r) for r in memories], "summaries": [dict(r) for r in summaries],
                "receipts": [dict(r) for r in receipts], "days": days, "since": since}

    def recent_success_evidence(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, session_id, user_text, tools_json, effect_fence_json, created_at FROM turn_receipts WHERE status='succeeded' ORDER BY id DESC LIMIT ?",
                (max(1, min(100, int(limit or 20))),),
            ).fetchall()
        return [dict(r) for r in rows]

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "sessions": int(self._conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]),
                "messages": int(self._conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]),
                "memories": int(self._conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]),
                "summaries": int(self._conn.execute("SELECT COUNT(*) FROM summaries").fetchone()[0]),
            }
