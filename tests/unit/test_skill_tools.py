"""Tests for the safe read-only skill tools: list, view, jail and permissions."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from kai_core import PermissionEngine, ToolContext
from kai_skills import SkillsRegistry
from kai_skills.paths import builtin_skills_dir
from kai_tools import SkillViewTool, SkillsListTool, create_default_registry


def make_registry(tmp_path, refs=True):
    user = tmp_path / "skills"
    user.mkdir(parents=True, exist_ok=True)
    if refs:
        folder = user / "tests" / "tool-demo"
        (folder / "references").mkdir(parents=True, exist_ok=True)
        (folder / "templates").mkdir(parents=True, exist_ok=True)
        meta = {
            "name": "tool-demo", "version": "1.2.3",
            "description": "مهارة تجريبية لاختبار أدوات المهارات",
            "tools": ["file_manager"], "tags": ["اختبار"], "triggers": ["عرض المهارة التجريبية"],
            "category": "tests", "author": "KAI", "license": "Apache-2.0",
        }
        md = "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip() + "\n---\n\n"
        md += "# Tool Demo\n\nMAIN_INSTRUCTIONS_MARKER: اقرأ المرجع ثم اتبع الخطوات بدقة.\n"
        (folder / "SKILL.md").write_text(md, encoding="utf-8")
        (folder / "references" / "guide.md").write_text(
            "# Guide\n\nREFERENCE_MARKER: هذه مراجعة تفصيلية للمرجع.\n", encoding="utf-8")
        (folder / "templates" / "card.md").write_text("TEMPLATE_MARKER\n", encoding="utf-8")
    return SkillsRegistry([builtin_skills_dir(), user], known_tools=create_default_registry().names())


def ctx(tmp_path):
    return ToolContext(workspace=str(tmp_path))


@pytest.mark.asyncio
async def test_default_registry_registers_skill_tools_as_read(tmp_path):
    reg = make_registry(tmp_path)
    tools = create_default_registry(str(tmp_path), skill_provider=reg)
    assert {"skills_list", "skill_view"} <= set(tools.names())
    lst = tools.get("skills_list")
    view = tools.get("skill_view")
    assert isinstance(lst, SkillsListTool) and isinstance(view, SkillViewTool)
    assert lst.permission == "read" and view.permission == "read"
    assert lst.permission_for({}) == "read" and view.permission_for({"name": "x"}) == "read"
    # read permission is auto-allowed without an approver
    engine = PermissionEngine(workspace=str(tmp_path))
    d1 = await engine.check(lst, {})
    d2 = await engine.check(view, {"name": "tool-demo"})
    assert d1.allowed and not d1.requires_approval and d1.level == "read"
    assert d2.allowed and not d2.requires_approval and d2.level == "read"
    # provider can be attached after creation (container pattern)
    late = create_default_registry(str(tmp_path))
    assert late.get("skills_list").skill_provider is None
    late.set_skill_provider(reg)
    assert late.get("skills_list").skill_provider is reg
    assert late.get("skill_view").skill_provider is reg
    res = await late.get("skills_list").execute({}, ctx(tmp_path))
    assert res.ok and "daily-digest" in res.output


@pytest.mark.asyncio
async def test_skills_list_returns_bounded_index_and_excludes_disabled(tmp_path):
    reg = make_registry(tmp_path)
    tool = SkillsListTool(reg)
    res = await tool.execute({}, ctx(tmp_path))
    assert res.ok is True
    assert "daily-digest" in res.output and "tool-demo" in res.output
    assert "## متى تستخدم" not in res.output  # compact index, not full instructions
    assert res.metadata["tokens"] <= 1200 and res.metadata["budget"] == 1200
    assert len(res.output) // 3 + 1 <= 1200
    assert res.metadata["count"] == len(reg.names())

    # small explicit budget still respected
    small = await SkillsListTool(reg, max_tokens=120).execute({}, ctx(tmp_path))
    assert small.ok and small.metadata["tokens"] <= 120 and len(small.output) // 3 + 1 <= 120

    reg.disable("tool-demo")
    res2 = await tool.execute({}, ctx(tmp_path))
    assert res2.ok and "tool-demo" not in res2.output and "daily-digest" in res2.output

    revoked_path = tmp_path / "revoked.json"
    revoked_path.write_text(json.dumps({"schema": 1, "revoked": [
        {"name": "weekly-placeholder", "reason": "x"},
        {"name": "daily-digest", "reason": "سبب اختبار"},
    ]}, ensure_ascii=False), encoding="utf-8")
    reg.configure_revocations(revoked_path=revoked_path)
    res3 = await tool.execute({}, ctx(tmp_path))
    assert res3.ok and "daily-digest" not in res3.output


@pytest.mark.asyncio
async def test_skills_list_without_provider_or_empty(tmp_path):
    no_provider = SkillsListTool(None)
    res = await no_provider.execute({}, ctx(tmp_path))
    assert res.ok is False and "not available" in res.error
    empty = SkillsRegistry([], known_tools=[])
    res2 = await SkillsListTool(empty).execute({}, ctx(tmp_path))
    assert res2.ok is True and res2.metadata["count"] == 0


@pytest.mark.asyncio
async def test_skill_view_returns_skill_md_and_files_then_reference(tmp_path):
    reg = make_registry(tmp_path)
    tool = SkillViewTool(reg)
    res = await tool.execute({"name": "tool-demo"}, ctx(tmp_path))
    assert res.ok is True, res.error
    assert "MAIN_INSTRUCTIONS_MARKER" in res.output
    assert "Files (2):" in res.output
    assert "references/guide.md" in res.output and "templates/card.md" in res.output
    assert res.metadata["name"] == "tool-demo" and res.metadata["version"] == "1.2.3"
    assert res.metadata["file_path"] is None and res.metadata["files_count"] == 2
    assert res.metadata["truncated"] is False

    ref = await tool.execute({"name": "tool-demo", "file_path": "references/guide.md"}, ctx(tmp_path))
    assert ref.ok is True, ref.error
    assert "REFERENCE_MARKER" in ref.output
    assert "MAIN_INSTRUCTIONS_MARKER" not in ref.output
    assert "references/guide.md" in ref.output
    assert ref.metadata["file_path"] == "references/guide.md"
    assert ref.metadata["kind"] == "references"

    # Windows-style separators are accepted for a valid relative path
    win = await tool.execute({"name": "tool-demo", "file_path": "references\\guide.md"}, ctx(tmp_path))
    assert win.ok and "REFERENCE_MARKER" in win.output
    # Explicit SKILL.md path works too.
    main = await tool.execute({"name": "tool-demo", "file_path": "SKILL.md"}, ctx(tmp_path))
    assert main.ok and "MAIN_INSTRUCTIONS_MARKER" in main.output


@pytest.mark.asyncio
async def test_skill_view_long_text_is_bounded_with_notice(tmp_path):
    user = tmp_path / "skills"
    folder = user / "huge-skill"
    folder.mkdir(parents=True)
    refs = folder / "references"
    refs.mkdir()
    meta = {"name": "huge-skill", "version": "1.0.0", "description": "مهارة طويلة",
            "tools": ["file_manager"], "category": "tests"}
    text = "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip() + "\n---\n\n"
    text += "START_MARKER " + "أ" * 9000 + " TAIL_MARKER_XYZ\n"
    (folder / "SKILL.md").write_text(text, encoding="utf-8")
    (refs / "long.md").write_text("REF_START " + "ب" * 5000 + " REF_TAIL\n", encoding="utf-8")
    reg = SkillsRegistry([user], known_tools=create_default_registry().names())
    tool = SkillViewTool(reg)
    res = await tool.execute({"name": "huge-skill"}, ctx(tmp_path))
    assert res.ok is True
    assert "START_MARKER" in res.output and "TAIL_MARKER_XYZ" not in res.output
    assert "truncated" in res.output and "SKILL.md" in res.output
    assert res.metadata["truncated"] is True and res.metadata["chars"] > 4000
    assert res.metadata["files_count"] == 1
    # The reference is only read on demand, and is not in the SKILL.md response.
    assert "REF_START" not in res.output
    ref = await tool.execute({"name": "huge-skill", "file_path": "references/long.md"}, ctx(tmp_path))
    assert ref.ok and "REF_START" in ref.output and "REF_TAIL" in ref.output


@pytest.mark.asyncio
async def test_skill_view_refuses_disabled_revoked_unknown(tmp_path):
    reg = make_registry(tmp_path)
    tool = SkillViewTool(reg)
    unknown = await tool.execute({"name": "does-not-exist"}, ctx(tmp_path))
    assert unknown.ok is False and "not found" in unknown.error
    missing_name = await tool.execute({}, ctx(tmp_path))
    assert missing_name.ok is False and "name is required" in missing_name.error
    bad_arg = await tool.execute({"name": "tool-demo", "file_path": 123}, ctx(tmp_path))
    assert bad_arg.ok is False and "file_path must be a string" in bad_arg.error

    reg.disable("tool-demo")
    disabled = await tool.execute({"name": "tool-demo"}, ctx(tmp_path))
    assert disabled.ok is False and "disabled" in disabled.error
    assert "MAIN_INSTRUCTIONS_MARKER" not in disabled.output
    reg.enable("tool-demo")
    assert (await tool.execute({"name": "tool-demo"}, ctx(tmp_path))).ok

    revoked_path = tmp_path / "revoked.json"
    revoked_path.write_text(json.dumps({"schema": 1, "revoked": [
        {"name": "tool-demo", "reason": "مهارة مسحوبة للاختبار"},
    ]}, ensure_ascii=False), encoding="utf-8")
    reg.configure_revocations(revoked_path=revoked_path)
    revoked = await tool.execute({"name": "tool-demo"}, ctx(tmp_path))
    assert revoked.ok is False and "revoked" in revoked.error and "مهارة مسحوبة للاختبار" in revoked.error
    assert "MAIN_INSTRUCTIONS_MARKER" not in revoked.output


@pytest.mark.asyncio
async def test_skill_view_refuses_path_escape_and_absolute_paths(tmp_path):
    reg = make_registry(tmp_path)
    outside = tmp_path / "outside.txt"
    outside.write_text("TOP_SECRET_OUTSIDE", encoding="utf-8")
    tool = SkillViewTool(reg)
    bad_paths = [
        "../outside.txt",
        "../../outside.txt",
        "references/../../outside.txt",
        "references/../guide.md",
        "..\\outside.txt",
        "references\\..\\..\\outside.txt",
        "/etc/passwd",
        "\\Windows\\win.ini",
        "C:\\Windows\\win.ini",
        "c:/Windows/win.ini",
        "references//guide.md",
        "./",
        ".",
        "..",
        "references/",
        "references/guide.md:stream",
    ]
    for bad in bad_paths:
        res = await tool.execute({"name": "tool-demo", "file_path": bad}, ctx(tmp_path))
        assert res.ok is False, bad
        assert "TOP_SECRET_OUTSIDE" not in res.output, bad
        assert not res.output

    missing = await tool.execute({"name": "tool-demo", "file_path": "references/missing.md"}, ctx(tmp_path))
    assert missing.ok is False and "not found in skill" in missing.error
    hidden = await tool.execute({"name": "tool-demo", "file_path": ".git/config"}, ctx(tmp_path))
    assert hidden.ok is False


@pytest.mark.asyncio
async def test_skill_view_refuses_symlinks_even_after_load(tmp_path, monkeypatch):
    reg = make_registry(tmp_path)
    tool = SkillViewTool(reg)
    skill = reg.get("tool-demo")
    base = Path(skill.path)
    ref = base / "references" / "guide.md"
    real_is_symlink = Path.is_symlink

    def fake_is_symlink(self):
        if self.name == "guide.md" and self.parent.name == "references":
            return True
        return real_is_symlink(self)

    monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)
    res = await tool.execute({"name": "tool-demo", "file_path": "references/guide.md"}, ctx(tmp_path))
    assert res.ok is False and "symlink" in res.error
    assert "REFERENCE_MARKER" not in res.output

    # Symlinked SKILL.md is refused as well.
    def fake_md(self):
        return True if self.name == "SKILL.md" else real_is_symlink(self)

    monkeypatch.setattr(Path, "is_symlink", fake_md)
    res2 = await tool.execute({"name": "tool-demo"}, ctx(tmp_path))
    assert res2.ok is False and "symlink" in res2.error
    assert "MAIN_INSTRUCTIONS_MARKER" not in res2.output


@pytest.mark.asyncio
async def test_skill_view_refuses_untrusted_and_missing_provider(tmp_path):
    user = tmp_path / "skills"
    folder = user / "untrusted-skill"
    folder.mkdir(parents=True)
    meta = {"name": "untrusted-skill", "version": "1.0.0", "description": "من مصدر غير موثوق",
            "tools": ["file_manager"], "source": "clawhub"}
    folder.joinpath("SKILL.md").write_text(
        "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip() + "\n---\n\n"
        + "# Untrusted\n\nUNTRUSTED_INSTRUCTIONS: long enough instructions for validation.\n",
        encoding="utf-8")
    reg = SkillsRegistry([user], known_tools=create_default_registry().names())
    assert reg.get("untrusted-skill") is not None
    tool = SkillViewTool(reg)
    res = await tool.execute({"name": "untrusted-skill"}, ctx(tmp_path))
    assert res.ok is False and "untrusted" in res.error
    no_provider = await SkillViewTool(None).execute({"name": "x"}, ctx(tmp_path))
    assert no_provider.ok is False and "not available" in no_provider.error
