"""Integration tests for cost telemetry settings/summary and memory summary API."""
from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient

from kai_api.container import AppContainer
from kai_core.types import ModelResponse, Usage
from kai_gateway import create_app
from tests.conftest import ScriptedProvider


def test_model_prices_api_persist_and_validation(container):
    with TestClient(create_app(container)) as client:
        st = client.get("/api/settings").json()["settings"]
        assert st["model_prices"] == {}
        prices = {"fake:fake-1": {"input": 3.0, "output": 6.0}}
        r = client.put("/api/settings", json={"model_prices": prices})
        assert r.status_code == 200 and r.json()["settings"]["model_prices"] == prices
        disk = json.loads((container.data_dir / "settings.json").read_text(encoding="utf-8"))
        assert disk["model_prices"] == prices
        # invalid entries/shapes are ignored safely, current value stays
        for bad in (
            {"fake:fake-1": {"input": -1, "output": 2}},
            {"fake:fake-1": {"input": 1}},
            {"bad\nkey": {"input": 1, "output": 2}},
            "not-a-dict",
            [1, 2],
            {"k": {"input": "1", "output": 2}},
        ):
            r2 = client.put("/api/settings", json={"model_prices": bad})
            assert r2.status_code == 200, bad
            assert r2.json()["settings"]["model_prices"] == prices
        assert client.put("/api/settings", json={"model_prices": {}}).json()["settings"]["model_prices"] == {}
    c2 = AppContainer(data_dir=container.data_dir, workspace=container.workspace, start_scheduler=False)
    try:
        assert c2.settings["model_prices"] == {}
    finally:
        c2.bots.close(); c2.memory.close(); c2.scheduler_store.close()


def test_cost_summary_endpoints_track_known_and_unknown_runs(container):
    container.router._providers["fake"] = ScriptedProvider([
        ModelResponse(content="known", usage=Usage(1_000_000, 500_000, 1_500_000)),
        ModelResponse(content="unknown-one", usage=Usage(1000, 500, 1500)),
        ModelResponse(content="unknown-two", usage=Usage(1000, 500, 1500)),
    ])
    with TestClient(create_app(container)) as client:
        # no runs yet: zero summary, no invented values
        r = client.get("/api/cost/summary")
        assert r.status_code == 200 and r.json() == {
            "total_known_usd": 0.0, "known_runs": 0, "unknown_runs": 0, "currency": "USD",
        }
        assert client.put("/api/settings", json={"model_prices": {
            "fake:fake-1": {"input": 2.0, "output": 4.0},
        }}).status_code == 200
        chat1 = client.post("/api/chat", json={"text": "one", "session_id": "s-cost"})
        assert chat1.status_code == 200 and chat1.json()["content"] == "known"

        # removing prices turns subsequent runs into unknown rather than cheap/zero
        assert client.put("/api/settings", json={"model_prices": {}}).status_code == 200
        chat2 = client.post("/api/chat", json={"text": "two", "session_id": "s-cost"})
        assert chat2.status_code == 200 and chat2.json()["content"] == "unknown-one"
        chat3 = client.post("/api/chat", json={"text": "three", "session_id": "s-other"})
        assert chat3.status_code == 200 and chat3.json()["content"] == "unknown-two"

        all_summary = client.get("/api/cost/summary").json()
        assert all_summary == {
            "total_known_usd": 4.0, "known_runs": 1, "unknown_runs": 2, "currency": "USD",
        }
        session_summary = client.get("/api/usage/cost", params={"session_id": "s-cost"}).json()
        assert session_summary == {
            "total_known_usd": 4.0, "known_runs": 1, "unknown_runs": 1, "currency": "USD",
        }
        other = client.get("/api/usage/cost", params={"session_id": "s-other"}).json()
        assert other == {
            "total_known_usd": 0.0, "known_runs": 0, "unknown_runs": 1, "currency": "USD",
        }

        # early-error run is counted as unknown and still emits done cost fields
        container.router.active_model = ""
        async def collect_early():
            return [ev async for ev in container.run_chat("s-early", "x")]
        events = asyncio.run(collect_early())
        assert events[-1]["type"] == "done" and events[-1]["cost_known"] is False
        assert events[-1]["cost_usd"] is None
        early_summary = client.get("/api/cost/summary", params={"session_id": "s-early"}).json()
        assert early_summary == {
            "total_known_usd": 0.0, "known_runs": 0, "unknown_runs": 1, "currency": "USD",
        }


def test_cost_and_memory_summary_require_auth(container):
    with TestClient(create_app(container, token="cost-token")) as client:
        for path in ("/api/cost/summary", "/api/usage/cost", "/api/memories/summary"):
            assert client.get(path).status_code == 401
        headers = {"Authorization": "Bearer cost-token"}
        assert client.get("/api/cost/summary", headers=headers).status_code == 200
        assert client.get("/api/memories/summary", headers=headers).status_code == 200


def test_memory_summary_api_counts_and_read_only(container):
    with TestClient(create_app(container)) as client:
        p1 = client.post("/api/memories", json={"content": "pref used", "kind": "preference", "scope": "global"}).json()["memory"]
        p2 = client.post("/api/memories", json={"content": "fact project", "kind": "fact", "scope": "project", "project_path": "/p"}).json()["memory"]
        p3 = client.post("/api/memories", json={"content": "fact session", "kind": "fact", "scope": "session", "session_id": "s"}).json()["memory"]
        container.memory.touch_memories_used([p1["id"]], used_at=100)
        container.memory.touch_memories_used([p2["id"]], used_at=200)
        container.memory.touch_memories_used([p1["id"]], used_at=300)
        pending = client.post("/api/memories/proposals", json={"content": "pending one"}).json()["review"]
        refused = client.post("/api/memories/proposals", json={"content": "refused one"}).json()["review"]
        client.post(f"/api/memories/reviews/{refused['id']}/refuse", json={"reason": "no"})
        before = {m["id"]: (m["use_count"], m["last_used_at"]) for m in client.get("/api/memories").json()["memories"]}
        r = client.get("/api/memories/summary")
        assert r.status_code == 200
        body = r.json()
        assert body["total_active"] == 3
        assert body["pending_reviews"] == 1 and body["refused_reviews"] == 1
        assert body["by_kind"] == {"preference": 1, "fact": 2}
        assert body["by_scope"] == {"global": 1, "project": 1, "session": 1}
        assert [m["id"] for m in body["most_used"]] == [p1["id"], p2["id"]]
        assert body["most_used"][0]["use_count"] == 2
        assert [m["id"] for m in body["recently_used"]] == [p1["id"], p2["id"]]
        assert body["recently_used"][0]["last_used_at"] == 300
        assert body["unused_count"] == 1
        after = {m["id"]: (m["use_count"], m["last_used_at"]) for m in client.get("/api/memories").json()["memories"]}
        assert before == after
        assert p3["id"] and pending["id"]
