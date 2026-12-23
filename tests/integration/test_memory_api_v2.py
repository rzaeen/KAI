"""Integration tests for memory v0.2 REST endpoints and settings."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from kai_api.container import AppContainer
from kai_gateway import create_app


def test_memories_list_scope_and_create_fields(container):
    with TestClient(create_app(container)) as client:
        r = client.post("/api/memories", json={"content": "المستخدم يفضل القهوة", "kind": "preference", "tags": "drink"})
        assert r.status_code == 200
        mem = r.json()["memory"]
        assert mem["scope"] == "global" and mem["reason"] == "manual"
        assert mem["project_path"] == "" and mem["session_id"] == ""
        assert mem["use_count"] == 0 and mem["last_used_at"] is None

        project = client.post("/api/memories", json={
            "content": "المشروع يستخدم pytest", "kind": "fact", "tags": "dev",
            "scope": "project", "reason": "ملاحظة مشروع", "project_path": "/ws/proj",
        }).json()["memory"]
        session = client.post("/api/memories", json={
            "content": "هذه الجلسة عن docker", "kind": "fact",
            "scope": "session", "session_id": "s1",
        }).json()["memory"]
        assert project["scope"] == "project" and project["reason"] == "ملاحظة مشروع"
        assert project["project_path"] == "/ws/proj"
        assert session["scope"] == "session" and session["session_id"] == "s1"

        all_items = client.get("/api/memories").json()["memories"]
        assert {m["id"] for m in all_items} == {mem["id"], project["id"], session["id"]}
        project_items = client.get("/api/memories", params={"scope": "project"}).json()["memories"]
        assert [m["id"] for m in project_items] == [project["id"]]
        session_items = client.get("/api/memories", params={"scope": "session"}).json()["memories"]
        assert [m["id"] for m in session_items] == [session["id"]]
        assert client.get("/api/memories", params={"scope": "bad"}).status_code == 400
        assert client.get("/api/memories/search", params={"q": "pytest"}).json()["results"][0]["id"] == project["id"]
        # secrets and invalid scope are rejected safely
        assert client.post("/api/memories", json={"content": "password=supersecret123"}).status_code == 400
        assert client.post("/api/memories", json={"content": "نص سليم", "scope": "other"}).status_code == 400


def test_memory_proposals_and_reviews_api_state_machine(container):
    with TestClient(create_app(container)) as client:
        r = client.post("/api/memories/proposals", json={
            "content": "يفضل المستخدم الإجابات المختصرة", "kind": "preference", "tags": "tone",
            "scope": "global", "reason": "طلب المستخدم",
        })
        assert r.status_code == 200
        review = r.json()["review"]
        rid = review["id"]
        assert review["decision"] == "deferred" and review["reason"] == "طلب المستخدم"
        assert review["candidate"] == "يفضل المستخدم الإجابات المختصرة"
        # proposal defaults and pending isolation
        p2 = client.post("/api/memories/proposals", json={"content": "اقتراح افتراضي"}).json()["review"]
        assert p2["decision"] == "deferred" and p2["reason"] == "بانتظار المراجعة"
        assert client.post("/api/memories/proposals", json={"content": "password=supersecret123"}).status_code == 400
        assert client.post("/api/memories/proposals", json={"content": "نص", "scope": "bad"}).status_code == 400
        assert client.get("/api/memories").json()["memories"] == []
        assert client.get("/api/memories/search", params={"q": "الإجابات"}).json()["results"] == []
        assert client.get("/api/memories/reviews").json()["reviews"]
        assert [x["id"] for x in client.get("/api/memories/reviews", params={"decision": "deferred"}).json()["reviews"]] == [p2["id"], rid]
        assert client.get("/api/memories/reviews", params={"decision": "bad"}).status_code == 400

        # empty/missing reason is 400; unknown id 404
        assert client.post(f"/api/memories/reviews/{rid}/admit", json={}).status_code == 400
        assert client.post(f"/api/memories/reviews/{rid}/admit", json={"reason": "   "}).status_code == 400
        assert client.post(f"/api/memories/reviews/{rid}/refuse", json={"reason": ""}).status_code == 400
        assert client.post("/api/memories/reviews/9999/admit", json={"reason": "ok"}).status_code == 404
        assert client.post("/api/memories/reviews/9999/refuse", json={"reason": "no"}).status_code == 404

        admitted = client.post(f"/api/memories/reviews/{rid}/admit", json={"reason": "وافق المستخدم", "reviewer": "admin"})
        assert admitted.status_code == 200
        body = admitted.json()
        assert body["review"]["decision"] == "admitted"
        assert body["review"]["reason"] == "وافق المستخدم" and body["review"]["reviewer"] == "admin"
        assert body["memory"]["content"] == "يفضل المستخدم الإجابات المختصرة"
        assert body["memory"]["reason"] == "وافق المستخدم" and body["memory"]["kind"] == "preference"
        memory_id = body["memory"]["id"]
        assert [m["id"] for m in client.get("/api/memories").json()["memories"]] == [memory_id]
        # non-deferred is 409 for both admit and refuse
        assert client.post(f"/api/memories/reviews/{rid}/admit", json={"reason": "again"}).status_code == 409
        assert client.post(f"/api/memories/reviews/{rid}/refuse", json={"reason": "no"}).status_code == 409

        refused = client.post(f"/api/memories/reviews/{p2['id']}/refuse", json={"reason": "غير مهم"})
        assert refused.status_code == 200
        assert refused.json()["review"]["decision"] == "refused"
        assert refused.json()["review"]["reason"] == "غير مهم"
        assert len(client.get("/api/memories").json()["memories"]) == 1
        assert client.post(f"/api/memories/reviews/{p2['id']}/refuse", json={"reason": "again"}).status_code == 409
        assert client.post(f"/api/memories/reviews/{p2['id']}/admit", json={"reason": "try"}).status_code == 409
        assert [x["id"] for x in client.get("/api/memories/reviews", params={"decision": "refused"}).json()["reviews"]] == [p2["id"]]


def test_recall_preview_endpoint_and_usage_not_mutated(container):
    with TestClient(create_app(container)) as client:
        g = client.post("/api/memories", json={"content": "nebula global preference", "kind": "preference"}).json()["memory"]
        p = client.post("/api/memories", json={
            "content": "nebula project fact", "kind": "fact", "scope": "project",
            "project_path": str(container.workspace),
        }).json()["memory"]
        s = client.post("/api/memories", json={
            "content": "nebula session fact", "kind": "fact", "scope": "session", "session_id": "s1",
        }).json()["memory"]
        other = client.post("/api/memories", json={"content": "unrelated memory", "kind": "fact"}).json()["memory"]

        r = client.post("/api/memories/recall-preview", json={"query": "nebula", "token_budget": 200})
        assert r.status_code == 200
        pack = r.json()
        assert set(pack) == {"items", "used_tokens", "budget", "discarded"}
        assert pack["budget"] == 200 and pack["used_tokens"] <= 200
        ids = [i["id"] for i in pack["items"]]
        assert ids[0] == g["id"] and p["id"] in ids and g["id"] in ids
        assert s["id"] not in ids
        by_id = {d["id"]: d["reason"] for d in pack["discarded"]}
        assert by_id[s["id"]] == "scope_mismatch" and by_id[other["id"]] == "no_match"
        assert set(pack["items"][0]) == {"id", "content", "kind", "scope", "tags", "score"}
        # preview does not update usage counters
        assert all(m["use_count"] == 0 and m["last_used_at"] is None for m in client.get("/api/memories").json()["memories"])

        # explicit scope filter and invalid scope
        scoped = client.post("/api/memories/recall-preview", json={"query": "nebula", "scope": "session"}).json()
        assert [i["id"] for i in scoped["items"]] == [s["id"]]
        assert client.post("/api/memories/recall-preview", json={"query": "nebula", "scope": "bad"}).status_code == 400
        # budget preset from settings, clamped by build_recall_pack
        client.put("/api/settings", json={"memory_recall_tokens": 350})
        sf = client.post("/api/memories/recall-preview", json={"query": "nebula"}).json()
        assert sf["budget"] == 350
        # preview never saves settings
        before = (container.data_dir / "settings.json").read_text(encoding="utf-8")
        client.post("/api/memories/recall-preview", json={"query": "nebula"})
        assert (container.data_dir / "settings.json").read_text(encoding="utf-8") == before


def test_memory_recall_tokens_api_persistence_and_auth(container):
    with TestClient(create_app(container, token="mem-token")) as client:
        assert client.get("/api/memories").status_code == 401
        assert client.post("/api/memories/proposals", json={"content": "x"}).status_code == 401
        assert client.post("/api/memories/recall-preview", json={"query": "x"}).status_code == 401
        headers = {"Authorization": "Bearer mem-token"}
        st = client.get("/api/settings", headers=headers).json()["settings"]
        assert st["memory_recall_tokens"] == 600
        r = client.put("/api/settings", json={"memory_recall_tokens": 850}, headers=headers)
        assert r.status_code == 200 and r.json()["settings"]["memory_recall_tokens"] == 850
        disk = json.loads((container.data_dir / "settings.json").read_text(encoding="utf-8"))
        assert disk["memory_recall_tokens"] == 850
        assert client.put("/api/settings", json={"memory_recall_tokens": 5}, headers=headers).json()["settings"]["memory_recall_tokens"] == 100
        assert client.put("/api/settings", json={"memory_recall_tokens": 9000}, headers=headers).json()["settings"]["memory_recall_tokens"] == 4000
    c2 = AppContainer(data_dir=container.data_dir, workspace=container.workspace, start_scheduler=False)
    try:
        assert c2.settings["memory_recall_tokens"] == 4000
    finally:
        c2.bots.close()
        c2.memory.close()
        c2.scheduler_store.close()
