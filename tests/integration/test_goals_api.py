"""Integration tests for persistent goals API, container runner and CLI."""
from __future__ import annotations

import json
import threading
import time

from fastapi.testclient import TestClient

from kai_agents import PlanStore
from kai_api.cli import main
from kai_core.types import ModelResponse, ToolCall
from kai_gateway import create_app
from tests.conftest import ScriptedProvider


def wait_goal(client, goal_id, statuses=("completed", "completed_unverified", "failed", "stopped", "paused"), timeout=6.0):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        r = client.get(f"/api/goals/{goal_id}")
        assert r.status_code == 200
        last = r.json()["goal"]
        if last["status"] in statuses:
            return last
        time.sleep(0.02)
    raise AssertionError(f"goal did not reach {statuses}: {last}")


def test_goals_api_auth_and_validation(container):
    with TestClient(create_app(container, token="goal-token")) as client:
        assert client.post("/api/goals", json={"goal": "g", "done_criteria": "c"}).status_code == 401
        assert client.get("/api/goals").status_code == 401
        assert client.get("/api/goals/1").status_code == 401
        assert client.post("/api/goals/1/start").status_code == 401
        assert client.post("/api/goals/1/pause").status_code == 401
        assert client.post("/api/goals/1/resume").status_code == 401
        assert client.post("/api/goals/1/stop").status_code == 401
        headers = {"Authorization": "Bearer goal-token"}
        for bad in (
            {}, {"goal": "", "done_criteria": "c"}, {"goal": "g"},
            {"goal": "g", "done_criteria": ""},
            {"goal": "g", "done_criteria": "c", "max_rounds": 0},
            {"goal": "g", "done_criteria": "c", "max_rounds": 11},
            {"goal": "g", "done_criteria": "c", "max_seconds": 29},
            {"goal": "g", "done_criteria": "c", "max_tokens": 999},
            {"goal": "g", "done_criteria": "c", "max_tokens": 500001},
        ):
            r = client.post("/api/goals", json=bad, headers=headers)
            assert r.status_code == 400 and r.json()["detail"], bad
        assert client.get("/api/goals/9999", headers=headers).status_code == 404
        assert client.post("/api/goals/9999/start", headers=headers).status_code == 404
        assert client.post("/api/goals/9999/pause", headers=headers).status_code == 404
        assert client.post("/api/goals/9999/resume", headers=headers).status_code == 404
        assert client.post("/api/goals/9999/stop", headers=headers).status_code == 404


def test_goals_api_unverified_and_verified_runs(container):
    # unverified goal (no tools -> answered) reaches completed_unverified
    container.router.register("fake", ScriptedProvider([
        ModelResponse(content="just text 1"), ModelResponse(content="just text 2"),
        ModelResponse(content="just text 3"),
    ]))
    with TestClient(create_app(container)) as client:
        goal = client.post("/api/goals", json={
            "goal": "Write evidence", "done_criteria": "A tool test passes",
            "max_rounds": 3, "max_seconds": 300, "max_tokens": 50000,
        }).json()["goal"]
        assert goal["status"] == "queued" and goal["max_rounds"] == 3
        assert goal["goal"] == "Write evidence" and goal["rounds"] == []
        run = client.post(f"/api/goals/{goal['id']}/start")
        assert run.status_code == 200 and run.json()["goal"]["status"] in ("running", "queued", "completed_unverified")
        final = wait_goal(client, goal["id"])
        assert final["status"] == "completed_unverified"
        assert "max_rounds" in final["error"] and "without verified evidence" in final["error"]
        assert [r["approach"] for r in final["rounds"]] == ["direct", "direct", "stepwise"]
        assert final["approach_history"] == ["direct", "direct", "stepwise"]
        assert final["current_round"] == 3 and len(final["rounds"]) == 3
        # list is concise with progress; detail includes rounds
        listed = client.get("/api/goals").json()["goals"]
        assert listed[0]["id"] == goal["id"] and "rounds" not in listed[0]
        assert listed[0]["progress"]["current_round"] == 3 and listed[0]["progress"]["max_rounds"] == 3
        assert len(client.get("/api/goals", params={"limit": 1}).json()["goals"]) == 1

        # verified goal: tool execution evidence via real terminal echo -> completed in one round
        container.update_settings({"auto_approve": ["execute"]})
        container.router.register("fake", ScriptedProvider([
            ModelResponse(tool_calls=[ToolCall(id="t1", name="terminal", arguments={"command": "echo goal-verified"})]),
            ModelResponse(content="verified by command"),
        ]))
        goal2 = client.post("/api/goals", json={
            "goal": "Run check", "done_criteria": "Command succeeds", "max_rounds": 3,
        }).json()["goal"]
        assert client.post(f"/api/goals/{goal2['id']}/start").status_code == 200
        final2 = wait_goal(client, goal2["id"])
        assert final2["status"] == "completed" and final2["error"] == ""
        assert final2["current_round"] == 1 and len(final2["rounds"]) == 1
        assert final2["rounds"][0]["evidence_status"] == "verified" and final2["rounds"][0]["ok"] is True
        assert final2["approach_history"] == ["direct"]
        assert final2["used_tokens"] >= 0 and final2["used_seconds"] >= 0
        # child sessions are subagent sessions hidden from normal chat list
        sessions = container.memory.list_sessions(include_subagents=True)
        goal_sessions = [s["id"] for s in sessions if s["id"].startswith(f"goal-{goal['id']}-")]
        assert len(goal_sessions) == 3
        goal2_sessions = [s for s in sessions if s["id"].startswith(f"goal-{goal2['id']}-")]
        assert len(goal2_sessions) == 1 and goal2_sessions[0]["source"] == "subagent"


def test_goals_api_pause_resume_stop_with_blocking_runner(container):
    started = threading.Event()
    release = threading.Event()
    calls = []

    async def fake(prompt, session_id):
        import asyncio
        calls.append(prompt)
        if len(calls) == 1:
            started.set()
            while not release.is_set():
                await asyncio.sleep(0.01)
            return {"evidence_status": "reported_done", "output": "r1", "tokens": 10, "seconds": 1}
        return {"evidence_status": "verified", "output": "r2", "tokens": 5, "seconds": 1}

    container.goal_runner.runner = fake
    with TestClient(create_app(container)) as client:
        goal = client.post("/api/goals", json={"goal": "Pause/Resume", "done_criteria": "verified"}).json()["goal"]
        gid = goal["id"]
        assert client.post(f"/api/goals/{gid}/start").status_code == 200
        assert started.wait(timeout=3)
        paused = client.post(f"/api/goals/{gid}/pause")
        assert paused.status_code == 200 and paused.json()["goal"]["status"] == "paused"
        time.sleep(0.05)
        assert len(calls) == 1  # pause did not kill the running round
        release.set()
        deadline = time.monotonic() + 3
        current = None
        while time.monotonic() < deadline:
            current = client.get(f"/api/goals/{gid}").json()["goal"]
            if current["status"] == "paused" and len(current["rounds"]) == 1:
                break
            time.sleep(0.02)
        assert current["status"] == "paused" and len(current["rounds"]) == 1
        assert current["current_round"] == 1 and len(calls) == 1
        resumed = client.post(f"/api/goals/{gid}/resume")
        assert resumed.status_code == 200 and resumed.json()["goal"]["status"] in ("running", "completed")
        final = wait_goal(client, gid, statuses=("completed", "completed_unverified", "failed"))
        assert final["status"] == "completed"
        assert [r["round_no"] for r in final["rounds"]] == [1, 2]
        assert final["current_round"] == 2 and final["used_tokens"] == 15
        # completed goal pause/resume/stop are safe no-ops
        assert client.post(f"/api/goals/{gid}/pause").json()["goal"]["status"] == "completed"
        assert client.post(f"/api/goals/{gid}/resume").json()["goal"]["status"] == "completed"
        assert client.post(f"/api/goals/{gid}/stop").json()["goal"]["status"] == "completed"

        # stop a running goal -> cancelled task and stopped status
        started.clear()
        release.clear()
        calls.clear()

        async def blocking(prompt, session_id):
            import asyncio
            calls.append(prompt)
            started.set()
            await asyncio.sleep(60)
            return {"evidence_status": "verified", "output": "never"}

        container.goal_runner.runner = blocking
        goal2 = client.post("/api/goals", json={"goal": "Stop me", "done_criteria": "verified", "max_rounds": 2}).json()["goal"]
        assert client.post(f"/api/goals/{goal2['id']}/start").status_code == 200
        assert started.wait(timeout=3)
        stopped = client.post(f"/api/goals/{goal2['id']}/stop")
        assert stopped.status_code == 200
        assert stopped.json()["goal"]["status"] == "stopped"
        assert stopped.json()["goal"]["error"] == "goal stopped"
        assert stopped.json()["goal"]["rounds"] == []


def test_cli_goal_list_show_and_validation(tmp_path, capsys):
    data = tmp_path / "cli-data"
    ws = tmp_path / "cli-ws"
    store = PlanStore(data / "plans.db")
    try:
        g = store.create_goal("CLI goal", "Criteria verified", max_rounds=2, max_seconds=120, max_tokens=5000)
        gid = g["id"]
        store.add_goal_round(gid, round_no=1, approach="direct", prompt="p1", output="o1",
                             evidence_status="reported_done", ok=False,
                             failure_signature="evidence:reported_done", tokens=100, seconds=2.0,
                             started_at=1.0, finished_at=3.0)
        store.update_goal(gid, status="paused", current_round=1, used_tokens=100,
                          used_seconds=2.0, approach_history=["direct"])
    finally:
        store.close()
    base = ["--data-dir", str(data), "--workspace", str(ws)]

    assert main(base + ["goal", "list", "--json"]) == 0
    listing = json.loads(capsys.readouterr().out)["goals"]
    assert listing[0]["id"] == gid and listing[0]["status"] == "paused"
    assert listing[0]["progress"]["current_round"] == 1 and listing[0]["progress"]["used_tokens"] == 100

    assert main(base + ["goal", "show", str(gid), "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)["goal"]
    assert shown["goal"] == "CLI goal" and len(shown["rounds"]) == 1
    assert shown["rounds"][0]["approach"] == "direct"

    assert main(base + ["goal", "show", str(gid)]) == 0
    human = capsys.readouterr().out
    assert "CLI goal" in human and "paused" in human and "direct" in human

    assert main(base + ["goal", "show", "9999"]) == 1
    assert "not found" in capsys.readouterr().err
    assert main(base + ["goal", "show", "abc"]) == 1
    assert "integer" in capsys.readouterr().err

    # start validates through the same store and reports clear errors without running
    assert main(base + ["goal", "start", "--goal", "", "--criteria", "c"]) == 1
    assert "goal must be" in capsys.readouterr().err
    assert main(base + ["goal", "start", "--goal", "g", "--criteria", "c", "--max-rounds", "11"]) == 1
    assert "max_rounds" in capsys.readouterr().err
    assert main(base + ["goal", "start", "--goal", "g", "--criteria", "c", "--max-tokens", "50"]) == 1
    assert "max_tokens" in capsys.readouterr().err
