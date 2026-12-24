"""SQLite store for TaskGraph plan runs and node states (plans.db)."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .graph import GraphValidationError, TaskGraph, validate_graph

RUN_STATUSES = ("queued", "running", "completed", "verified", "reported_done", "failed", "stopped")
NODE_STATUSES = ("pending", "running", "done", "failed", "skipped")
TERMINAL_RUN_STATUSES = ("completed", "verified", "reported_done", "failed", "stopped")

GOAL_STATUSES = ("queued", "running", "paused", "completed", "completed_unverified", "failed", "stopped")
TERMINAL_GOAL_STATUSES = ("completed", "completed_unverified", "failed", "stopped")
GOAL_APPROACHES = ("direct", "stepwise", "verify-first")
DEFAULT_GOAL_MAX_ROUNDS = 3
DEFAULT_GOAL_MAX_SECONDS = 300
DEFAULT_GOAL_MAX_TOKENS = 50000
MIN_GOAL_MAX_ROUNDS, MAX_GOAL_MAX_ROUNDS = 1, 10
MIN_GOAL_MAX_SECONDS, MAX_GOAL_MAX_SECONDS = 30, 3600
MIN_GOAL_MAX_TOKENS, MAX_GOAL_MAX_TOKENS = 1000, 500000

_UNSET = object()


class GoalValidationError(ValueError):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class GoalNotFound(KeyError):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message

    def __str__(self) -> str:
        return self.message


class GoalStateError(RuntimeError):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _validate_goal_status(status: str) -> str:
    if status not in GOAL_STATUSES and status != "interrupted":
        raise ValueError(f"unsupported goal status '{status}'")
    return status


def validate_goal_input(goal: Any, done_criteria: Any, *,
                        max_rounds: Any = DEFAULT_GOAL_MAX_ROUNDS,
                        max_seconds: Any = DEFAULT_GOAL_MAX_SECONDS,
                        max_tokens: Any = DEFAULT_GOAL_MAX_TOKENS) -> dict[str, Any]:
    if not isinstance(goal, str):
        raise GoalValidationError("goal must be a string")
    goal_text = goal.strip()
    if not (1 <= len(goal_text) <= 2000):
        raise GoalValidationError("goal must be 1-2000 characters")
    if not isinstance(done_criteria, str):
        raise GoalValidationError("done_criteria must be a string")
    criteria_text = done_criteria.strip()
    if not (1 <= len(criteria_text) <= 2000):
        raise GoalValidationError("done_criteria must be 1-2000 characters")
    if isinstance(max_rounds, bool) or not isinstance(max_rounds, int):
        raise GoalValidationError("max_rounds must be an integer between 1 and 10")
    if not (MIN_GOAL_MAX_ROUNDS <= max_rounds <= MAX_GOAL_MAX_ROUNDS):
        raise GoalValidationError("max_rounds must be between 1 and 10")
    if isinstance(max_seconds, bool) or not isinstance(max_seconds, (int, float)):
        raise GoalValidationError("max_seconds must be a number between 30 and 3600")
    if not (MIN_GOAL_MAX_SECONDS <= float(max_seconds) <= MAX_GOAL_MAX_SECONDS):
        raise GoalValidationError("max_seconds must be between 30 and 3600")
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int):
        raise GoalValidationError("max_tokens must be an integer between 1000 and 500000")
    if not (MIN_GOAL_MAX_TOKENS <= max_tokens <= MAX_GOAL_MAX_TOKENS):
        raise GoalValidationError("max_tokens must be between 1000 and 500000")
    return {
        "goal": goal_text,
        "done_criteria": criteria_text,
        "max_rounds": int(max_rounds),
        "max_seconds": float(max_seconds),
        "max_tokens": int(max_tokens),
    }


class PlanNotFound(KeyError):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message

    def __str__(self) -> str:
        return self.message


def _validate_run_status(status: str) -> str:
    if status not in RUN_STATUSES and status != "interrupted":
        raise ValueError(f"unsupported plan status '{status}'")
    return status


def _validate_node_status(status: str) -> str:
    if status not in NODE_STATUSES:
        raise ValueError(f"unsupported node status '{status}'")
    return status


class PlanStore:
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

    # -- schema migrations ---------------------------------------------------
    def _migrate(self) -> None:
        from kai_core.migrations import Migration, apply_migrations

        plan_runs_sql = """CREATE TABLE IF NOT EXISTS {name} (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    goal TEXT NOT NULL,
                    graph_json TEXT NOT NULL,
                    max_parallel INTEGER NOT NULL DEFAULT 2,
                    status TEXT NOT NULL DEFAULT 'queued'
                        CHECK (status IN ('queued','running','interrupted','completed','verified','reported_done','failed','stopped')),
                    error TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )"""
        goal_runs_sql = """CREATE TABLE IF NOT EXISTS {name} (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    goal TEXT NOT NULL,
                    done_criteria TEXT NOT NULL,
                    max_rounds INTEGER NOT NULL DEFAULT 3,
                    max_seconds REAL NOT NULL DEFAULT 300,
                    max_tokens INTEGER NOT NULL DEFAULT 50000,
                    used_seconds REAL NOT NULL DEFAULT 0,
                    used_tokens INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'queued'
                        CHECK (status IN ('queued','running','interrupted','paused','completed','completed_unverified','failed','stopped')),
                    current_round INTEGER NOT NULL DEFAULT 0,
                    approach_history_json TEXT NOT NULL DEFAULT '[]',
                    error TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )"""

        def baseline(conn: sqlite3.Connection) -> None:
            conn.executescript(
                plan_runs_sql.format(name="plan_runs") + """;
                CREATE TABLE IF NOT EXISTS plan_nodes (
                    run_id INTEGER NOT NULL REFERENCES plan_runs(id) ON DELETE CASCADE,
                    node_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    depends_on_json TEXT NOT NULL DEFAULT '[]',
                    verify INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending','running','done','failed','skipped')),
                    output TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    evidence_status TEXT NOT NULL DEFAULT '',
                    started_at REAL,
                    finished_at REAL,
                    PRIMARY KEY (run_id, node_id)
                );
                CREATE INDEX IF NOT EXISTS idx_plan_nodes_run ON plan_nodes(run_id);
                CREATE INDEX IF NOT EXISTS idx_plan_runs_created ON plan_runs(created_at);
                """ + goal_runs_sql.format(name="goal_runs") + """;
                CREATE TABLE IF NOT EXISTS goal_rounds (
                    goal_id INTEGER NOT NULL REFERENCES goal_runs(id) ON DELETE CASCADE,
                    round_no INTEGER NOT NULL,
                    approach TEXT NOT NULL DEFAULT 'direct',
                    prompt TEXT NOT NULL DEFAULT '',
                    output TEXT NOT NULL DEFAULT '',
                    evidence_status TEXT NOT NULL DEFAULT '',
                    ok INTEGER NOT NULL DEFAULT 0,
                    failure_signature TEXT NOT NULL DEFAULT '',
                    tokens INTEGER NOT NULL DEFAULT 0,
                    seconds REAL NOT NULL DEFAULT 0,
                    started_at REAL,
                    finished_at REAL,
                    PRIMARY KEY (goal_id, round_no)
                );
                CREATE INDEX IF NOT EXISTS idx_goal_rounds_goal ON goal_rounds(goal_id, round_no);
                CREATE INDEX IF NOT EXISTS idx_goal_runs_created ON goal_runs(created_at);
                """
            )

        def rebuild_old_checks(conn: sqlite3.Connection) -> None:
            # Old databases have CHECK constraints without 'interrupted'. Rebuild
            # the parent tables in place while preserving every row and the
            # child foreign keys (which reference the final table names).
            def needs_rebuild(table: str) -> bool:
                row = conn.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
                ).fetchone()
                return bool(row and "'interrupted'" not in str(row["sql"] or ""))

            plan_cols = ["id", "goal", "graph_json", "max_parallel", "status", "error", "created_at", "updated_at"]
            goal_cols = ["id", "goal", "done_criteria", "max_rounds", "max_seconds", "max_tokens",
                         "used_seconds", "used_tokens", "status", "current_round",
                         "approach_history_json", "error", "created_at", "updated_at"]
            if not (needs_rebuild("plan_runs") or needs_rebuild("goal_runs")):
                return
            conn.commit()
            conn.execute("PRAGMA foreign_keys=OFF")
            try:
                if needs_rebuild("plan_runs"):
                    conn.execute("DROP TABLE IF EXISTS plan_runs__migration")
                    conn.execute(plan_runs_sql.format(name="plan_runs__migration"))
                    conn.execute(
                        f"INSERT INTO plan_runs__migration({','.join(plan_cols)}) "
                        f"SELECT {','.join(plan_cols)} FROM plan_runs"
                    )
                    conn.execute("DROP TABLE plan_runs")
                    conn.execute("ALTER TABLE plan_runs__migration RENAME TO plan_runs")
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_plan_runs_created ON plan_runs(created_at)")
                if needs_rebuild("goal_runs"):
                    conn.execute("DROP TABLE IF EXISTS goal_runs__migration")
                    conn.execute(goal_runs_sql.format(name="goal_runs__migration"))
                    conn.execute(
                        f"INSERT INTO goal_runs__migration({','.join(goal_cols)}) "
                        f"SELECT {','.join(goal_cols)} FROM goal_runs"
                    )
                    conn.execute("DROP TABLE goal_runs")
                    conn.execute("ALTER TABLE goal_runs__migration RENAME TO goal_runs")
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_goal_runs_created ON goal_runs(created_at)")
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                try:
                    conn.execute("PRAGMA foreign_keys=ON")
                except Exception:
                    pass

        def subagent_tables(conn: sqlite3.Connection) -> None:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS subagent_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    parent_session_id TEXT NOT NULL DEFAULT '',
                    child_session_id TEXT NOT NULL UNIQUE,
                    task TEXT NOT NULL,
                    profile_name TEXT NOT NULL DEFAULT '',
                    model_ref TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'running'
                        CHECK (status IN ('running','completed','failed','interrupted','stopped')),
                    steps INTEGER NOT NULL DEFAULT 0,
                    tool_calls INTEGER NOT NULL DEFAULT 0,
                    output TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    effect_fence_json TEXT NOT NULL DEFAULT '{}',
                    auto_resume INTEGER NOT NULL DEFAULT 1,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_subagent_runs_status ON subagent_runs(status);
                CREATE INDEX IF NOT EXISTS idx_subagent_runs_parent ON subagent_runs(parent_session_id);
                """
            )

        apply_migrations(
            self._conn,
            [
                Migration(1, "baseline_schema", baseline),
                Migration(2, "interrupted_status", rebuild_old_checks),
                Migration(3, "subagent_runs", subagent_tables),
            ],
        )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------ serialization
    @staticmethod
    def _node_dict(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        try:
            depends = json.loads(data.get("depends_on_json") or "[]")
            if not isinstance(depends, list):
                depends = []
        except Exception:
            depends = []
        return {
            "run_id": int(data["run_id"]),
            "node_id": str(data["node_id"]),
            "id": str(data["node_id"]),
            "title": str(data["title"] or ""),
            "prompt": str(data["prompt"] or ""),
            "depends_on": depends,
            "depends_on_json": data.get("depends_on_json") or "[]",
            "verify": bool(data.get("verify")),
            "status": str(data.get("status") or "pending"),
            "output": str(data.get("output") or ""),
            "error": str(data.get("error") or ""),
            "evidence_status": str(data.get("evidence_status") or ""),
            "started_at": data.get("started_at"),
            "finished_at": data.get("finished_at"),
        }

    def _plan_dict(self, row: sqlite3.Row, nodes: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        data = dict(row)
        return {
            "id": int(data["id"]),
            "goal": str(data["goal"] or ""),
            "graph_json": data.get("graph_json") or "{}",
            "max_parallel": int(data.get("max_parallel") or 2),
            "status": str(data.get("status") or "queued"),
            "error": str(data.get("error") or ""),
            "created_at": float(data.get("created_at") or 0.0),
            "updated_at": float(data.get("updated_at") or 0.0),
            "nodes": nodes if nodes is not None else [],
        }

    # ------------------------------------------------------------ runs
    def create_plan(self, graph: TaskGraph | dict[str, Any]) -> dict[str, Any]:
        validated = validate_graph(graph)
        now = time.time()
        graph_json = json.dumps(validated.to_dict(), ensure_ascii=False)
        with self._lock:
            try:
                cur = self._conn.execute(
                    """INSERT INTO plan_runs(goal, graph_json, max_parallel, status, error, created_at, updated_at)
                       VALUES (?,?,?,'queued','',?,?)""",
                    (validated.goal, graph_json, validated.max_parallel, now, now),
                )
                run_id = int(cur.lastrowid)
                for node in validated.nodes:
                    self._conn.execute(
                        """INSERT INTO plan_nodes(run_id, node_id, title, prompt, depends_on_json, verify,
                                                  status, output, error, evidence_status, started_at, finished_at)
                           VALUES (?,?,?,?,?,?,'pending','','','',NULL,NULL)""",
                        (run_id, node.id, node.title, node.prompt,
                         json.dumps(list(node.depends_on), ensure_ascii=False), 1 if node.verify else 0),
                    )
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
        return self.get_plan(run_id) or {}

    def get_plan(self, run_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM plan_runs WHERE id=?", (int(run_id),)).fetchone()
            if row is None:
                return None
            nodes = self._conn.execute(
                "SELECT * FROM plan_nodes WHERE run_id=? ORDER BY rowid ASC", (int(run_id),)
            ).fetchall()
            return self._plan_dict(row, [self._node_dict(n) for n in nodes])

    def get_graph(self, run_id: int) -> TaskGraph:
        plan = self.get_plan(run_id)
        if plan is None:
            raise PlanNotFound(f"plan '{run_id}' not found")
        try:
            data = json.loads(plan["graph_json"])
        except Exception:
            raise GraphValidationError("stored graph JSON is invalid") from None
        return TaskGraph.from_dict(data)

    def list_plans(self, limit: int = 50) -> list[dict[str, Any]]:
        try:
            limit_value = int(limit)
        except (TypeError, ValueError):
            limit_value = 50
        limit_value = max(1, min(50, limit_value))
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM plan_runs ORDER BY created_at DESC, id DESC LIMIT ?", (limit_value,)
            ).fetchall()
            out: list[dict[str, Any]] = []
            for row in rows:
                item = self._plan_dict(row, [])
                count = self._conn.execute(
                    """SELECT COUNT(*) AS total,
                              SUM(CASE WHEN status='done' THEN 1 ELSE 0 END) AS done
                       FROM plan_nodes WHERE run_id=?""",
                    (int(row["id"]),),
                ).fetchone()
                item["node_count"] = int(count["total"] or 0)
                item["done_count"] = int(count["done"] or 0)
                item.pop("graph_json", None)
                item.pop("nodes", None)
                out.append(item)
            return out

    def update_run(self, run_id: int, *, status: str | None = None, error: str | None = None,
                   updated_at: float | None = None) -> dict[str, Any] | None:
        now = float(updated_at if updated_at is not None else time.time())
        fields: list[str] = ["updated_at=?"]
        params: list[Any] = [now]
        if status is not None:
            fields.append("status=?")
            params.append(_validate_run_status(status))
        if error is not None:
            fields.append("error=?")
            params.append(str(error))
        params.append(int(run_id))
        with self._lock:
            cur = self._conn.execute(f"UPDATE plan_runs SET {', '.join(fields)} WHERE id=?", params)
            self._conn.commit()
            if cur.rowcount == 0:
                return None
        return self.get_plan(run_id)

    def update_node(self, run_id: int, node_id: str, *, status: str | None = None,
                    output: str | None = None, error: str | None = None,
                    evidence_status: str | None = None,
                    started_at: Any = _UNSET, finished_at: Any = _UNSET) -> dict[str, Any] | None:
        fields: list[str] = []
        params: list[Any] = []
        if status is not None:
            fields.append("status=?")
            params.append(_validate_node_status(status))
        if output is not None:
            fields.append("output=?")
            params.append(str(output))
        if error is not None:
            fields.append("error=?")
            params.append(str(error))
        if evidence_status is not None:
            fields.append("evidence_status=?")
            params.append(str(evidence_status))
        if started_at is not _UNSET:
            fields.append("started_at=?")
            params.append(started_at)
        if finished_at is not _UNSET:
            fields.append("finished_at=?")
            params.append(finished_at)
        if not fields:
            return self.get_node(run_id, node_id)
        params.extend([int(run_id), str(node_id)])
        with self._lock:
            cur = self._conn.execute(
                f"UPDATE plan_nodes SET {', '.join(fields)} WHERE run_id=? AND node_id=?", params
            )
            self._conn.commit()
            if cur.rowcount == 0:
                return None
        return self.get_node(run_id, node_id)

    def get_node(self, run_id: int, node_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM plan_nodes WHERE run_id=? AND node_id=?", (int(run_id), str(node_id))
            ).fetchone()
            return self._node_dict(row) if row else None

    def prepare_run(self, run_id: int) -> dict[str, Any] | None:
        """Reset a saved plan for a fresh run (keeps goal/nodes/timestamps)."""
        now = time.time()
        with self._lock:
            row = self._conn.execute("SELECT id FROM plan_runs WHERE id=?", (int(run_id),)).fetchone()
            if row is None:
                return None
            try:
                self._conn.execute(
                    """UPDATE plan_nodes SET status='pending', output='', error='', evidence_status='',
                                              started_at=NULL, finished_at=NULL WHERE run_id=?""",
                    (int(run_id),),
                )
                self._conn.execute(
                    "UPDATE plan_runs SET status='queued', error='', updated_at=? WHERE id=?",
                    (now, int(run_id)),
                )
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
        return self.get_plan(run_id)


    # ------------------------------------------------------------ crash recovery
    def recover_interrupted(self, *, now: float | None = None,
                            exclude_ids: set[int] | list[int] | tuple[int, ...] = (),
                            include_queued: bool = True) -> list[int]:
        """Mark plan runs left queued/running by a dead process as interrupted.

        Never claims success and never auto-runs them again. Done nodes stay
        done; nodes that were mid-flight become skipped with the same reason.
        """
        ts = float(now if now is not None else time.time())
        excluded = {int(x) for x in exclude_ids}
        message = "interrupted: process stopped before the plan finished; manual re-run required"
        with self._lock:
            states = "('running','queued')" if include_queued else "('running')"
            rows = self._conn.execute(
                f"SELECT id FROM plan_runs WHERE status IN {states} ORDER BY id ASC"
            ).fetchall()
            ids: list[int] = []
            for row in rows:
                rid = int(row["id"])
                if rid in excluded:
                    continue
                self._conn.execute(
                    "UPDATE plan_runs SET status='interrupted', error=?, updated_at=? WHERE id=?",
                    (message, ts, rid),
                )
                self._conn.execute(
                    """UPDATE plan_nodes SET status='skipped', error=?, finished_at=?
                       WHERE run_id=? AND status='running'""",
                    (message, ts, rid),
                )
                ids.append(rid)
            self._conn.commit()
        return ids

    recover_interrupted_plans = recover_interrupted

    def recover_interrupted_goals(self, *, now: float | None = None,
                                  exclude_ids: set[int] | list[int] | tuple[int, ...] = (),
                                  include_queued: bool = True) -> list[int]:
        """Mark goals left queued/running by a dead process as interrupted.

        ``interrupted`` is resumable: the existing rounds/usage are kept and
        the API/runner resume starts the next round.
        """
        ts = float(now if now is not None else time.time())
        excluded = {int(x) for x in exclude_ids}
        message = "interrupted: process stopped before the goal finished; resume to continue"
        with self._lock:
            states = "('running','queued')" if include_queued else "('running')"
            rows = self._conn.execute(
                f"SELECT id FROM goal_runs WHERE status IN {states} ORDER BY id ASC"
            ).fetchall()
            ids: list[int] = []
            for row in rows:
                gid = int(row["id"])
                if gid in excluded:
                    continue
                self._conn.execute(
                    "UPDATE goal_runs SET status='interrupted', error=?, updated_at=? WHERE id=?",
                    (message, ts, gid),
                )
                ids.append(gid)
            self._conn.commit()
        return ids

    recover_interrupted_goal_runs = recover_interrupted_goals

    # ------------------------------------------------------------ subagent persistence
    @staticmethod
    def _subagent_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        data = dict(row)
        return {
            "id": int(data["id"]),
            "parent_session_id": str(data.get("parent_session_id") or ""),
            "child_session_id": str(data.get("child_session_id") or ""),
            "task": str(data.get("task") or ""),
            "profile_name": str(data.get("profile_name") or ""),
            "model_ref": str(data.get("model_ref") or ""),
            "status": str(data.get("status") or "running"),
            "steps": int(data.get("steps") or 0),
            "tool_calls": int(data.get("tool_calls") or 0),
            "output": str(data.get("output") or ""),
            "error": str(data.get("error") or ""),
            "effect_fence_json": str(data.get("effect_fence_json") or "{}"),
            "auto_resume": bool(data.get("auto_resume")),
            "attempts": int(data.get("attempts") or 0),
            "created_at": float(data.get("created_at") or 0.0),
            "updated_at": float(data.get("updated_at") or 0.0),
        }

    def create_subagent_run(self, child_session_id: str, task: str, *,
                            parent_session_id: str = "", profile_name: str = "",
                            model_ref: str = "", auto_resume: bool = True) -> dict[str, Any]:
        sid = str(child_session_id or "").strip()
        if not sid:
            raise ValueError("child_session_id is required")
        now = time.time()
        with self._lock:
            existing = self._conn.execute(
                "SELECT * FROM subagent_runs WHERE child_session_id=?", (sid,)
            ).fetchone()
            if existing is not None:
                return self._subagent_dict(existing) or {}
            self._conn.execute(
                """INSERT INTO subagent_runs(parent_session_id, child_session_id, task, profile_name,
                                             model_ref, status, created_at, updated_at, auto_resume)
                   VALUES (?,?,?,?,?,'running',?,?,?)""",
                (str(parent_session_id or ""), sid, str(task or ""),
                 str(profile_name or ""), str(model_ref or ""), now, now, 1 if auto_resume else 0),
            )
            self._conn.commit()
        return self.get_subagent_run(sid) or {}

    def get_subagent_run(self, child_session_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM subagent_runs WHERE child_session_id=?", (str(child_session_id),)
            ).fetchone()
            return self._subagent_dict(row)

    def update_subagent_run(self, child_session_id: str, **fields: Any) -> dict[str, Any] | None:
        allowed = {"status", "steps", "tool_calls", "output", "error", "effect_fence_json",
                   "attempts", "auto_resume", "model_ref", "profile_name"}
        sets: list[str] = []
        params: list[Any] = []
        for key, value in fields.items():
            if key not in allowed or value is None:
                continue
            if key in ("steps", "tool_calls", "attempts"):
                value = max(0, int(value))
            elif key == "auto_resume":
                value = 1 if value else 0
            elif key in ("output", "error", "effect_fence_json"):
                value = str(value)
            sets.append(f"{key}=?")
            params.append(value)
        if not sets:
            return self.get_subagent_run(child_session_id)
        sets.append("updated_at=?")
        params.append(time.time())
        params.append(str(child_session_id))
        with self._lock:
            cur = self._conn.execute(
                f"UPDATE subagent_runs SET {', '.join(sets)} WHERE child_session_id=?", params
            )
            self._conn.commit()
            if cur.rowcount == 0:
                return None
        return self.get_subagent_run(child_session_id)

    def list_subagent_runs(self, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        limit_value = max(1, min(200, int(limit or 50)))
        with self._lock:
            if status:
                rows = self._conn.execute(
                    "SELECT * FROM subagent_runs WHERE status=? ORDER BY id DESC LIMIT ?",
                    (str(status), limit_value),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM subagent_runs ORDER BY id DESC LIMIT ?", (limit_value,)
                ).fetchall()
        return [self._subagent_dict(r) or {} for r in rows]

    def recover_interrupted_subagents(self, *, now: float | None = None) -> list[str]:
        ts = float(now if now is not None else time.time())
        message = "interrupted: process stopped before subagent finished; effect fence preserved"
        with self._lock:
            rows = self._conn.execute(
                "SELECT child_session_id FROM subagent_runs WHERE status='running'"
            ).fetchall()
            ids = [str(r["child_session_id"]) for r in rows]
            for sid in ids:
                self._conn.execute(
                    """UPDATE subagent_runs SET status='interrupted', error=?, updated_at=?
                       WHERE child_session_id=? AND status='running'""",
                    (message, ts, sid),
                )
            self._conn.commit()
        return ids

    def save_subagent_fence(self, child_session_id: str, fence_json: str) -> None:
        self.update_subagent_run(child_session_id, effect_fence_json=str(fence_json or "{}"))

    # ------------------------------------------------------------ persistent goals
    @staticmethod
    def _goal_dict(row: sqlite3.Row, rounds: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        data = dict(row)
        try:
            history = json.loads(data.get("approach_history_json") or "[]")
            if not isinstance(history, list):
                history = []
        except Exception:
            history = []
        out = {
            "id": int(data["id"]),
            "goal": str(data.get("goal") or ""),
            "done_criteria": str(data.get("done_criteria") or ""),
            "max_rounds": int(data.get("max_rounds") or DEFAULT_GOAL_MAX_ROUNDS),
            "max_seconds": float(data.get("max_seconds") or DEFAULT_GOAL_MAX_SECONDS),
            "max_tokens": int(data.get("max_tokens") or DEFAULT_GOAL_MAX_TOKENS),
            "used_seconds": float(data.get("used_seconds") or 0.0),
            "used_tokens": int(data.get("used_tokens") or 0),
            "status": str(data.get("status") or "queued"),
            "current_round": int(data.get("current_round") or 0),
            "approach_history_json": data.get("approach_history_json") or "[]",
            "approach_history": history,
            "error": str(data.get("error") or ""),
            "created_at": float(data.get("created_at") or 0.0),
            "updated_at": float(data.get("updated_at") or 0.0),
            "rounds": rounds if rounds is not None else [],
        }
        return out

    @staticmethod
    def _round_dict(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        return {
            "goal_id": int(data["goal_id"]),
            "round_no": int(data["round_no"]),
            "approach": str(data.get("approach") or "direct"),
            "prompt": str(data.get("prompt") or ""),
            "output": str(data.get("output") or ""),
            "evidence_status": str(data.get("evidence_status") or ""),
            "ok": bool(data.get("ok")),
            "failure_signature": str(data.get("failure_signature") or ""),
            "tokens": int(data.get("tokens") or 0),
            "seconds": float(data.get("seconds") or 0.0),
            "started_at": data.get("started_at"),
            "finished_at": data.get("finished_at"),
        }

    def create_goal(self, goal: Any, done_criteria: Any, *, max_rounds: Any = DEFAULT_GOAL_MAX_ROUNDS,
                    max_seconds: Any = DEFAULT_GOAL_MAX_SECONDS,
                    max_tokens: Any = DEFAULT_GOAL_MAX_TOKENS) -> dict[str, Any]:
        values = validate_goal_input(goal, done_criteria, max_rounds=max_rounds,
                                     max_seconds=max_seconds, max_tokens=max_tokens)
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO goal_runs(goal, done_criteria, max_rounds, max_seconds, max_tokens,
                                         used_seconds, used_tokens, status, current_round,
                                         approach_history_json, error, created_at, updated_at)
                   VALUES (?,?,?,?,?,0,0,'queued',0,'[]','',?,?)""",
                (values["goal"], values["done_criteria"], values["max_rounds"], values["max_seconds"],
                 values["max_tokens"], now, now),
            )
            self._conn.commit()
            gid = int(cur.lastrowid)
        return self.get_goal(gid) or {}

    def get_goal(self, goal_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM goal_runs WHERE id=?", (int(goal_id),)).fetchone()
            if row is None:
                return None
            rounds = self._conn.execute(
                "SELECT * FROM goal_rounds WHERE goal_id=? ORDER BY round_no ASC", (int(goal_id),)
            ).fetchall()
            return self._goal_dict(row, [self._round_dict(r) for r in rounds])

    def list_goals(self, limit: int = 50) -> list[dict[str, Any]]:
        try:
            limit_value = int(limit)
        except (TypeError, ValueError):
            limit_value = 50
        limit_value = max(1, min(50, limit_value))
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM goal_runs ORDER BY created_at DESC, id DESC LIMIT ?", (limit_value,)
            ).fetchall()
            out: list[dict[str, Any]] = []
            for row in rows:
                item = self._goal_dict(row, None)
                item.pop("rounds", None)
                item["rounds_count"] = item["current_round"]
                item["progress"] = {
                    "current_round": item["current_round"],
                    "max_rounds": item["max_rounds"],
                    "used_tokens": item["used_tokens"],
                    "max_tokens": item["max_tokens"],
                    "used_seconds": item["used_seconds"],
                    "max_seconds": item["max_seconds"],
                }
                out.append(item)
            return out

    def update_goal(self, goal_id: int, *, status: str | None = None,
                    used_seconds: float | None = None, used_tokens: int | None = None,
                    current_round: int | None = None, approach_history: list[Any] | None = None,
                    error: str | None = None, updated_at: float | None = None) -> dict[str, Any] | None:
        fields: list[str] = ["updated_at=?"]
        params: list[Any] = [float(updated_at if updated_at is not None else time.time())]
        if status is not None:
            fields.append("status=?")
            params.append(_validate_goal_status(status))
        if used_seconds is not None:
            fields.append("used_seconds=?")
            params.append(max(0.0, float(used_seconds)))
        if used_tokens is not None:
            fields.append("used_tokens=?")
            params.append(max(0, int(used_tokens)))
        if current_round is not None:
            fields.append("current_round=?")
            params.append(max(0, int(current_round)))
        if approach_history is not None:
            if not isinstance(approach_history, (list, tuple)):
                raise ValueError("approach_history must be a list")
            fields.append("approach_history_json=?")
            params.append(json.dumps(list(approach_history), ensure_ascii=False))
        if error is not None:
            fields.append("error=?")
            params.append(str(error))
        params.append(int(goal_id))
        with self._lock:
            cur = self._conn.execute(f"UPDATE goal_runs SET {', '.join(fields)} WHERE id=?", params)
            self._conn.commit()
            if cur.rowcount == 0:
                return None
        return self.get_goal(goal_id)

    def update_goal_details(self, goal_id: int, *, goal: Any = None,
                            done_criteria: Any = None) -> dict[str, Any] | None:
        """Update a goal's text/criteria (used by TUI /subgoal) with validation."""
        if self.get_goal(goal_id) is None:
            return None
        fields: list[str] = []
        params: list[Any] = []
        if goal is not None:
            if not isinstance(goal, str) or not (1 <= len(goal.strip()) <= 2000):
                raise GoalValidationError("goal must be 1-2000 characters")
            fields.append("goal=?")
            params.append(goal.strip())
        if done_criteria is not None:
            if not isinstance(done_criteria, str) or not (1 <= len(done_criteria.strip()) <= 2000):
                raise GoalValidationError("done_criteria must be 1-2000 characters")
            fields.append("done_criteria=?")
            params.append(done_criteria.strip())
        if not fields:
            return self.get_goal(goal_id)
        fields.append("updated_at=?")
        params.append(time.time())
        params.append(int(goal_id))
        with self._lock:
            self._conn.execute(f"UPDATE goal_runs SET {', '.join(fields)} WHERE id=?", params)
            self._conn.commit()
        return self.get_goal(goal_id)

    def add_goal_round(self, goal_id: int, *, round_no: int | None = None, approach: str = "direct",
                       prompt: str = "", output: str = "", evidence_status: str = "", ok: bool = False,
                       failure_signature: str = "", tokens: int = 0, seconds: float = 0.0,
                       started_at: float | None = None, finished_at: float | None = None) -> dict[str, Any]:
        gid = int(goal_id)
        with self._lock:
            if self._conn.execute("SELECT id FROM goal_runs WHERE id=?", (gid,)).fetchone() is None:
                raise GoalNotFound(f"goal '{gid}' not found")
            if round_no is None:
                row = self._conn.execute(
                    "SELECT COALESCE(MAX(round_no), 0) AS mx FROM goal_rounds WHERE goal_id=?", (gid,)
                ).fetchone()
                no = int(row["mx"] or 0) + 1
            else:
                no = int(round_no)
            try:
                self._conn.execute(
                    """INSERT INTO goal_rounds(goal_id, round_no, approach, prompt, output, evidence_status,
                                               ok, failure_signature, tokens, seconds, started_at, finished_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (gid, no, str(approach or "direct"), str(prompt or ""), str(output or ""),
                     str(evidence_status or ""), 1 if ok else 0, str(failure_signature or ""),
                     max(0, int(tokens or 0)), max(0.0, float(seconds or 0.0)), started_at, finished_at),
                )
                self._conn.commit()
            except sqlite3.IntegrityError:
                self._conn.rollback()
                raise ValueError(f"goal round {no} already exists for goal {gid}") from None
            row = self._conn.execute(
                "SELECT * FROM goal_rounds WHERE goal_id=? AND round_no=?", (gid, no)
            ).fetchone()
            return self._round_dict(row)

    def get_goal_round(self, goal_id: int, round_no: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM goal_rounds WHERE goal_id=? AND round_no=?", (int(goal_id), int(round_no))
            ).fetchone()
            return self._round_dict(row) if row else None

    def list_goal_rounds(self, goal_id: int) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM goal_rounds WHERE goal_id=? ORDER BY round_no ASC", (int(goal_id),)
            ).fetchall()
            return [self._round_dict(r) for r in rows]

    def delete_goal(self, goal_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM goal_runs WHERE id=?", (int(goal_id),))
            self._conn.commit()
            return cur.rowcount > 0


__all__ = [
    "PlanStore", "PlanNotFound", "RUN_STATUSES", "NODE_STATUSES", "TERMINAL_RUN_STATUSES",
    "GOAL_STATUSES", "TERMINAL_GOAL_STATUSES", "GOAL_APPROACHES",
    "DEFAULT_GOAL_MAX_ROUNDS", "DEFAULT_GOAL_MAX_SECONDS", "DEFAULT_GOAL_MAX_TOKENS",
    "GoalValidationError", "GoalNotFound", "GoalStateError", "validate_goal_input",
]
