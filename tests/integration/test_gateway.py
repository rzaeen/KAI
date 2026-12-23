"""Integration tests for the FastAPI gateway using a scripted provider (no network)."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from kai_core.types import ModelResponse, ToolCall
from kai_gateway import create_app
from tests.conftest import ScriptedProvider


def make_client(container, **kw):
    app = create_app(container, **kw)
    return TestClient(app)


def test_health_system_and_sessions(container):
    with make_client(container) as client:
        r = client.get("/api/health")
        assert r.status_code == 200 and r.json() == {"status": "ok", "name": "KAI", "version": "0.1.0"}
        sysr = client.get("/api/system").json()
        assert sysr["kai_version"] == "0.1.0" and sysr["tools"] >= 8 and "workspace" in sysr
        assert client.get("/api/sessions").json()["sessions"] == []
        s = client.post("/api/sessions", json={"title": "اختبار"}).json()["session"]
        sid = s["id"]
        assert s["title"] == "اختبار"
        assert client.patch(f"/api/sessions/{sid}", json={"title": "عنوان جديد"}).json()["session"]["title"] == "عنوان جديد"
        assert client.get(f"/api/sessions/{sid}").json()["messages"] == []
        assert client.get("/api/sessions/nope").status_code == 404
        assert client.delete(f"/api/sessions/{sid}").json()["deleted"] is True
        assert client.get("/api/sessions").json()["sessions"] == []


def test_non_streaming_chat_with_tool_call(container, tmp_workspace):
    (tmp_workspace / "note.txt").write_text("مرحبا من الملف", encoding="utf-8")
    container.router.register("fake", ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="c1", name="file_manager", arguments={"action": "read", "path": "note.txt"})]),
        ModelResponse(content="الملف يقول: مرحبا من الملف"),
    ]))
    with make_client(container) as client:
        r = client.post("/api/chat", json={"text": "اقرأ note.txt"})
        assert r.status_code == 200
        data = r.json()
        assert data["content"] == "الملف يقول: مرحبا من الملف"
        types = [e["type"] for e in data["events"]]
        assert types == ["tool_call", "tool_result"]
        sid = data["session_id"]
        msgs = client.get(f"/api/sessions/{sid}").json()["messages"]
        assert [m["role"] for m in msgs] == ["user", "assistant", "tool", "assistant"]
        # session title derived from first user message
        assert client.get("/api/sessions").json()["sessions"][0]["title"].startswith("اقرأ")


def test_chat_write_denied_without_approver(container, tmp_workspace):
    container.router.register("fake", ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="w1", name="file_manager", arguments={"action": "write", "path": "x.txt", "content": "no"})]),
        ModelResponse(content="لم أستطع"),
    ]))
    with make_client(container) as client:
        data = client.post("/api/chat", json={"text": "اكتب"}).json()
        tr = [e for e in data["events"] if e["type"] == "tool_result"][0]
        assert tr["ok"] is False and tr["metadata"]["denied"] is True
        assert not (tmp_workspace / "x.txt").exists()


def test_models_and_providers(container):
    with make_client(container) as client:
        data = client.get("/api/models").json()
        assert data["active"] == {"provider": "fake", "model": "fake-1"}
        assert any(p["id"] == "ollama" for p in data["providers"])
        assert all("api_key" not in p for p in data["providers"])
        # switch active model to fake
        r = client.post("/api/models/active", json={"provider": "fake", "model": "fake-1"})
        assert r.status_code == 200
        assert client.post("/api/models/active", json={"provider": "ghost", "model": "x"}).status_code == 404
        # add a custom provider with a key
        r = client.post("/api/providers", json={"id": "local-x", "kind": "custom", "label": "Local X", "base_url": "http://127.0.0.1:9/v1", "api_key": "sk-integration-secret-123456", "models": ["m1"]})
        assert r.status_code == 200
        body = r.text
        assert "sk-integration-secret-123456" not in body
        assert r.json()["provider"]["has_key"] is True
        assert "local-x" in client.get("/api/models").text
        # connection test to a dead port fails cleanly
        t = client.post("/api/providers/local-x/test").json()
        assert t["ok"] is False and t["provider"] == "local-x" and t["message"]
        # builtin providers cannot be deleted; custom ones can
        assert client.delete("/api/providers/ollama").status_code == 400
        assert client.delete("/api/providers/local-x").status_code == 200
        assert client.delete("/api/providers/local-x").status_code == 404
        assert client.post("/api/providers", json={"id": "bad id!", "base_url": "http://x"}).status_code == 400


def test_memories_api(container):
    with make_client(container) as client:
        r = client.post("/api/memories", json={"content": "المستخدم يفضل الإجابة بالعربية", "kind": "preference", "tags": "lang"})
        assert r.status_code == 200
        mid = r.json()["memory"]["id"]
        assert client.get("/api/memories").json()["memories"][0]["content"].startswith("المستخدم")
        assert client.get("/api/memories/search", params={"q": "العربية"}).json()["results"]
        upd = client.put(f"/api/memories/{mid}", json={"content": "المستخدم يفضل العربية الفصحى"}).json()["memory"]
        assert upd["content"].endswith("الفصحى")
        # secrets are refused
        r = client.post("/api/memories", json={"content": "password=supersecret123"})
        assert r.status_code == 400 and "secret" in r.json()["detail"]
        r = client.put(f"/api/memories/{mid}", json={"content": "sk-abcdefghijklmnopqrstuvwx"})
        assert r.status_code == 400
        assert client.put("/api/memories/99999", json={"content": "x"}).status_code == 404
        assert client.delete(f"/api/memories/{mid}").json()["deleted"] is True
        assert client.get("/api/memories").json()["memories"] == []


def test_skills_tools_and_settings_api(container):
    with make_client(container) as client:
        skills = client.get("/api/skills").json()
        assert len(skills["skills"]) == 23 and skills["errors"] == {}
        detail = client.get("/api/skills/research").json()["skill"]
        assert "web_search" in detail["tools"] and len(detail["instructions"]) > 50
        assert client.get("/api/skills/nope").status_code == 404
        r = client.post("/api/skills", json={"name": "api-skill", "description": "created via api", "instructions": "Do the steps carefully and verify the result.", "tools": ["file_manager"]})
        assert r.status_code == 200 and r.json()["skill"]["name"] == "api-skill"
        assert client.post("/api/skills", json={"name": "api-skill", "description": "dup", "instructions": "Another long enough text for validation."}).status_code == 400
        assert client.post("/api/skills", json={"name": "bad skill", "description": "d", "instructions": "Long enough instructions text here."}).status_code == 400
        assert client.delete("/api/skills/research").status_code == 400
        assert client.delete("/api/skills/api-skill").json()["deleted"] is True
        tools = client.get("/api/tools").json()["tools"]
        names = {t["name"] for t in tools}
        assert {"file_manager", "terminal", "python_runner", "browser", "web_search", "git", "system_info", "http_request"} <= names
        fm = [t for t in tools if t["name"] == "file_manager"][0]
        assert fm["permission"] == "read" and "properties" in fm["parameters"]
        # settings
        st = client.get("/api/settings").json()
        assert st["settings"]["language"] == "ar" and st["settings"]["theme"] == "dark"
        r = client.put("/api/settings", json={"language": "en", "theme": "light", "auto_approve": ["write", "dangerous", "bogus"], "max_steps": 7, "temperature": 5})
        s = r.json()["settings"]
        assert s["language"] == "en" and s["theme"] == "light" and s["max_steps"] == 7
        assert s["auto_approve"] == ["write"]  # dangerous and unknown levels are filtered
        assert s["temperature"] == 2.0  # clamped
        assert client.get("/api/settings").json()["settings"]["max_steps"] == 7


def test_tasks_api(container, tmp_workspace):
    container.router.register("fake", ScriptedProvider([ModelResponse(content="تم التنفيذ")]))
    with make_client(container) as client:
        assert client.get("/api/tasks").json()["tasks"] == []
        r = client.post("/api/tasks", json={"name": "صباحي", "prompt": "لخص الأخبار", "schedule_type": "interval", "schedule_expr": "120"})
        assert r.status_code == 200
        tid = r.json()["task"]["id"]
        assert r.json()["task"]["status"] == "active"
        assert client.post("/api/tasks", json={"name": "bad", "prompt": "x", "schedule_type": "cron", "schedule_expr": "nope"}).status_code == 400
        assert client.post("/api/tasks", json={"name": "bad", "prompt": "x", "schedule_type": "once", "schedule_expr": "1"}).status_code == 400
        assert client.post(f"/api/tasks/{tid}/pause").json()["task"]["status"] == "paused"
        assert client.post(f"/api/tasks/{tid}/pause").status_code == 404
        assert client.post(f"/api/tasks/{tid}/resume").json()["task"]["status"] == "active"
        run = client.post(f"/api/tasks/{tid}/run-now").json()["run"]
        assert run["status"] == "success" and run["output"] == "تم التنفيذ"
        runs = client.get(f"/api/tasks/{tid}/runs").json()["runs"]
        assert len(runs) == 1
        assert client.get("/api/notifications").json()["notifications"][0]["task_id"] == tid
        assert client.get("/api/tasks").json()["tasks"][0]["run_count"] == 1
        assert client.delete(f"/api/tasks/{tid}").json()["deleted"] is True
        assert client.post(f"/api/tasks/{tid}/run-now").status_code == 404


def test_upload_and_search(container, tmp_workspace):
    container.router.register("fake", ScriptedProvider([ModelResponse(content="ok")]))
    with make_client(container) as client:
        r = client.post("/api/upload", files={"file": ("report.txt", b"hello upload", "text/plain")})
        assert r.status_code == 200
        body = r.json()
        assert body["relative_path"] == "uploads/report.txt" and body["size"] == 12
        assert (tmp_workspace / "uploads" / "report.txt").read_bytes() == b"hello upload"
        # search stored messages (from a chat)
        client.post("/api/chat", json={"text": "ابحث عن كلمة فريدة pineapplexyz"})
        res = client.get("/api/search", params={"q": "pineapplexyz"}).json()["results"]
        assert res and res[0]["role"] == "user"


def test_websocket_streaming_approval_flow(container, tmp_workspace):
    provider = ScriptedProvider([
        ModelResponse(content="", tool_calls=[ToolCall(id="w1", name="file_manager", arguments={"action": "write", "path": "approved.txt", "content": "تمت الموافقة"})]),
        ModelResponse(content="تم إنشاء الملف بنجاح"),
    ])
    container.router.register("fake", provider)
    with make_client(container) as client:
        with client.websocket_connect("/ws/chat") as ws:
            ws.send_json({"type": "ping"})
            assert ws.receive_json()["type"] == "pong"
            ws.send_json({"type": "user_message", "text": "أنشئ ملفاً", "agent_mode": True})
            seen = []
            tokens = ""
            approved = False
            while True:
                ev = ws.receive_json()
                seen.append(ev["type"])
                if ev["type"] == "token":
                    tokens += ev["text"]
                if ev["type"] == "approval_required":
                    assert ev["tool"] == "file_manager" and ev["level"] == "write"
                    ws.send_json({"type": "approval_response", "id": ev["id"], "approved": True})
                    approved = True
                if ev["type"] == "done":
                    break
            assert approved
            assert "approval_required" in seen and "approval_resolved" in seen
            assert "tool_call" in seen and "tool_result" in seen and "token" in seen
            assert tokens == "تم إنشاء الملف بنجاح"
            assert (tmp_workspace / "approved.txt").read_text(encoding="utf-8") == "تمت الموافقة"

            # second run: empty message rejected, busy run rejected
            ws.send_json({"type": "user_message", "text": "   "})
            assert ws.receive_json()["type"] == "error"


def test_websocket_rejection_blocks_write(container, tmp_workspace):
    container.router.register("fake", ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="w1", name="file_manager", arguments={"action": "write", "path": "denied.txt", "content": "no"})]),
        ModelResponse(content="لم أكتب الملف"),
    ]))
    with make_client(container) as client:
        with client.websocket_connect("/ws/chat") as ws:
            ws.send_json({"type": "user_message", "text": "اكتب ملف"})
            while True:
                ev = ws.receive_json()
                if ev["type"] == "approval_required":
                    ws.send_json({"type": "approval_response", "id": ev["id"], "approved": False})
                if ev["type"] == "tool_result":
                    assert ev["ok"] is False and ev["metadata"]["denied"] is True
                if ev["type"] == "done":
                    assert ev["content"] == "لم أكتب الملف"
                    break
            assert not (tmp_workspace / "denied.txt").exists()
