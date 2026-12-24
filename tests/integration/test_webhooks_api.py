"""Integration tests for webhook routine creation, triggering, rotation, rate limits."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from kai_core.types import ModelResponse
from kai_gateway import create_app
from tests.conftest import ScriptedProvider


def _create_hook(client, **extra):
    payload = {"name": "hook task", "prompt": "Run webhook task", "schedule_type": "webhook"}
    payload.update(extra)
    return client.post("/api/tasks", json=payload)


def test_webhook_create_trigger_rotate_delete_and_no_secret_leak(container):
    provider = ScriptedProvider([
        ModelResponse(content="HOOK_RUN_1"),
        ModelResponse(content="HOOK_RUN_2"),
        ModelResponse(content="HOOK_RUN_3"),
    ])
    container.router._providers["fake"] = provider
    container.settings["model_prices"] = {"fake:fake-1": {"input": 1.0, "output": 2.0}}
    with TestClient(create_app(container)) as client:
        r = _create_hook(client, name="hook-one", webhook_enabled=True)
        assert r.status_code == 200, r.text
        body = r.json()
        task = body["task"]
        token = body["webhook_token"]
        assert len(token) >= 32 and token not in json.dumps(task)
        assert body["webhook_url"] == f"/api/webhooks/{token}"
        assert task["schedule_type"] == "webhook" and task["status"] == "active"
        assert task["next_run_at"] is None
        assert task["webhook_enabled"] is True and task["has_webhook"] is True
        assert set(task).isdisjoint({"webhook_token", "webhook_token_hash", "webhook_token_last4"})
        tid = task["id"]
        assert token not in (container.data_dir / "scheduler.db").read_bytes().decode("utf-8", errors="ignore")

        listing = client.get("/api/tasks")
        assert listing.status_code == 200 and token not in listing.text
        listed = listing.json()["tasks"][0]
        assert listed["webhook_enabled"] is True and listed["has_webhook"] is True
        assert "webhook_token" not in listed and "webhook_token_hash" not in listed

        # trigger with optional message executes the task like a normal run
        trig = client.post(f"/api/webhooks/{token}", json={"message": "extra payload"})
        assert trig.status_code == 200, trig.text
        data = trig.json()
        assert data["ok"] is True and data["run"]["status"] == "success"
        assert data["run"]["output"] == "HOOK_RUN_1" and data["run"]["task_id"] == tid
        assert token not in trig.text and "model_prices" not in trig.text
        sent_messages = [m.content for m in provider.calls[-1]["messages"] if m.role == "user"]
        assert any("Run webhook task" in (m or "") and "extra payload" in (m or "") for m in sent_messages)

        # empty body works too, no message appended
        empty = client.post(f"/api/webhooks/{token}")
        assert empty.status_code == 200 and empty.json()["run"]["output"] == "HOOK_RUN_2"
        sent_empty = [m.content for m in provider.calls[-1]["messages"] if m.role == "user"]
        assert any("Run webhook task" in (m or "") and "extra payload" not in (m or "") for m in sent_empty)

        # invalid bodies are rejected 400 and never echo secret content
        for bad in (b"{bad json", b"[1,2]", json.dumps({"message": 5}).encode(),
                    json.dumps({"message": "x" * 4001}).encode()):
            resp = client.post(f"/api/webhooks/{token}", content=bad,
                               headers={"Content-Type": "application/json"})
            assert resp.status_code == 400, bad[:30]
        assert provider.calls[-1] and len(provider.calls) == 2  # bad requests did not run the task

        # wrong/unknown tokens and normal tasks never trigger
        assert client.post(f"/api/webhooks/{token}x").status_code == 404
        assert client.post("/api/webhooks/" + "x" * 43).status_code == 404
        normal = client.post("/api/tasks", json={"name": "normal", "prompt": "normal prompt",
                                                 "schedule_type": "interval", "schedule_expr": "60"})
        assert normal.status_code == 200
        nbody = normal.json()
        assert "webhook_token" not in nbody and nbody["task"]["webhook_enabled"] is False
        assert nbody["task"]["has_webhook"] is False
        assert client.post(f"/api/webhooks/{normal.json()['task']['id']}").status_code == 404
        assert len(provider.calls) == 2

        # rotate returns a new token once and invalidates the old one
        rot = client.post(f"/api/tasks/{tid}/webhook/rotate")
        assert rot.status_code == 200
        new_token = rot.json()["webhook_token"]
        assert new_token != token and len(new_token) >= 32
        assert rot.json()["webhook_url"] == f"/api/webhooks/{new_token}"
        assert rot.json()["task"]["has_webhook"] is True and new_token not in json.dumps(rot.json()["task"])
        assert client.post(f"/api/webhooks/{token}", json={"message": "old"}).status_code == 404
        # clean up provider script? third response used here
        used = client.post(f"/api/webhooks/{new_token}", json={})
        assert used.status_code == 200 and used.json()["run"]["output"] == "HOOK_RUN_3"

        # disabling webhook clears it; enabling issues a fresh one
        patched = client.patch(f"/api/tasks/{tid}", json={"webhook_enabled": False})
        assert patched.status_code == 200
        assert patched.json()["task"]["webhook_enabled"] is False and patched.json()["task"]["has_webhook"] is False
        assert client.post(f"/api/webhooks/{new_token}").status_code == 404
        enabled = client.patch(f"/api/tasks/{tid}", json={"webhook_enabled": True})
        assert enabled.status_code == 200 and enabled.json()["webhook_token"]
        fresh = enabled.json()["webhook_token"]
        assert fresh != new_token and len(fresh) >= 32

        # delete invalidates the URL
        assert client.delete(f"/api/tasks/{tid}").json()["deleted"] is True
        assert client.post(f"/api/webhooks/{fresh}").status_code == 404
        assert client.post(f"/api/webhooks/{tid}").status_code == 404


def test_webhook_rate_limit_per_token_and_auth_protection(container):
    container.router._providers["fake"] = ScriptedProvider([])
    with TestClient(create_app(container, token="hook-gate")) as client:
        h = {"Authorization": "Bearer hook-gate"}
        assert client.post("/api/tasks", json={"name": "x", "prompt": "p", "schedule_type": "webhook"}).status_code == 401
        assert client.get("/api/tasks").status_code == 401
        r = client.post("/api/tasks", headers=h, json={"name": "limited", "prompt": "p", "schedule_type": "webhook"})
        assert r.status_code == 200
        token = r.json()["webhook_token"]
        # public webhook path needs no Authorization header
        for i in range(30):
            resp = client.post(f"/api/webhooks/{token}")
            assert resp.status_code == 200, i
        limited = client.post(f"/api/webhooks/{token}")
        assert limited.status_code == 429
        assert limited.json()["detail"] and "rate" in limited.json()["detail"].lower()
        assert "retry-after" in {k.lower() for k in limited.headers}
        # rotation gets a fresh per-token bucket
        rot = client.post(f"/api/tasks/{r.json()['task']['id']}/webhook/rotate", headers=h)
        new_token = rot.json()["webhook_token"]
        assert client.post(f"/api/webhooks/{new_token}").status_code == 200
        # old token is invalid, not merely limited
        assert client.post(f"/api/webhooks/{token}").status_code == 404


def test_webhook_enabled_on_scheduled_task_and_no_secret_in_run_output(container):
    container.router._providers["fake"] = ScriptedProvider([
        ModelResponse(content="normal output"),
        ModelResponse(content="output with secret-like sk-abcdefghijklmnopqrstuvwxyz123456"),
    ])
    with TestClient(create_app(container)) as client:
        r = client.post("/api/tasks", json={
            "name": "scheduled-hook", "prompt": "scheduled prompt",
            "schedule_type": "interval", "schedule_expr": "120", "webhook_enabled": True,
        })
        assert r.status_code == 200
        body = r.json()
        assert body["task"]["schedule_type"] == "interval"
        assert body["task"]["next_run_at"] and body["task"]["webhook_enabled"] is True
        token = body["webhook_token"]
        # manual webhook trigger works for a scheduled task too
        trig = client.post(f"/api/webhooks/{token}", json={})
        assert trig.status_code == 200 and trig.json()["run"]["output"] == "normal output"
        trig2 = client.post(f"/api/webhooks/{token}", json={})
        assert trig2.status_code == 200
        assert "sk-abcdefghijklmnopqrstuvwxyz123456" not in trig2.text
        assert "[REDACTED]" in trig2.json()["run"]["output"]
        # still scheduled and active after webhook runs
        task = [t for t in client.get("/api/tasks").json()["tasks"] if t["id"] == body["task"]["id"]][0]
        assert task["status"] == "active" and task["next_run_at"]
