"""SQLite-backed store for scheduled KAI tasks."""
from __future__ import annotations

import sqlite3
import threading
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from croniter import croniter

from .webhooks import compare_webhook_hash, hash_webhook_token


def compute_next(kind: str, expr: str, *, after: float | None = None) -> float | None:
    """Return the next run timestamp for 'once' (unix ts), 'interval' (seconds) or 'cron'."""
    now = after if after is not None else time.time()
    if kind == "once":
        try:
            ts = float(expr)
        except ValueError:
            return None
        return ts if ts > now else None
    if kind == "interval":
        try:
            sec = float(expr)
        except ValueError:
            return None
        if sec < 5:  # safety floor: never spin faster than every 5 seconds
            sec = 5
        return now + sec
    if kind == "cron":
        try:
            itr = croniter(expr, now)
            return float(itr.get_next(float))
        except Exception:
            return None
    if kind == "webhook":
        return None
    return None


def validate_schedule(kind: str, expr: str) -> str | None:
    if kind not in ("once", "interval", "cron", "webhook"):
        return "schedule_type must be once, interval, cron or webhook"
    if kind == "webhook":
        if expr is None:
            return None
        if not isinstance(expr, str):
            return "for 'webhook' schedule_expr must be a string (usually empty)"
        if len(expr) > 256:
            return "webhook schedule_expr is too long"
        return None
    if kind == "once":
        try:
            float(expr)
        except (TypeError, ValueError):
            return "for 'once' the schedule must be a unix timestamp"
        return None
    if kind == "interval":
        try:
            sec = float(expr)
        except (TypeError, ValueError):
            return "for 'interval' the schedule must be a number of seconds"
        if sec < 5:
            return "interval must be at least 5 seconds"
        return None
    if kind == "cron":
        if not croniter.is_valid(expr):
            return "invalid cron expression"
        return None
    return None


@dataclass
class TaskRow:
    id: int
    name: str
    prompt: str
    schedule_type: str
    schedule_expr: str
    next_run_at: float | None
    status: str
    created_at: float
    last_run_at: float | None
    run_count: int
    notify: int
    webhook_enabled: int = 0
    webhook_token_hash: str = ""
    webhook_token_last4: str = ""
    delivery_channel: str = ""
    delivery_target: str = ""
    missed_policy: str = "run_once"
    missed_grace_seconds: int = 60
    delivery_max_attempts: int = 3
    delivery_retry_backoff: float = 30.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name, "prompt": self.prompt,
            "schedule_type": self.schedule_type, "schedule_expr": self.schedule_expr,
            "next_run_at": self.next_run_at, "status": self.status,
            "created_at": self.created_at, "last_run_at": self.last_run_at,
            "run_count": self.run_count, "notify": bool(self.notify),
            "webhook_enabled": bool(self.webhook_enabled),
            "has_webhook": bool(self.webhook_token_hash),
            "delivery_channel": self.delivery_channel,
            "delivery_target": self.delivery_target,
            "missed_policy": self.missed_policy,
            "missed_grace_seconds": int(self.missed_grace_seconds),
            "delivery_max_attempts": int(self.delivery_max_attempts),
            "delivery_retry_backoff": float(self.delivery_retry_backoff),
        }


class SchedulerStore:
    def __init__(self, db_path: str | Path) -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._migrate()

    def _migrate(self) -> None:
        from kai_core.migrations import Migration, apply_migrations

        def baseline(conn: sqlite3.Connection) -> None:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    schedule_type TEXT NOT NULL,
                    schedule_expr TEXT NOT NULL,
                    next_run_at REAL,
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at REAL NOT NULL,
                    last_run_at REAL,
                    run_count INTEGER NOT NULL DEFAULT 0,
                    notify INTEGER NOT NULL DEFAULT 1,
                    webhook_enabled INTEGER NOT NULL DEFAULT 0,
                    webhook_token_hash TEXT NOT NULL DEFAULT '',
                    webhook_token_last4 TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id INTEGER NOT NULL,
                    started_at REAL NOT NULL,
                    finished_at REAL,
                    status TEXT NOT NULL,
                    output TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    seen INTEGER NOT NULL DEFAULT 0
                );
                """
            )

        def legacy_webhook_columns(conn: sqlite3.Connection) -> None:
            task_cols = {row["name"] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()}
            for col, ddl in (
                ("webhook_enabled", "INTEGER NOT NULL DEFAULT 0"),
                ("webhook_token_hash", "TEXT NOT NULL DEFAULT ''"),
                ("webhook_token_last4", "TEXT NOT NULL DEFAULT ''"),
            ):
                if col not in task_cols:
                    conn.execute(f"ALTER TABLE tasks ADD COLUMN {col} {ddl}")

        def delivery_columns(conn: sqlite3.Connection) -> None:
            task_cols = {row["name"] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()}
            for col, ddl in (
                ("delivery_channel", "TEXT NOT NULL DEFAULT ''"),
                ("delivery_target", "TEXT NOT NULL DEFAULT ''"),
                ("missed_policy", "TEXT NOT NULL DEFAULT 'run_once'"),
                ("missed_grace_seconds", "INTEGER NOT NULL DEFAULT 60"),
            ):
                if col not in task_cols:
                    conn.execute(f"ALTER TABLE tasks ADD COLUMN {col} {ddl}")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS deliveries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id INTEGER NOT NULL,
                    task_id INTEGER NOT NULL,
                    channel TEXT NOT NULL,
                    target TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 1,
                    max_attempts INTEGER NOT NULL DEFAULT 3,
                    next_retry_at REAL,
                    error TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    finished_at REAL,
                    UNIQUE(run_id, channel, target)
                );
                CREATE INDEX IF NOT EXISTS idx_deliveries_task ON deliveries(task_id);
                """
            )

        def delivery_retry_columns(conn: sqlite3.Connection) -> None:
            task_cols = {row["name"] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()}
            for col, ddl in (
                ("delivery_max_attempts", "INTEGER NOT NULL DEFAULT 3"),
                ("delivery_retry_backoff", "REAL NOT NULL DEFAULT 30.0"),
            ):
                if col not in task_cols:
                    conn.execute(f"ALTER TABLE tasks ADD COLUMN {col} {ddl}")
            deliv_cols = {row["name"] for row in conn.execute("PRAGMA table_info(deliveries)").fetchall()}
            for col, ddl in (
                ("max_attempts", "INTEGER NOT NULL DEFAULT 3"),
                ("next_retry_at", "REAL"),
            ):
                if col not in deliv_cols:
                    conn.execute(f"ALTER TABLE deliveries ADD COLUMN {col} {ddl}")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_deliveries_retry ON deliveries(status, next_retry_at)")

        apply_migrations(
            self._conn,
            [
                Migration(1, "baseline_schema", baseline),
                Migration(2, "webhook_columns", legacy_webhook_columns),
                Migration(3, "delivery_ledger", delivery_columns),
                Migration(4, "delivery_retry", delivery_retry_columns),
            ],
        )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- tasks ---------------------------------------------------------------
    def create_task(self, name: str, prompt: str, schedule_type: str, schedule_expr: str, *,
                    notify: bool = True, now: float | None = None,
                    webhook_enabled: bool = False, webhook_token_hash: str = "",
                    webhook_token_last4: str = "", delivery_channel: str = "",
                    delivery_target: str = "", missed_policy: str = "run_once",
                    missed_grace_seconds: int = 60, delivery_max_attempts: int = 3,
                    delivery_retry_backoff: float = 30.0) -> TaskRow:
        err = validate_schedule(schedule_type, schedule_expr)
        if err:
            raise ValueError(err)
        if not prompt.strip():
            raise ValueError("prompt is required")
        if len(prompt.strip()) > 20000:
            raise ValueError("prompt is too long (max 20000 characters)")
        now = now or time.time()
        next_run = compute_next(schedule_type, schedule_expr, after=now)
        if schedule_type == "once" and next_run is None:
            raise ValueError("the run time must be in the future")
        if schedule_type == "webhook":
            next_run = None
        hook_enabled = bool(webhook_enabled) or schedule_type == "webhook"
        hook_hash = str(webhook_token_hash or "") if hook_enabled else ""
        hook_last4 = str(webhook_token_last4 or "") if hook_hash else ""
        delivery_channel = str(delivery_channel or "").strip().lower()
        if delivery_channel and not re.match(r"^[a-z0-9_-]{1,32}$", delivery_channel):
            raise ValueError("invalid delivery_channel")
        delivery_target = str(delivery_target or "").strip()
        if delivery_channel and not delivery_target:
            raise ValueError("delivery_target is required when delivery_channel is set")
        if len(delivery_target) > 200:
            raise ValueError("delivery_target is too long")
        if missed_policy not in ("run_once", "skip"):
            raise ValueError("missed_policy must be run_once or skip")
        if isinstance(missed_grace_seconds, bool) or not isinstance(missed_grace_seconds, int) or not (0 <= missed_grace_seconds <= 86400):
            raise ValueError("missed_grace_seconds must be between 0 and 86400")
        if isinstance(delivery_max_attempts, bool) or not isinstance(delivery_max_attempts, int) or not (1 <= delivery_max_attempts <= 10):
            raise ValueError("delivery_max_attempts must be between 1 and 10")
        if isinstance(delivery_retry_backoff, bool) or not isinstance(delivery_retry_backoff, (int, float)) or not (0.0 <= float(delivery_retry_backoff) <= 3600.0):
            raise ValueError("delivery_retry_backoff must be between 0 and 3600 seconds")
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO tasks(name, prompt, schedule_type, schedule_expr, next_run_at, status,
                                     created_at, notify, webhook_enabled, webhook_token_hash, webhook_token_last4,
                                     delivery_channel, delivery_target, missed_policy, missed_grace_seconds,
                                     delivery_max_attempts, delivery_retry_backoff)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (name.strip() or "Task", prompt.strip(), schedule_type, str(schedule_expr or ""), next_run,
                 "active", now, int(notify), int(hook_enabled), hook_hash, hook_last4,
                 delivery_channel, delivery_target, missed_policy, missed_grace_seconds,
                 delivery_max_attempts, float(delivery_retry_backoff)),
            )
            self._conn.commit()
            return self.get_task(int(cur.lastrowid))  # type: ignore[return-value]

    def get_task(self, task_id: int) -> TaskRow | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            return TaskRow(**dict(row)) if row else None

    def list_tasks(self) -> list[TaskRow]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM tasks ORDER BY created_at DESC").fetchall()
            return [TaskRow(**dict(r)) for r in rows]

    def update_task(self, task_id: int, **fields: Any) -> TaskRow | None:
        """Update editable task fields; unknown keys are rejected by callers.

        Supports name, prompt, schedule_type, schedule_expr, notify, webhook_enabled,
        webhook_token_hash, webhook_token_last4. Token fields are never exposed.
        """
        task = self.get_task(task_id)
        if task is None:
            return None
        name = task.name
        prompt = task.prompt
        schedule_type = task.schedule_type
        schedule_expr = task.schedule_expr
        notify = task.notify
        webhook_enabled = int(task.webhook_enabled)
        token_hash = task.webhook_token_hash
        token_last4 = task.webhook_token_last4
        delivery_channel = task.delivery_channel
        delivery_target = task.delivery_target
        missed_policy = task.missed_policy
        missed_grace = task.missed_grace_seconds
        delivery_max_attempts = task.delivery_max_attempts
        delivery_retry_backoff = task.delivery_retry_backoff
        recompute = False
        if "name" in fields and fields["name"] is not None:
            if not isinstance(fields["name"], str):
                raise ValueError("name must be a string")
            name = fields["name"].strip()[:200] or "Task"
        if "prompt" in fields and fields["prompt"] is not None:
            if not isinstance(fields["prompt"], str) or not fields["prompt"].strip():
                raise ValueError("prompt is required")
            if len(fields["prompt"].strip()) > 20000:
                raise ValueError("prompt is too long (max 20000 characters)")
            prompt = fields["prompt"].strip()
        if "schedule_type" in fields and fields["schedule_type"] is not None:
            if not isinstance(fields["schedule_type"], str):
                raise ValueError("schedule_type must be a string")
            if fields["schedule_type"] != schedule_type:
                recompute = True
            schedule_type = fields["schedule_type"].strip()
            if schedule_type == "webhook":
                webhook_enabled = 1
                if "schedule_expr" not in fields or fields.get("schedule_expr") is None:
                    schedule_expr = ""
        if "schedule_expr" in fields and fields["schedule_expr"] is not None:
            if not isinstance(fields["schedule_expr"], str):
                raise ValueError("schedule_expr must be a string")
            if fields["schedule_expr"] != schedule_expr:
                recompute = True
            schedule_expr = fields["schedule_expr"]
        if "notify" in fields and fields["notify"] is not None:
            if not isinstance(fields["notify"], (bool, int)):
                raise ValueError("notify must be a boolean")
            notify = int(bool(fields["notify"]))
        if "webhook_enabled" in fields and fields["webhook_enabled"] is not None:
            if not isinstance(fields["webhook_enabled"], bool):
                raise ValueError("webhook_enabled must be a boolean")
            webhook_enabled = int(fields["webhook_enabled"])
            if not webhook_enabled:
                token_hash = ""
                token_last4 = ""
        if "webhook_token_hash" in fields and fields["webhook_token_hash"] is not None:
            token_hash = str(fields["webhook_token_hash"])
            token_last4 = str(fields.get("webhook_token_last4") or "")
            if token_hash:
                webhook_enabled = 1
        if "delivery_channel" in fields and fields["delivery_channel"] is not None:
            if not isinstance(fields["delivery_channel"], str):
                raise ValueError("delivery_channel must be a string")
            delivery_channel = fields["delivery_channel"].strip().lower()
            if delivery_channel and not re.match(r"^[a-z0-9_-]{1,32}$", delivery_channel):
                raise ValueError("invalid delivery_channel")
        if "delivery_target" in fields and fields["delivery_target"] is not None:
            if not isinstance(fields["delivery_target"], str):
                raise ValueError("delivery_target must be a string")
            delivery_target = fields["delivery_target"].strip()
            if len(delivery_target) > 200:
                raise ValueError("delivery_target is too long")
        if delivery_channel and not delivery_target:
            raise ValueError("delivery_target is required when delivery_channel is set")
        if "missed_policy" in fields and fields["missed_policy"] is not None:
            if fields["missed_policy"] not in ("run_once", "skip"):
                raise ValueError("missed_policy must be run_once or skip")
            missed_policy = str(fields["missed_policy"])
        if "missed_grace_seconds" in fields and fields["missed_grace_seconds"] is not None:
            val = fields["missed_grace_seconds"]
            if isinstance(val, bool) or not isinstance(val, int) or not (0 <= val <= 86400):
                raise ValueError("missed_grace_seconds must be between 0 and 86400")
            missed_grace = val
        if "delivery_max_attempts" in fields and fields["delivery_max_attempts"] is not None:
            val = fields["delivery_max_attempts"]
            if isinstance(val, bool) or not isinstance(val, int) or not (1 <= val <= 10):
                raise ValueError("delivery_max_attempts must be between 1 and 10")
            delivery_max_attempts = val
        if "delivery_retry_backoff" in fields and fields["delivery_retry_backoff"] is not None:
            val = fields["delivery_retry_backoff"]
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not (0.0 <= float(val) <= 3600.0):
                raise ValueError("delivery_retry_backoff must be between 0 and 3600 seconds")
            delivery_retry_backoff = float(val)
        err = validate_schedule(schedule_type, schedule_expr)
        if err:
            raise ValueError(err)
        next_run = task.next_run_at
        if recompute or schedule_type == "webhook":
            if schedule_type == "webhook":
                next_run = None
            else:
                next_run = compute_next(schedule_type, schedule_expr, after=time.time())
                if schedule_type == "once" and next_run is None:
                    raise ValueError("the run time must be in the future")
        with self._lock:
            self._conn.execute(
                """UPDATE tasks SET name=?, prompt=?, schedule_type=?, schedule_expr=?, next_run_at=?,
                                    notify=?, webhook_enabled=?, webhook_token_hash=?, webhook_token_last4=?,
                                    delivery_channel=?, delivery_target=?, missed_policy=?, missed_grace_seconds=?,
                                    delivery_max_attempts=?, delivery_retry_backoff=?
                   WHERE id=?""",
                (name, prompt, schedule_type, schedule_expr, next_run, int(notify), int(webhook_enabled),
                 token_hash, token_last4, delivery_channel, delivery_target, missed_policy, missed_grace,
                 delivery_max_attempts, delivery_retry_backoff, task_id),
            )
            self._conn.commit()
        return self.get_task(task_id)

    def set_webhook_token(self, task_id: int, token_hash: str, token_last4: str = "",
                          *, enabled: bool = True) -> TaskRow | None:
        if not self.get_task(task_id):
            return None
        with self._lock:
            self._conn.execute(
                "UPDATE tasks SET webhook_enabled=?, webhook_token_hash=?, webhook_token_last4=? WHERE id=?",
                (int(bool(enabled)), str(token_hash or ""), str(token_last4 or ""), task_id),
            )
            self._conn.commit()
        return self.get_task(task_id)

    def clear_webhook_token(self, task_id: int) -> TaskRow | None:
        if not self.get_task(task_id):
            return None
        with self._lock:
            self._conn.execute(
                """UPDATE tasks SET webhook_enabled=0, webhook_token_hash='', webhook_token_last4=''
                   WHERE id=?""",
                (task_id,),
            )
            self._conn.commit()
        return self.get_task(task_id)

    def find_task_by_webhook_token(self, token: str) -> TaskRow | None:
        """Constant-time verification across all stored webhook hashes."""
        if not isinstance(token, str) or not token:
            return None
        candidate = hash_webhook_token(token)
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM tasks WHERE webhook_token_hash <> '' ORDER BY id"
            ).fetchall()
        found: TaskRow | None = None
        for row in rows:
            stored = str(row["webhook_token_hash"] or "")
            matched = compare_webhook_hash(stored, candidate)
            if matched and found is None:
                found = TaskRow(**dict(row))
        return found

    get_task_by_webhook_hash = find_task_by_webhook_token

    def claim_task(self, task_id: int, *, allow_states: tuple[str, ...] = ("active",)) -> bool:
        """Atomically move a task to 'running' and clear its next run (at-most-once).

        The UPDATE ... WHERE status IN (...) is a single SQLite statement, so two
        tickers sharing the database file cannot both claim the same task. A crash
        after this point leaves the task 'running' (never re-fired); recover_interrupted()
        resolves it on the next start.
        """
        states = tuple(allow_states) or ("active",)
        placeholders = ",".join("?" for _ in states)
        with self._lock:
            cur = self._conn.execute(
                f"UPDATE tasks SET status='running', next_run_at=NULL WHERE id=? AND status IN ({placeholders})",
                (task_id, *states),
            )
            self._conn.commit()
            return cur.rowcount == 1

    def recover_interrupted(self, now: float | None = None, *, include_queued: bool = True) -> int:
        """Resolve tasks left in 'running' by a crashed process.

        At-most-once: an interrupted run is recorded in the ledger but never re-run.
        A one-shot becomes 'failed'; a recurring task becomes 'active' again with its
        next run recomputed from now.
        """
        now = now if now is not None else time.time()
        with self._lock:
            states = "('running','queued')" if include_queued else "('running')"
            rows = self._conn.execute(
                f"SELECT * FROM tasks WHERE status IN {states} ORDER BY id ASC"
            ).fetchall()
            for row in rows:
                t = TaskRow(**dict(row))
                was_queued = str(t.status) == "queued"
                if t.schedule_type == "once":
                    self._conn.execute(
                        "UPDATE tasks SET status='failed', next_run_at=NULL, last_run_at=?, run_count=run_count+1 WHERE id=?",
                        (now, t.id),
                    )
                else:
                    nxt = None if t.schedule_type == "webhook" else compute_next(t.schedule_type, t.schedule_expr, after=now)
                    self._conn.execute(
                        "UPDATE tasks SET status='active', next_run_at=?, last_run_at=?, run_count=run_count+1 WHERE id=?",
                        (nxt, now, t.id),
                    )
                error = (
                    "interrupted: process stopped while queued before completion; not re-run (at-most-once)"
                    if was_queued else
                    "interrupted: process stopped before completion; not re-run (at-most-once)"
                )
                self._conn.execute(
                    "INSERT INTO runs(task_id, started_at, finished_at, status, output, error) VALUES (?,?,?,?,?,?)",
                    (t.id, t.last_run_at or now, now, "interrupted", "", error),
                )
            self._conn.commit()
            return len(rows)

    def due_tasks(self, now: float | None = None) -> list[TaskRow]:
        now = now or time.time()
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM tasks WHERE status='active' AND next_run_at IS NOT NULL AND next_run_at <= ? ORDER BY next_run_at",
                (now,),
            ).fetchall()
            return [TaskRow(**dict(r)) for r in rows]

    def pause_task(self, task_id: int) -> bool:
        with self._lock:
            return self._conn.execute("UPDATE tasks SET status='paused' WHERE id=? AND status='active'", (task_id,)).rowcount > 0

    def resume_task(self, task_id: int, now: float | None = None) -> TaskRow | None:
        now = now or time.time()
        task = self.get_task(task_id)
        if not task:
            return None
        if task.status not in ("paused", "failed"):
            return task
        if task.schedule_type == "webhook":
            nxt = None
        else:
            nxt = task.next_run_at if (task.next_run_at and task.next_run_at > now) else compute_next(task.schedule_type, task.schedule_expr, after=now)
            if nxt is None and task.schedule_type == "once":
                raise ValueError("one-shot task time has passed; create a new task")
        with self._lock:
            self._conn.execute("UPDATE tasks SET status='active', next_run_at=? WHERE id=?", (nxt, task_id))
            self._conn.commit()
        return self.get_task(task_id)

    def delete_task(self, task_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM tasks WHERE id=?", (task_id,))
            self._conn.execute("DELETE FROM runs WHERE task_id=?", (task_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def mark_finished(self, task_id: int, *, next_run_at: float | None, status: str, run_at: float) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE tasks SET next_run_at=?, status=?, last_run_at=?, run_count=run_count+1 WHERE id=?",
                (next_run_at, status, run_at, task_id),
            )
            self._conn.commit()

    # -- delivery ledger -----------------------------------------------------
    def claim_delivery(self, run_id: int, task_id: int, channel: str, target: str, *,
                       max_attempts: int = 3) -> int | None:
        """Atomically claim one delivery per (run, channel, target); None if already claimed."""
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                """INSERT OR IGNORE INTO deliveries(run_id, task_id, channel, target, status, attempts,
                                                     max_attempts, created_at)
                   VALUES (?,?,?,?,'pending',1,?,?)""",
                (int(run_id), int(task_id), str(channel or ""), str(target or ""),
                 max(1, min(10, int(max_attempts or 3))), now),
            )
            self._conn.commit()
            if cur.rowcount != 1:
                return None
            return int(cur.lastrowid)

    def finish_delivery(self, delivery_id: int, ok: bool, error: str = "") -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE deliveries SET status=?, error=?, finished_at=?, next_retry_at=NULL WHERE id=?",
                ("delivered" if ok else "failed", str(error or "")[:500], time.time(), int(delivery_id)),
            )
            self._conn.commit()

    def get_delivery(self, delivery_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM deliveries WHERE id=?", (int(delivery_id),)).fetchone()
            return dict(row) if row else None

    def record_delivery_failure(self, delivery_id: int, error: str, *, now: float | None = None,
                                backoff: float = 30.0) -> dict[str, Any] | None:
        ts = float(now if now is not None else time.time())
        with self._lock:
            row = self._conn.execute("SELECT * FROM deliveries WHERE id=?", (int(delivery_id),)).fetchone()
            if row is None:
                return None
            attempts = int(row["attempts"] or 1)
            max_attempts = int(row["max_attempts"] or 3)
            if attempts >= max_attempts:
                self._conn.execute(
                    "UPDATE deliveries SET status='failed', error=?, finished_at=?, next_retry_at=NULL WHERE id=?",
                    (str(error or "")[:500], ts, int(delivery_id)),
                )
            else:
                delay = max(0.0, min(3600.0, float(backoff or 0.0) * (2 ** (attempts - 1))))
                self._conn.execute(
                    "UPDATE deliveries SET status='retrying', attempts=attempts+1, error=?, "
                    "next_retry_at=?, finished_at=NULL WHERE id=?",
                    (str(error or "")[:500], ts + delay, int(delivery_id)),
                )
            self._conn.commit()
            out = self._conn.execute("SELECT * FROM deliveries WHERE id=?", (int(delivery_id),)).fetchone()
            return dict(out) if out else None

    def due_deliveries(self, now: float | None = None, limit: int = 50) -> list[dict[str, Any]]:
        ts = float(now if now is not None else time.time())
        with self._lock:
            rows = self._conn.execute(
                """SELECT * FROM deliveries
                   WHERE status='retrying' AND next_retry_at IS NOT NULL AND next_retry_at <= ?
                     AND attempts <= max_attempts
                   ORDER BY next_retry_at ASC LIMIT ?""",
                (ts, max(1, min(200, int(limit or 50)))),
            ).fetchall()
            return [dict(r) for r in rows]

    def claim_retry_delivery(self, delivery_id: int, now: float | None = None) -> bool:
        ts = float(now if now is not None else time.time())
        with self._lock:
            cur = self._conn.execute(
                """UPDATE deliveries SET status='sending'
                   WHERE id=? AND status='retrying' AND next_retry_at IS NOT NULL
                     AND next_retry_at <= ? AND attempts <= max_attempts""",
                (int(delivery_id), ts),
            )
            self._conn.commit()
            return cur.rowcount == 1

    def get_run(self, run_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM runs WHERE id=?", (int(run_id),)).fetchone()
            return dict(row) if row else None

    def list_deliveries(self, *, task_id: int | None = None, run_id: int | None = None,
                        limit: int = 100) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if task_id is not None:
            clauses.append("task_id=?")
            params.append(int(task_id))
        if run_id is not None:
            clauses.append("run_id=?")
            params.append(int(run_id))
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(max(1, min(500, int(limit or 100))))
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM deliveries {where} ORDER BY id DESC LIMIT ?", params
            ).fetchall()
            return [dict(r) for r in rows]

    # -- runs ----------------------------------------------------------------
    def add_run(self, task_id: int, started_at: float, finished_at: float, status: str, output: str, error: str = "") -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO runs(task_id, started_at, finished_at, status, output, error) VALUES (?,?,?,?,?,?)",
                (task_id, started_at, finished_at, status, output[:20000], error[:4000]),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_runs(self, task_id: int | None = None, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            if task_id is not None:
                rows = self._conn.execute("SELECT * FROM runs WHERE task_id=? ORDER BY id DESC LIMIT ?", (task_id, limit)).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    def unseen_runs(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT r.*, t.name AS task_name FROM runs r LEFT JOIN tasks t ON t.id=r.task_id WHERE r.seen=0 ORDER BY r.id ASC").fetchall()
            return [dict(r) for r in rows]

    def mark_runs_seen(self, ids: list[int]) -> None:
        if not ids:
            return
        with self._lock:
            self._conn.executemany("UPDATE runs SET seen=1 WHERE id=?", [(i,) for i in ids])
            self._conn.commit()
