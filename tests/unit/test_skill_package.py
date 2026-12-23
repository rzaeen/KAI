"""Tests for KAI safe skill package installer, lock, update, disable/enable, catalog."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

from kai_core.errors import SkillError
from kai_skills import (
    SkillConflictError,
    SkillNotFoundError,
    SkillPackageError,
    SkillsRegistry,
    load_lock,
)
from kai_skills.paths import builtin_skills_dir
from kai_tools import create_default_registry

SHA1 = "a" * 40
SHA2 = "b" * 40


def known():
    return create_default_registry().names()


def make_reg(tmp_path, revoked_path=None, github_fetcher=None):
    data = tmp_path / "data"
    return SkillsRegistry(
        [builtin_skills_dir(), data / "skills"],
        known_tools=known(),
        revoked_path=revoked_path or (data / "revoked_skills.json"),
        disabled_path=data / "disabled_skills.json",
        lock_path=data / "skills_lock.json",
        github_fetcher=github_fetcher,
    )


def skill_md(name="pkg-skill", version="1.0.0", category="productivity", extra=""):
    cat = f"category: {category}\n" if category else ""
    return (
        "---\n"
        f"name: {name}\nversion: {version}\n"
        f"description: وصف تجريبي للمهارة {name}.\n"
        f"{cat}"
        "tags: [تجربة, أدوات]\n"
        "triggers: [جرب المهارة, test skill]\n"
        "tools: [file_manager]\n"
        "author: Tester\nlicense: MIT\n"
        "---\n\n"
        f"# {name}\n\n## متى تستخدم\nاستخدم هذه المهارة عند الاختبار.\n\n"
        "## خطوات\n1. اقرأ الملف.\n2. تحقق من النتيجة.\n\n"
        "## معايير الإنجاز\n- نتيجة صحيحة وواضحة.\n" + extra
    )


def make_folder(root: Path, name="pkg-skill", version="1.0.0", category="productivity", *,
                with_ref=True, extra_md="") -> Path:
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(skill_md(name, version, category, extra_md), encoding="utf-8")
    if with_ref:
        (d / "references").mkdir(exist_ok=True)
        (d / "references" / "guide.md").write_text("# دليل مرجعي\n", encoding="utf-8")
    return d


def make_zip(files: dict[str, bytes | str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel, content in files.items():
            zf.writestr(rel, content)
    return buf.getvalue()


def github_zip(name="gh-skill", version="1.0.0", category="development") -> bytes:
    return make_zip({
        f"repo-main/SKILL.md": skill_md(name, version, category),
        "repo-main/references/api.md": "# API\n",
        "repo-main/README.md": "readme\n",
    })


def test_local_folder_install_writes_lock_and_loads(tmp_path):
    reg = make_reg(tmp_path)
    src = make_folder(tmp_path / "src", "pkg-skill")
    skill = reg.install("local", str(src))
    assert skill.name == "pkg-skill" and skill.version == "1.0.0" and skill.category == "productivity"
    target = tmp_path / "data" / "skills" / "productivity" / "pkg-skill"
    assert target.is_dir() and (target / "SKILL.md").is_file()
    assert (target / "references" / "guide.md").is_file()
    lock = json.loads((tmp_path / "data" / "skills_lock.json").read_text(encoding="utf-8"))
    entry = lock["pkg-skill"]
    assert set(entry) >= {"source", "identifier", "commit", "sha256", "install_path", "installed_at", "version", "trusted"}
    assert entry["source"] == "local" and entry["identifier"] == str(src.resolve())
    assert entry["commit"] == "" and entry["install_path"] == "productivity/pkg-skill"
    assert entry["version"] == "1.0.0" and entry["trusted"] is True and len(entry["sha256"]) == 64
    assert "pkg-skill" in reg.names() and reg.get("pkg-skill").files
    assert reg.last_scan is not None and reg.last_scan.safe
    # duplicate install is a conflict and does not overwrite
    with pytest.raises(SkillConflictError):
        reg.install("local", str(src))


def test_zip_install_with_wrapper_folder(tmp_path):
    reg = make_reg(tmp_path)
    zp = tmp_path / "package.zip"
    zp.write_bytes(make_zip({
        "wrapped-1.0/SKILL.md": skill_md("zip-skill", "1.0.0", "data"),
        "wrapped-1.0/references/notes.md": "notes",
        "wrapped-1.0/templates/t.md": "t",
    }))
    skill = reg.install("local", str(zp))
    assert skill.name == "zip-skill" and skill.category == "data"
    assert skill.references_count == 1 and len(skill.files) == 2
    assert (tmp_path / "data" / "skills" / "data" / "zip-skill" / "templates" / "t.md").is_file()


def test_github_install_requires_pinned_commit_or_explicit_branch(tmp_path):
    calls = []

    def fetcher(owner, repo, ref):
        calls.append((owner, repo, ref))
        return github_zip()

    reg = make_reg(tmp_path, github_fetcher=fetcher)
    with pytest.raises(SkillPackageError) as exc:
        reg.install("github", "acme/skills@main")
    assert "allow_branch" in str(exc.value)
    assert not (tmp_path / "data" / "skills").exists() or not any((tmp_path / "data" / "skills").rglob("SKILL.md"))

    skill = reg.install("github", f"acme/skills@{SHA1}")
    assert calls[-1] == ("acme", "skills", SHA1)
    assert skill.name == "gh-skill" and skill.source == "github" and skill.source_trusted is True
    lock = load_lock(tmp_path / "data" / "skills_lock.json")[0]["gh-skill"]
    assert lock["source"] == "github" and lock["identifier"] == "acme/skills"
    assert lock["commit"] == SHA1 and lock["trusted"] is True
    assert lock["install_path"] == "development/gh-skill"

    # branch allowed only with explicit flag
    branch_reg = make_reg(tmp_path / "second", github_fetcher=fetcher)
    branch_skill = branch_reg.install("github", "acme/skills@main", allow_branch=True)
    assert branch_skill.name == "gh-skill"
    assert calls[-1] == ("acme", "skills", "main")
    assert load_lock(tmp_path / "second" / "data" / "skills_lock.json")[0]["gh-skill"]["commit"] == "main"


def test_github_identifier_and_commit_argument_forms(tmp_path):
    calls = []

    def fetcher(owner, repo, ref):
        calls.append((owner, repo, ref))
        return github_zip("http-skill")

    reg = make_reg(tmp_path, github_fetcher=fetcher)
    skill = reg.install("github", "https://github.com/acme/repo.git", commit=SHA1)
    assert skill.name == "http-skill" and calls[-1] == ("acme", "repo", SHA1)
    assert load_lock(tmp_path / "data" / "skills_lock.json")[0]["http-skill"]["identifier"] == "acme/repo"
    with pytest.raises(SkillPackageError):
        reg.install("github", "https://gitlab.com/acme/repo", commit=SHA1)
    with pytest.raises(SkillPackageError):
        reg.install("github", "acme/repo", commit="main")


def test_update_github_success_and_local_modification_guard(tmp_path):
    versions = {"v": github_zip("upd-skill", "1.0.0", "writing")}
    calls = []

    def fetcher(owner, repo, ref):
        calls.append(ref)
        return versions["v"]

    reg = make_reg(tmp_path, github_fetcher=fetcher)
    reg.install("github", f"acme/skills@{SHA1}")
    installed = tmp_path / "data" / "skills" / "writing" / "upd-skill" / "SKILL.md"
    old_sha = load_lock(tmp_path / "data" / "skills_lock.json")[0]["upd-skill"]["sha256"]

    # local edit blocks update until force is explicit
    original = installed.read_text(encoding="utf-8")
    installed.write_text(original + "\nتعديل محلي\n", encoding="utf-8")
    versions["v"] = github_zip("upd-skill", "1.1.0", "writing")
    with pytest.raises(SkillConflictError) as exc:
        reg.update("upd-skill")
    assert "force" in str(exc.value) and "local" in str(exc.value)
    assert reg.get("upd-skill").version == "1.0.0"

    updated = reg.update("upd-skill", force=True)
    assert updated.version == "1.1.0"
    assert "تعديل محلي" not in installed.read_text(encoding="utf-8")
    lock = load_lock(tmp_path / "data" / "skills_lock.json")[0]["upd-skill"]
    assert lock["version"] == "1.1.0" and lock["sha256"] != old_sha
    assert calls[-1] == SHA1

    # a second update without local modifications works normally
    versions["v"] = github_zip("upd-skill", "1.2.0", "writing")
    assert reg.update("upd-skill").version == "1.2.0"


def test_update_local_source_and_unmanaged_refusals(tmp_path):
    src = make_folder(tmp_path / "src", "local-upd", "1.0.0", "files")
    reg = make_reg(tmp_path)
    reg.install("local", str(src))
    (src / "SKILL.md").write_text(skill_md("local-upd", "2.0.0", "files"), encoding="utf-8")
    skill = reg.update("local-upd")
    assert skill.version == "2.0.0"

    with pytest.raises(SkillConflictError):
        reg.update("research")  # builtin is not managed
    reg.create("manual-skill", "desc", "Long enough instructions for validation.")
    with pytest.raises(SkillConflictError):
        reg.update("manual-skill")
    with pytest.raises(SkillNotFoundError):
        reg.update("missing-skill")


def test_update_refuses_package_with_different_name(tmp_path):
    src = make_folder(tmp_path / "src", "name-one", "1.0.0", "files")
    reg = make_reg(tmp_path)
    reg.install("local", str(src))
    other = make_folder(tmp_path / "other", "name-two", "2.0.0", "files")
    # point the lock identifier at another folder by installing then swapping source dir content
    (src / "SKILL.md").write_text(skill_md("name-two", "2.0.0", "files"), encoding="utf-8")
    with pytest.raises(SkillConflictError) as exc:
        reg.update("name-one")
    assert "does not match" in str(exc.value)


def test_disable_enable_is_reversible_and_persisted(tmp_path):
    reg = make_reg(tmp_path)
    assert reg.disable("daily-digest") is True
    assert reg.disable("daily-digest") is True  # idempotent
    assert "daily-digest" not in reg.names() and reg.get("daily-digest") is None
    assert reg.is_disabled("daily-digest") and reg.get("any") is None
    assert reg.get_any("daily-digest") is not None
    data = json.loads((tmp_path / "data" / "disabled_skills.json").read_text(encoding="utf-8"))
    assert data == {"schema": 1, "disabled": ["daily-digest"]}
    assert "daily-digest" not in reg.index_text()
    assert any(s["name"] == "daily-digest" and s["disabled"] and not s["enabled"]
               for s in reg.list(include_disabled=True))

    reg2 = make_reg(tmp_path)
    assert "daily-digest" not in reg2.names() and reg2.is_disabled("daily-digest")
    assert reg2.enable("daily-digest") is True
    assert reg2.enable("daily-digest") is True
    assert "daily-digest" in reg2.names() and not reg2.is_disabled("daily-digest")
    assert "daily-digest" in reg2.index_text()
    with pytest.raises(SkillNotFoundError):
        reg2.disable("no-such-skill")
    with pytest.raises(SkillNotFoundError):
        reg2.enable("no-such-skill")


def test_disable_installed_skill_and_files_show_catalog(tmp_path):
    reg = make_reg(tmp_path)
    src = make_folder(tmp_path / "src", "show-skill", "1.0.0", "research")
    reg.install("local", str(src))
    assert reg.disable("show-skill")
    shown = reg.show("show-skill")
    assert shown["enabled"] is False and shown["disabled"] is True and shown["revoked"] is False
    assert "## متى تستخدم" in shown["content"] and shown["files"]
    assert reg.files("show-skill") == reg.get_any("show-skill").files

    reg.enable("show-skill")
    catalog = {item["name"]: item for item in reg.catalog()}
    assert "daily-digest" in catalog and catalog["daily-digest"]["builtin"] is True
    assert catalog["daily-digest"]["installed"] is False
    entry = catalog["show-skill"]
    assert entry["installed"] is True and entry["builtin"] is False and entry["managed"] is True
    assert entry["category"] == "research" and entry["enabled"] is True
    assert entry["triggers"] and entry["tags"] and entry["source_trusted"] is True


def test_corrupt_disabled_list_does_not_block_skills(tmp_path):
    data = tmp_path / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "disabled_skills.json").write_text("{broken", encoding="utf-8")
    reg = make_reg(tmp_path)
    assert "daily-digest" in reg.names()
    assert reg.disabled_errors and "cannot read disabled skills list" in reg.disabled_errors[0]
    assert reg.errors["disabled_skills"] == reg.disabled_errors
    # invalid entries skipped while valid ones apply
    (data / "disabled_skills.json").write_text(json.dumps({"schema": 1, "disabled": ["daily-digest", "Bad Name!", 4]}), encoding="utf-8")
    reg.reload()
    assert reg.is_disabled("daily-digest") and "daily-digest" not in reg.names()
    assert len(reg.disabled_errors) == 2
    assert reg.errors["disabled_skills"] == reg.disabled_errors


def test_uninstall_removes_installed_and_protects_builtin(tmp_path):
    reg = make_reg(tmp_path)
    src = make_folder(tmp_path / "src", "gone-skill", "1.0.0", "files")
    reg.install("local", str(src))
    target = tmp_path / "data" / "skills" / "files" / "gone-skill"
    assert target.is_dir()
    assert reg.uninstall("gone-skill") is True
    assert not target.exists() and reg.get("gone-skill") is None
    assert "gone-skill" not in load_lock(tmp_path / "data" / "skills_lock.json")[0]
    assert reg.uninstall("gone-skill") is False
    with pytest.raises(SkillError):
        reg.uninstall("research")
    with pytest.raises(SkillError):
        reg.delete("daily-digest")
    reg.create("manual-delete", "desc", "Long enough instructions for validation.")
    assert reg.delete("manual-delete") is True
    assert not (tmp_path / "data" / "skills" / "manual-delete").exists()


def test_revocation_applies_to_installed_skills(tmp_path):
    revoked = tmp_path / "data" / "revoked_skills.json"
    revoked.parent.mkdir(parents=True, exist_ok=True)
    revoked.write_text(json.dumps({"schema": 1, "revoked": [
        {"name": "rev-skill", "reason": "v1 unsafe", "versions": ["1.0.0"]},
    ]}), encoding="utf-8")
    reg = make_reg(tmp_path, revoked_path=revoked)
    src = make_folder(tmp_path / "src1", "rev-skill", "1.0.0", "files")
    with pytest.raises(SkillPackageError) as exc:
        reg.install("local", str(src))
    assert "revoked" in str(exc.value) and "v1 unsafe" in str(exc.value)
    assert not (tmp_path / "data" / "skills" / "files" / "rev-skill").exists()

    src2 = make_folder(tmp_path / "src2", "rev-skill", "2.0.0", "files")
    skill = reg.install("local", str(src2))
    assert skill.version == "2.0.0" and "rev-skill" in reg.names()
    # later revoke all versions: hidden, files preserved, update refused
    revoked.write_text(json.dumps({"schema": 1, "revoked": [
        {"name": "rev-skill", "reason": "pulled"},
    ]}), encoding="utf-8")
    reg.reload()
    assert "rev-skill" not in reg.names() and reg.revocation_reason("rev-skill") == "pulled"
    assert (tmp_path / "data" / "skills" / "files" / "rev-skill" / "SKILL.md").exists()
    src3 = make_folder(tmp_path / "src3", "rev-skill", "3.0.0", "files")
    with pytest.raises(SkillPackageError) as exc:
        reg.update("rev-skill", force=True)
    assert "revoked" in str(exc.value)


def test_corrupt_lock_file_is_reported_and_does_not_break_skills(tmp_path):
    data = tmp_path / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "skills_lock.json").write_text("{not json", encoding="utf-8")
    reg = make_reg(tmp_path)
    assert "daily-digest" in reg.names()
    assert reg.lock_errors and "cannot read skills lock" in reg.lock_errors[0]
    assert reg.errors["skills_lock"] == reg.lock_errors
    with pytest.raises(SkillPackageError):
        reg.update("anything")
