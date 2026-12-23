"""Tests for the 18 original KAI builtin skills and the injected skills index."""
from __future__ import annotations

from pathlib import Path

import pytest

from kai_core import AgentLoop, ModelRouter, PermissionEngine
from kai_core.types import ModelResponse
from kai_skills import (
    DEFAULT_INDEX_TOKEN_BUDGET,
    SkillsRegistry,
    estimate_index_tokens,
    load_skill_file,
    validate_skill,
)
from kai_skills.index import build_skill_index
from kai_skills.paths import builtin_skills_dir
from kai_tools import create_default_registry
from tests.conftest import ScriptedProvider

EXPECTED = {
    "daily-digest": "productivity",
    "week-wrap": "productivity",
    "learning-plan": "productivity",
    "mail-sorter": "communication",
    "support-reply": "communication",
    "doc-drafting": "writing",
    "arabic-style": "writing",
    "bilingual-review": "writing",
    "research-brief": "research",
    "meeting-minutes": "research",
    "data-insights": "data",
    "report-builder": "data",
    "code-review": "development",
    "test-authoring": "development",
    "bug-isolation": "development",
    "project-docs": "development",
    "release-notes": "development",
    "file-tidy": "files",
}


def registry():
    return SkillsRegistry([builtin_skills_dir()], known_tools=create_default_registry().names())


def test_eighteen_original_builtin_skills_exist_and_validate():
    known = create_default_registry().names()
    root = builtin_skills_dir()
    for name, category in EXPECTED.items():
        md = root / category / name / "SKILL.md"
        assert md.is_file(), f"missing {md}"
        raw = md.read_text(encoding="utf-8")
        lines = raw.splitlines()
        assert len(lines) <= 80, f"{name} has {len(lines)} lines"
        skill = load_skill_file(md, category_hint=category)
        assert validate_skill(skill, known_tools=known, skills_root=str(root)) == []
        assert skill.name == name and skill.category == category
        assert skill.version == "1.0.0"
        assert 20 <= len(skill.description) <= 100, f"{name} description length"
        assert skill.tags and skill.triggers and skill.platforms and skill.related_skills
        assert skill.tools and set(skill.tools) <= set(known)
        assert "## متى تستخدم" in skill.instructions
        assert "## خطوات" in skill.instructions
        assert "## معايير الإنجاز" in skill.instructions
        assert len(skill.instructions) > 150
        # original KAI content: no upstream names/prefixes or upstream markers
        low = raw.lower()
        assert "hermes" not in low and "omh-" not in low and "ulw-" not in low
        # related skills are real IDs in the builtin library
        for related in skill.related_skills:
            candidates = [
                root / category / related / "SKILL.md",
                root / EXPECTED.get(related, "core") / related / "SKILL.md",
                root / related / "SKILL.md",
            ]
            assert any(c.is_file() for c in candidates), related


def test_registry_loads_all_23_builtin_skills_without_errors():
    reg = registry()
    assert reg.errors == {}
    assert set(EXPECTED) <= set(reg.names()) and len(reg.names()) == 23
    for name in EXPECTED:
        sk = reg.get(name)
        assert sk is not None and sk.source_trusted is True and sk.category == EXPECTED[name]


def test_skills_index_is_deterministic_bounded_and_lists_names():
    reg = registry()
    text1 = reg.index_text()
    text2 = reg.index_text()
    assert text1 == text2
    tokens = estimate_index_tokens(text1)
    assert tokens <= DEFAULT_INDEX_TOKEN_BUDGET
    assert text1.startswith("Skills index")
    for name in EXPECTED:
        assert name in text1
    entries = reg.index_entries()
    assert len(entries) == 23 and {e["name"] for e in entries} == set(reg.names())
    assert entries == sorted(entries, key=lambda e: (e["category"], e["name"]))
    for entry in entries:
        assert len(entry["description"]) <= 100
        assert set(entry) == {"name", "description", "category", "tags", "tools"}
    assert all(len(e["description"]) <= 100 for e in entries)


def test_skills_index_degrades_within_tight_budgets():
    reg = registry()
    for budget in (1200, 600, 300, 120, 40, 10):
        text = build_skill_index(reg.all(), max_tokens=budget)
        assert estimate_index_tokens(text) <= budget, (budget, estimate_index_tokens(text))
    assert build_skill_index(reg.all(), max_tokens=0) == ""
    # large synthetic set still fits a small budget
    fake = [type("S", (), {"name": f"skill-{i:03d}", "description": "وصف " * 20, "category": "cat",
                           "tags": ["a"], "tools": ["file_manager"]})() for i in range(120)]
    for budget in (1200, 250, 50):
        text = build_skill_index(fake, max_tokens=budget)
        assert estimate_index_tokens(text) <= budget


@pytest.mark.asyncio
async def test_agent_loop_injects_index_and_emits_skill_events(tmp_path):
    reg = SkillsRegistry([builtin_skills_dir(), tmp_path / "skills"],
                         known_tools=create_default_registry().names())
    provider = ScriptedProvider([ModelResponse(content="تم")])
    router = ModelRouter()
    router.register("fake", provider)
    router.set_active("fake", "m")
    loop = AgentLoop(
        router=router, tools=create_default_registry(), memory=None,
        permissions=PermissionEngine(workspace=str(tmp_path)), workspace=str(tmp_path),
        skill_provider=reg,
    )
    events = [ev async for ev in loop.run("s", "لخص يومي", skill_names=["daily-digest"])]
    types = [ev["type"] for ev in events]
    assert types[0] == "start" and "skill_index" in types and "skill_loaded" in types
    idx_event = [ev for ev in events if ev["type"] == "skill_index"][0]
    assert idx_event["count"] == 23 and 0 < idx_event["tokens"] <= DEFAULT_INDEX_TOKEN_BUDGET
    loaded = [ev for ev in events if ev["type"] == "skill_loaded"][0]
    assert loaded["name"] == "daily-digest" and loaded["version"] == "1.0.0" and loaded["category"] == "productivity"
    done = events[-1]
    assert done["type"] == "done" and done["active_skills"] == ["daily-digest"]
    system = provider.calls[0]["system"]
    assert "Skills index" in system and "daily-digest" in system
    assert "## Skill: daily-digest" in system
    # skill tools narrow the offered tools
    assert {t["function"]["name"] for t in provider.calls[0]["tools"]} == {"file_manager"}


@pytest.mark.asyncio
async def test_agent_loop_without_skill_provider_keeps_event_contract(tmp_path):
    provider = ScriptedProvider([ModelResponse(content="مرحبا")])
    router = ModelRouter()
    router.register("fake", provider)
    router.set_active("fake", "m")
    loop = AgentLoop(router=router, tools=create_default_registry(), memory=None,
                     permissions=PermissionEngine(workspace=str(tmp_path)), workspace=str(tmp_path))
    events = [ev async for ev in loop.run("s", "hi")]
    assert [e["type"] for e in events][:2] == ["start", "status"]
    assert events[-1]["type"] == "done" and events[-1]["active_skills"] == []
