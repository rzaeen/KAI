"""Native schema_migrations layer and legacy database compatibility."""
from __future__ import annotations

import sqlite3

import pytest

from kai_agents import PlanStore
from kai_api.container import AppContainer
from kai_core.migrations import (
    MIGRATION_TABLE,
    Migration,
    MigrationError,
    applied_migrations,
    apply_migrations,
    get_schema_version,
)
from kai_memory import MemoryStore
from kai_scheduler import SchedulerStore


def _versions(conn_or_store):
    conn = getattr(conn_or_store, "_conn", conn_or_store)
    return [int(r["version"]) for r in applied_migrations(conn)]


def _table_names(conn):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_core_migration_runner_is_idempotent_and_safe_on_failure():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    try:
        def m1(c):
            c.execute("CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, name TEXT)")

        def m2_bad(c):
            c.execute("CREATE TABLE should_rollback (x INTEGER)")
            raise RuntimeError("secret-ish original error text")

        assert apply_migrations(conn, [Migration(1, "one", m1)]) == [1]
        assert apply_migrations(conn, [Migration(1, "one", m1)]) == []
        assert get_schema_version(conn) == 1
        with pytest.raises(MigrationError) as exc:
            apply_migrations(conn, [Migration(1, "one", m1), Migration(2, "bad", m2_bad)])
        assert "secret-ish" not in str(exc.value)
        assert _versions(conn) == [1]
        # Rolled back bookkeeping: re-running a fixed version 2 applies exactly once.
        assert apply_migrations(conn, [
            Migration(1, "one", m1),
            Migration(2, "two", lambda c: c.execute("CREATE TABLE IF NOT EXISTS two (id INTEGER)")),
        ]) == [2]
        assert _versions(conn) == [1, 2]
        assert apply_migrations(conn, [Migration(1, "one", m1), Migration(2, "two", lambda c: None)]) == []
        assert MIGRATION_TABLE in _table_names(conn)
    finally:
        conn.close()


def test_fresh_stores_create_schema_migrations_idempotently(tmp_path):
    mem_path = tmp_path / "kai.db"
    m = MemoryStore(mem_path)
    assert _versions(m) == [1, 2, 3, 4, 5, 6, 7] and get_schema_version(m._conn) == 7
    assert "session_evidence" in _table_names(m._conn)
    m.close()
    m2 = MemoryStore(mem_path)
    assert _versions(m2) == [1, 2, 3, 4, 5, 6, 7]
    m2.close()

    plan_path = tmp_path / "plans.db"
    p = PlanStore(plan_path)
    assert _versions(p) == [1, 2, 3]
    p.close()
    p2 = PlanStore(plan_path)
    assert _versions(p2) == [1, 2, 3]
    p2.close()

    sched_path = tmp_path / "scheduler.db"
    s = SchedulerStore(sched_path)
    assert _versions(s) == [1, 2, 3, 4]
    s.close()
    s2 = SchedulerStore(sched_path)
    assert _versions(s2) == [1, 2, 3, 4]
    s2.close()


def test_old_kai_db_without_migrations_table_upgrades_preserving_data(tmp_path):
    db = tmp_path / "kai.db"
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT 'New chat',
                               created_at REAL NOT NULL, updated_at REAL NOT NULL);
        CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT,
                               session_id TEXT NOT NULL, role TEXT NOT NULL,
                               content TEXT NOT NULL DEFAULT '', tool_calls TEXT,
                               tool_call_id TEXT, name TEXT, created_at REAL NOT NULL);
        CREATE TABLE memories (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL DEFAULT 'fact',
                               content TEXT NOT NULL, tags TEXT NOT NULL DEFAULT '',
                               created_at REAL NOT NULL, updated_at REAL NOT NULL);
        INSERT INTO sessions(id, title, created_at, updated_at) VALUES ('legacy', 'قديمة', 1, 1);
        INSERT INTO messages(session_id, role, content, created_at) VALUES ('legacy', 'user', 'رسالة قديمة', 2);
        INSERT INTO memories(kind, content, tags, created_at, updated_at)
        VALUES ('fact', 'ذكرى قديمة', 'arch', 1, 1);
    """)
    con.commit(); con.close()

    m = MemoryStore(db)
    try:
        assert _versions(m) == [1, 2, 3, 4, 5, 6, 7]
        assert "session_evidence" in _table_names(m._conn)
        assert m.get_session("legacy")["title"] == "قديمة"
        assert [msg.content for msg in m.get_messages("legacy")] == ["رسالة قديمة"]
        old_mem = m.get_memory(1)
        assert old_mem["content"] == "ذكرى قديمة" and old_mem["scope"] == "global"
        assert m.list_session_evidence("legacy") == []
        # New writes continue to work after the upgrade.
        assert m.add_memory("ذاكرة جديدة") > 0
    finally:
        m.close()


def test_old_plans_db_check_constraint_rebuilt_preserving_rows(tmp_path):
    db = tmp_path / "plans.db"
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE plan_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, goal TEXT NOT NULL, graph_json TEXT NOT NULL,
            max_parallel INTEGER NOT NULL DEFAULT 2,
            status TEXT NOT NULL DEFAULT 'queued'
                CHECK (status IN ('queued','running','completed','verified','reported_done','failed','stopped')),
            error TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, updated_at REAL NOT NULL);
        CREATE TABLE plan_nodes (
            run_id INTEGER NOT NULL REFERENCES plan_runs(id) ON DELETE CASCADE,
            node_id TEXT NOT NULL, title TEXT NOT NULL, prompt TEXT NOT NULL,
            depends_on_json TEXT NOT NULL DEFAULT '[]', verify INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','running','done','failed','skipped')),
            output TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
            evidence_status TEXT NOT NULL DEFAULT '', started_at REAL, finished_at REAL,
            PRIMARY KEY (run_id, node_id));
        CREATE TABLE goal_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, goal TEXT NOT NULL, done_criteria TEXT NOT NULL,
            max_rounds INTEGER NOT NULL DEFAULT 3, max_seconds REAL NOT NULL DEFAULT 300,
            max_tokens INTEGER NOT NULL DEFAULT 50000, used_seconds REAL NOT NULL DEFAULT 0,
            used_tokens INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'queued'
                CHECK (status IN ('queued','running','paused','completed','completed_unverified','failed','stopped')),
            current_round INTEGER NOT NULL DEFAULT 0, approach_history_json TEXT NOT NULL DEFAULT '[]',
            error TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, updated_at REAL NOT NULL);
        CREATE TABLE goal_rounds (
            goal_id INTEGER NOT NULL REFERENCES goal_runs(id) ON DELETE CASCADE,
            round_no INTEGER NOT NULL, approach TEXT NOT NULL DEFAULT 'direct', prompt TEXT NOT NULL DEFAULT '',
            output TEXT NOT NULL DEFAULT '', evidence_status TEXT NOT NULL DEFAULT '',
            ok INTEGER NOT NULL DEFAULT 0, failure_signature TEXT NOT NULL DEFAULT '',
            tokens INTEGER NOT NULL DEFAULT 0, seconds REAL NOT NULL DEFAULT 0,
            started_at REAL, finished_at REAL, PRIMARY KEY (goal_id, round_no));
        INSERT INTO plan_runs(goal, graph_json, status, error, created_at, updated_at)
        VALUES ('قديم', '{}', 'running', '', 1, 1);
        INSERT INTO plan_nodes(run_id, node_id, title, prompt, status, output)
        VALUES (1, 'a', 'A', 'p', 'done', 'kept');
        INSERT INTO goal_runs(goal, done_criteria, status, created_at, updated_at)
        VALUES ('هدف قديم', 'c', 'running', 1, 1);
    """)
    con.commit(); con.close()

    store = PlanStore(db)
    try:
        assert _versions(store) == [1, 2, 3]
        plan = store.get_plan(1)
        assert plan["goal"] == "قديم" and plan["status"] == "running"
        assert plan["nodes"][0]["output"] == "kept"
        assert store.get_goal(1)["goal"] == "هدف قديم"
        assert store.recover_interrupted() == [1]
        assert store.recover_interrupted_goals() == [1]
        assert store.get_plan(1)["status"] == "interrupted"
        assert store.get_goal(1)["status"] == "interrupted"
        assert store.get_plan(1)["nodes"][0]["status"] == "done"
        # update_goal accepts interrupted on the rebuilt table
        assert store.update_goal(1, status="interrupted") is not None
    finally:
        store.close()


def test_old_scheduler_db_and_legacy_tasks_db_upgrade(tmp_path):
    data, ws = tmp_path / "data", tmp_path / "ws"
    data.mkdir(); ws.mkdir()
    old_sql = """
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
        VALUES ('قديمة', 'legacy prompt', 'interval', '60', 9999999999, 'active', 1, 1);
    """
    for filename in ("scheduler.db", "tasks.db"):
        con = sqlite3.connect(data / filename)
        con.executescript(old_sql)
        con.commit(); con.close()

    c = AppContainer(data, ws, start_scheduler=False, start_channels=False, recover_state=False)
    try:
        for filename in ("scheduler.db", "tasks.db"):
            con = sqlite3.connect(data / filename)
            try:
                tables = _table_names(con)
                assert MIGRATION_TABLE in tables
                assert [r["version"] for r in applied_migrations(con)] == [1, 2, 3, 4]
                cols = {r[1] for r in con.execute("PRAGMA table_info(tasks)")}
                assert {"webhook_enabled", "webhook_token_hash", "webhook_token_last4"} <= cols
                row = con.execute("SELECT name, prompt, status FROM tasks WHERE id=1").fetchone()
                assert row == ("قديمة", "legacy prompt", "active")
            finally:
                con.close()
    finally:
        c.memory.close(); c.plans.close(); c.scheduler_store.close(); c.bots.close()
