"""Skills system tests: loading, validation, creation, versioning, no escalation."""
from __future__ import annotations

import pytest

from kai_core.errors import SkillError
from kai_core import AgentLoop, ModelRouter, PermissionEngine
from kai_skills import SkillsRegistry, parse_frontmatter, validate_skill
from kai_skills.paths import builtin_skills_dir
from kai_tools import create_default_registry
from tests.conftest import ScriptedProvider


def make_registry(tmp_path, extra_tools=None):
    known = create_default_registry().names() + list(extra_tools or [])
    return SkillsRegistry([builtin_skills_dir(), tmp_path / "skills"], known_tools=known)


def test_builtin_skills_load(tmp_path):
    reg = make_registry(tmp_path)
    assert reg.errors == {}
    assert {
        "software-development", "research", "file-management", "github-workflow", "system-diagnostics",
        "daily-digest", "week-wrap", "learning-plan", "mail-sorter", "support-reply", "doc-drafting",
        "arabic-style", "bilingual-review", "research-brief", "meeting-minutes", "data-insights",
        "report-builder", "code-review", "test-authoring", "bug-isolation", "project-docs",
        "release-notes", "file-tidy",
    } <= set(reg.names())
    sk = reg.get("software-development")
    assert sk.version == "1.0.0" and "file_manager" in sk.tools and len(sk.instructions) > 50
    assert "System Diagnostics" in reg.get("system-diagnostics").instructions


def test_parse_frontmatter_errors():
    with pytest.raises(ValueError):
        parse_frontmatter("no front matter")
    meta, body = parse_frontmatter("---\nname: demo\nversion: 1.0.0\n---\nHello body")
    assert meta["name"] == "demo" and body == "Hello body"


def test_parse_frontmatter_unclosed():
    with pytest.raises(ValueError):
        parse_frontmatter("---\nname: x\nbody without close")


def test_invalid_skill_files_are_reported(tmp_path):
    user = tmp_path / "skills"
    (user / "Bad Name").mkdir(parents=True)
    (user / "Bad Name" / "SKILL.md").write_text("not yaml frontmatter", encoding="utf-8")
    (user / "unknown-tool").mkdir()
    (user / "unknown-tool" / "SKILL.md").write_text(
        "---\nname: unknown-tool\nversion: 1.0.0\ndescription: uses unknown tool\ntools: [nope_tool]\n---\nSome long enough instructions here.",
        encoding="utf-8",
    )
    (user / "bad-version").mkdir()
    (user / "bad-version" / "SKILL.md").write_text(
        "---\nname: bad-version\nversion: v1\ndescription: bad version\ntools: []\n---\nSome long enough instructions here.",
        encoding="utf-8",
    )
    reg = SkillsRegistry([user], known_tools=["file_manager"])
    assert not any(n in reg.names() for n in ("unknown-tool", "bad-version"))
    assert "unknown-tool" in reg.errors and "bad-version" in reg.errors
    assert any("Bad Name" in k for k in reg.errors)


def test_create_skill_versioning_and_delete(tmp_path):
    reg = make_registry(tmp_path)
    sk = reg.create("my-workflow", "Helps with repeated tasks", "Step 1: do the thing carefully.\nStep 2: verify it.", version="1.2.0", tools=["file_manager"], dependencies=["pytest"])
    assert sk.name == "my-workflow" and sk.version == "1.2.0" and sk.tools == ["file_manager"]
    path = tmp_path / "skills" / "my-workflow" / "SKILL.md"
    assert path.exists()
    text = path.read_text(encoding="utf-8")
    assert "version: 1.2.0" in text and "name: my-workflow" in text
    # duplicate without overwrite
    with pytest.raises(SkillError):
        reg.create("my-workflow", "desc", "instructions long enough for validation")
    # overwrite with a new version
    sk2 = reg.create("my-workflow", "desc v2", "instructions long enough for validation v2", version="2.0.0", overwrite=True)
    assert sk2.version == "2.0.0"
    # validation failures
    with pytest.raises(SkillError):
        reg.create("Bad Name", "d", "long enough instructions text")
    with pytest.raises(SkillError):
        reg.create("ok-name", "d", "short")
    with pytest.raises(SkillError):
        reg.create("ok-name", "d", "long enough instructions text", tools=["not_a_tool"])
    with pytest.raises(SkillError):
        reg.create("ok-name", "d", "long enough instructions text", version="1")
    # builtin cannot be deleted, user skill can
    with pytest.raises(SkillError):
        reg.delete("research")
    assert reg.delete("my-workflow") is True
    assert reg.get("my-workflow") is None


def test_validate_skill_rules():
    from kai_skills.loader import Skill

    s = Skill(name="ok", version="1.0.0", description="d", instructions="x" * 30, tools=[])
    assert validate_skill(s, known_tools=[]) == []
    bad = Skill(name="Bad", version="x", description="", instructions="short", tools="nope")  # type: ignore[arg-type]
    errs = validate_skill(bad)
    assert len(errs) >= 4


async def test_skill_can_only_narrow_tools(tmp_path):
    """A skill listing only file_manager must hide every other tool from the model."""
    reg = make_registry(tmp_path)
    reg.create("narrow", "only files", "Use only the file manager tool for this task.", tools=["file_manager"])
    router = ModelRouter()
    provider = ScriptedProvider([__import__("kai_core").types.ModelResponse(content="ok")])
    router.register("fake", provider)
    router.set_active("fake", "m")
    loop = AgentLoop(
        router=router, tools=create_default_registry(), memory=None,
        permissions=PermissionEngine(workspace=str(tmp_path)), workspace=str(tmp_path),
        skill_provider=reg,
    )
    events = [ev async for ev in loop.run("s", "hi", skill_names=["narrow"])]
    tool_names = [t["function"]["name"] for t in provider.calls[0]["tools"]]
    assert tool_names == ["file_manager"]
    assert events[-1]["type"] == "done"
    # system prompt includes the skill instructions
    assert "file manager" in provider.calls[0]["system"].lower()


async def test_skill_without_tools_does_not_restrict(tmp_path):
    reg = make_registry(tmp_path)
    reg.create("free-form", "no tool list", "Follow these guidance steps for any task you receive.", tools=[])
    router = ModelRouter()
    provider = ScriptedProvider([__import__("kai_core").types.ModelResponse(content="ok")])
    router.register("fake", provider)
    router.set_active("fake", "m")
    loop = AgentLoop(router=router, tools=create_default_registry(), permissions=PermissionEngine(workspace=str(tmp_path)), workspace=str(tmp_path), skill_provider=reg)
    _ = [ev async for ev in loop.run("s", "hi", skill_names=["free-form"])]
    names = {t["function"]["name"] for t in provider.calls[0]["tools"]}
    assert "file_manager" in names and "terminal" in names
    assert len(names) >= 8


async def test_skill_with_tools_restricts_to_its_allowlist(tmp_path):
    reg = make_registry(tmp_path)
    router = ModelRouter()
    provider = ScriptedProvider([__import__("kai_core").types.ModelResponse(content="ok")])
    router.register("fake", provider)
    router.set_active("fake", "m")
    loop = AgentLoop(router=router, tools=create_default_registry(), permissions=PermissionEngine(workspace=str(tmp_path)), workspace=str(tmp_path), skill_provider=reg)
    _ = [ev async for ev in loop.run("s", "hi", skill_names=["research"])]
    names = {t["function"]["name"] for t in provider.calls[0]["tools"]}
    assert names == {"web_search", "http_request", "browser"}
