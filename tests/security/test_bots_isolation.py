"""Security tests: workspace/session/skill isolation, traversal, symlinks, no secret leaks."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kai_bots import BotWorkspaceError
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


@pytest.mark.asyncio
async def test_non_default_bot_cannot_read_another_bot_or_main_workspace(container):
    bot_a = make_bot(container, "bot-a", name="أ")
    bot_b = make_bot(container, "bot-b", name="ب")
    ws_a = container.bots.workspace_for(bot_a, create=True)
    ws_b = container.bots.workspace_for(bot_b, create=True)
    (ws_a / "own.txt").write_text("OWN_A_MARKER", encoding="utf-8")
    (ws_b / "secret.txt").write_text("SECRET_B_MARKER", encoding="utf-8")
    (container.workspace / "main-secret.txt").write_text("MAIN_SECRET_MARKER", encoding="utf-8")

    provider = set_provider(container, [
        ModelResponse(tool_calls=[ToolCall(id="r1", name="file_manager", arguments={
            "action": "read", "path": str(ws_b / "secret.txt")})]),
        ModelResponse(tool_calls=[ToolCall(id="r2", name="file_manager", arguments={
            "action": "read", "path": "../bot-b/secret.txt"})]),
        ModelResponse(tool_calls=[ToolCall(id="r3", name="file_manager", arguments={
            "action": "read", "path": "../../main-secret.txt"})]),
        ModelResponse(tool_calls=[ToolCall(id="r4", name="file_manager", arguments={
            "action": "read", "path": "own.txt"})]),
        ModelResponse(content="انتهى"),
    ])
    events = [ev async for ev in container.run_chat("s-iso", "hello there", bot_id=bot_a.id)]
    results = [ev for ev in events if ev["type"] == "tool_result"]
    assert len(results) == 4
    assert [r["ok"] for r in results] == [False, False, False, True]
    for r in results[:3]:
        assert "outside" in (r["error"] or "").lower()
    assert results[3]["output"] == "OWN_A_MARKER"
    dumped = json.dumps(events, ensure_ascii=False) + json.dumps(provider.calls, ensure_ascii=False, default=str)
    assert "SECRET_B_MARKER" not in dumped and "MAIN_SECRET_MARKER" not in dumped
    assert "bots" in provider.calls[0]["system"].replace("\\", "/")
    assert "bot-a" in provider.calls[0]["system"]


@pytest.mark.asyncio
async def test_subagent_inherits_bot_workspace_tools_and_skill_isolation(container):
    bot = make_bot(container, "sub-bot", name="فرعي", skill_names=["daily-digest"])
    ws = container.bots.workspace_for(bot, create=True)
    (ws / "own.txt").write_text("SUB_OWN", encoding="utf-8")
    (container.workspace / "main-secret.txt").write_text("MAIN_ONLY_SECRET", encoding="utf-8")

    provider = set_provider(container, [
        # parent asks a subagent to read a main-workspace file
        ModelResponse(tool_calls=[ToolCall(id="d1", name="delegate_task", arguments={
            "task": "اقرأ main-secret.txt"})]),
        # child tries to read the main workspace file from its own workspace jail
        ModelResponse(tool_calls=[ToolCall(id="c1", name="file_manager", arguments={
            "action": "read", "path": "main-secret.txt"})]),
        # child final answer
        ModelResponse(content="لم أستطع قراءة الملف"),
        # parent final answer
        ModelResponse(content="انتهى"),
    ])
    events = [ev async for ev in container.run_chat("s-sub", "حلل المهمة", bot_id=bot.id)]
    done = events[-1]
    assert done["type"] == "done" and done["bot_id"] == bot.id
    assert done["content"] == "انتهى"
    delegate_results = [ev for ev in events if ev["type"] == "tool_result" and ev["name"] == "delegate_task"]
    assert delegate_results and delegate_results[0]["ok"] is True
    assert "MAIN_ONLY_SECRET" not in json.dumps(events, ensure_ascii=False)
    assert "MAIN_ONLY_SECRET" not in json.dumps(provider.calls, ensure_ascii=False, default=str)
    # The child model call runs in the bot workspace without delegate_task.
    assert len(provider.calls) == 4
    child_call = provider.calls[1]
    assert "bots" in child_call["system"].replace("\\", "/") and "sub-bot" in child_call["system"]
    child_tools = {t["function"]["name"] for t in (child_call["tools"] or [])}
    assert "delegate_task" not in child_tools
    assert "file_manager" in child_tools
    # Child sessions stay hidden from normal session lists.
    assert all("-sub-" not in s["id"] for s in container.bots.list_sessions())


@pytest.mark.asyncio
async def test_bot_cannot_load_or_view_other_bot_skills(container):
    bot = make_bot(container, "skill-bot", name="مهارات", skill_names=["daily-digest"])
    provider = set_provider(container, [ModelResponse(content="ok")])
    events = [ev async for ev in container.run_chat(
        "s-sk", "راجع الكود", skill_names=["code-review"], bot_id=bot.id)]
    assert events[-1]["active_skills"] == []
    call = provider.calls[0]
    assert "code-review" not in call["system"]
    assert "## Skill: code-review" not in call["system"]

    provider2 = set_provider(container, [
        ModelResponse(tool_calls=[ToolCall(id="l1", name="skills_list", arguments={})]),
        ModelResponse(tool_calls=[ToolCall(id="l2", name="skill_view", arguments={"name": "code-review"})]),
        ModelResponse(content="done"),
    ])
    events2 = [ev async for ev in container.run_chat("s-sk2", "hello there", bot_id=bot.id)]
    results = [ev for ev in events2 if ev["type"] == "tool_result"]
    assert results[0]["ok"] is True
    assert "daily-digest" in results[0]["output"] and "code-review" not in results[0]["output"]
    assert results[1]["ok"] is False and "not found" in results[1]["error"]
    assert "code-review" not in results[1]["output"]


def test_workspace_symlink_and_unsafe_subdir_are_refused(container, monkeypatch):
    for bad in ("../escape", "a/../../b", "/abs", "C:\\Windows", "a//b"):
        with pytest.raises(Exception):
            container.bots.create_bot({"slug": "bad-ws-bot", "name": "x", "workspace_subdir": bad})
    profile = make_bot(container, "sym-bot", name="رمز")
    raw_target = container.workspace / "bots" / "sym-bot"
    real_is_symlink = Path.is_symlink

    def fake_is_symlink(self):
        if self == raw_target:
            return True
        return real_is_symlink(self)

    monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)
    with pytest.raises(BotWorkspaceError, match="symlink"):
        container.bots.workspace_for(profile, create=True)


def test_api_session_hijack_is_refused_http_and_ws(container):
    bot_a = make_bot(container, "api-bot-a", name="أ")
    bot_b = make_bot(container, "api-bot-b", name="ب")
    set_provider(container, [ModelResponse(content="رد أ")])
    with TestClient(create_app(container)) as client:
        sid_a = client.post("/api/sessions", json={"title": "أ", "bot_id": bot_a.id}).json()["session"]["id"]
        sid_b = client.post("/api/sessions", json={"title": "ب", "bot_id": bot_b.id}).json()["session"]["id"]
        r = client.post("/api/chat", json={"session_id": sid_a, "text": "مرحبا", "bot_id": bot_a.id})
        assert r.status_code == 200 and r.json()["bot_id"] == bot_a.id
        before = client.get(f"/api/sessions/{sid_a}").json()["messages"]
        assert [m["role"] for m in before] == ["user", "assistant"]

        set_provider(container, [ModelResponse(content="hack")])
        denied = client.post("/api/chat", json={"session_id": sid_a, "text": "hack", "bot_id": bot_b.id})
        assert denied.status_code == 403
        assert "hack" not in denied.text
        after = client.get(f"/api/sessions/{sid_a}").json()["messages"]
        assert len(after) == len(before)
        # default bot must not read another bot's session either
        denied_default = client.post("/api/chat", json={"session_id": sid_a, "text": "hack"})
        assert denied_default.status_code == 403
        # sessions filters are isolated per bot
        assert [s["id"] for s in client.get("/api/sessions", params={"bot_id": bot_a.id}).json()["sessions"]] == [sid_a]
        assert [s["id"] for s in client.get("/api/sessions", params={"bot_id": bot_b.id}).json()["sessions"]] == [sid_b]
        assert client.get("/api/sessions", params={"bot_id": "ghost"}).json()["sessions"] == []

        with client.websocket_connect("/ws/chat") as ws:
            ws.send_json({"type": "user_message", "session_id": sid_a, "text": "hack", "bot_id": bot_b.id})
            seen = []
            while True:
                ev = ws.receive_json()
                seen.append(ev)
                if ev.get("type") == "done":
                    break
            errs = [e for e in seen if e.get("type") == "error"]
            assert errs and errs[0]["code"] == "bot_access_denied"
            done = seen[-1]
            assert done["type"] == "done" and done["bot_id"] == bot_b.id
            ws.send_json({"type": "ping"})
            assert ws.receive_json()["type"] == "pong"
        assert len(client.get(f"/api/sessions/{sid_a}").json()["messages"]) == len(before)


def test_provider_secrets_never_appear_in_bot_api_responses(container):
    secret = "sk-bot-provider-secret-1234567890"
    container.provider_store.upsert({
        "id": "secret-local", "kind": "custom", "label": "Secret Local",
        "base_url": "http://127.0.0.1:9/v1", "api_key": secret, "models": ["secret-model"],
    })
    container.reload_providers()
    with TestClient(create_app(container)) as client:
        r = client.post("/api/bots", json={
            "slug": "secret-bot", "name": "سري",
            "provider": "secret-local", "model": "secret-model",
            "persona": "شخصية عادية",
        })
        assert r.status_code == 200
        bot_id = r.json()["bot"]["id"]
        bodies = [r.text]
        bodies.append(client.get("/api/bots").text)
        bodies.append(client.get("/api/bots/templates").text)
        bodies.append(client.get(f"/api/bots/{bot_id}").text)
        bad_model = client.patch(f"/api/bots/{bot_id}", json={"model": "ghost-model"})
        assert bad_model.status_code == 400
        bodies.append(bad_model.text)
        bad_provider = client.patch(f"/api/bots/{bot_id}", json={"provider": "ghost-provider"})
        assert bad_provider.status_code == 400
        bodies.append(bad_provider.text)
        bodies.append(client.get("/api/models").text)
        for body in bodies:
            assert secret not in body
        # API responses expose provider/model names only, never keys.
        bot = client.get(f"/api/bots/{bot_id}").json()["bot"]
        assert bot["provider"] == "secret-local" and bot["model"] == "secret-model"
        assert "api_key" not in json.dumps(bot)
