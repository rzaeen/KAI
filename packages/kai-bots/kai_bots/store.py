"""SQLite store for KAI bots, channel bindings and bot-session links.

The tables live in the same ``kai.db`` as sessions/messages so foreign keys
can enforce that ``bot_sessions.session_id`` references a real session and
that deleting a bot or a session cleans up its links. Schema creation is
idempotent and upgrades an existing KAI database in place.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .errors import (
    BotConflictError,
    BotNotFoundError,
    BotValidationError,
)
from .profile import BotProfile, default_bot_profile


def _json_list(value: Any) -> str:
    return json.dumps(list(value or []), ensure_ascii=False)


def _json_optional_list(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(list(value), ensure_ascii=False)


def _parse_json(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, (list, dict)):
        return value
    try:
        parsed = json.loads(value)
    except Exception:
        return default
    return default if not isinstance(parsed, type(default)) else parsed


class BotStore:
    def __init__(self, db_path: str | Path, *, ensure_default: bool = True) -> None:
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._migrate()
        if ensure_default:
            self._ensure_default_builtin()

    def _ensure_default_builtin(self) -> None:
        try:
            if self.get_default_bot() is None:
                self.create_bot(default_bot_profile())
        except Exception:
            # An existing non-default row using slug "default" wins; the
            # service layer will report a clear conflict if it cannot migrate.
            pass

    # ------------------------------------------------------------ schema
    def _migrate(self) -> None:
        c = self._conn
        # Match MemoryStore's minimal sessions schema so a standalone BotStore
        # can be used in tests and during upgrades before MemoryStore opens.
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT 'New chat',
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                source TEXT NOT NULL DEFAULT 'chat'
            );
            CREATE TABLE IF NOT EXISTS bots (
                id TEXT PRIMARY KEY,
                slug TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                avatar TEXT NOT NULL DEFAULT '',
                persona TEXT NOT NULL DEFAULT '',
                provider TEXT,
                model TEXT,
                skill_names TEXT NOT NULL DEFAULT '[]',
                disabled_skills TEXT NOT NULL DEFAULT '[]',
                allowed_tools TEXT,
                workspace_subdir TEXT,
                language TEXT NOT NULL DEFAULT 'ar',
                approval_policy TEXT NOT NULL DEFAULT 'inherit',
                channels TEXT NOT NULL DEFAULT '[]',
                is_default INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_bots_slug ON bots(slug);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_bots_one_default ON bots(is_default) WHERE is_default = 1;
            CREATE TABLE IF NOT EXISTS bot_channels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                bot_id TEXT NOT NULL REFERENCES bots(id) ON DELETE CASCADE,
                channel TEXT NOT NULL,
                external_bot_id TEXT,
                chat_id TEXT,
                created_at REAL NOT NULL,
                UNIQUE(channel, external_bot_id),
                UNIQUE(channel, chat_id),
                CHECK (external_bot_id IS NOT NULL OR chat_id IS NOT NULL)
            );
            CREATE INDEX IF NOT EXISTS idx_bot_channels_bot ON bot_channels(bot_id);
            CREATE TABLE IF NOT EXISTS bot_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                bot_id TEXT NOT NULL REFERENCES bots(id) ON DELETE CASCADE,
                channel TEXT NOT NULL DEFAULT 'chat',
                chat_id TEXT NOT NULL DEFAULT '',
                session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                UNIQUE(bot_id, channel, chat_id),
                UNIQUE(session_id)
            );
            CREATE INDEX IF NOT EXISTS idx_bot_sessions_bot ON bot_sessions(bot_id);
            CREATE INDEX IF NOT EXISTS idx_bot_sessions_session ON bot_sessions(session_id);
            """
        )
        cols = {row["name"] for row in c.execute("PRAGMA table_info(sessions)").fetchall()}
        if "source" not in cols:
            c.execute("ALTER TABLE sessions ADD COLUMN source TEXT NOT NULL DEFAULT 'chat'")
        c.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------ bots CRUD
    @staticmethod
    def _row_to_profile(row: sqlite3.Row) -> BotProfile:
        data = dict(row)
        allowed_raw = data.get("allowed_tools")
        allowed: list[str] | None
        if allowed_raw is None:
            allowed = None
        else:
            parsed = _parse_json(allowed_raw, [])
            allowed = list(parsed) if isinstance(parsed, list) else []
        return BotProfile(
            id=str(data.get("id") or ""),
            slug=str(data.get("slug") or ""),
            name=str(data.get("name") or ""),
            title=str(data.get("title") or ""),
            description=str(data.get("description") or ""),
            avatar=str(data.get("avatar") or ""),
            persona=str(data.get("persona") or ""),
            provider=data.get("provider") or None,
            model=data.get("model") or None,
            skill_names=list(_parse_json(data.get("skill_names"), [])),
            disabled_skills=list(_parse_json(data.get("disabled_skills"), [])),
            allowed_tools=allowed,
            workspace_subdir=data.get("workspace_subdir") or None,
            language=str(data.get("language") or "ar"),
            approval_policy=str(data.get("approval_policy") or "inherit"),
            channels=list(_parse_json(data.get("channels"), [])),
            is_default=bool(data.get("is_default")),
            created_at=float(data.get("created_at") or 0.0),
            updated_at=float(data.get("updated_at") or 0.0),
        )

    @staticmethod
    def _profile_params(profile: BotProfile) -> tuple[Any, ...]:
        return (
            profile.id, profile.slug, profile.name, profile.title, profile.description,
            profile.avatar, profile.persona, profile.provider, profile.model,
            _json_list(profile.skill_names), _json_list(profile.disabled_skills),
            _json_optional_list(profile.allowed_tools), profile.workspace_subdir,
            profile.language, profile.approval_policy, _json_list(profile.channels),
            1 if profile.is_default else 0, profile.created_at, profile.updated_at,
        )

    def create_bot(self, profile: BotProfile) -> BotProfile:
        now = time.time()
        profile.created_at = float(profile.created_at or now)
        profile.updated_at = float(profile.updated_at or profile.created_at)
        with self._lock:
            try:
                self._conn.execute(
                    """INSERT INTO bots(
                           id, slug, name, title, description, avatar, persona, provider, model,
                           skill_names, disabled_skills, allowed_tools, workspace_subdir,
                           language, approval_policy, channels, is_default, created_at, updated_at
                       ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    self._profile_params(profile),
                )
                self._conn.commit()
            except sqlite3.IntegrityError as exc:
                self._conn.rollback()
                msg = str(exc).lower()
                if "slug" in msg:
                    raise BotConflictError(f"bot slug '{profile.slug}' already exists") from None
                if "is_default" in msg:
                    raise BotConflictError("a default bot already exists") from None
                raise BotConflictError("bot id or slug already exists") from None
        return self.get_bot(profile.id) or profile

    def update_bot(self, profile: BotProfile) -> BotProfile:
        profile.updated_at = time.time()
        with self._lock:
            try:
                cur = self._conn.execute(
                    """UPDATE bots SET
                           slug=?, name=?, title=?, description=?, avatar=?, persona=?,
                           provider=?, model=?, skill_names=?, disabled_skills=?,
                           allowed_tools=?, workspace_subdir=?, language=?, approval_policy=?,
                           channels=?, is_default=?, updated_at=?
                       WHERE id=?""",
                    (
                        profile.slug, profile.name, profile.title, profile.description,
                        profile.avatar, profile.persona, profile.provider, profile.model,
                        _json_list(profile.skill_names), _json_list(profile.disabled_skills),
                        _json_optional_list(profile.allowed_tools), profile.workspace_subdir,
                        profile.language, profile.approval_policy, _json_list(profile.channels),
                        1 if profile.is_default else 0, profile.updated_at, profile.id,
                    ),
                )
                self._conn.commit()
                if cur.rowcount == 0:
                    raise BotNotFoundError(f"bot '{profile.id}' not found")
            except sqlite3.IntegrityError as exc:
                self._conn.rollback()
                msg = str(exc).lower()
                if "slug" in msg:
                    raise BotConflictError(f"bot slug '{profile.slug}' already exists") from None
                if "is_default" in msg:
                    raise BotConflictError("a default bot already exists") from None
                raise BotConflictError("bot slug already exists") from None
        return self.get_bot(profile.id) or profile

    def get_bot(self, bot_id: str) -> BotProfile | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM bots WHERE id=?", (str(bot_id),)).fetchone()
            return self._row_to_profile(row) if row else None

    def get_bot_by_slug(self, slug: str) -> BotProfile | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM bots WHERE slug=?", (str(slug),)).fetchone()
            return self._row_to_profile(row) if row else None

    def get_default_bot(self) -> BotProfile | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM bots WHERE is_default=1 LIMIT 1").fetchone()
            return self._row_to_profile(row) if row else None

    # Friendly aliases
    get_default = get_default_bot

    def ensure_default(self, profile: BotProfile | None = None) -> BotProfile:
        return self.ensure_default_bot(profile or default_bot_profile())

    def list_bots(self) -> list[BotProfile]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM bots ORDER BY is_default DESC, created_at ASC, slug ASC"
            ).fetchall()
            return [self._row_to_profile(r) for r in rows]

    def delete_bot(self, bot_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM bots WHERE id=?", (str(bot_id),))
            self._conn.commit()
            return cur.rowcount > 0

    def ensure_default_bot(self, profile: BotProfile) -> BotProfile:
        existing = self.get_default_bot()
        if existing is not None:
            return existing
        if not profile.is_default:
            raise BotValidationError("default profile must have is_default=True")
        try:
            return self.create_bot(profile)
        except BotConflictError:
            existing = self.get_default_bot()
            if existing is not None:
                return existing
            raise

    # ------------------------------------------------------------ channel bindings
    def _channel_row(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "bot_id": str(row["bot_id"]),
            "channel": str(row["channel"]),
            "external_bot_id": row["external_bot_id"],
            "chat_id": row["chat_id"],
            "created_at": float(row["created_at"] or 0.0),
        }

    def bind_channel(self, bot_id: str, channel: str, *, external_bot_id: str | None = None,
                     chat_id: str | None = None) -> dict[str, Any]:
        channel = str(channel or "").strip().lower()
        if not channel:
            raise BotValidationError("channel is required")
        ext = None if external_bot_id in (None, "") else str(external_bot_id)
        chat = None if chat_id in (None, "") else str(chat_id)
        if ext is None and chat is None:
            raise BotValidationError("external_bot_id or chat_id is required")
        with self._lock:
            if self._conn.execute("SELECT id FROM bots WHERE id=?", (str(bot_id),)).fetchone() is None:
                raise BotNotFoundError(f"bot '{bot_id}' not found")
            rows = self._conn.execute(
                """SELECT * FROM bot_channels
                   WHERE channel=? AND (
                       (? IS NOT NULL AND external_bot_id=?) OR
                       (? IS NOT NULL AND chat_id=?)
                   )""",
                (channel, ext, ext, chat, chat),
            ).fetchall()
            same_bot_rows = [r for r in rows if str(r["bot_id"]) == str(bot_id)]
            conflict_rows = [r for r in rows if str(r["bot_id"]) != str(bot_id)]
            if conflict_rows:
                raise BotConflictError(f"channel '{channel}' binding already belongs to another bot")
            # Exact existing row: idempotent.
            for r in same_bot_rows:
                if (ext is None or r["external_bot_id"] == ext) and (chat is None or r["chat_id"] == chat):
                    return self._channel_row(r)
            # Same bot extends an existing row that only had the other identifier.
            if len(same_bot_rows) == 1:
                r = same_bot_rows[0]
                new_ext = ext if ext is not None else r["external_bot_id"]
                new_chat = chat if chat is not None else r["chat_id"]
                try:
                    self._conn.execute(
                        "UPDATE bot_channels SET external_bot_id=?, chat_id=? WHERE id=?",
                        (new_ext, new_chat, int(r["id"])),
                    )
                    self._conn.commit()
                except sqlite3.IntegrityError:
                    self._conn.rollback()
                    raise BotConflictError(f"channel '{channel}' binding already belongs to another bot") from None
                row = self._conn.execute("SELECT * FROM bot_channels WHERE id=?", (int(r["id"]),)).fetchone()
                return self._channel_row(row)
            now = time.time()
            try:
                cur = self._conn.execute(
                    "INSERT INTO bot_channels(bot_id, channel, external_bot_id, chat_id, created_at) VALUES (?,?,?,?,?)",
                    (str(bot_id), channel, ext, chat, now),
                )
                self._conn.commit()
            except sqlite3.IntegrityError:
                self._conn.rollback()
                raise BotConflictError(f"channel '{channel}' binding already exists") from None
            row = self._conn.execute("SELECT * FROM bot_channels WHERE id=?", (int(cur.lastrowid),)).fetchone()
            return self._channel_row(row)

    def find_bot_for_external(self, channel: str, external_bot_id: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT bot_id FROM bot_channels WHERE channel=? AND external_bot_id=? LIMIT 1",
                (str(channel or "").strip().lower(), str(external_bot_id)),
            ).fetchone()
            return str(row["bot_id"]) if row else None

    def find_bot_for_chat(self, channel: str, chat_id: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT bot_id FROM bot_channels WHERE channel=? AND chat_id=? LIMIT 1",
                (str(channel or "").strip().lower(), str(chat_id)),
            ).fetchone()
            return str(row["bot_id"]) if row else None

    def list_channels(self, bot_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if bot_id is None:
                rows = self._conn.execute("SELECT * FROM bot_channels ORDER BY channel, id").fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM bot_channels WHERE bot_id=? ORDER BY channel, id", (str(bot_id),)
                ).fetchall()
            return [self._channel_row(r) for r in rows]

    def delete_channel(self, binding_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM bot_channels WHERE id=?", (int(binding_id),))
            self._conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------ session links
    def link_session(self, bot_id: str, channel: str, chat_id: str, session_id: str) -> dict[str, Any]:
        channel = str(channel or "chat").strip().lower() or "chat"
        chat = str(chat_id or "")
        sid = str(session_id or "")
        if not sid:
            raise BotValidationError("session_id is required")
        with self._lock:
            if self._conn.execute("SELECT id FROM bots WHERE id=?", (str(bot_id),)).fetchone() is None:
                raise BotNotFoundError(f"bot '{bot_id}' not found")
            if self._conn.execute("SELECT id FROM sessions WHERE id=?", (sid,)).fetchone() is None:
                raise BotValidationError(f"session '{sid}' not found")
            existing_slot = self._conn.execute(
                "SELECT * FROM bot_sessions WHERE bot_id=? AND channel=? AND chat_id=?",
                (str(bot_id), channel, chat),
            ).fetchone()
            if existing_slot is not None:
                if str(existing_slot["session_id"]) == sid:
                    return dict(existing_slot)
                raise BotConflictError("this conversation is already linked to another session")
            existing_session = self._conn.execute(
                "SELECT * FROM bot_sessions WHERE session_id=?", (sid,)
            ).fetchone()
            if existing_session is not None:
                raise BotConflictError("session is already linked to another bot or conversation")
            now = time.time()
            try:
                cur = self._conn.execute(
                    "INSERT INTO bot_sessions(bot_id, channel, chat_id, session_id, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                    (str(bot_id), channel, chat, sid, now, now),
                )
                self._conn.commit()
            except sqlite3.IntegrityError:
                self._conn.rollback()
                raise BotConflictError("session link conflicts with an existing link") from None
            row = self._conn.execute("SELECT * FROM bot_sessions WHERE id=?", (int(cur.lastrowid),)).fetchone()
            return dict(row)

    def get_session_for_channel(self, bot_id: str, channel: str, chat_id: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT session_id FROM bot_sessions WHERE bot_id=? AND channel=? AND chat_id=? LIMIT 1",
                (str(bot_id), str(channel or "chat").strip().lower() or "chat", str(chat_id or "")),
            ).fetchone()
            return str(row["session_id"]) if row else None

    def get_session_owner(self, session_id: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT bot_id FROM bot_sessions WHERE session_id=? LIMIT 1", (str(session_id),)
            ).fetchone()
            return str(row["bot_id"]) if row else None

    def session_owner_map(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT session_id, bot_id FROM bot_sessions").fetchall()
            return {str(r["session_id"]): str(r["bot_id"]) for r in rows}

    def list_bot_sessions(self, bot_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM bot_sessions WHERE bot_id=? ORDER BY updated_at DESC, id DESC", (str(bot_id),)
            ).fetchall()
            return [dict(r) for r in rows]

    def unlink_session(self, session_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM bot_sessions WHERE session_id=?", (str(session_id),))
            self._conn.commit()
            return cur.rowcount > 0
