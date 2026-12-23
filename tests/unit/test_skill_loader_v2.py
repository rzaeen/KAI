"""Tests for skill loader v2: categories, optional metadata and safe resources."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from kai_skills import (
    SkillsRegistry,
    discover_skill_files,
    load_skill_file,
    scan_skill_resources,
    validate_skill,
)
from kai_skills.loader import Skill
from kai_skills.paths import builtin_skills_dir
from kai_tools import create_default_registry


def write_skill(root: Path, rel: str, *, text: str | None = None, **fields) -> Path:
    d = root / rel
    d.mkdir(parents=True, exist_ok=True)
    name = fields.pop("name", Path(rel).name)
    meta = {
        "name": name, "version": fields.pop("version", "1.0.0"),
        "description": fields.pop("description", "A test skill with enough text."),
        **fields,
    }
    if text is None:
        lines = ["---"]
        for key, value in meta.items():
            if isinstance(value, list):
                lines.append(f"{key}: [" + ", ".join(str(x) for x in value) + "]")
            else:
                lines.append(f"{key}: {value}")
        lines += ["---", "", f"# {name}", "", "## متى تستخدم", "استخدم هذه المهارة في الاختبار.", "",
                  "## خطوات", "1. اقرأ ثم تحقق.", "", "## معايير الإنجاز", "- نتيجة واضحة.", ""]
        text = "\n".join(lines)
    md = d / "SKILL.md"
    md.write_text(text, encoding="utf-8")
    return d


def known():
    return create_default_registry().names()


def make_reg(user_root: Path, **kw):
    return SkillsRegistry([builtin_skills_dir(), user_root], known_tools=known(), **kw)


def test_legacy_and_categorised_layouts_are_discovered(tmp_path):
    user = tmp_path / "skills"
    write_skill(user, "legacy-skill")
    write_skill(user, "productivity/category-skill", category="productivity", tags=["إنتاجية"], triggers=["لخص"], tools=["file_manager"])
    write_skill(user, "writing/frontmatter-category", category="writing")
    reg = make_reg(user)
    assert reg.errors == {}
    assert "legacy-skill" in reg.names() and "category-skill" in reg.names()
    legacy = reg.get("legacy-skill")
    assert legacy.category == "" and legacy.path == str((user / "legacy-skill").resolve())
    cat = reg.get("category-skill")
    assert cat.category == "productivity"
    assert cat.tags == ["إنتاجية"] and cat.triggers == ["لخص"] and cat.tools == ["file_manager"]
    assert reg.get("frontmatter-category").category == "writing"
    found = discover_skill_files(user)
    paths = [p.relative_to(user).as_posix() for p, _ in found]
    assert paths == ["legacy-skill/SKILL.md", "productivity/category-skill/SKILL.md", "writing/frontmatter-category/SKILL.md"]


def test_new_optional_fields_and_summary(tmp_path):
    user = tmp_path / "skills"
    write_skill(
        user, "research/my-skill",
        category="research", tags=["بحث", "مصادر"], triggers=["ابحث", "research"],
        platforms=["linux", "windows"], related_skills=["research-brief"],
        requires_tools=["web_search", "file_manager"], tools=["web_search"],
        author="Tester", license="MIT", dependencies=["pytest"],
    )
    (user / "research" / "my-skill" / "references").mkdir()
    (user / "research" / "my-skill" / "references" / "guide.md").write_text("# Guide\n", encoding="utf-8")
    (user / "research" / "my-skill" / "templates").mkdir()
    (user / "research" / "my-skill" / "templates" / "t.md").write_text("template", encoding="utf-8")
    reg = make_reg(user)
    sk = reg.get("my-skill")
    assert sk is not None and reg.errors == {}
    assert sk.category == "research" and sk.tags == ["بحث", "مصادر"]
    assert sk.triggers == ["ابحث", "research"] and sk.platforms == ["linux", "windows"]
    assert sk.related_skills == ["research-brief"] and sk.requires_tools == ["web_search", "file_manager"]
    assert sk.author == "Tester" and sk.license == "MIT" and sk.dependencies == ["pytest"]
    assert sk.references_count == 1 and len(sk.files) == 2
    assert {f["path"] for f in sk.files} == {"references/guide.md", "templates/t.md"}
    assert {f["kind"] for f in sk.files} == {"references", "templates"}
    detail = sk.to_dict()
    assert detail["content"].startswith("---") and "my-skill" in detail["content"]
    assert detail["files"] == sk.files and detail["references_count"] == 1
    summary = reg.list()[0] if reg.list()[0]["name"] == "my-skill" else next(x for x in reg.list() if x["name"] == "my-skill")
    for key in ("category", "tags", "source_trusted", "source", "references_count", "enabled", "disabled", "revoked", "revocation_reason"):
        assert key in summary


def test_invalid_optional_fields_reported_not_loaded(tmp_path):
    user = tmp_path / "skills"
    write_skill(user, "bad-tags", tags="not-a-list", category="research")
    write_skill(user, "bad-category", category="Bad Category")
    write_skill(user, "bad-related", related_skills=["Bad Name"])
    reg = make_reg(user)
    assert "bad-tags" not in reg.names() and "bad-category" not in reg.names() and "bad-related" not in reg.names()
    assert "bad-tags" in reg.errors and "tags" in " ".join(reg.errors["bad-tags"])
    assert "bad-category" in reg.errors and "category" in " ".join(reg.errors["bad-category"])
    assert "bad-related" in reg.errors


def test_resource_folders_are_bounded_and_paths_safe(tmp_path):
    user = tmp_path / "skills"
    d = write_skill(user, "res-skill")
    for kind in ("references", "templates", "assets", "scripts"):
        (d / kind).mkdir()
        (d / kind / "file.txt").write_text("data", encoding="utf-8")
    skill = load_skill_file(d / "SKILL.md")
    assert len(skill.files) == 4
    assert validate_skill(skill, known_tools=known()) == []
    # unsafe paths in a manually built Skill are caught by validate_skill
    bad = Skill(name="ok-name", version="1.0.0", description="d", instructions="x" * 30, tools=[],
                files=[{"path": "../escape.txt", "kind": "references", "size": 1}])
    assert any("resource paths" in e for e in validate_skill(bad))
    # oversized resource is refused
    big = write_skill(user, "big-resource")
    (big / "references").mkdir()
    (big / "references" / "big.bin").write_bytes(b"0" * (1024 * 1024 + 1))
    with pytest.raises(ValueError, match="too large"):
        load_skill_file(big / "SKILL.md")
    reg = make_reg(user)
    assert "big-resource" not in reg.names() and "big-resource" in reg.errors


def test_resource_symlink_refused(tmp_path, monkeypatch):
    user = tmp_path / "skills"
    d = write_skill(user, "link-skill")
    (d / "references").mkdir()
    target = tmp_path / "outside.txt"
    target.write_text("outside", encoding="utf-8")
    link = d / "references" / "escape.md"
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        link.write_text("outside", encoding="utf-8")
        real_is_symlink = Path.is_symlink
        monkeypatch.setattr(Path, "is_symlink", lambda self: True if self == link else real_is_symlink(self))
    with pytest.raises(ValueError, match="symlink"):
        scan_skill_resources(d)
    reg = make_reg(user)
    assert "link-skill" not in reg.names() and "symlink" in " ".join(reg.errors["link-skill"])


def test_skill_md_symlink_and_size_guards(tmp_path, monkeypatch):
    user = tmp_path / "skills"
    d = write_skill(user, "md-link")
    target = tmp_path / "real.md"
    target.write_text((d / "SKILL.md").read_text(encoding="utf-8"), encoding="utf-8")
    md = d / "SKILL.md"
    try:
        md.unlink()
        os.symlink(target, md)
    except (OSError, NotImplementedError):
        real_is_symlink = Path.is_symlink
        monkeypatch.setattr(Path, "is_symlink", lambda self: True if self == md else real_is_symlink(self))
    with pytest.raises(ValueError, match="symlink"):
        load_skill_file(md)
    huge = write_skill(user, "huge-md", text="---\nname: huge-md\n---\n" + "x" * (1024 * 1024 + 10))
    with pytest.raises(ValueError, match="too large"):
        load_skill_file(huge / "SKILL.md")


def test_tools_remain_narrowing_only():
    skill = Skill(name="narrow-test", version="1.0.0", description="d", instructions="x" * 30, tools=["file_manager"])
    assert validate_skill(skill, known_tools=known()) == []
    skill.tools = ["file_manager", "terminal"]
    assert validate_skill(skill, known_tools=["file_manager"]) != []
    # empty tools list is valid and means "do not narrow"
    skill.tools = []
    assert validate_skill(skill, known_tools=["file_manager"]) == []
