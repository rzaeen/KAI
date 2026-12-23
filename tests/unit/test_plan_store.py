"""PlanStore persistence, schema fields, status transitions and reload tests."""
from __future__ import annotations

import sqlite3

import pytest

from kai_agents import PlanStore, TaskGraph, validate_graph
from kai_agents.store import NODE_STATUSES, RUN_STATUSES


def sample_graph(goal="Plan goal"):
    return TaskGraph(goal=goal, nodes=[
        {"id": "a", "title": "A", "prompt": "Do A"},
        {"id": "b", "title": "B", "prompt": "Do B", "depends_on": ["a"], "verify": True},
    ], max_parallel=3)


def test_plan_schema_and_create_get(tmp_path):
    db = tmp_path / "plans.db"
    store = PlanStore(db)
    try:
        with sqlite3.connect(str(db)) as raw:
            tables = {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            assert {"plan_runs", "plan_nodes"} <= tables
            run_cols = {r[1] for r in raw.execute("PRAGMA table_info(plan_runs)")}
            assert {"id", "goal", "graph_json", "max_parallel", "status", "error", "created_at", "updated_at"} <= run_cols
            node_cols = {r[1] for r in raw.execute("PRAGMA table_info(plan_nodes)")}
            assert {"run_id", "node_id", "title", "prompt", "depends_on_json", "verify", "status",
                    "output", "error", "evidence_status", "started_at", "finished_at"} <= node_cols
        assert RUN_STATUSES == ("queued", "running", "completed", "verified", "reported_done", "failed", "stopped")
        assert NODE_STATUSES == ("pending", "running", "done", "failed", "skipped")
        plan = store.create_plan(sample_graph())
        assert plan["id"] > 0 and plan["goal"] == "Plan goal"
        assert plan["max_parallel"] == 3 and plan["status"] == "queued" and plan["error"] == ""
        assert plan["created_at"] > 0 and plan["updated_at"] > 0
        assert [n["node_id"] for n in plan["nodes"]] == ["a", "b"]
        a, b = plan["nodes"]
        assert a["id"] == "a" and a["title"] == "A" and a["prompt"] == "Do A"
        assert a["depends_on"] == [] and a["verify"] is False
        assert a["status"] == "pending" and a["output"] == "" and a["error"] == ""
        assert a["evidence_status"] == "" and a["started_at"] is None and a["finished_at"] is None
        assert b["depends_on"] == ["a"] and b["verify"] is True
        assert store.get_plan(999) is None
        assert store.get_node(plan["id"], "a")["node_id"] == "a"
        assert store.get_node(plan["id"], "nope") is None
        graph = store.get_graph(plan["id"])
        assert graph.to_dict() == sample_graph().to_dict()
    finally:
        store.close()


def test_status_updates_and_list_summaries(tmp_path):
    store = PlanStore(tmp_path / "plans.db")
    try:
        p1 = store.create_plan(sample_graph("First"))
        p2 = store.create_plan(sample_graph("Second"))
        updated = store.update_run(p1["id"], status="running", error="")
        assert updated["status"] == "running"
        assert store.update_run(999, status="running") is None
        with pytest.raises(ValueError):
            store.update_run(p1["id"], status="bogus")

        node = store.update_node(
            p1["id"], "a", status="done", output="result A", error="",
            evidence_status="verified", started_at=10.0, finished_at=20.0,
        )
        assert node["status"] == "done" and node["output"] == "result A"
        assert node["evidence_status"] == "verified"
        assert node["started_at"] == 10.0 and node["finished_at"] == 20.0
        assert store.get_node(p1["id"], "a")["status"] == "done"
        assert store.update_node(p1["id"], "nope", status="done") is None
        with pytest.raises(ValueError):
            store.update_node(p1["id"], "a", status="bogus")
        completed = store.update_run(p1["id"], status="verified", error="")
        assert completed["status"] == "verified"

        summary = store.list_plans(limit=1)
        assert len(summary) == 1 and summary[0]["id"] == p2["id"]
        assert "nodes" not in summary[0] and "graph_json" not in summary[0]
        assert summary[0]["node_count"] == 2 and summary[0]["done_count"] == 0
        assert len(store.list_plans(limit=0)) == 1
        assert len(store.list_plans(limit=999)) == 2
        one = [x for x in store.list_plans(limit=50) if x["id"] == p1["id"]][0]
        assert one["done_count"] == 1 and one["status"] == "verified"
    finally:
        store.close()


def test_plan_persists_after_reopen_and_prepare_resets_nodes(tmp_path):
    db = tmp_path / "plans.db"
    store = PlanStore(db)
    plan = store.create_plan(sample_graph())
    store.update_run(plan["id"], status="running")
    store.update_node(plan["id"], "a", status="done", output="kept", evidence_status="reported_done",
                      started_at=1.0, finished_at=2.0)
    store.update_node(plan["id"], "b", status="failed", output="partial", error="boom", finished_at=3.0)
    store.update_run(plan["id"], status="failed", error="node b failed")
    store.close()

    reopened = PlanStore(db)
    try:
        loaded = reopened.get_plan(plan["id"])
        assert loaded["status"] == "failed" and loaded["error"] == "node b failed"
        by_id = {n["node_id"]: n for n in loaded["nodes"]}
        assert by_id["a"]["status"] == "done" and by_id["a"]["output"] == "kept"
        assert by_id["b"]["status"] == "failed" and by_id["b"]["error"] == "boom"
        assert reopened.get_graph(plan["id"]).goal == "Plan goal"
        assert reopened.get_plan(999) is None
        prepared = reopened.prepare_run(plan["id"])
        assert prepared["status"] == "queued" and prepared["error"] == ""
        for node in prepared["nodes"]:
            assert node["status"] == "pending" and node["output"] == "" and node["error"] == ""
            assert node["evidence_status"] == "" and node["started_at"] is None and node["finished_at"] is None
    finally:
        reopened.close()


def test_create_plan_validates_graph(tmp_path):
    store = PlanStore(tmp_path / "plans.db")
    try:
        with pytest.raises(ValueError):
            store.create_plan({"goal": "g", "nodes": [{"id": "a", "title": "A", "prompt": "A", "depends_on": ["missing"]}]})
        assert store.list_plans() == []
    finally:
        store.close()
