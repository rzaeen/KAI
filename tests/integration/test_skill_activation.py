"""Integration tests for automatic skill activation, events and settings."""
from __future__ import annotations

import json

import pytest
import yaml
from fastapi.testclient import TestClient

from kai_api.container import DEFAULT_SETTINGS, EDITABLE_SETTINGS
from kai_core.types import ModelResponse, ToolCall
from kai_gateway import create_app
from tests.conftest import ScriptedProvider


def set_provider(container, responses):
    provider = ScriptedProvider(responses)
    container.router.register("fake", provider)
    container.router.set_active("fake", "fake-1")
    return provider


async def run_events(container, text, **kwargs):
    return [ev async for ev in container.run_chat("sess", text, **kwargs)]


@pytest.mark.asyncio
async def test_auto_route_loads_one_skill_narrows_tools_and_emits_events(container):
    provider = set_provider(container, [ModelResponse(content="تم التلخيص")])
    events = await run_events(container, "لخّص يومي من فضلك")
    types = [ev["type"] for ev in events]
    assert types[0] == "start"
    idx = [ev for ev in events if ev["type"] == "skill_index"][0]
    assert 0 < idx["tokens"] <= 1200 and idx["count"] == 23
    loaded = [ev for ev in events if ev["type"] == "skill_loaded"]
    assert len(loaded) == 1
    ev = loaded[0]
    assert ev["name"] == "daily-digest"
    assert ev["reason"] == "auto_route"
    assert ev["score"] is not None and ev["score"] > 0
    assert ev["matched_triggers"] and ev["matched_by"] in ("trigger", "trigger+bm25", "bm25")
    assert ev["truncated"] is False
    done = events[-1]
    assert done["type"] == "done" and done["active_skills"] == ["daily-digest"]
    call = provider.calls[0]
    system = call["system"]
    assert "Skills index" in system and "daily-digest" in system
    assert "## Skill: daily-digest" in system
    # The active skill narrows offered tools to its declared list.
    assert {t["function"]["name"] for t in call["tools"]} == {"file_manager"}


@pytest.mark.asyncio
async def test_explicit_skill_selection_always_wins(container):
    provider = set_provider(container, [ModelResponse(content="تم")])
    events = await run_events(container, "لخّص يومي من فضلك", skill_names=["arabic-style"])
    loaded = [ev for ev in events if ev["type"] == "skill_loaded"]
    assert len(loaded) == 1
    assert loaded[0]["name"] == "arabic-style"
    assert loaded[0]["reason"] == "explicit" and loaded[0]["score"] is None
    assert events[-1]["active_skills"] == ["arabic-style"]
    system = provider.calls[0]["system"]
    assert "## Skill: arabic-style" in system
    assert "## Skill: daily-digest" not in system
    assert {t["function"]["name"] for t in provider.calls[0]["tools"]} == {"file_manager"}

    # An explicitly named but unknown skill does not fall back to auto routing.
    provider2 = set_provider(container, [ModelResponse(content="تم")])
    events2 = await run_events(container, "لخّص يومي من فضلك", skill_names=["no-such-skill"])
    assert not [ev for ev in events2 if ev["type"] == "skill_loaded"]
    assert events2[-1]["active_skills"] == []
    call2 = provider2.calls[0]
    assert "## Skill:" not in call2["system"]
    names2 = {t["function"]["name"] for t in call2["tools"]}
    assert {"skills_list", "skill_view", "terminal", "file_manager"} <= names2


@pytest.mark.asyncio
async def test_ambiguous_query_emits_candidates_without_loading(container):
    provider = set_provider(container, [ModelResponse(content="اختر من فضلك")])
    events = await run_events(container, "راجع الكود واكتب اختبار")
    cand_events = [ev for ev in events if ev["type"] == "skill_candidates"]
    assert len(cand_events) == 1
    payload = cand_events[0]
    assert 2 <= len(payload["candidates"]) <= 3
    names = [c["name"] for c in payload["candidates"]]
    assert "code-review" in names and "test-authoring" in names
    assert payload["reason"] and payload["score"] > 0
    assert not [ev for ev in events if ev["type"] == "skill_loaded"]
    assert events[-1]["active_skills"] == []
    call = provider.calls[0]
    assert "## Skill:" not in call["system"]
    offered = {t["function"]["name"] for t in call["tools"]}
    assert {"skills_list", "skill_view", "file_manager", "terminal"} <= offered


@pytest.mark.asyncio
async def test_skills_auto_route_setting_disables_and_enables(container):
    assert DEFAULT_SETTINGS["skills_auto_route"] is True
    assert "skills_auto_route" in EDITABLE_SETTINGS
    assert container.settings["skills_auto_route"] is True

    container.update_settings({"skills_auto_route": False})
    assert container.settings["skills_auto_route"] is False
    saved = json.loads((container.data_dir / "settings.json").read_text(encoding="utf-8"))
    assert saved["skills_auto_route"] is False

    provider = set_provider(container, [ModelResponse(content="تم")])
    events = await run_events(container, "لخّص يومي من فضلك")
    assert not [ev for ev in events if ev["type"] == "skill_loaded"]
    assert not [ev for ev in events if ev["type"] == "skill_candidates"]
    assert events[-1]["active_skills"] == []
    call = provider.calls[0]
    assert "## Skill:" not in call["system"]
    assert {"skills_list", "skill_view", "terminal"} <= {t["function"]["name"] for t in call["tools"]}

    # explicit selection still loads even when auto-route is disabled
    provider2 = set_provider(container, [ModelResponse(content="تم")])
    events2 = await run_events(container, "لخّص يومي من فضلك", skill_names=["daily-digest"])
    assert events2[-1]["active_skills"] == ["daily-digest"]

    # string booleans from persisted/API values are parsed safely
    container.update_settings({"skills_auto_route": "false"})
    assert container.settings["skills_auto_route"] is False
    container.update_settings({"skills_auto_route": "true"})
    assert container.settings["skills_auto_route"] is True

    # per-loop override beats the container setting
    provider3 = set_provider(container, [ModelResponse(content="تم")])
    loop = container.make_loop(skills_auto_route=False)
    events3 = [ev async for ev in loop.run("sess-override", "لخّص يومي من فضلك")]
    assert events3[-1]["active_skills"] == []
    assert "## Skill:" not in provider3.calls[0]["system"]


@pytest.mark.asyncio
async def test_auto_route_disabled_by_loop_argument(container):
    provider = set_provider(container, [ModelResponse(content="تم")])
    loop = container.make_loop(skills_auto_route=False)
    events = [ev async for ev in loop.run("s", "لخّص يومي من فضلك")]
    assert events[-1]["active_skills"] == []
    assert not [ev for ev in events if ev["type"] == "skill_loaded"]
    assert "## Skill:" not in provider.calls[0]["system"]


def test_gateway_settings_exposes_skills_auto_route(container):
    with TestClient(create_app(container)) as client:
        st = client.get("/api/settings").json()["settings"]
        assert st["skills_auto_route"] is True
        r = client.put("/api/settings", json={"skills_auto_route": False})
        assert r.status_code == 200 and r.json()["settings"]["skills_auto_route"] is False
        assert client.get("/api/settings").json()["settings"]["skills_auto_route"] is False
        r2 = client.put("/api/settings", json={"skills_auto_route": True})
        assert r2.status_code == 200 and r2.json()["settings"]["skills_auto_route"] is True


@pytest.mark.asyncio
async def test_long_skill_is_truncated_to_4000_chars_with_notice(container):
    user = container.data_dir / "skills"
    folder = user / "tests" / "huge-skill"
    folder.mkdir(parents=True)
    meta = {
        "name": "huge-skill", "version": "1.0.0", "description": "مهارة طويلة للاختبار",
        "tools": ["file_manager"], "category": "tests", "tags": ["طويلة"],
        "triggers": ["تشغيل ضخم"], "author": "KAI", "license": "Apache-2.0",
    }
    text = "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip() + "\n---\n\n"
    text += "# Huge\n\nSTART_MARKER " + "أ" * 9000 + " TAIL_MARKER_XYZ\n"
    (folder / "SKILL.md").write_text(text, encoding="utf-8")
    container.reload_skills()
    assert "huge-skill" in container.skills.names()

    provider = set_provider(container, [ModelResponse(content="تم")])
    events = await run_events(container, "تشغيل ضخم")
    loaded = [ev for ev in events if ev["type"] == "skill_loaded"]
    assert len(loaded) == 1
    ev = loaded[0]
    assert ev["name"] == "huge-skill" and ev["reason"] == "auto_route"
    assert ev["truncated"] is True and ev["chars"] > 4000
    assert ev["included_chars"] <= 4000
    assert events[-1]["active_skills"] == ["huge-skill"]
    system = provider.calls[0]["system"]
    assert "START_MARKER" in system and "TAIL_MARKER_XYZ" not in system
    assert "truncated" in system and "SKILL.md" in system
    idx = [e for e in events if e["type"] == "skill_index"][0]
    assert idx["tokens"] <= 1200
    assert {t["function"]["name"] for t in provider.calls[0]["tools"]} == {"file_manager"}


@pytest.mark.asyncio
async def test_disabled_and_revoked_skills_are_not_auto_loaded(container):
    set_provider(container, [ModelResponse(content="تم"), ModelResponse(content="تم"), ModelResponse(content="تم")])
    container.skills.disable("daily-digest")
    events = await run_events(container, "لخّص يومي من فضلك")
    assert not [ev for ev in events if ev["type"] == "skill_loaded"]
    assert events[-1]["active_skills"] == []

    container.skills.enable("daily-digest")
    events2 = await run_events(container, "لخّص يومي من فضلك")
    assert events2[-1]["active_skills"] == ["daily-digest"]

    # revoked custom skill is ignored by auto-routing and never loaded
    user = container.data_dir / "skills"
    folder = user / "custom-revoke"
    folder.mkdir(parents=True)
    meta = {"name": "custom-revoke", "version": "1.0.0", "description": "مهارة للسحب",
            "tools": ["file_manager"], "triggers": ["عبارة سحب فريدة"]}
    folder.joinpath("SKILL.md").write_text(
        "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip() + "\n---\n\n"
        + "# Custom\n\nتعليمات كافية لاجتياز التحقق من الطول.\n", encoding="utf-8")
    container.revoked_skills_path.write_text(json.dumps({"schema": 1, "revoked": [
        {"name": "custom-revoke", "reason": "سحب اختباري"},
    ]}, ensure_ascii=False), encoding="utf-8")
    container.reload_skills()
    events3 = await run_events(container, "عبارة سحب فريدة")
    assert not [ev for ev in events3 if ev["type"] == "skill_loaded"]
    assert events3[-1]["active_skills"] == []


@pytest.mark.asyncio
async def test_container_injects_provider_and_agent_can_call_skill_tools(container):
    assert container.tools.get("skills_list").skill_provider is container.skills
    assert container.tools.get("skill_view").skill_provider is container.skills
    provider = set_provider(container, [
        ModelResponse(tool_calls=[ToolCall(id="c1", name="skills_list", arguments={})]),
        ModelResponse(tool_calls=[ToolCall(id="c2", name="skill_view", arguments={"name": "research"})]),
        ModelResponse(content="تم عرض المهارات"),
    ])
    events = await run_events(container, "hello there")  # no skill matches, tools stay available
    results = [ev for ev in events if ev["type"] == "tool_result"]
    assert len(results) == 2
    assert results[0]["ok"] is True and "daily-digest" in results[0]["output"]
    assert results[1]["ok"] is True and "Research" in results[1]["output"]
    assert events[-1]["content"] == "تم عرض المهارات"
    assert events[-1]["active_skills"] == []
    # no approval prompts were needed for these read tools
    names = {t["function"]["name"] for t in provider.calls[0]["tools"]}
    assert {"skills_list", "skill_view"} <= names
