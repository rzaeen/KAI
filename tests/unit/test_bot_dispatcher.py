"""Bot dispatcher tests: persona, skills, tools, model, workspace, approvals, sessions."""
from __future__ import annotations

from pathlib import Path

import pytest

from kai_bots import BotAccessDenied, BotNotFoundError
from kai_core import ToolContext
from kai_core.types import ModelResponse, ToolCall
from tests.conftest import ScriptedProvider


def set_provider(container, responses):
    provider = ScriptedProvider(responses)
    container.router.register("fake", provider)
    container.router.set_active("fake", "fake-1")
    return provider


def make_bot(container, slug="test-bot", **fields):
    data = {"slug": slug, "name": fields.pop("name", slug)}
    data.update(fields)
    return container.bots.create_bot(data)


@pytest.mark.asyncio
async def test_default_bot_matches_existing_behaviour(container):
    provider = set_provider(container, [ModelResponse(content="مرحبا")])
    loop = container.build_loop()
    assert loop._bot_profile.id == "default" and loop._bot_profile.is_default
    assert Path(loop.workspace).resolve() == container.workspace.resolve()
    events = [ev async for ev in container.run_chat("s-default", "hello there")]
    assert events[0]["type"] == "start" and events[0]["bot_id"] == "default"
    done = events[-1]
    assert done["type"] == "done" and done["bot_id"] == "default" and done["content"] == "مرحبا"
    call = provider.calls[0]
    system = call["system"]
    assert "You are KAI" in system
    assert "daily-digest" in system and "code-review" in system
    offered = {t["function"]["name"] for t in call["tools"]}
    assert {"file_manager", "terminal", "skills_list", "skill_view"} <= offered
    session = container.bots.get_session("s-default")
    assert session["bot_id"] == "default"
    listed = {s["id"]: s for s in container.bots.list_sessions()}
    assert listed["s-default"]["bot_id"] == "default"


@pytest.mark.asyncio
async def test_custom_bot_persona_language_skills_model_workspace_and_tools(container):
    provider = set_provider(container, [ModelResponse(content="تم التلخيص")])
    profile = make_bot(
        container, "digest-bot", name="موجز", title="مساعد الموجز",
        persona="شخصية خاصة: أنت مساعد موجز ودقيق.",
        language="en", skill_names=["daily-digest"],
        allowed_tools=["file_manager", "skills_list", "skill_view"],
        provider="fake", model="fake-1", workspace_subdir="work",
    )
    events = [ev async for ev in container.run_chat("s-bot", "لخّص يومي من فضلك", bot_id=profile.id)]
    assert events[0]["bot_id"] == profile.id
    done = events[-1]
    assert done["bot_id"] == profile.id and done["active_skills"] == ["daily-digest"]
    call = provider.calls[0]
    system = call["system"]
    assert "You are KAI" in system
    assert "شخصية خاصة: أنت مساعد موجز ودقيق." in system
    assert "Reply in English (en)" in system
    assert "## Skill: daily-digest" in system and "daily-digest" in system
    assert "code-review" not in system and "## Skill: code-review" not in system
    assert call["model"] == "fake-1"
    # daily-digest narrows tools to its declared file_manager
    assert {t["function"]["name"] for t in call["tools"]} == {"file_manager"}
    expected_ws = (container.workspace / "bots" / "digest-bot" / "work").resolve()
    assert Path(container.bots.workspace_for(profile)).resolve() == expected_ws
    assert expected_ws.is_dir()
    session = container.bots.get_session("s-bot")
    assert session["bot_id"] == profile.id


@pytest.mark.asyncio
async def test_bot_tool_view_restricts_tools_and_skill_tools_to_bot_scope(container):
    set_provider(container, [ModelResponse(content="ok")])
    profile = make_bot(
        container, "scoped-bot", name="مقيد",
        skill_names=["daily-digest"],
        allowed_tools=["file_manager", "skills_list", "skill_view"],
    )
    provider = set_provider(container, [ModelResponse(content="ok")])
    events = [ev async for ev in container.run_chat("s-scope", "hello there", bot_id=profile.id)]
    assert events[-1]["bot_id"] == profile.id
    offered = {t["function"]["name"] for t in provider.calls[0]["tools"]}
    assert offered == {"file_manager", "skills_list", "skill_view"}

    loop = container.build_loop(profile.id)
    ctx = ToolContext(workspace=loop.workspace)
    lst = await loop.tools.get("skills_list").execute({}, ctx)
    assert lst.ok and "daily-digest" in lst.output and "code-review" not in lst.output
    own = await loop.tools.get("skill_view").execute({"name": "daily-digest"}, ctx)
    assert own.ok and "daily-digest" in own.output
    other = await loop.tools.get("skill_view").execute({"name": "code-review"}, ctx)
    assert other.ok is False and "not found" in other.error
    assert "code-review" not in other.output


@pytest.mark.asyncio
async def test_explicit_skill_cannot_escape_bot_skills(container):
    provider = set_provider(container, [ModelResponse(content="ok")])
    profile = make_bot(container, "narrow-bot", name="ضيق", skill_names=["daily-digest"])
    events = [
        ev async for ev in container.run_chat(
            "s-narrow", "راجع الكود", skill_names=["code-review"], bot_id=profile.id,
        )
    ]
    done = events[-1]
    assert done["active_skills"] == []
    call = provider.calls[0]
    assert "code-review" not in call["system"]
    assert "## Skill: code-review" not in call["system"]
    assert not [ev for ev in events if ev["type"] == "skill_loaded"]

    # auto-router also only sees the bot's skills: the code-review trigger does not load it
    provider2 = set_provider(container, [ModelResponse(content="ok")])
    events2 = [ev async for ev in container.run_chat("s-narrow2", "راجع الكود", bot_id=profile.id)]
    assert events2[-1]["active_skills"] == []
    assert "code-review" not in provider2.calls[0]["system"]


@pytest.mark.asyncio
async def test_channel_session_mapping_reuses_one_conversation(container):
    profile = make_bot(container, "channel-bot", name="قناة")
    container.bots.bind_channel(profile.id, "telegram", chat_id="777")
    resolved = container.bots.resolve_bot(None, channel="telegram", chat_id="777")
    assert resolved.id == profile.id

    p1 = set_provider(container, [ModelResponse(content="أول")])
    ev1 = [ev async for ev in container.bot_dispatcher.chat(
        profile.id, "", "مرحبا", channel="telegram", chat_id="777")]
    sid1 = ev1[-1]["session_id"]
    assert ev1[-1]["bot_id"] == profile.id
    p2 = set_provider(container, [ModelResponse(content="ثاني")])
    ev2 = [ev async for ev in container.bot_dispatcher.chat(
        profile.id, "", "مرة أخرى", channel="telegram", chat_id="777")]
    assert ev2[-1]["session_id"] == sid1
    assert p1.calls and p2.calls
    sessions = container.bots.conversations(profile.id)
    assert len(sessions) == 1 and sessions[0]["id"] == sid1 and sessions[0]["bot_id"] == profile.id
    assert container.bots.get_session(sid1)["source"] == "telegram"


@pytest.mark.asyncio
async def test_approval_policy_always_ask_ignores_auto_approve_settings(container):
    container.update_settings({"auto_approve": ["write"]})
    inherit = make_bot(container, "inherit-bot", name="موروث", allowed_tools=["file_manager"])
    always = make_bot(container, "always-bot", name="يسأل دائماً", allowed_tools=["file_manager"],
                      approval_policy="always_ask")

    set_provider(container, [
        ModelResponse(tool_calls=[ToolCall(id="w1", name="file_manager", arguments={"action": "write", "path": "inherit.txt", "content": "ok"})]),
        ModelResponse(content="تم"),
    ])
    events = [ev async for ev in container.run_chat("s-inherit", "hello there", bot_id=inherit.id)]
    tr = [ev for ev in events if ev["type"] == "tool_result"][0]
    assert tr["ok"] is True
    assert (Path(container.bots.workspace_for(inherit)) / "inherit.txt").read_text(encoding="utf-8") == "ok"

    set_provider(container, [
        ModelResponse(tool_calls=[ToolCall(id="w2", name="file_manager", arguments={"action": "write", "path": "always.txt", "content": "no"})]),
        ModelResponse(content="لم أستطع"),
    ])
    events2 = [ev async for ev in container.run_chat("s-always", "hello there", bot_id=always.id)]
    tr2 = [ev for ev in events2 if ev["type"] == "tool_result"][0]
    assert tr2["ok"] is False and tr2["metadata"]["denied"] is True
    assert not (Path(container.bots.workspace_for(always)) / "always.txt").exists()


@pytest.mark.asyncio
async def test_session_ownership_prevents_cross_bot_history(container):
    a = make_bot(container, "bot-a", name="أ")
    b = make_bot(container, "bot-b", name="ب")
    set_provider(container, [ModelResponse(content="مرحبا من أ")])
    result = await container.chat_once("s-owned", "مرحبا", bot_id=a.id)
    assert result["bot_id"] == a.id and result["content"] == "مرحبا من أ"
    before = container.memory.get_messages("s-owned")
    assert len(before) == 2

    provider_b = set_provider(container, [ModelResponse(content="يجب ألا يحدث")])
    with pytest.raises(BotAccessDenied):
        [ev async for ev in container.run_chat("s-owned", "hack", bot_id=b.id)]
    with pytest.raises(BotAccessDenied):
        [ev async for ev in container.run_chat("s-owned", "hack", bot_id=None)]
    with pytest.raises(BotNotFoundError):
        [ev async for ev in container.run_chat("s-new", "hi", bot_id="ghost-bot")]
    assert provider_b.calls == []
    after = container.memory.get_messages("s-owned")
    assert len(after) == len(before) and all("hack" not in (m.content or "") for m in after)


@pytest.mark.asyncio
async def test_chat_once_and_events_carry_bot_id(container):
    profile = make_bot(container, "id-bot", name="معرف")
    provider = set_provider(container, [ModelResponse(content="جواب")])
    result = await container.chat_once("s-id", "hello", bot_id=profile.id)
    assert result["bot_id"] == profile.id and result["content"] == "جواب"
    assert result["session_id"] == "s-id"
    assert provider.calls[0]["model"] == "fake-1"
