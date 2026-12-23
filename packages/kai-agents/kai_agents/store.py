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

_UNSET = object()


class PlanNotFound(KeyError):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message

    def __str__(self) -> str:
        return self.message


def _validate_run_status(status: str) -> str:
    if status not in RUN_STATUSES:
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
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS plan_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    goal TEXT NOT NULL,
                    graph_json TEXT NOT NULL,
                    max_parallel INTEGER NOT NULL DEFAULT 2,
                    status TEXT NOT NULL DEFAULT 'queued'
                        CHECK (status IN ('queued','running','completed','verified','reported_done','failed','stopped')),
                    error TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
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
                """
            )
            self._conn.commit()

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


__all__ = [
    "PlanStore", "PlanNotFound", "RUN_STATUSES", "NODE_STATUSES", "TERMINAL_RUN_STATUSES",
]
