"""Unit tests for webhook tokens, rate limiter and scheduler store support."""
from __future__ import annotations

import sqlite3
import time

import pytest

from kai_scheduler import (
    SchedulerStore,
    WEBHOOK_RATE_LIMIT,
    WEBHOOK_RATE_WINDOW,
    WebhookRateLimiter,
    compare_webhook_hash,
    generate_webhook_token,
    hash_webhook_token,
    validate_schedule,
    webhook_last4,
)


def test_token_generation_hash_compare_and_last4():
    tokens = {generate_webhook_token() for _ in range(25)}
    assert len(tokens) == 25
    for token in tokens:
        assert len(token) >= 32
        assert token == token.strip()
        assert "/" not in token or True  # URL-safe characters only
        assert all(ch.isalnum() or ch in "-_" for ch in token)
        digest = hash_webhook_token(token)
        assert len(digest) == 64 and digest == hash_webhook_token(token)
        assert token not in digest
        assert compare_webhook_hash(digest, hash_webhook_token(token)) is True
        assert compare_webhook_hash(digest, hash_webhook_token(token + "x")) is False
        assert compare_webhook_hash("", digest) is False
        assert webhook_last4(token) == token[-4:]
    assert webhook_last4("abc") == "abc" and webhook_last4("") == ""


def test_rate_limiter_per_key_window_and_clock():
    now = [0.0]
    limiter = WebhookRateLimiter(limit=3, window=10.0, clock=lambda: now[0])
    assert [limiter.check("a")[0] for _ in range(3)] == [True, True, True]
    allowed, retry = limiter.check("a")
    assert allowed is False and 0 < retry <= 10.0
    # another key has an independent bucket
    assert limiter.check("b")[0] is True
    now[0] = 9.5
    assert limiter.check("a")[0] is False
    now[0] = 10.0
    assert limiter.check("a")[0] is True
    limiter.reset("a")
    assert limiter.check("a")[0] is True


def test_webhook_schedule_validation_and_store_lifecycle(tmp_path):
    assert validate_schedule("webhook", "") is None
    assert validate_schedule("webhook", "ignored") is None
    store = SchedulerStore(tmp_path / "s.db")
    try:
        t = store.create_task("hook", "do the thing", "webhook", "", webhook_enabled=True)
        assert t.schedule_type == "webhook" and t.status == "active"
        assert t.next_run_at is None and t.webhook_enabled == 1 and t.webhook_token_hash == ""
        d = t.to_dict()
        assert d["webhook_enabled"] is True and d["has_webhook"] is False
        token1 = generate_webhook_token()
        t = store.set_webhook_token(t.id, hash_webhook_token(token1), webhook_last4(token1))
        assert t.webhook_token_hash == hash_webhook_token(token1) and t.webhook_token_last4 == token1[-4:]
        assert t.to_dict()["has_webhook"] is True
        assert token1 not in str(t.to_dict())
        # lookup rejects wrong token and matches right token
        assert store.find_task_by_webhook_token(token1 + "x") is None
        found = store.find_task_by_webhook_token(token1)
        assert found is not None and found.id == t.id
        # database row stores only the hash, and raw db/wal files never contain the plaintext token
        con = sqlite3.connect(tmp_path / "s.db")
        try:
            stored_hash = con.execute("SELECT webhook_token_hash FROM tasks WHERE id=?", (t.id,)).fetchone()[0]
        finally:
            con.close()
        assert stored_hash == hash_webhook_token(token1)
        raw_files = b"".join(p.read_bytes() for p in tmp_path.glob("s.db*"))
        assert token1.encode() not in raw_files
        # update fields, token preserved unless explicitly changed/disabled
        t = store.update_task(t.id, prompt="updated prompt", name="Renamed")
        assert t.prompt == "updated prompt" and t.name == "Renamed"
        assert t.webhook_token_hash == hash_webhook_token(token1)
        t = store.update_task(t.id, webhook_enabled=False)
        assert t.webhook_enabled == 0 and t.webhook_token_hash == ""
        assert store.find_task_by_webhook_token(token1) is None
        t = store.update_task(t.id, webhook_enabled=True)
        assert t.webhook_enabled == 1 and t.webhook_token_hash == ""
        # rotating replaces old token
        token2 = generate_webhook_token()
        t = store.set_webhook_token(t.id, hash_webhook_token(token2), webhook_last4(token2))
        assert store.find_task_by_webhook_token(token1) is None
        assert store.find_task_by_webhook_token(token2).id == t.id
        # delete invalidates token and runs
        assert store.delete_task(t.id) is True
        assert store.find_task_by_webhook_token(token2) is None
        # invalid updates
        t2 = store.create_task("x", "p", "interval", "30")
        with pytest.raises(ValueError):
            store.update_task(t2.id, prompt="   ")
        with pytest.raises(ValueError):
            store.update_task(t2.id, schedule_type="cron", schedule_expr="bad cron")
        with pytest.raises(ValueError):
            store.update_task(t2.id, webhook_enabled="yes")  # type: ignore[arg-type]
        assert store.update_task(99999, name="missing") is None
    finally:
        store.close()


def test_old_scheduler_db_migrates_webhook_columns(tmp_path):
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, prompt TEXT NOT NULL,
            schedule_type TEXT NOT NULL, schedule_expr TEXT NOT NULL, next_run_at REAL,
            status TEXT NOT NULL DEFAULT 'active', created_at REAL NOT NULL, last_run_at REAL,
            run_count INTEGER NOT NULL DEFAULT 0, notify INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL, started_at REAL NOT NULL,
            finished_at REAL, status TEXT NOT NULL, output TEXT NOT NULL DEFAULT '',
            error TEXT NOT NULL DEFAULT '', seen INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO tasks(name, prompt, schedule_type, schedule_expr, next_run_at, status, created_at, notify)
        VALUES ('old', 'legacy prompt', 'interval', '60', 9999999999, 'active', 1, 1);
    """)
    con.commit(); con.close()
    store = SchedulerStore(db)
    try:
        old = store.get_task(1)
        assert old.name == "old" and old.webhook_enabled == 0 and old.webhook_token_hash == ""
        assert old.to_dict()["webhook_enabled"] is False and old.to_dict()["has_webhook"] is False
        token = generate_webhook_token()
        updated = store.set_webhook_token(1, hash_webhook_token(token), webhook_last4(token))
        assert updated is not None and updated.webhook_enabled == 1
        assert store.find_task_by_webhook_token(token).id == 1
        # new tasks still work alongside migrated ones
        new = store.create_task("new", "p", "webhook", "")
        assert new.status == "active" and new.next_run_at is None
    finally:
        store.close()
