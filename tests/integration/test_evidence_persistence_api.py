"""Evidence persistence: live stream contract unchanged, SQLite reload matches it."""
from __future__ import annotations

import asyncio
import time

from fastapi.testclient import TestClient

from kai_api.container import AppContainer
from kai_core.types import Message, ModelResponse, ToolCall
from kai_gateway import create_app
from tests.conftest import ScriptedProvider

SECRET = "sk-abcdefghijklmnopqrstuvwx"


def _make_container(data, ws):
    c = AppContainer(data, ws, start_scheduler=False, start_channels=False, recover_state=False)
    c.router.register("fake", ScriptedProvider())
    c.router.set_active("fake", "fake-1")
    c.settings["active_provider"] = "fake"
    c.settings["active_model"] = "fake-1"
    return c


def _close(c):
    c.memory.close()
    c.plans.close()
    c.scheduler_store.close()
    c.bots.close()


def _wait_plan(client, plan_id, timeout=5.0):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        r = client.get(f"/api/plans/{plan_id}")
        assert r.status_code == 200
        last = r.json()["plan"]
        if last["status"] in ("completed", "verified", "failed", "stopped"):
            return last
        time.sleep(0.02)
    raise AssertionError(f"plan did not finish: {last}")


async def test_evidence_persisted_and_matches_stream_after_container_reload(tmp_path):
    data, ws = tmp_path / "data", tmp_path / "ws"
    ws.mkdir()
    c = _make_container(data, ws)
    c.settings["auto_approve"] = ["execute"]
    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="t1", name="terminal", arguments={"command": "echo evidence-ok"})]),
        ModelResponse(content="تم التنفيذ"),
    ])
    c.router.register("fake", provider)
    events = [ev async for ev in c.run_chat("sess-evidence", "شغّل تحققاً")]
    evidence_events = [ev for ev in events if ev["type"] == "evidence"]
    assert len(evidence_events) == 1
    done = events[-1]
    assert done["type"] == "done"
    assert done["evidence_status"] == "verified" and len(done["evidence"]) == 1
    assert done["evidence"] == evidence_events[0]["entries"]
    assert evidence_events[0]["status"] == done["evidence_status"]
    _close(c)

    # Recreate the whole container from disk (simulates application restart).
    c2 = AppContainer(data, ws, start_scheduler=False, start_channels=False, recover_state=False)
    try:
        with TestClient(create_app(c2)) as client:
            r = client.get("/api/sessions/sess-evidence")
            assert r.status_code == 200
            body = r.json()
            assert body["evidence_status"] == done["evidence_status"]
            assert body["evidence"] == done["evidence"]
            assert body["session"]["evidence_status"] == done["evidence_status"]
            assert body["session"]["evidence"] == done["evidence"]
            assert len(body["evidence_runs"]) == 1
            run = body["evidence_runs"][0]
            assert run["status"] == "verified" and run["evidence"] == done["evidence"]
            last = body["messages"][-1]
            assert last["role"] == "assistant"
            assert last["evidence_status"] == done["evidence_status"]
            assert last["evidence"] == done["evidence"]
    finally:
        # TestClient shutdown closed the container; just in case it did not.
        pass


async def test_evidence_is_redacted_and_no_secret_in_database(tmp_path):
    data, ws = tmp_path / "data", tmp_path / "ws"
    ws.mkdir()
    c = _make_container(data, ws)
    c.settings["auto_approve"] = ["execute"]
    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="t1", name="terminal", arguments={"command": f"echo {SECRET}"})]),
        ModelResponse(content="تم"),
    ])
    c.router.register("fake", provider)
    events = [ev async for ev in c.run_chat("sess-secret", "secret test")]
    done = events[-1]
    assert done["evidence_status"] == "verified"
    # live evidence keeps the same shape; persisted copy is redacted
    persisted = c.memory.list_session_evidence("sess-secret")
    assert len(persisted) == 1
    entries = persisted[0]["entries"]
    assert entries[0]["kind"] == "command_exit" and entries[0]["ok"] is True
    assert SECRET not in entries[0]["detail"] and "[REDACTED]" in entries[0]["detail"]
    # live stream entries may contain the tool output but never crash the contract
    assert len(done["evidence"]) == 1
    c.memory.close()
    c.plans.close()
    c.scheduler_store.close()
    c.bots.close()
    blobs = b""
    for name in ("kai.db", "kai.db-wal", "kai.db-shm"):
        p = data / name
        if p.exists():
            blobs += p.read_bytes()
    assert SECRET.encode() not in blobs


def test_old_session_without_evidence_and_plan_child_session_evidence(tmp_path):
    data, ws = tmp_path / "data", tmp_path / "ws"
    ws.mkdir()
    c = _make_container(data, ws)
    c.memory.ensure_session("legacy-sess", "قديمة")
    c.memory.add_message("legacy-sess", Message(role="user", content="سؤال قديم"))
    c.memory.add_message("legacy-sess", Message(role="assistant", content="جواب قديم"))
    c.settings["auto_approve"] = ["execute"]
    c.router.register("fake", ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="p1", name="terminal", arguments={"command": "echo plan-ok"})]),
        ModelResponse(content="plan node done"),
    ]))
    with TestClient(create_app(c)) as client:
        old = client.get("/api/sessions/legacy-sess")
        assert old.status_code == 200
        old_body = old.json()
        assert [m["content"] for m in old_body["messages"]] == ["سؤال قديم", "جواب قديم"]
        assert old_body["evidence"] == [] and old_body["evidence_status"] is None
        assert old_body["evidence_runs"] == []

        created = client.post("/api/plans", json={
            "goal": "Persist child evidence",
            "nodes": [{"id": "a", "title": "A", "prompt": "run check"}],
        }).json()["plan"]
        assert client.post(f"/api/plans/{created['id']}/run").status_code == 200
        final = _wait_plan(client, created["id"])
        assert final["status"] == "completed"
        assert final["nodes"][0]["evidence_status"] == "verified"
        all_sessions = c.memory.list_sessions(include_subagents=True)
        child = [s for s in all_sessions if s["id"].startswith(f"plan-{created['id']}-")]
        assert child
        child_resp = client.get(f"/api/sessions/{child[0]['id']}")
        assert child_resp.status_code == 200
        child_body = child_resp.json()
        assert child_body["evidence_status"] == "verified"
        assert len(child_body["evidence"]) >= 1
        assert child_body["messages"][-1]["evidence_status"] == "verified"
