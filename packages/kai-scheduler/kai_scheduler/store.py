"""SQLite-backed store for scheduled KAI tasks."""
from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from croniter import croniter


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
    return None


def validate_schedule(kind: str, expr: str) -> str | None:
    if kind not in ("once", "interval", "cron"):
        return "schedule_type must be once, interval or cron"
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

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name, "prompt": self.prompt,
            "schedule_type": self.schedule_type, "schedule_expr": self.schedule_expr,
            "next_run_at": self.next_run_at, "status": self.status,
            "created_at": self.created_at, "last_run_at": self.last_run_at,
            "run_count": self.run_count, "notify": bool(self.notify),
        }


class SchedulerStore:
    def __init__(self, db_path: str | Path) -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.executescript(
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
                    notify INTEGER NOT NULL DEFAULT 1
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
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- tasks ---------------------------------------------------------------
    def create_task(self, name: str, prompt: str, schedule_type: str, schedule_expr: str, *, notify: bool = True, now: float | None = None) -> TaskRow:
        err = validate_schedule(schedule_type, schedule_expr)
        if err:
            raise ValueError(err)
        if not prompt.strip():
            raise ValueError("prompt is required")
        now = now or time.time()
        next_run = compute_next(schedule_type, schedule_expr, after=now)
        if schedule_type == "once" and next_run is None:
            raise ValueError("the run time must be in the future")
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO tasks(name, prompt, schedule_type, schedule_expr, next_run_at, status, created_at, notify) VALUES (?,?,?,?,?,?,?,?)",
                (name.strip() or "Task", prompt.strip(), schedule_type, str(schedule_expr), next_run, "active", now, int(notify)),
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

    def recover_interrupted(self, now: float | None = None) -> int:
        """Resolve tasks left in 'running' by a crashed process.

        At-most-once: an interrupted run is recorded in the ledger but never re-run.
        A one-shot becomes 'failed'; a recurring task becomes 'active' again with its
        next run recomputed from now.
        """
        now = now if now is not None else time.time()
        with self._lock:
            rows = self._conn.execute("SELECT * FROM tasks WHERE status='running'").fetchall()
            for row in rows:
                t = TaskRow(**dict(row))
                if t.schedule_type == "once":
                    self._conn.execute(
                        "UPDATE tasks SET status='failed', next_run_at=NULL, last_run_at=?, run_count=run_count+1 WHERE id=?",
                        (now, t.id),
                    )
                else:
                    nxt = compute_next(t.schedule_type, t.schedule_expr, after=now)
                    self._conn.execute(
                        "UPDATE tasks SET status='active', next_run_at=?, last_run_at=?, run_count=run_count+1 WHERE id=?",
                        (nxt, now, t.id),
                    )
                self._conn.execute(
                    "INSERT INTO runs(task_id, started_at, finished_at, status, output, error) VALUES (?,?,?,?,?,?)",
                    (t.id, t.last_run_at or now, now, "interrupted", "",
                     "process interrupted before completion; not re-run (at-most-once)"),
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
