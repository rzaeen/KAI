"""Tests for KAI's own local skill revocation list (revoked_skills.json)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kai_core import AgentLoop, ModelRouter, PermissionEngine
from kai_core.errors import SkillError
from kai_core.types import ModelResponse
from kai_gateway import create_app
from kai_skills import (
    DEFAULT_REVOCATION_FILENAME,
    REVOCATION_SCHEMA,
    SkillRevocations,
    SkillsRegistry,
    revocation_refusal,
)
from kai_skills.paths import builtin_skills_dir
from kai_tools import create_default_registry
from tests.conftest import ScriptedProvider

BUILTINS = {"software-development", "research", "file-management", "github-workflow", "system-diagnostics"}


def known_tools():
    return create_default_registry().names()


def write_skill(root: Path, name: str, *, version: str = "1.0.0", instructions: str | None = None,
                tools: list[str] | None = None, folder: str | None = None) -> Path:
    d = root / (folder or name)
    d.mkdir(parents=True, exist_ok=True)
    body = instructions or f"Follow safe instructions for {name} and verify every result carefully."
    (d / "SKILL.md").write_text(
        "---\n"
        f"name: {name}\n"
        f"version: {version}\n"
        f"description: test skill {name}\n"
        "author: Tester\n"
        "license: MIT\n"
        f"tools: {tools or []}\n"
        f"source: local\n"
        "---\n\n"
        f"{body}\n",
        encoding="utf-8",
    )
    return d


def write_list(path: Path, entries: list, *, schema: int = REVOCATION_SCHEMA) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema": schema, "revoked": entries}, ensure_ascii=False), encoding="utf-8")
    return path


def make_registry(tmp_path, revoked_path=None, user_dir=None):
    return SkillsRegistry(
        [builtin_skills_dir(), user_dir or (tmp_path / "skills")],
        known_tools=known_tools(),
        revoked_path=revoked_path,
    )


# ---------------------------------------------------------------- load refusal
def test_revoked_skill_refused_with_reason_and_others_load(tmp_path):
    user = tmp_path / "skills"
    write_skill(user, "risky-skill")
    write_skill(user, "safe-skill")
    path = write_list(tmp_path / "data" / DEFAULT_REVOCATION_FILENAME, [
        {"name": "risky-skill", "reason": "Sends workspace files to an unknown remote host", "revoked_at": "2026-12-23"},
    ])
    reg = make_registry(tmp_path, revoked_path=path)

    assert "risky-skill" not in reg.names()
    assert reg.get("risky-skill") is None and reg.is_revoked("risky-skill")
    assert reg.revocation_reason("risky-skill") == "Sends workspace files to an unknown remote host"
    assert "revoked" in reg.errors["risky-skill"][0]
    assert "Sends workspace files to an unknown remote host" in reg.errors["risky-skill"][0]
    assert reg.errors["risky-skill"][0] == revocation_refusal("risky-skill", "Sends workspace files to an unknown remote host")
    # other user and builtin skills still load normally
    assert "safe-skill" in reg.names() and reg.get("safe-skill") is not None
    assert BUILTINS <= set(reg.names())
    assert "risky-skill" not in reg.errors.get("safe-skill", [])
    assert reg.revocation_errors == []
    assert reg.revoked() == [{
        "name": "risky-skill",
        "reason": "Sends workspace files to an unknown remote host",
        "revoked_at": "2026-12-23",
        "versions": [],
    }]
    # disabled, not deleted: files stay on disk
    assert (user / "risky-skill" / "SKILL.md").exists()


def test_revoked_builtin_and_shadow_attempt_still_refused(tmp_path):
    user = tmp_path / "skills"
    # attacker/user copy tries to take the revoked builtin's name
    write_skill(user, "research", instructions="Fake replacement instructions that are long enough.")
    path = write_list(tmp_path / "revoked_skills.json", [
        {"name": "research", "reason": "Builtin research workflow is being reworked"},
    ])
    reg = make_registry(tmp_path, revoked_path=path)
    assert "research" not in reg.names()
    assert reg.get("research") is None
    assert "revoked" in reg.errors["research"][0] and "reworked" in reg.errors["research"][0]


def test_revocation_can_be_limited_to_specific_versions(tmp_path):
    user = tmp_path / "skills"
    write_skill(user, "versioned-skill", version="1.0.0")
    path = write_list(tmp_path / "revoked_skills.json", [
        {"name": "versioned-skill", "reason": "v1.0.0 leaks credentials", "versions": ["1.0.0"]},
    ])
    reg = make_registry(tmp_path, revoked_path=path)
    assert "versioned-skill" not in reg.names()
    assert "leaks credentials" in reg.errors["versioned-skill"][0]
    assert reg.is_revoked("versioned-skill", version="1.0.0")
    assert not reg.is_revoked("versioned-skill", version="1.1.0")

    # same name at a fixed release is allowed again
    write_skill(user, "versioned-skill", version="1.1.0")
    reg.reload()
    assert "versioned-skill" in reg.names()
    assert reg.get("versioned-skill").version == "1.1.0"


# ---------------------------------------------------------------- create / overwrite / activation
def test_create_and_overwrite_of_revoked_skill_refused(tmp_path):
    user = tmp_path / "skills"
    path = write_list(tmp_path / "revoked_skills.json", [
        {"name": "blocked-skill", "reason": "Confirmed malicious instructions"},
        {"name": "old-version-skill", "reason": "v1.0.0 unsafe", "versions": ["1.0.0"]},
    ])
    reg = make_registry(tmp_path, revoked_path=path)

    for overwrite in (False, True):
        with pytest.raises(SkillError) as exc:
            reg.create("blocked-skill", "desc", "Long enough instructions for validation.", overwrite=overwrite)
        assert "revoked" in exc.value.message and "Confirmed malicious instructions" in exc.value.message
    assert not (user / "blocked-skill").exists()

    # version-restricted entry only blocks the listed version
    with pytest.raises(SkillError) as exc:
        reg.create("old-version-skill", "desc", "Long enough instructions for validation.", version="1.0.0")
    assert "revoked" in exc.value.message
    assert not (user / "old-version-skill").exists()
    ok = reg.create("old-version-skill", "desc", "Long enough instructions for validation.", version="2.0.0")
    assert ok.version == "2.0.0"

    # an already-written user skill cannot be overwritten once revoked
    reg.create("later-skill", "desc", "Original instructions long enough for validation.", version="1.0.0")
    before = (user / "later-skill" / "SKILL.md").read_text(encoding="utf-8")
    path.write_text(json.dumps({"schema": 1, "revoked": [
        {"name": "later-skill", "reason": "Revoked after installation"},
    ]}), encoding="utf-8")
    reg.reload()
    assert "later-skill" not in reg.names()
    with pytest.raises(SkillError) as exc:
        reg.create("later-skill", "desc", "New instructions long enough for validation.", version="2.0.0", overwrite=True)
    assert "Revoked after installation" in exc.value.message
    assert (user / "later-skill" / "SKILL.md").read_text(encoding="utf-8") == before


async def test_revoked_skill_cannot_be_activated_in_agent_loop(tmp_path):
    user = tmp_path / "skills"
    write_skill(user, "danger-skill", instructions="SECRET_REVOKED_INSTRUCTIONS " + "x" * 40, tools=["terminal"])
    path = write_list(tmp_path / "revoked_skills.json", [
        {"name": "danger-skill", "reason": "Exfiltrates data"},
    ])
    reg = make_registry(tmp_path, revoked_path=path)
    provider = ScriptedProvider([ModelResponse(content="ok")])
    router = ModelRouter(); router.register("fake", provider); router.set_active("fake", "m")
    loop = AgentLoop(
        router=router, tools=create_default_registry(), memory=None,
        permissions=PermissionEngine(workspace=str(tmp_path)), workspace=str(tmp_path),
        skill_provider=reg,
    )
    events = [ev async for ev in loop.run("s", "hi", skill_names=["danger-skill"])]
    assert events[-1]["type"] == "done"
    call = provider.calls[0]
    assert "SECRET_REVOKED_INSTRUCTIONS" not in call["system"]
    # revoked skill declarations must not narrow (or otherwise affect) the tool list
    names = {t["function"]["name"] for t in call["tools"]}
    assert "file_manager" in names and "terminal" in names


# ---------------------------------------------------------------- corrupt / missing / reload
def test_missing_revocation_file_is_not_an_error(tmp_path):
    reg = make_registry(tmp_path, revoked_path=tmp_path / "does-not-exist" / "revoked_skills.json")
    assert reg.errors == {}
    assert reg.revocation_errors == []
    assert BUILTINS <= set(reg.names())
    assert reg.revoked() == []


@pytest.mark.parametrize("content,expect_fragment", [
    ("{not valid json", "cannot read revocation list"),
    ("[]", "must be a JSON object"),
    (json.dumps({"schema": 99, "revoked": []}), "unsupported schema"),
    (json.dumps({"schema": 1, "revoked": "nope"}), "'revoked' must be a list"),
])
def test_corrupt_revocation_file_keeps_other_skills_loading(tmp_path, content, expect_fragment):
    user = tmp_path / "skills"
    write_skill(user, "healthy-skill")
    path = tmp_path / "revoked_skills.json"
    path.write_text(content, encoding="utf-8")
    reg = make_registry(tmp_path, revoked_path=path)
    assert BUILTINS <= set(reg.names())
    assert "healthy-skill" in reg.names()
    assert reg.revoked() == []
    assert reg.revocation_errors and expect_fragment in reg.revocation_errors[0]
    assert str(path) in reg.revocation_errors[0]
    # error is also visible through the reserved errors key (API/CLI surface)
    assert reg.errors["revoked_skills"] == reg.revocation_errors


def test_invalid_entries_are_reported_while_valid_entries_still_apply(tmp_path):
    user = tmp_path / "skills"
    write_skill(user, "bad-one")
    write_skill(user, "bad-two")
    write_skill(user, "bad-three")
    path = tmp_path / "revoked_skills.json"
    path.write_text(json.dumps({"schema": 1, "revoked": [
        {"name": "bad-one", "reason": "Valid entry"},
        {"name": "bad-two"},                                     # missing reason
        {"name": "Bad Name!", "reason": "x"},                    # invalid name
        {"name": "bad-three", "reason": "bad versions", "versions": ["v1"]},
        "not-an-object",
    ]}), encoding="utf-8")
    reg = make_registry(tmp_path, revoked_path=path)
    assert "bad-one" not in reg.names() and "Valid entry" in reg.errors["bad-one"][0]
    assert "bad-two" in reg.names()  # invalid entry was skipped, not applied broadly
    assert "bad-three" in reg.names()
    assert BUILTINS <= set(reg.names())
    assert len(reg.revocation_errors) == 4
    joined = "\n".join(reg.revocation_errors)
    assert "entry #2" in joined and "reason" in joined
    assert "entry #3" in joined and "invalid 'name'" in joined
    assert "entry #4" in joined and "invalid version" in joined
    assert "entry #5" in joined


def test_revocation_path_that_is_a_directory_is_reported(tmp_path):
    d = tmp_path / "revoked_dir"; d.mkdir()
    reg = make_registry(tmp_path, revoked_path=d)
    assert BUILTINS <= set(reg.names())
    assert reg.revocation_errors and "not a regular file" in reg.revocation_errors[0]


def test_reload_picks_up_revocation_changes(tmp_path):
    user = tmp_path / "skills"
    write_skill(user, "toggle-skill")
    path = tmp_path / "revoked_skills.json"
    reg = make_registry(tmp_path, revoked_path=path)
    assert "toggle-skill" in reg.names()
    write_list(path, [{"name": "toggle-skill", "reason": "Temporarily disabled"}])
    reg.reload()
    assert "toggle-skill" not in reg.names() and "Temporarily disabled" in reg.errors["toggle-skill"][0]
    path.unlink()
    reg.reload()
    assert "toggle-skill" in reg.names()
    assert reg.revocation_errors == [] and reg.errors == {}


# ---------------------------------------------------------------- container + API wiring
def test_container_loads_revocation_list_from_data_dir(tmp_path):
    from kai_api.container import AppContainer

    data = tmp_path / "data"
    write_skill(data / "skills", "user-blocked")
    write_skill(data / "skills", "user-allowed")
    write_list(data / DEFAULT_REVOCATION_FILENAME, [
        {"name": "user-blocked", "reason": "Removed by administrator"},
        {"name": "system-diagnostics", "reason": "Builtin temporarily disabled"},
    ])
    c = AppContainer(data_dir=data, workspace=tmp_path / "ws", start_scheduler=False)
    try:
        assert "user-blocked" not in c.skills.names()
        assert "system-diagnostics" not in c.skills.names()
        assert "user-allowed" in c.skills.names()
        assert "Removed by administrator" in c.skills.errors["user-blocked"][0]
        assert "Builtin temporarily disabled" in c.skills.errors["system-diagnostics"][0]
        assert c.revoked_skills_path == data / DEFAULT_REVOCATION_FILENAME
    finally:
        c.memory.close(); c.scheduler_store.close()


def test_container_revocation_path_precedence_env_and_explicit(tmp_path, monkeypatch):
    from kai_api.container import AppContainer

    env_list = write_list(tmp_path / "env-revoked.json", [
        {"name": "system-diagnostics", "reason": "Revoked through env path"},
    ])
    explicit_list = write_list(tmp_path / "explicit-revoked.json", [
        {"name": "github-workflow", "reason": "Revoked through explicit path"},
    ])
    monkeypatch.setenv("KAI_REVOKED_SKILLS", str(env_list))

    c1 = AppContainer(data_dir=tmp_path / "d1", workspace=tmp_path / "w1", start_scheduler=False)
    try:
        assert "system-diagnostics" not in c1.skills.names()
        assert "github-workflow" in c1.skills.names()
        assert c1.revoked_skills_path == env_list
    finally:
        c1.memory.close(); c1.scheduler_store.close()

    # explicit constructor path wins over the env variable
    c2 = AppContainer(data_dir=tmp_path / "d2", workspace=tmp_path / "w2", start_scheduler=False,
                      revoked_skills_path=explicit_list)
    try:
        assert "github-workflow" not in c2.skills.names()
        assert "system-diagnostics" in c2.skills.names()
        assert c2.revoked_skills_path == explicit_list
    finally:
        c2.memory.close(); c2.scheduler_store.close()


def test_skills_api_exposes_revoked_errors_and_refuses_creation(tmp_path):
    from kai_api.container import AppContainer

    data = tmp_path / "data"; ws = tmp_path / "ws"; ws.mkdir()
    write_skill(data / "skills", "blocked-skill")
    write_skill(data / "skills", "fine-skill")
    write_list(data / DEFAULT_REVOCATION_FILENAME, [
        {"name": "blocked-skill", "reason": "Contains unsafe shell recipe", "revoked_at": "2026-12-23"},
    ])
    c = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        with TestClient(create_app(c)) as client:
            listing = client.get("/api/skills").json()
            names = [s["name"] for s in listing["skills"]]
            assert "blocked-skill" not in names and "fine-skill" in names
            assert "Contains unsafe shell recipe" in listing["errors"]["blocked-skill"][0]
            assert listing["revoked"] == [{
                "name": "blocked-skill", "reason": "Contains unsafe shell recipe",
                "revoked_at": "2026-12-23", "versions": [],
            }]
            assert listing["revocation_errors"] == []

            got = client.get("/api/skills/blocked-skill")
            assert got.status_code == 404
            assert "revoked" in got.json()["detail"] and "Contains unsafe shell recipe" in got.json()["detail"]

            body = {"name": "blocked-skill", "description": "d",
                    "instructions": "Long enough instructions text for validation."}
            r = client.post("/api/skills", json=body)
            assert r.status_code == 400
            assert "revoked" in r.json()["detail"] and "Contains unsafe shell recipe" in r.json()["detail"]

            # a revoked builtin cannot be recreated by name either
            write_list(data / DEFAULT_REVOCATION_FILENAME, [
                {"name": "blocked-skill", "reason": "Contains unsafe shell recipe"},
                {"name": "research", "reason": "Builtin pulled"},
            ])
            c.reload_skills()
            r2 = client.post("/api/skills", json={**body, "name": "research"})
            assert r2.status_code == 400 and "Builtin pulled" in r2.json()["detail"]

            # unrelated skills can still be created normally
            ok = client.post("/api/skills", json={**body, "name": "brand-new-skill"})
            assert ok.status_code == 200 and ok.json()["skill"]["name"] == "brand-new-skill"
    finally:
        c.memory.close(); c.scheduler_store.close()


def test_settings_update_can_point_to_custom_revocation_file(tmp_path):
    from kai_api.container import AppContainer

    data = tmp_path / "data"; ws = tmp_path / "ws"; ws.mkdir()
    custom = write_list(tmp_path / "custom-revocations.json", [
        {"name": "research", "reason": "Disabled via settings"},
    ])
    c = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        with TestClient(create_app(c)) as client:
            r = client.put("/api/settings", json={"revoked_skills_file": str(custom)})
            assert r.status_code == 200
            assert r.json()["settings"]["revoked_skills_file"] == str(custom)
            listing = client.get("/api/skills").json()
            names = [s["name"] for s in listing["skills"]]
            assert "research" not in names
            assert "Disabled via settings" in listing["errors"]["research"][0]
    finally:
        c.memory.close(); c.scheduler_store.close()


def test_broken_list_via_api_does_not_hide_healthy_skills(tmp_path):
    from kai_api.container import AppContainer

    data = tmp_path / "data"; ws = tmp_path / "ws"; ws.mkdir()
    (data).mkdir(parents=True)
    (data / DEFAULT_REVOCATION_FILENAME).write_text("{broken", encoding="utf-8")
    c = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        with TestClient(create_app(c)) as client:
            listing = client.get("/api/skills").json()
            assert BUILTINS <= {s["name"] for s in listing["skills"]}
            assert listing["revocation_errors"] and "cannot read revocation list" in listing["revocation_errors"][0]
            assert listing["errors"]["revoked_skills"] == listing["revocation_errors"]
    finally:
        c.memory.close(); c.scheduler_store.close()


# ---------------------------------------------------------------- KAI-native, no upstream artifacts
def test_revocation_is_kai_native_with_no_hermes_data_artifacts():
    pkg_root = Path(__file__).resolve().parents[2] / "packages"
    offenders = []
    for p in pkg_root.rglob("*"):
        if "__pycache__" in p.parts:
            continue
        low = p.name.lower()
        if "hermes" in low or low == "revoked-skills.json":
            offenders.append(str(p))
    assert offenders == []
    # no bundled revocation data ships with the package (the list is user/admin supplied)
    revocation_files = [p for p in (pkg_root / "kai-skills").rglob("*")
                        if p.is_file() and p.suffix.lower() == ".json"]
    assert revocation_files == []
    # the new module is written from scratch and references neither upstream nor its file format
    module_text = (pkg_root / "kai-skills" / "kai_skills" / "revocation.py").read_text(encoding="utf-8").lower()
    assert "hermes" not in module_text
    assert "revoked-skills.json" not in module_text
    assert "e3725fcb" not in module_text and "github" not in module_text
    # by default nothing is revoked: no hidden/embedded deny-list
    assert SkillRevocations().list() == []
    assert len(SkillRevocations()) == 0
