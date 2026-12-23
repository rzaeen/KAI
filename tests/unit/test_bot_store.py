"""BotStore schema, unique constraints, migrations, resolution and session links."""
from __future__ import annotations

import sqlite3
import time

import pytest

from kai_bots import (
    BotConflictError,
    BotNotFoundError,
    BotProfile,
    BotResolver,
    BotStore,
    default_bot_profile,
)
from kai_memory import MemoryStore

TABLES = {"bots", "bot_channels", "bot_sessions"}


def profile(bid, slug=None, *, default=False, **kw):
    now = time.time()
    data = dict(id=bid, slug=slug or bid, name=kw.pop("name", bid.title()),
                is_default=default, created_at=now, updated_at=now)
    data.update(kw)
    return BotProfile(**data)


def db_conn(path):
    c = sqlite3.connect(str(path))
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c


def test_store_creates_tables_and_crud(tmp_path):
    db = tmp_path / "kai.db"
    store = BotStore(db)
    try:
        with sqlite3.connect(str(db)) as raw:
            names = {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            assert TABLES <= names
            bot_cols = {r[1] for r in raw.execute("PRAGMA table_info(bots)")}
            assert {"id", "slug", "name", "persona", "provider", "model", "skill_names",
                    "disabled_skills", "allowed_tools", "workspace_subdir", "language",
                    "approval_policy", "channels", "is_default", "created_at", "updated_at"} <= bot_cols
        default = store.ensure_default_bot(default_bot_profile())
        assert default.id == "default" and default.is_default
        # second ensure returns existing, never duplicates
        assert store.ensure_default_bot(default_bot_profile()).id == "default"
        p = profile("bot-a", "alpha-bot", skill_names=["daily-digest"], allowed_tools=None,
                    workspace_subdir="work", channels=["telegram"])
        created = store.create_bot(p)
        assert created.id == "bot-a" and created.slug == "alpha-bot"
        assert created.skill_names == ["daily-digest"] and created.allowed_tools is None
        assert created.workspace_subdir == "work"
        fetched = store.get_bot("bot-a")
        assert fetched.slug == "alpha-bot" and fetched.name == "Bot-A"
        assert store.get_bot_by_slug("alpha-bot").id == "bot-a"
        assert [b.id for b in store.list_bots()][0] == "default"
        fetched.title = "عنوان محدث"
        fetched.allowed_tools = ["file_manager"]
        fetched.updated_at = 0
        updated = store.update_bot(fetched)
        assert updated.title == "عنوان محدث" and updated.allowed_tools == ["file_manager"]
        assert updated.updated_at > 0
        with pytest.raises(BotNotFoundError):
            store.update_bot(BotProfile(id="ghost", slug="ghost", name="ghost"))
        assert store.delete_bot("bot-a") is True
        assert store.get_bot("bot-a") is None
        assert store.delete_bot("bot-a") is False
    finally:
        store.close()


def test_unique_slug_default_and_channel_and_session_constraints(tmp_path):
    db = tmp_path / "kai.db"
    store = BotStore(db)
    try:
        store.ensure_default_bot(default_bot_profile())
        store.create_bot(profile("bot-a", "alpha"))
        store.create_bot(profile("bot-b", "beta"))
        with pytest.raises(BotConflictError, match="slug"):
            store.create_bot(profile("bot-c", "alpha"))
        with pytest.raises(BotConflictError):
            store.create_bot(profile("bot-second-default", "second", default=True))

        # channel bindings: unique (channel, external_bot_id) and (channel, chat_id)
        store.bind_channel("bot-a", "telegram", external_bot_id="ext-1", chat_id="chat-1")
        same = store.bind_channel("bot-a", "telegram", external_bot_id="ext-1", chat_id="chat-1")
        assert same["bot_id"] == "bot-a"
        assert store.find_bot_for_external("telegram", "ext-1") == "bot-a"
        assert store.find_bot_for_chat("telegram", "chat-1") == "bot-a"
        with pytest.raises(BotConflictError):
            store.bind_channel("bot-b", "telegram", external_bot_id="ext-1")
        with pytest.raises(BotConflictError):
            store.bind_channel("bot-b", "telegram", chat_id="chat-1")
        # another channel/chat is fine; another bot's chat is fine
        store.bind_channel("bot-b", "telegram", chat_id="chat-2")
        assert store.find_bot_for_chat("telegram", "chat-2") == "bot-b"
        with pytest.raises(sqlite3.IntegrityError):
            with sqlite3.connect(str(db)) as raw:
                raw.execute("INSERT INTO bot_channels(bot_id, channel, external_bot_id, created_at) VALUES (?,?,?,?)",
                            ("bot-b", "telegram", "ext-1", time.time()))

        # bot_sessions links require a real session and enforce unique keys
        with sqlite3.connect(str(db)) as raw:
            raw.execute("INSERT INTO sessions(id, title, created_at, updated_at, source) VALUES (?,?,?,?,?)",
                        ("s1", "One", time.time(), time.time(), "chat"))
            raw.execute("INSERT INTO sessions(id, title, created_at, updated_at, source) VALUES (?,?,?,?,?)",
                        ("s2", "Two", time.time(), time.time(), "chat"))
        link = store.link_session("bot-a", "chat", "s1", "s1")
        assert link["session_id"] == "s1" and link["bot_id"] == "bot-a"
        assert store.link_session("bot-a", "chat", "s1", "s1")["session_id"] == "s1"
        assert store.get_session_for_channel("bot-a", "chat", "s1") == "s1"
        assert store.get_session_owner("s1") == "bot-a"
        assert store.session_owner_map() == {"s1": "bot-a"}
        with pytest.raises(BotConflictError):
            store.link_session("bot-a", "chat", "s1", "s2")   # slot already linked
        with pytest.raises(BotConflictError):
            store.link_session("bot-b", "chat", "s1", "s1")   # session already linked
        with pytest.raises(BotConflictError):
            store.link_session("bot-b", "telegram", "x", "s1")  # session already linked
        with pytest.raises(Exception):
            store.link_session("bot-b", "chat", "s2", "missing-session")
        store.link_session("bot-b", "chat", "s2", "s2")
        # direct duplicate slot rejected by UNIQUE constraint
        with sqlite3.connect(str(db)) as raw:
            with pytest.raises(sqlite3.IntegrityError):
                raw.execute(
                    "INSERT INTO bot_sessions(bot_id, channel, chat_id, session_id, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                    ("bot-a", "chat", "s1", "s2", time.time(), time.time()),
                )
        # delete bot cascades channels and session links, not sessions
        store.delete_bot("bot-a")
        assert store.list_channels("bot-a") == []
        assert store.get_session_owner("s1") is None
        assert store.list_bot_sessions("bot-a") == []
        # deleting a session cascades its bot_sessions row
        raw = db_conn(db)
        try:
            raw.execute("DELETE FROM sessions WHERE id='s2'")
            raw.commit()
        finally:
            raw.close()
        assert store.get_session_owner("s2") is None
        assert store.list_bot_sessions("bot-b") == []
    finally:
        store.close()


def test_store_migrates_existing_memory_db_and_preserves_sessions(tmp_path):
    db = tmp_path / "kai.db"
    mem = MemoryStore(db)
    mem.ensure_session("legacy", "قديم")
    mem.add_message("legacy", __import__("kai_core").Message(role="user", content="مرحبا"))
    store = BotStore(db)
    try:
        assert mem.get_session("legacy")["title"] == "قديم"
        assert len(mem.get_messages("legacy")) == 1
        store.ensure_default_bot(default_bot_profile())
        from kai_core.types import Message
        mem.ensure_session("new-session", "جديد")
        store.link_session("default", "chat", "new-session", "new-session")
        assert store.get_session_owner("new-session") == "default"
        mem.delete_session("new-session")
        assert store.get_session_owner("new-session") is None
    finally:
        store.close()
        mem.close()


def test_resolver_precedence_and_errors(tmp_path):
    store = BotStore(tmp_path / "kai.db")
    try:
        default = store.ensure_default_bot(default_bot_profile())
        a = store.create_bot(profile("bot-a", "alpha"))
        b = store.create_bot(profile("bot-b", "beta"))
        store.bind_channel("bot-a", "telegram", external_bot_id="ext-a")
        store.bind_channel("bot-b", "telegram", chat_id="chat-b")
        resolver = BotResolver(store)
        assert resolver.resolve(None).id == default.id
        assert resolver.resolve("bot-a").id == "bot-a"
        assert resolver.resolve("beta").id == "bot-b"
        assert resolver.resolve(None, channel="telegram", external_bot_id="ext-a", chat_id="chat-b").id == "bot-a"
        assert resolver.resolve(None, channel="telegram", external_bot_id="missing", chat_id="chat-b").id == "bot-b"
        assert resolver.resolve(None, channel="telegram", chat_id="unknown").id == default.id
        assert resolver.resolve("bot-b", channel="telegram", external_bot_id="ext-a").id == "bot-b"
        with pytest.raises(BotNotFoundError):
            resolver.resolve("ghost")
        assert resolver.resolve_id("alpha") == "bot-a"
    finally:
        store.close()
