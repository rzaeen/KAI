"""Integration tests for bots REST API, sessions filtering, WebSocket and CLI."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from kai_api.cli import build_parser, main
from kai_core.types import ModelResponse, ToolCall
from kai_gateway import create_app
from tests.conftest import ScriptedProvider


def set_provider(container, responses):
    provider = ScriptedProvider(responses)
    container.router.register("fake", provider)
    container.router.set_active("fake", "fake-1")
    return provider


def make_bot(container, slug, **fields):
    data = {"slug": slug, "name": fields.pop("name", slug)}
    data.update(fields)
    return container.bots.create_bot(data)


def test_bots_and_sessions_endpoints_require_auth(container):
    app = create_app(container, token="bot-token-123")
    with TestClient(app) as client:
        for method, path, body in [
            ("GET", "/api/bots", None),
            ("GET", "/api/bots/templates", None),
            ("POST", "/api/bots", {"slug": "x-bot", "name": "x"}),
            ("GET", "/api/bots/default", None),
            ("PATCH", "/api/bots/default", {"name": "hacked"}),
            ("DELETE", "/api/bots/default", None),
            ("GET", "/api/sessions", None),
            ("POST", "/api/sessions", {"title": "x"}),
            ("POST", "/api/chat", {"text": "hi", "bot_id": "default"}),
        ]:
            r = client.request(method, path, json=body)
            assert r.status_code == 401, (method, path)
        headers = {"Authorization": "Bearer bot-token-123"}
        r = client.get("/api/bots", headers=headers)
        assert r.status_code == 200 and r.json()["default_bot_id"] == "default"
        assert client.get("/api/bots/templates", headers=headers).status_code == 200
        assert client.post("/api/bots", json={"slug": "authed-bot", "name": "authed"}, headers=headers).status_code == 200
        assert client.post("/api/sessions", json={"title": "authed"}, headers=headers).status_code == 200


def test_bots_templates_crud_default_protection_and_validation(container):
    with TestClient(create_app(container)) as client:
        listing = client.get("/api/bots").json()
        assert listing["default_bot_id"] == "default"
        assert len(listing["templates"]) == 6
        assert listing["bots"][0]["id"] == "default" and listing["bots"][0]["is_default"] is True
        templates = client.get("/api/bots/templates").json()["templates"]
        assert [t["id"] for t in templates] == [
            "mail-assistant", "code-reviewer", "source-researcher",
            "file-manager", "report-editor", "support-agent",
        ]
        assert all(t["persona"] and t["skill_names"] for t in templates)

        # template-only creation works and uses the template's persona + KAI skill
        r1 = client.post("/api/bots", json={"template_id": "mail-assistant"})
        assert r1.status_code == 200
        b1 = r1.json()["bot"]
        assert b1["is_default"] is False and b1["skill_names"] == ["mail-sorter"]
        assert b1["language"] == "ar" and b1["persona"] and b1["id"] != "mail-assistant"
        r2 = client.post("/api/bots", json={"template_id": "mail-assistant", "slug": "mail-two", "name": "بريد 2"})
        assert r2.status_code == 200
        b2 = r2.json()["bot"]
        assert b2["id"] != b1["id"] and b2["slug"] == "mail-two" and b2["name"] == "بريد 2"
        assert b2["skill_names"] == ["mail-sorter"]

        # custom CRUD
        r = client.post("/api/bots", json={
            "slug": "custom-bot", "name": "بوت مخصص", "title": "عنوان",
            "persona": "شخصية مخصصة أصلية", "skill_names": ["code-review"],
            "language": "en", "approval_policy": "always_ask",
            "workspace_subdir": "project-a",
        })
        assert r.status_code == 200
        bot = r.json()["bot"]
        id_ = bot["id"]
        assert bot["provider"] is None and bot["model"] is None
        assert bot["created_at"] > 0 and bot["updated_at"] > 0
        assert client.get(f"/api/bots/{id_}").json()["bot"]["slug"] == "custom-bot"
        assert client.get("/api/bots/custom-bot").json()["bot"]["id"] == id_  # slug lookup

        patched = client.patch(f"/api/bots/{id_}", json={
            "title": "عنوان جديد", "persona": "شخصية معدلة", "language": "ar",
            "skill_names": ["daily-digest"], "allowed_tools": ["file_manager"],
            "workspace_subdir": "project-b",
        })
        assert patched.status_code == 200
        pb = patched.json()["bot"]
        assert pb["title"] == "عنوان جديد" and pb["persona"] == "شخصية معدلة"
        assert pb["skill_names"] == ["daily-digest"] and pb["allowed_tools"] == ["file_manager"]
        assert pb["workspace_subdir"] == "project-b"

        applied = client.post(f"/api/bots/{id_}/templates/apply", json={"template_id": "support-agent"})
        assert applied.status_code == 200
        ab = applied.json()["bot"]
        assert ab["skill_names"] == ["support-reply"] and "دعم" in ab["persona"]
        assert client.post(f"/api/bots/{id_}/templates/apply", json={"template_id": "nope"}).status_code == 400

        # conversations
        assert client.get(f"/api/bots/{id_}/conversations").json()["conversations"] == []
        sess = client.post("/api/sessions", json={"title": "محادثة البوت", "bot_id": id_}).json()["session"]
        convs = client.get(f"/api/bots/{id_}/conversations").json()["conversations"]
        assert len(convs) == 1 and convs[0]["id"] == sess["id"] and convs[0]["bot_id"] == id_

        # validation errors
        assert client.post("/api/bots", json={"slug": "custom-bot", "name": "dup"}).status_code == 409
        assert client.post("/api/bots", json={"slug": "Bad Slug", "name": "x"}).status_code == 400
        assert client.post("/api/bots", json={"slug": "no-name"}).status_code == 400
        assert client.post("/api/bots", json={"slug": "x", "name": "x", "skill_names": ["no-such-skill"]}).status_code == 400
        assert client.post("/api/bots", json={"slug": "x", "name": "x", "provider": "ghost"}).status_code == 400
        assert client.post("/api/bots", json={"slug": "x", "name": "x", "provider": "fake", "model": "ghost-model"}).status_code == 400
        assert client.post("/api/bots", json={"slug": "x", "name": "x", "allowed_tools": ["not_a_tool"]}).status_code == 400
        assert client.post("/api/bots", json={"slug": "x", "name": "x", "workspace_subdir": "../escape"}).status_code == 400
        assert client.post("/api/bots", json={"slug": "x", "name": "x", "template_id": "nope"}).status_code == 400
        assert client.patch(f"/api/bots/{id_}", json={"skill_names": ["no-such-skill"]}).status_code == 400
        assert client.get("/api/bots/ghost-id").status_code == 404
        assert client.patch("/api/bots/ghost-id", json={"name": "x"}).status_code == 404
        assert client.get("/api/bots/ghost-id/conversations").status_code == 404

        container.skills.disable("daily-digest")
        assert client.post("/api/bots", json={"slug": "disabled-bot", "name": "x", "skill_names": ["daily-digest"]}).status_code == 400
        container.skills.enable("daily-digest")

        # default bot protection
        default_patch = client.patch("/api/bots/default", json={"name": "KAI الرئيسي"})
        assert default_patch.status_code == 200 and default_patch.json()["bot"]["is_default"] is True
        assert client.patch("/api/bots/default", json={"slug": "other"}).status_code == 400
        assert client.delete("/api/bots/default").status_code == 400
        assert client.get("/api/bots/default").status_code == 200

        # delete custom bot removes it and its conversation link
        deleted = client.delete(f"/api/bots/{id_}")
        assert deleted.status_code == 200 and deleted.json()["deleted"] is True
        assert client.get(f"/api/bots/{id_}").status_code == 404
        assert client.get(f"/api/sessions/{sess['id']}").status_code == 404
        assert client.delete(f"/api/bots/{id_}").status_code == 404


def test_sessions_filter_and_chat_with_bot_profile(container):
    bot = make_bot(container, "chat-bot", name="محادثة", persona="أنت بوت المحادثة المخصص.",
                   skill_names=["daily-digest"])
    provider = set_provider(container, [ModelResponse(content="رد البوت المخصص")])
    with TestClient(create_app(container)) as client:
        s1 = client.post("/api/sessions", json={"title": "جلسة البوت", "bot_id": bot.id}).json()["session"]
        s2 = client.post("/api/sessions", json={"title": "جلسة افتراضية"}).json()["session"]
        assert s1["bot_id"] == bot.id and s2["bot_id"] == "default"
        assert client.post("/api/sessions", json={"title": "bad", "bot_id": "ghost-bot"}).status_code == 404

        all_sessions = client.get("/api/sessions").json()["sessions"]
        assert {s["id"]: s["bot_id"] for s in all_sessions} == {s1["id"]: bot.id, s2["id"]: "default"}
        only_bot = client.get("/api/sessions", params={"bot_id": bot.id}).json()["sessions"]
        assert [s["id"] for s in only_bot] == [s1["id"]]
        only_default = client.get("/api/sessions", params={"bot_id": "default"}).json()["sessions"]
        assert [s["id"] for s in only_default] == [s2["id"]]
        assert client.get("/api/sessions", params={"bot_id": "ghost"}).json()["sessions"] == []
        detail = client.get(f"/api/sessions/{s1['id']}").json()
        assert detail["session"]["bot_id"] == bot.id and detail["messages"] == []

        r = client.post("/api/chat", json={"session_id": s1["id"], "text": "hello there", "bot_id": bot.id})
        assert r.status_code == 200
        body = r.json()
        assert body["bot_id"] == bot.id and body["content"] == "رد البوت المخصص"
        call = provider.calls[0]
        assert "أنت بوت المحادثة المخصص." in call["system"]
        assert "daily-digest" in call["system"] and "code-review" not in call["system"]
        msgs = client.get(f"/api/sessions/{s1['id']}").json()["messages"]
        assert [m["role"] for m in msgs] == ["user", "assistant"]
        assert client.get(f"/api/bots/{bot.id}/conversations").json()["conversations"][0]["id"] == s1["id"]
        assert client.post("/api/chat", json={"text": "hi", "bot_id": "ghost-bot"}).status_code == 404
        assert client.post("/api/chat", json={"session_id": s1["id"], "text": "hack", "bot_id": "default"}).status_code == 403


def test_websocket_bot_id_workspace_approval_and_unknown_bot(container):
    bot = make_bot(container, "ws-bot", name="ويب سوكت", persona="بوت ويب سوكت")
    provider = set_provider(container, [
        ModelResponse(tool_calls=[ToolCall(id="w1", name="file_manager", arguments={
            "action": "write", "path": "ws-out.txt", "content": "محتوى البوت"})]),
        ModelResponse(content="تمت الكتابة داخل مساحة البوت"),
    ])
    with TestClient(create_app(container)) as client:
        with client.websocket_connect("/ws/chat") as ws:
            ws.send_json({
                "type": "user_message", "session_id": "ws-bot-sess", "text": "اكتب ملف",
                "agent_mode": True, "bot_id": bot.id,
            })
            seen = []
            approved = False
            while True:
                ev = ws.receive_json()
                seen.append(ev)
                if ev["type"] == "approval_required":
                    assert ev["session_id"] == "ws-bot-sess"
                    ws.send_json({"type": "approval_response", "id": ev["id"], "approved": True})
                    approved = True
                if ev["type"] == "done":
                    break
            assert approved
            start = [e for e in seen if e["type"] == "start"][0]
            done = [e for e in seen if e["type"] == "done"][0]
            assert start["bot_id"] == bot.id and done["bot_id"] == bot.id
            assert done["content"] == "تمت الكتابة داخل مساحة البوت"
            ws_workspace = container.bots.workspace_for(bot)
            assert (ws_workspace / "ws-out.txt").read_text(encoding="utf-8") == "محتوى البوت"
            assert not (container.workspace / "ws-out.txt").exists()
            session = client.get("/api/sessions/ws-bot-sess").json()["session"]
            assert session["bot_id"] == bot.id

            # unknown bot id is reported and the socket stays usable
            ws.send_json({"type": "user_message", "session_id": "ws-ghost-sess", "text": "hi", "bot_id": "ghost-bot"})
            ghost = []
            while True:
                ev = ws.receive_json()
                ghost.append(ev)
                if ev["type"] == "done":
                    break
            errs = [e for e in ghost if e["type"] == "error"]
            assert errs and errs[0]["code"] == "bot_not_found"
            assert ghost[-1]["type"] == "done"
            assert ghost[-1]["bot_id"] == "ghost-bot"
            ws.send_json({"type": "ping"})
            assert ws.receive_json()["type"] == "pong"
    assert provider.calls


def test_cli_bots_commands_and_chat_bot_option(tmp_path, capsys):
    data = str(tmp_path / "data")
    ws = str(tmp_path / "ws")
    base = ["--data-dir", data, "--workspace", ws]

    assert main(base + ["bots", "list", "--json"]) == 0
    listing = json.loads(capsys.readouterr().out)
    assert listing["default_bot_id"] == "default" and len(listing["templates"]) == 6
    assert [b["id"] for b in listing["bots"]] == ["default"]

    assert main(base + ["bots", "templates", "--json"]) == 0
    assert len(json.loads(capsys.readouterr().out)["templates"]) == 6

    assert main(base + ["bots", "create", "--template", "mail-assistant", "--slug", "cli-mail",
                        "--name", "بريد CLI", "--json"]) == 0
    created = json.loads(capsys.readouterr().out)["bot"]
    assert created["slug"] == "cli-mail" and created["skill_names"] == ["mail-sorter"]
    assert created["persona"]

    assert main(base + ["bots", "edit", "cli-mail", "--persona", "شخصية معدلة",
                        "--skill", "daily-digest", "--json"]) == 0
    edited = json.loads(capsys.readouterr().out)["bot"]
    assert edited["persona"] == "شخصية معدلة" and edited["skill_names"] == ["daily-digest"]

    assert main(base + ["bots", "show", "cli-mail", "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)["bot"]
    assert shown["id"] == edited["id"] and shown["persona"] == "شخصية معدلة"

    assert main(base + ["bots", "create", "--name", "سيئ", "--slug", "bad-cli-bot",
                        "--skill", "ghost-skill"]) == 1
    assert "not found" in capsys.readouterr().err

    assert main(base + ["bots", "delete", "default"]) == 1
    assert "default" in capsys.readouterr().err

    assert main(base + ["bots", "delete", "cli-mail", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["deleted"] is True
    assert main(base + ["bots", "show", "cli-mail"]) == 1
    capsys.readouterr()

    parser = build_parser()
    args = parser.parse_args(["chat", "--bot", "cli-mail", "--skill", "daily-digest"])
    assert args.bot == "cli-mail" and args.skill == ["daily-digest"]
    args2 = parser.parse_args(["--data-dir", data, "--workspace", ws, "bots", "list", "--json"])
    assert args2.bots_action == "list" and args2.bots_json is True
