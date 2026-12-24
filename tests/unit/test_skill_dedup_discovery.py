"""Unit tests for duplicate skill discovery rows and real-folder identity dedup."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from kai_skills import (
    SkillsRegistry,
    discover_skill_files,
    folder_identity,
)
from kai_skills.paths import builtin_skills_dir
from kai_tools import create_default_registry


def known_tools():
    return create_default_registry().names()


def write_skill(root: Path, name: str, *, folder: str | None = None) -> Path:
    d = root / (folder or name)
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(
        "---\n"
        f"name: {name}\nversion: 1.0.0\n"
        f"description: test skill {name}\n"
        "author: Tester\nlicense: MIT\ntools: []\nsource: local\n"
        "---\n\n"
        f"Follow safe instructions for {name} and verify every result carefully.\n",
        encoding="utf-8",
    )
    return d


def test_overlapping_roots_produce_one_row_for_load_list_and_catalog(tmp_path):
    user = tmp_path / "skills"
    write_skill(user, "dup-skill", folder="category/dup-skill")
    reg = SkillsRegistry(
        [builtin_skills_dir(), user, user / "category"],
        known_tools=known_tools(),
        revoked_path=tmp_path / "revoked.json",
    )
    assert "dup-skill" in reg.names()
    listed = [row for row in reg.list(include_disabled=True) if row["name"] == "dup-skill"]
    assert len(listed) == 1
    catalog = [row for row in reg.catalog() if row["name"] == "dup-skill"]
    assert len(catalog) == 1 and catalog[0]["enabled"] is True


def test_symlink_root_alias_dedup_and_disabled_revoked_rows_kept(tmp_path):
    real_root = tmp_path / "real-skills"
    write_skill(real_root, "alias-skill")
    write_skill(real_root, "off-skill")
    write_skill(real_root, "pulled-skill")
    alias_root = tmp_path / "alias-skills"
    try:
        alias_root.symlink_to(real_root, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"directory symlinks unavailable: {exc}")

    # Different st_dev/st_ino should still collapse through the real folder.
    assert folder_identity(real_root / "alias-skill") == folder_identity(alias_root / "alias-skill")
    files = discover_skill_files(alias_root)
    names = {p.parent.name for p, _ in files}
    assert "alias-skill" in names and len(files) == 3

    disabled_path = tmp_path / "disabled_skills.json"
    revoked_path = tmp_path / "revoked_skills.json"
    revoked_path.write_text(json.dumps({"schema": 1, "revoked": [
        {"name": "pulled-skill", "reason": "Pulled by admin"},
    ]}), encoding="utf-8")
    reg = SkillsRegistry(
        [builtin_skills_dir(), real_root, alias_root],
        known_tools=known_tools(),
        revoked_path=revoked_path,
        disabled_path=disabled_path,
    )
    reg.disable("off-skill")
    reg.reload()

    catalog = reg.catalog()
    for name in ("alias-skill", "off-skill", "pulled-skill"):
        rows = [r for r in catalog if r["name"] == name]
        assert len(rows) == 1, name
    by_name = {r["name"]: r for r in catalog}
    assert by_name["alias-skill"]["enabled"] is True
    assert by_name["off-skill"]["disabled"] is True and by_name["off-skill"]["enabled"] is False
    assert by_name["pulled-skill"]["revoked"] is True and by_name["pulled-skill"]["enabled"] is False
    # hidden/saved disabled name is preserved even while aliased roots are scanned
    assert reg.disabled_names() == ["off-skill"]
    assert json.loads(disabled_path.read_text(encoding="utf-8"))["disabled"] == ["off-skill"]
    assert (real_root / "off-skill" / "SKILL.md").exists()
    assert (real_root / "pulled-skill" / "SKILL.md").exists()
    # revoked rows are hidden from active names and catalog still shows them
    assert "pulled-skill" not in reg.names()
    listed = reg.list(include_disabled=True)
    assert [r["name"] for r in listed if r["name"] == "alias-skill"] == ["alias-skill"]
    assert [r["name"] for r in listed if r["name"] == "off-skill"] == ["off-skill"]


def test_folder_identity_falls_back_to_realpath_normcase(tmp_path, monkeypatch):
    target = tmp_path / "Dir"
    target.mkdir()
    monkeypatch.setattr("kai_skills.loader.os.stat", lambda *_a, **_k: (_ for _ in ()).throw(OSError("no inode")))
    ident = folder_identity(target)
    assert ident == ("path", os.path.normcase(os.path.realpath(str(target))))
    # same underlying folder expressed relative to tmp_path has the same fallback identity
    monkeypatch.chdir(tmp_path)
    assert folder_identity(Path(".") / "Dir") == ident
