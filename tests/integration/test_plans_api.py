"""Integration tests for plan REST API, container runner and CLI plan commands."""
from __future__ import annotations

import json
import time

from fastapi.testclient import TestClient

from kai_agents import PlanStore
from kai_api.cli import main
from kai_core.types import ModelResponse, ToolCall
from kai_gateway import create_app
from tests.conftest import ScriptedProvider


def wait_plan(client, plan_id, terminal=("completed", "verified", "failed", "stopped"), timeout=5.0):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        r = client.get(f"/api/plans/{plan_id}")
        assert r.status_code == 200
        last = r.json()["plan"]
        if last["status"] in terminal:
            return last
        time.sleep(0.02)
    raise AssertionError(f"plan did not finish: {last}")


def test_plans_api_auth_create_validation_list_get(container):
    with TestClient(create_app(container, token="plan-token")) as client:
        assert client.post("/api/plans", json={"goal": "g", "nodes": [{"id": "a", "title": "A", "prompt": "p"}]}).status_code == 401
        assert client.get("/api/plans").status_code == 401
        assert client.get("/api/plans/1").status_code == 401
        assert client.post("/api/plans/1/run").status_code == 401
        assert client.post("/api/plans/1/stop").status_code == 401
        headers = {"Authorization": "Bearer plan-token"}
        ok = client.post("/api/plans", json={
            "goal": "Plan goal",
            "nodes": [
                {"id": "a", "title": "A", "prompt": "Do A"},
                {"id": "b", "title": "B", "prompt": "Do B", "depends_on": ["a"], "verify": True},
            ],
            "max_parallel": 2,
        }, headers=headers)
        assert ok.status_code == 200
        plan = ok.json()["plan"]
        assert plan["goal"] == "Plan goal" and plan["status"] == "queued"
        assert [n["node_id"] for n in plan["nodes"]] == ["a", "b"]
        assert plan["nodes"][1]["depends_on"] == ["a"] and plan["nodes"][1]["verify"] is True

        for bad in (
            {"goal": "g", "nodes": []},
            {"goal": "", "nodes": [{"id": "a", "title": "A", "prompt": "p"}]},
            {"goal": "g", "nodes": [{"id": "a", "title": "A", "prompt": "p", "depends_on": ["a"]}]},
            {"goal": "g", "nodes": [{"id": "a", "title": "A", "prompt": "p", "depends_on": ["missing"]}]},
            {"goal": "g", "nodes": [{"id": "a", "title": "A", "prompt": "p"},
                                    {"id": "b", "title": "B", "prompt": "p", "depends_on": ["c"]},
                                    {"id": "c", "title": "C", "prompt": "p", "depends_on": ["b"]}]},
            {"goal": "g", "nodes": [{"id": "a", "title": "A", "prompt": "p"},
                                    {"id": "a", "title": "B", "prompt": "p"}]},
            {"goal": "g", "nodes": [{"id": "a", "title": "A", "prompt": "p"}], "max_parallel": 9},
        ):
            r = client.post("/api/plans", json=bad, headers=headers)
            assert r.status_code == 400 and r.json()["detail"], bad
        assert client.post("/api/plans", json={}, headers=headers).status_code == 400
        assert client.post("/api/plans", json={"goal": "g"}, headers=headers).status_code == 400

        p2 = client.post("/api/plans", json={
            "goal": "Second", "nodes": [{"id": "x", "title": "X", "prompt": "p"}],
        }, headers=headers).json()["plan"]
        listing = client.get("/api/plans", headers=headers).json()["plans"]
        assert {p["id"] for p in listing} == {plan["id"], p2["id"]}
        assert all("nodes" not in p and "graph_json" not in p for p in listing)
        for p in listing:
            detail = client.get(f"/api/plans/{p['id']}", headers=headers).json()["plan"]
            assert p["node_count"] == len(detail["nodes"])
        assert len(client.get("/api/plans", params={"limit": 1}, headers=headers).json()["plans"]) == 1
        got = client.get(f"/api/plans/{plan['id']}", headers=headers).json()["plan"]
        assert got["id"] == plan["id"] and len(got["nodes"]) == 2
        assert client.get("/api/plans/9999", headers=headers).status_code == 404


def test_plans_api_run_background_completes_and_isolates_sessions(container):
    provider = ScriptedProvider([
        ModelResponse(content="out a"),
        ModelResponse(content="out b"),
    ])
    container.router.register("fake", provider)
    container.router.set_active("fake", "fake-1")
    with TestClient(create_app(container)) as client:
        normal = client.post("/api/sessions", json={"title": "عادية"}).json()["session"]
        created = client.post("/api/plans", json={
            "goal": "Do two steps",
            "nodes": [
                {"id": "a", "title": "A", "prompt": "perform A"},
                {"id": "b", "title": "B", "prompt": "perform B", "depends_on": ["a"]},
            ],
            "max_parallel": 1,
        }).json()["plan"]
        run = client.post(f"/api/plans/{created['id']}/run")
        assert run.status_code == 200
        assert run.json()["plan"]["status"] in ("running", "queued", "completed")
        final = wait_plan(client, created["id"])
        assert final["status"] == "completed" and final["error"] == ""
        nodes = {n["node_id"]: n for n in final["nodes"]}
        assert nodes["a"]["status"] == "done" and nodes["a"]["output"] == "out a"
        assert nodes["b"]["status"] == "done" and nodes["b"]["output"] == "out b"
        assert nodes["a"]["finished_at"] is not None and nodes["b"]["started_at"] is not None
        assert "out a" in provider.calls[1]["messages"][-1].content
        # node sessions are subagent sessions and hidden from normal session listing
        sessions = {s["id"]: s for s in client.get("/api/sessions").json()["sessions"]}
        assert list(sessions) == [normal["id"]]
        assert client.get(f"/api/sessions/{normal['id']}").status_code == 200
        all_sessions = container.memory.list_sessions(include_subagents=True)
        plan_sessions = [s for s in all_sessions if s["id"].startswith(f"plan-{created['id']}-")]
        assert len(plan_sessions) == 2 and all(s["source"] == "subagent" for s in plan_sessions)
        assert client.post("/api/plans/9999/run").status_code == 404
        assert client.post("/api/plans/9999/stop").status_code == 404


def test_plans_verify_gate_api_without_tools_is_failed(container):
    provider = ScriptedProvider([ModelResponse(content="just words")])
    container.router.register("fake", provider)
    container.router.set_active("fake", "fake-1")
    with TestClient(create_app(container)) as client:
        plan = client.post("/api/plans", json={
            "goal": "Verify",
            "nodes": [{"id": "v", "title": "Verify", "prompt": "check it", "verify": True}],
        }).json()["plan"]
        assert client.post(f"/api/plans/{plan['id']}/run").status_code == 200
        final = wait_plan(client, plan["id"])
        assert final["status"] == "failed"
        node = final["nodes"][0]
        assert node["status"] == "failed" and "verified" in node["error"]
        assert node["evidence_status"] != "verified"
        assert final["error"] and "v" in final["error"]


def test_plan_node_auto_approve_and_no_delegation_in_container(container):
    # read-only tool works, delegated task removed, write denied without auto_approve
    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="d1", name="delegate_task", arguments={"task": "should not run"})]),
        ModelResponse(tool_calls=[ToolCall(id="w1", name="file_manager", arguments={
            "action": "write", "path": "plan-denied.txt", "content": "no"})]),
        ModelResponse(content="done without write"),
    ])
    container.router.register("fake", provider)
    container.router.set_active("fake", "fake-1")
    with TestClient(create_app(container)) as client:
        plan = client.post("/api/plans", json={
            "goal": "Permission check",
            "nodes": [{"id": "n", "title": "N", "prompt": "try tools"}],
        }).json()["plan"]
        assert client.post(f"/api/plans/{plan['id']}/run").status_code == 200
        final = wait_plan(client, plan["id"])
        assert final["status"] == "completed"
        assert final["nodes"][0]["output"] == "done without write"
        names = {t["function"]["name"] for t in provider.calls[0]["tools"]}
        assert "delegate_task" not in names and "file_manager" in names
        assert not (container.workspace / "plan-denied.txt").exists()


def test_plans_stop_endpoint_and_cli_list_show(tmp_path, container):
    # API stop with a blocking fake runner
    with TestClient(create_app(container)) as client:
        plan = client.post("/api/plans", json={
            "goal": "Long",
            "nodes": [{"id": "a", "title": "A", "prompt": "wait"}, {"id": "b", "title": "B", "prompt": "b", "depends_on": ["a"]}],
        }).json()["plan"]

        async def blocking(prompt, session_id):
            import asyncio
            await asyncio.sleep(60)
            return "never"

        container.plan_runner.runner = blocking
        assert client.post(f"/api/plans/{plan['id']}/run").status_code == 200
        time.sleep(0.05)
        stop = client.post(f"/api/plans/{plan['id']}/stop")
        assert stop.status_code == 200
        stopped = stop.json()["plan"]
        assert stopped["status"] == "stopped"
        assert {n["status"] for n in stopped["nodes"]} == {"skipped"}



def test_cli_plan_list_show_and_run_errors(tmp_path, capsys):
    data = tmp_path / "cli-data"
    ws = tmp_path / "cli-ws"
    store = PlanStore(data / "plans.db")
    try:
        seeded = store.create_plan({"goal": "CLI plan", "nodes": [
            {"id": "one", "title": "One", "prompt": "first"},
            {"id": "two", "title": "Two", "prompt": "second", "depends_on": ["one"]},
        ], "max_parallel": 2})
        plan_id = seeded["id"]
    finally:
        store.close()
    base = ["--data-dir", str(data), "--workspace", str(ws)]

    assert main(base + ["plan", "list", "--json"]) == 0
    listing = json.loads(capsys.readouterr().out)["plans"]
    assert listing[0]["id"] == plan_id and listing[0]["node_count"] == 2

    assert main(base + ["plan", "show", str(plan_id), "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)["plan"]
    assert shown["goal"] == "CLI plan" and [n["node_id"] for n in shown["nodes"]] == ["one", "two"]

    assert main(base + ["plan", "show", str(plan_id)]) == 0
    human = capsys.readouterr().out
    assert "CLI plan" in human and "one" in human and "queued" in human

    assert main(base + ["plan", "show", "9999"]) == 1
    assert "not found" in capsys.readouterr().err
    assert main(base + ["plan", "show", "abc"]) == 1
    assert "integer" in capsys.readouterr().err

    # invalid JSON file / missing file / invalid graph -> rc 1 and no plan created
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not json", encoding="utf-8")
    assert main(base + ["plan", "run", str(bad_json), "--json"]) == 1
    assert "invalid JSON" in capsys.readouterr().err
    assert main(base + ["plan", "run", str(tmp_path / "missing.json")]) == 1
    assert "cannot read" in capsys.readouterr().err
    bad_graph = tmp_path / "bad_graph.json"
    bad_graph.write_text(json.dumps({"goal": "g", "nodes": [{"id": "a", "title": "A", "prompt": "p", "depends_on": ["a"]}]}), encoding="utf-8")
    assert main(base + ["plan", "run", str(bad_graph)]) == 1
    assert "itself" in capsys.readouterr().err
