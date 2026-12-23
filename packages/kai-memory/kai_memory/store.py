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
        c = self._conn
        c.executescript(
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
                updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS summaries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at REAL NOT NULL
            );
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
        # migration for databases created before sessions.source existed
        cols = {row["name"] for row in c.execute("PRAGMA table_info(sessions)").fetchall()}
        if "source" not in cols:
            c.execute("ALTER TABLE sessions ADD COLUMN source TEXT NOT NULL DEFAULT 'chat'")
        c.commit()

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
            self._conn.commit()
            return cur.rowcount > 0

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

    def get_messages(self, session_id: str, limit: int | None = None) -> list[Message]:
        with self._lock:
            if limit:
                rows = self._conn.execute(
                    "SELECT * FROM (SELECT * FROM messages WHERE session_id=? ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
                    (session_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM messages WHERE session_id=? ORDER BY id ASC", (session_id,)).fetchall()
        return [Message.from_dict(dict(r)) for r in rows]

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
    def add_memory(self, content: str, kind: str = "fact", tags: str = "") -> int:
        text = (content or "").strip()
        if not text:
            raise ValueError("memory content is empty")
        if contains_secret(text):
            raise ValueError("refusing to store a secret (API key, token or password) in memory")
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO memories(kind, content, tags, created_at, updated_at) VALUES (?,?,?,?,?)",
                (kind or "fact", text, tags or "", now, now),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_memories(self, kind: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if kind:
                rows = self._conn.execute("SELECT * FROM memories WHERE kind=? ORDER BY updated_at DESC", (kind,)).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM memories ORDER BY updated_at DESC").fetchall()
            return [dict(r) for r in rows]

    def get_memory(self, memory_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
            return dict(row) if row else None

    def update_memory(self, memory_id: int, *, content: str | None = None, kind: str | None = None, tags: str | None = None) -> dict[str, Any] | None:
        existing = self.get_memory(memory_id)
        if not existing:
            return None
        new_content = existing["content"] if content is None else content.strip()
        if content is not None and not new_content:
            raise ValueError("memory content is empty")
        if content is not None and contains_secret(new_content):
            raise ValueError("refusing to store a secret (API key, token or password) in memory")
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

    def search_memories(self, query: str, limit: int = 5, kind: str | None = None) -> list[dict[str, Any]]:
        q = _fts_query(query)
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
                    sql += " ORDER BY updated_at DESC LIMIT ?"
                    params.append(limit)
                    rows = self._conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    # -- summaries -----------------------------------------------------------
    def add_summary(self, session_id: str, content: str) -> int:
        if contains_secret(content):
            raise ValueError("refusing to store a secret in a summary")
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO summaries(session_id, content, created_at) VALUES (?,?,?)",
                (session_id, content, time.time()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_summaries(self, session_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if session_id:
                rows = self._conn.execute("SELECT * FROM summaries WHERE session_id=? ORDER BY id DESC", (session_id,)).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM summaries ORDER BY id DESC").fetchall()
            return [dict(r) for r in rows]

    def delete_summary(self, summary_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM summaries WHERE id=?", (summary_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "sessions": int(self._conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]),
                "messages": int(self._conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]),
                "memories": int(self._conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]),
                "summaries": int(self._conn.execute("SELECT COUNT(*) FROM summaries").fetchone()[0]),
            }
