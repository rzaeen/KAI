"""Unit tests for KAI's source-aware revocation schema (repos/urls) and refusals."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

from kai_core.errors import SkillError
from kai_skills import (
    REVOCATION_SCHEMA,
    SAFETY_NOTICE,
    SkillPackageError,
    SkillRevocations,
    SkillsRegistry,
    identities_match,
    identity_for,
    load_lock,
    normalize_repo_selector,
    normalize_url_selector,
    revocation_refusal,
    source_revocation_refusal,
)
from kai_skills.paths import builtin_skills_dir
from kai_tools import create_default_registry

SHA = "a" * 40


def known_tools():
    return create_default_registry().names()


def write_skill(root: Path, name: str, *, version: str = "1.0.0",
                source: str = "local", extra: str = "") -> Path:
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(
        "---\n"
        f"name: {name}\nversion: {version}\n"
        f"description: test skill {name}\n"
        "author: Tester\nlicense: MIT\n"
        "tools: []\n"
        f"source: {source}\n"
        f"{extra}"
        "---\n\n"
        f"Follow safe instructions for {name} and verify every result carefully.\n",
        encoding="utf-8",
    )
    return d


def write_list(path: Path, entries: list) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema": REVOCATION_SCHEMA, "revoked": entries}, ensure_ascii=False),
                    encoding="utf-8")
    return path


def make_registry(tmp_path: Path, revoked_path: Path | None = None, *,
                  github_fetcher=None) -> SkillsRegistry:
    data = tmp_path / "data"
    return SkillsRegistry(
        [builtin_skills_dir(), data / "skills"],
        known_tools=known_tools(),
        revoked_path=revoked_path or (data / "revoked_skills.json"),
        disabled_path=data / "disabled_skills.json",
        lock_path=data / "skills_lock.json",
        github_fetcher=github_fetcher,
    )


def test_source_identity_normalizes_urls_repos_and_pages():
    cases = [
        ("https://GitHub.com/%4Fwner/Repo.git/", "owner/repo"),
        ("HTTPS://WWW.GitHub.COM/Owner/Repo/?tab=readme#top", "owner/repo"),
        ("https://owner.github.io/", "owner/owner.github.io"),
        ("https://Owner.GitHub.io/Project/", "owner/project"),
        ("https://raw.githubusercontent.com/Owner/Repo/main/SKILL.md", "owner/repo"),
        ("git@github.com:Owner/Repo.git", "owner/repo"),
        ("Owner/Repo.git", "owner/repo"),
    ]
    for value, expected in cases:
        assert expected in identity_for(value).repos, value
        assert normalize_repo_selector(value) == expected
    # account/project pages match the corresponding repository selector
    page = identity_for("https://owner.github.io/project/")
    repo = identity_for("https://github.com/owner/project.git")
    assert identities_match(page, repo) and identities_match(repo, page)
    assert normalize_url_selector("HTTPS://Example.COM:443/Owner/My%20Skill.git/?x=1") == \
        "https://example.com/owner/my skill"
    assert normalize_url_selector("https://example.com:bad/path") is None
    assert normalize_url_selector("ftp://example.com/a") is None
    assert identity_for("/local/path/owner/repo") == identity_for("")


def test_source_schema_blocks_loaded_skill_and_keeps_warning(tmp_path):
    user = tmp_path / "data" / "skills"
    write_skill(user, "repo-skill", source="https://GitHub.com/Owner/Repo.git")
    write_skill(user, "project-page-skill", source="https://Owner.GitHub.io/Project/")
    write_skill(user, "healthy-skill")
    path = write_list(tmp_path / "revoked_skills.json", [
        {"repos": ["OWNER/Repo.git"], "reason": "Repository removed after incident",
         "revoked_at": "2026-12-24"},
        {"urls": ["https://github.com/owner/project"], "reason": "Project page revoked"},
    ])
    reg = make_registry(tmp_path, revoked_path=path)

    assert "repo-skill" not in reg.names()
    assert "project-page-skill" not in reg.names()
    assert "healthy-skill" in reg.names()
    for name, reason in (("repo-skill", "Repository removed after incident"),
                         ("project-page-skill", "Project page revoked")):
        message = reg.errors[name][0]
        assert reason in message
        assert "already have executed code" in message
        assert "Deleting or disabling it does not remove an existing compromise" in message
        assert "passwords" in message and "clean device" in message
        assert SAFETY_NOTICE in message
    assert (user / "repo-skill" / "SKILL.md").exists()
    assert reg.revocation_errors == []
    listed = reg.revoked()
    assert listed[0] == {
        "name": "", "repos": ["owner/repo"], "reason": "Repository removed after incident",
        "revoked_at": "2026-12-24", "versions": [],
    }
    assert listed[1]["urls"] == ["https://github.com/owner/project"]


def test_source_revocation_applies_to_lock_identifier_and_version_scope(tmp_path):
    user = tmp_path / "data" / "skills"
    write_skill(user, "locked-skill", source="local")
    write_skill(user, "versioned-source-skill", version="1.0.0", source="https://example.com/team/tool")
    lock_path = tmp_path / "data" / "skills_lock.json"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text(json.dumps({
        "locked-skill": {
            "source": "local", "identifier": "https://GitHub.com/Owner/Repo.git",
            "install_path": "locked-skill",
        },
    }), encoding="utf-8")
    path = write_list(tmp_path / "revoked_skills.json", [
        {"repos": ["owner/repo"], "reason": "Removed source repository"},
        {"urls": ["https://example.com/team/tool/"], "reason": "v1 URL revoked", "versions": ["1.0.0"]},
    ])
    reg = make_registry(tmp_path, revoked_path=path)
    assert "locked-skill" not in reg.names() and "Removed source repository" in reg.errors["locked-skill"][0]
    assert "versioned-source-skill" not in reg.names()
    assert "v1 URL revoked" in reg.errors["versioned-source-skill"][0]
    catalog = {row["name"]: row for row in reg.catalog()}
    assert catalog["locked-skill"]["revoked"] is True
    assert catalog["versioned-source-skill"]["revoked"] is True
    assert load_lock(lock_path)[0]["locked-skill"]["identifier"] == "https://GitHub.com/Owner/Repo.git"

    # A newer version of the source is allowed again by the version-scoped entry.
    write_skill(user, "versioned-source-skill", version="2.0.0", source="https://example.com/team/tool")
    reg.reload()
    assert "versioned-source-skill" in reg.names()
    assert reg.get("versioned-source-skill").version == "2.0.0"


def test_source_revocation_refuses_create_and_github_download(tmp_path):
    path = write_list(tmp_path / "revoked_skills.json", [
        {"repos": ["owner/repo"], "reason": "Known malicious repository"},
        {"urls": ["https://Example.COM/Team/Tool.git"], "reason": "Blocked source URL"},
    ])
    calls: list[tuple[str, str, str]] = []

    def fetcher(owner: str, repo: str, ref: str):
        calls.append((owner, repo, ref))
        return b"should-never-be-fetched"

    reg = make_registry(tmp_path, revoked_path=path, github_fetcher=fetcher)
    user = tmp_path / "data" / "skills"

    with pytest.raises(SkillError) as exc:
        reg.create("fresh-skill", "desc", "Long enough instructions for validation.",
                   source="https://example.com/team/tool/")
    assert "revoked" in exc.value.message and "Blocked source URL" in exc.value.message
    assert SAFETY_NOTICE in exc.value.message
    assert not (user / "fresh-skill").exists()

    with pytest.raises(SkillPackageError) as exc:
        reg.install("github", f"Owner/Repo@{SHA}")
    assert "revoked" in str(exc.value) and "Known malicious repository" in str(exc.value)
    assert SAFETY_NOTICE in str(exc.value)
    assert calls == []  # refused before any download attempt


def test_package_install_checks_frontmatter_source_before_writing(tmp_path):
    path = write_list(tmp_path / "revoked_skills.json", [
        {"urls": ["https://Example.COM/Owner/Repo.git"], "reason": "Blocked package source"},
    ])
    reg = make_registry(tmp_path, revoked_path=path)
    src = write_skill(tmp_path / "incoming", "incoming-skill",
                      source="https://example.com/owner/repo/")
    with pytest.raises(SkillPackageError) as exc:
        reg.install("local", str(src))
    assert "revoked" in str(exc.value) and "Blocked package source" in str(exc.value)
    assert SAFETY_NOTICE in str(exc.value)
    assert not (tmp_path / "data" / "skills" / "incoming-skill").exists()


def test_update_of_revoked_source_is_refused_before_download(tmp_path):
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("repo-main/SKILL.md",
                    "---\nname: gh-skill\nversion: 1.0.0\ndescription: test gh skill\n"
                    "author: Tester\nlicense: MIT\ntools: []\n---\n\nFollow safe steps for gh-skill carefully.\n")
    payload = zip_buf.getvalue()
    calls: list[tuple[str, str, str]] = []

    def fetcher(owner: str, repo: str, ref: str):
        calls.append((owner, repo, ref))
        return payload

    reg = make_registry(tmp_path, github_fetcher=fetcher)
    reg.install("github", f"Owner/Repo@{SHA}")
    assert len(calls) == 1
    write_list(tmp_path / "data" / "revoked_skills.json", [
        {"repos": ["owner/repo"], "reason": "Repo revoked after install"},
    ])
    reg.reload()
    assert "gh-skill" not in reg.names()
    with pytest.raises(SkillPackageError) as exc:
        reg.update("gh-skill", force=True)
    assert "Repo revoked after install" in str(exc.value) and SAFETY_NOTICE in str(exc.value)
    assert len(calls) == 1  # no second download


def test_schema1_compatibility_validation_and_warning_text(tmp_path):
    entries = [
        {"name": "old-skill", "reason": "Legacy entry", "revoked_at": "2026-01-01", "versions": ["1.0.0"]},
        {"repos": ["Owner/Repo"], "reason": "Repo entry"},
        {"urls": ["https://Example.com/Owner/Repo.git"], "reason": "URL entry"},
        {"repos": ["owner/repo"], "reason": ""},
        {"urls": ["ftp://example.com/repo"], "reason": "bad url"},
        {"repos": ["owner/repo"]},
        "not-an-object",
    ]
    path = write_list(tmp_path / "revoked_skills.json", entries)
    revs = SkillRevocations.load(path)
    assert revs.errors and len(revs.errors) == 4
    joined = "\n".join(revs.errors)
    assert "reason" in joined and "invalid 'urls' entry" in joined and "must be an object" in joined
    data = revs.list()
    assert data[0] == {
        "name": "old-skill", "reason": "Legacy entry", "revoked_at": "2026-01-01",
        "versions": ["1.0.0"],
    }
    assert data[1]["repos"] == ["owner/repo"] and "urls" not in data[1]
    assert data[2]["urls"] == ["https://example.com/owner/repo"] and data[2]["name"] == ""
    assert revs.is_revoked("renamed-copy", version="9.9.9", source="https://github.com/OWNER/repo.git")
    assert revs.source_reason("https://example.com/owner/repo/") == "URL entry"
    assert "already have executed code" in revocation_refusal("x", "r")
    assert "clean device" in source_revocation_refusal("r")
