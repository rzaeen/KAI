"""Integration tests for conversation export/import API endpoints."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from kai_core import Message, ToolCall
from kai_gateway import create_app


def _make_export_session(container):
    container.memory.ensure_session("sess-api", "جلسة التصدير")
    container.memory.add_message("sess-api", Message(role="system", content="SYSTEM_API_SECRET"))
    container.memory.add_message("sess-api", Message(role="user", content="سؤال المستخدم هنا"))
    container.memory.add_message("sess-api", Message(role="assistant", content="إجابة المساعد هنا"))
    container.memory.add_message("sess-api", Message(role="assistant", content="", tool_calls=[
        ToolCall(id="tc1", name="http_request", arguments={
            "url": "https://example.test", "api_key": "sk-api-export-secret-1234567890",
        }),
    ]))
    container.memory.add_message("sess-api", Message(role="tool", content="نتيجة", tool_call_id="tc1", name="http_request"))
    return "sess-api"


def test_export_json_and_markdown_headers_and_shapes(container):
    sid = _make_export_session(container)
    with TestClient(create_app(container)) as client:
        rj = client.get(f"/api/sessions/{sid}/export", params={"format": "json"})
        assert rj.status_code == 200
        assert rj.headers["content-type"].startswith("application/json")
        assert rj.headers["content-disposition"] == f'attachment; filename="kai-{sid}.json"'
        data = rj.json()
        assert data["schema"] == "kai.session.v1"
        assert set(data["session"]) == {"id", "title", "created_at", "updated_at"}
        assert data["session"]["id"] == sid and data["session"]["title"] == "جلسة التصدير"
        assert [m["role"] for m in data["messages"]] == ["user", "assistant", "assistant", "tool"]
        assert data["messages"][0]["content"] == "سؤال المستخدم هنا"
        assert data["messages"][1]["content"] == "إجابة المساعد هنا"
        assert data["messages"][2]["tool_calls"][0]["arguments"]["api_key"] == "[REDACTED]"
        raw = rj.text
        assert "SYSTEM_API_SECRET" not in raw and "sk-api-export-secret" not in raw

        # default is markdown; explicit markdown works; headers and content
        for params in ({}, {"format": "markdown"}):
            rm = client.get(f"/api/sessions/{sid}/export", params=params)
            assert rm.status_code == 200
            assert rm.headers["content-type"].startswith("text/markdown")
            assert rm.headers["content-disposition"] == f'attachment; filename="kai-{sid}.md"'
            text = rm.text
            assert text.startswith("# جلسة التصدير")
            assert "المستخدم (user)" in text and "المساعد (assistant)" in text and "الأداة (tool)" in text
            assert "سؤال المستخدم هنا" in text and "إجابة المساعد هنا" in text
            assert "SYSTEM_API_SECRET" not in text and "sk-api-export-secret" not in text
            assert "[REDACTED]" in text

        assert client.get("/api/sessions/unknown-session/export").status_code == 404
        assert client.get("/api/sessions/unknown-session/export", params={"format": "json"}).status_code == 404
        assert client.get(f"/api/sessions/{sid}/export", params={"format": "xml"}).status_code == 400


def test_import_roundtrip_new_session_and_old_untouched(container):
    sid = _make_export_session(container)
    with TestClient(create_app(container)) as client:
        exported = client.get(f"/api/sessions/{sid}/export", params={"format": "json"}).json()
        before_messages = client.get(f"/api/sessions/{sid}").json()["messages"]
        r = client.post("/api/sessions/import", json=exported)
        assert r.status_code == 200
        body = r.json()
        assert body["imported_messages"] == 4
        new_session = body["session"]
        assert new_session["id"] != sid and new_session["source"] == "import"
        assert new_session["title"] == "جلسة التصدير" and new_session["bot_id"] == "default"
        # old session untouched
        assert client.get(f"/api/sessions/{sid}").json()["messages"] == before_messages
        # imported messages preserve order and content; system excluded; no secret
        imported = client.get(f"/api/sessions/{new_session['id']}").json()
        assert [m["role"] for m in imported["messages"]] == ["user", "assistant", "assistant", "tool"]
        assert imported["messages"][0]["content"] == "سؤال المستخدم هنا"
        assert imported["messages"][2]["tool_calls"][0]["arguments"]["api_key"] == "[REDACTED]"
        assert "sk-api-export-secret" not in json.dumps(imported, ensure_ascii=False)
        # second import with payload trying to reuse old session id creates another new session
        exported["session"]["id"] = sid
        r2 = client.post("/api/sessions/import", json={"data": exported})
        assert r2.status_code == 200
        assert r2.json()["session"]["id"] not in (sid, new_session["id"])
        assert r2.json()["imported_messages"] == 4
        assert len(client.get(f"/api/sessions/{sid}").json()["messages"]) == len(before_messages)


def test_import_rejects_invalid_json_schema_roles_content_size_and_count(container):
    with TestClient(create_app(container)) as client:
        bad_json = client.post("/api/sessions/import", content=b"{not json",
                               headers={"content-type": "application/json"})
        assert bad_json.status_code == 400 and "JSON" in bad_json.json()["detail"]
        assert client.post("/api/sessions/import", content=b"",
                           headers={"content-type": "application/json"}).status_code == 400
        base = {"schema": "kai.session.v1", "session": {"title": "x"}, "messages": [{"role": "user", "content": "hi"}]}
        for bad in (
            {"schema": "wrong", "messages": []},
            {"schema": "kai.session.v1", "messages": [{"role": "system", "content": "x"}]},
            {"schema": "kai.session.v1", "messages": [{"role": "user", "content": "x" * 200001}]},
            {"schema": "kai.session.v1", "session": {"title": "t" * 201}, "messages": []},
            {"schema": "kai.session.v1", "messages": [{"role": "user", "content": "x", "tool_calls": "bad"}]},
            {"schema": "kai.session.v1", "messages": [{"role": "user", "content": "x"}] * 5001},
        ):
            r = client.post("/api/sessions/import", json=bad)
            assert r.status_code == 400, bad if len(str(bad)) < 200 else "large payload"
            assert r.json()["detail"]
        # oversized request body (>5 MB) rejected with 400
        huge = b'{"schema":"kai.session.v1","messages":[{"role":"user","content":"' + b"a" * (5 * 1024 * 1024 + 10) + b'"}]}'
        r = client.post("/api/sessions/import", content=huge, headers={"content-type": "application/json"})
        assert r.status_code == 400 and "large" in r.json()["detail"]
        # a valid minimal payload still works and is not affected by rejected attempts
        ok = client.post("/api/sessions/import", json=base)
        assert ok.status_code == 200 and ok.json()["imported_messages"] == 1


def test_export_import_require_auth(container):
    sid = _make_export_session(container)
    with TestClient(create_app(container, token="export-token")) as client:
        assert client.get(f"/api/sessions/{sid}/export").status_code == 401
        assert client.post("/api/sessions/import", json={"schema": "kai.session.v1", "messages": []}).status_code == 401
        headers = {"Authorization": "Bearer export-token"}
        assert client.get(f"/api/sessions/{sid}/export", headers=headers).status_code == 200
        assert client.post("/api/sessions/import", json={"schema": "kai.session.v1", "messages": []}, headers=headers).status_code == 200
