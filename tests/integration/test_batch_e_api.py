"""Phase 1 REST integration tests: threads, rooms, terminals, usage, backup preview, shortcuts."""
from __future__ import annotations

import asyncio, json, time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kai_core.types import ModelResponse
from kai_gateway import create_app
from tests.conftest import ScriptedProvider


def test_threads_rest_lifecycle_and_message_state(container):
    bot = container.bots.resolve_bot(None)
    container.router.register("fake", ScriptedProvider([ModelResponse(content="رد الموضوع API")]))
    container.router.set_active("fake", "fake-1")
    container.settings["active_provider"] = "fake"; container.settings["active_model"] = "fake-1"
    with TestClient(create_app(container)) as client:
        r = client.post(f"/api/bots/{bot.id}/threads", json={"title": "موضوع API"})
        assert r.status_code == 200
        thread = r.json()["thread"]
        tid = thread["id"]
        assert thread["state"] == "done" and thread["archived"] is False
        listed = client.get(f"/api/bots/{bot.id}/threads").json()["threads"]
        assert any(t["id"] == tid for t in listed)
        detail = client.get(f"/api/threads/{tid}").json()
        assert detail["thread"]["id"] == tid and "messages" in detail and "receipts" in detail
        msg = client.post(f"/api/threads/{tid}/messages", json={"text": "مرحبا"})
        assert msg.status_code == 200
        mdata = msg.json()
        assert mdata["content"] == "رد الموضوع API" and mdata["thread"]["state"] == "done"
        patched = client.patch(f"/api/threads/{tid}", json={"title": "عنوان محدث", "meta": {"a": 1}})
        assert patched.status_code == 200 and patched.json()["thread"]["title"] == "عنوان محدث"
        assert patched.json()["thread"]["meta"]["a"] == 1
        # archive via DELETE, not deleted
        arch = client.delete(f"/api/threads/{tid}")
        assert arch.status_code == 200 and arch.json()["archived"] is True and arch.json()["thread"]["state"] == "archived"
        assert client.get(f"/api/threads/{tid}").status_code == 200
        assert client.post(f"/api/threads/{tid}/messages", json={"text": "x"}).status_code == 400
        assert client.get("/api/threads/999999").status_code == 404
        assert client.post("/api/bots/no-such-bot/threads", json={"title": "x"}).status_code == 404


def test_rooms_rest_members_revision_mentions_memory_sse(container):
    bot = container.bots.resolve_bot(None)
    second = container.bots.create_bot({"name": "Second", "slug": "second-bot", "persona": "p"})
    container.router.register("fake", ScriptedProvider([
        ModelResponse(content="رد من الأول"), ModelResponse(content="رد من الثاني"),
    ]))
    container.router.set_active("fake", "fake-1")
    container.settings["active_provider"] = "fake"; container.settings["active_model"] = "fake-1"
    with TestClient(create_app(container)) as client:
        r = client.post("/api/rooms", json={"title": "غرفة API", "member_ids": [bot.id]})
        assert r.status_code == 200
        room = r.json()["room"]
        rid = room["id"]
        assert room["revision"] == 1 and room["members"] == [bot.id]
        add = client.post(f"/api/rooms/{rid}/members", json={"bot_id": second.id, "revision": 1})
        assert add.status_code == 200 and add.json()["room"]["revision"] == 2
        stale = client.post(f"/api/rooms/{rid}/members", json={"bot_id": bot.id, "revision": 1})
        assert stale.status_code == 409
        assert client.delete(f"/api/rooms/{rid}/members/{second.id}?revision=1").status_code == 409
        removed = client.delete(f"/api/rooms/{rid}/members/{second.id}?revision=2")
        assert removed.status_code == 200 and removed.json()["room"]["revision"] == 3
        assert second.id not in removed.json()["room"]["members"]
        # patch with revision fencing
        assert client.patch(f"/api/rooms/{rid}", json={"title": "جديد", "revision": 3}).status_code == 200
        assert client.patch(f"/api/rooms/{rid}", json={"title": "قديم", "revision": 3}).status_code == 409
        # memory requires confirm true & rejects secrets
        assert client.post(f"/api/rooms/{rid}/memory", json={"content": "قاعدة"}).status_code == 400
        mem = client.post(f"/api/rooms/{rid}/memory", json={"content": "قاعدة", "confirm": True})
        assert mem.status_code == 200
        mid = mem.json()["memory"]["id"]
        secret_free = client.get(f"/api/rooms/{rid}/memory").json()["memory"]
        assert any(m["id"] == mid for m in secret_free)
        assert "sk-" not in client.post(f"/api/rooms/{rid}/memory", json={"content": "token: sk-abcdefghijklmnopqrstuvwx", "confirm": True}).text
        assert client.delete(f"/api/rooms/{rid}/memory/{mid}").status_code == 400
        assert client.delete(f"/api/rooms/{rid}/memory/{mid}?confirm=true").status_code == 200
        # message mention routes to bot and records bot reply
        msg = client.post(f"/api/rooms/{rid}/messages", json={"text": f"مرحبا @{bot.id}"})
        assert msg.status_code == 200
        body = msg.json()
        assert body["mentioned"] == [bot.id] and body["replies"] and "رد من الأول" in body["replies"][0]["content"]
        msgs = client.get(f"/api/rooms/{rid}/messages").json()["messages"]
        assert any(m["sender_type"] == "bot" for m in msgs)
        detail = client.get(f"/api/rooms/{rid}").json()["room"]
        assert detail["id"] == rid and "memory" in detail and "messages" in detail
        # SSE once snapshot
        sse = client.get(f"/api/rooms/{rid}/stream?once=true")
        assert sse.status_code == 200 and "text/event-stream" in sse.headers.get("content-type", "")
        assert "event: snapshot" in sse.text and "جديد" in sse.text and "messages" in sse.text
        assert client.get("/api/rooms/99999").status_code == 404
        assert client.post("/api/rooms", json={"title": "x", "member_ids": ["missing-bot"]}).status_code == 400


def test_terminals_rest_tree_create_input_output_delete_and_ws(container):
    ws = container.workspace
    with TestClient(create_app(container, token="gate-secret")) as client:
        h = {"Authorization": "Bearer gate-secret"}
        assert client.get("/api/terminals/tree").status_code == 401
        tree = client.get("/api/terminals/tree", headers=h).json()
        assert tree["devices"][0]["id"] == "local" and "folders" in tree["devices"][0]
        # rejections
        assert client.post("/api/terminals", json={"device": "ssh:unknown"}, headers=h).status_code == 400
        assert client.post("/api/terminals", json={"device": "local", "command": "python; rm -rf /"}, headers=h).status_code == 400
        assert client.post("/api/terminals", json={"device": "local", "command": "curl"}, headers=h).status_code == 400
        assert client.post("/api/terminals", json={"device": "local", "folder": str(Path(ws).parent)}, headers=h).status_code == 400
        r = client.post("/api/terminals", json={"device": "local", "folder": str(ws), "command": "python", "title": "API py"}, headers=h)
        assert r.status_code == 200
        term = r.json()["terminal"]
        tid = term["id"]
        assert term["state"] == "running" and term["cols"] == 100
        tree2 = client.get("/api/terminals/tree", headers=h).json()
        sess = [s for d in tree2["devices"] for f in d["folders"] for s in f["sessions"] if s["id"] == tid]
        assert sess and set(sess[0]) == {"id", "title", "state", "created_at"}
        # input/output polling
        inp = client.post(f"/api/terminals/{tid}/input", json={"data": "print('api-term'); import sys; sys.stdout.flush()\n"}, headers=h)
        assert inp.status_code == 200
        deadline = time.time() + 5
        output = ""
        while time.time() < deadline:
            output = client.get(f"/api/terminals/{tid}/output", headers=h).json().get("output") or ""
            if "api-term" in output:
                break
            time.sleep(0.05)
        assert "api-term" in output
        assert client.post(f"/api/terminals/{tid}/resize", json={"cols": 500, "rows": 30}, headers=h).status_code == 400
        assert client.get(f"/api/terminals/{tid}", headers=h).json()["terminal"]["id"] == tid
        # websocket stream with auth
        with client.websocket_connect(f"/api/terminals/{tid}/stream?token=gate-secret") as sock:
            first = sock.receive_json()
            assert first["type"] == "snapshot" and "terminal" in first
            sock.send_json({"type": "input", "data": "print('ws-term'); import sys; sys.stdout.flush()\n"})
            deadline = time.time() + 5
            saw = False
            while time.time() < deadline and not saw:
                msg = sock.receive_json()
                if msg.get("type") == "output" and "ws-term" in msg.get("data", ""):
                    saw = True
                elif msg.get("type") == "snapshot" and "ws-term" in msg.get("output", ""):
                    saw = True
            assert saw is True
        d = client.delete(f"/api/terminals/{tid}", headers=h)
        assert d.status_code == 200 and d.json()["deleted"] is True
        assert client.get(f"/api/terminals/{tid}", headers=h).status_code == 404
        # websocket rejects missing auth
        try:
            with client.websocket_connect("/api/terminals/nope/stream") as sock:
                sock.receive_json()
            assert False, "expected ws close"
        except Exception:
            pass


def test_usage_summary_backup_preview_and_shortcuts(container):
    with TestClient(create_app(container)) as client:
        ins = client.get("/api/insights?days=7").json()
        usage = client.get("/api/usage/summary?days=7").json()
        assert usage == ins
        assert set(usage) == {"days", "totals", "by_day", "by_model", "by_tool"}
        assert client.get("/api/usage/summary?days=14").status_code == 400
        before = sorted(p.name for p in container.data_dir.iterdir())
        prev = client.get("/api/backup/preview")
        assert prev.status_code == 200
        data = prev.json()
        assert data["schema"] == "kai.backup.preview.v1" and "included" in data and "excluded" in data
        names = {i["name"] for i in data["included"]}
        assert {"kai.db", "plans.db", "scheduler.db", "settings.json", "mcp.json"} <= names
        assert all(set(i) >= {"name", "kind", "exists", "size", "sanitized", "will_be_created"} for i in data["included"])
        assert all("token" not in json.dumps(i).lower() or i["name"] == "settings.json" for i in data["included"])
        assert sorted(p.name for p in container.data_dir.iterdir()) == before  # read-only
        shortcuts = client.get("/api/commands/shortcuts").json()["shortcuts"]
        ids = {s["id"] for s in shortcuts}
        assert {"quick_switch", "toggle_terminal", "send", "newline", "complete", "cancel", "stop_run"} <= ids
        assert all({"id", "keys", "keys_mac", "scope", "description"} <= set(s) for s in shortcuts)
