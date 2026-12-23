"""Bot profile validation, templates and service-level registry checks."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from kai_bots import (
    APPROVAL_POLICIES,
    LANGUAGES,
    MAX_PERSONA_CHARS,
    SLUG_RE,
    TEMPLATES,
    BotConflictError,
    BotProfile,
    BotValidationError,
    default_bot_profile,
    get_template,
    list_templates,
    validate_bot_id,
    validate_slug,
    validate_workspace_subdir,
)
from kai_bots.templates import template_ids


def valid_profile(**overrides):
    data = dict(
        id="bot-test", slug="test-bot", name="بوت اختبار", title="عنوان",
        description="وصف مختصر", avatar="", persona="شخصية أصلية للاختبار.",
        provider=None, model=None, skill_names=["daily-digest"], disabled_skills=[],
        allowed_tools=["file_manager"], workspace_subdir="projects/demo",
        language="ar", approval_policy="inherit", channels=["telegram"],
    )
    data.update(overrides)
    return BotProfile(**data)


def write_user_skill(root: Path, name: str, *, source: str | None = None):
    folder = root / "tests" / name
    folder.mkdir(parents=True, exist_ok=True)
    meta = {
        "name": name, "version": "1.0.0", "description": "مهارة اختبار",
        "tools": ["file_manager"], "category": "tests", "tags": ["اختبار"],
        "triggers": ["كلمة إطلاق اختبار"],
    }
    if source:
        meta["source"] = source
    text = "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip() + "\n---\n\n"
    text += "# Test\n\nتعليمات كافية لاجتياز التحقق من الطول.\n"
    (folder / "SKILL.md").write_text(text, encoding="utf-8")


# ---------------------------------------------------------------- profile fields
def test_profile_fields_defaults_and_serialization():
    p = valid_profile()
    n = p.normalize()
    data = n.to_dict()
    for key in ("id", "slug", "name", "title", "description", "avatar", "persona", "provider",
                "model", "skill_names", "disabled_skills", "allowed_tools", "workspace_subdir",
                "language", "approval_policy", "channels", "is_default", "created_at", "updated_at"):
        assert key in data
    assert data["skill_names"] == ["daily-digest"] and data["channels"] == ["telegram"]
    assert data["workspace_subdir"] == "projects/demo"
    assert data["is_default"] is False
    blank = BotProfile(slug="blank-bot", name="Blank").normalize()
    assert blank.language == "ar" and blank.approval_policy == "inherit"
    assert blank.skill_names == [] and blank.allowed_tools is None
    assert blank.channels == []
    assert LANGUAGES == ("ar", "en") and APPROVAL_POLICIES == ("always_ask", "inherit")


@pytest.mark.parametrize("slug", ["a", "bot1", "my-bot_2.0", "a" * 64])
def test_slug_accepts_valid_values(slug):
    assert validate_slug(slug) == slug
    assert SLUG_RE.fullmatch(slug)


@pytest.mark.parametrize("slug", ["", "Bad", "bad slug", "-bad", ".bad", "_bad", "a" * 65, "bad/xx", "bad\\xx"])
def test_slug_rejects_invalid_values(slug):
    with pytest.raises(BotValidationError):
        validate_slug(slug)
    with pytest.raises(BotValidationError):
        valid_profile(slug=slug).normalize()


def test_name_persona_lengths_and_enums():
    p = valid_profile(persona="أ" * MAX_PERSONA_CHARS).normalize()
    assert len(p.persona) == 8000
    with pytest.raises(BotValidationError, match="8000"):
        valid_profile(persona="أ" * (MAX_PERSONA_CHARS + 1)).normalize()
    with pytest.raises(BotValidationError):
        valid_profile(name="").normalize()
    with pytest.raises(BotValidationError):
        valid_profile(language="fr").normalize()
    with pytest.raises(BotValidationError):
        valid_profile(approval_policy="never").normalize()
    with pytest.raises(BotValidationError):
        valid_profile(channels=["Bad Channel!"]).normalize()
    with pytest.raises(BotValidationError):
        valid_profile(skill_names="daily-digest").normalize()
    with pytest.raises(BotValidationError):
        valid_profile(allowed_tools="file_manager").normalize()
    with pytest.raises(BotValidationError):
        valid_profile(provider="x" * 81).normalize()
    with pytest.raises(BotValidationError):
        valid_profile(model="x" * 201).normalize()
    with pytest.raises(BotValidationError):
        validate_bot_id("bad id")


@pytest.mark.parametrize("value,expected", [
    (None, None), ("", None), ("  ", None), ("projects/demo", "projects/demo"),
    ("work\\sub", "work/sub"), ("a/b-c_1.2", "a/b-c_1.2"),
])
def test_workspace_subdir_valid(value, expected):
    assert validate_workspace_subdir(value) == expected


@pytest.mark.parametrize("value", [
    "../escape", "a/../../b", "/etc/passwd", "\\Windows\\win.ini", "C:\\temp", "c:temp",
    "a//b", "a/./b", ".", "..", "a/", "a\\..\\b", "bad|name", "bad?name", "x\x00y", "a" * 201,
])
def test_workspace_subdir_rejects_unsafe(value):
    with pytest.raises(BotValidationError):
        validate_workspace_subdir(value)
    with pytest.raises(BotValidationError):
        valid_profile(workspace_subdir=value).normalize()


# ---------------------------------------------------------------- templates
def test_six_original_templates_and_skill_mapping():
    assert template_ids() == [
        "mail-assistant", "code-reviewer", "source-researcher",
        "file-manager", "report-editor", "support-agent",
    ]
    expected = {
        "mail-assistant": "mail-sorter",
        "code-reviewer": "code-review",
        "source-researcher": "research-brief",
        "file-manager": "file-tidy",
        "report-editor": "report-builder",
        "support-agent": "support-reply",
    }
    templates = list_templates()
    assert len(templates) == 6
    joined = ""
    for tpl in templates:
        assert tpl["skill_names"] == [expected[tpl["id"]]]
        assert tpl["language"] == "ar" and tpl["approval_policy"] in APPROVAL_POLICIES
        assert tpl["name"] and tpl["title"] and tpl["description"]
        assert len(tpl["persona"]) >= 100
        assert any("\u0600" <= ch <= "\u06FF" for ch in tpl["persona"])
        joined += tpl["persona"] + tpl["name"] + tpl["title"]
    # Original KAI wording: no copied upstream markers.
    for forbidden in ("omh-", "ulw-", "Kami", "oh-my-hermes", "Hermes", "omher"):
        assert forbidden.lower() not in joined.lower()
    assert get_template("MAIL-ASSISTANT").id == "mail-assistant"
    with pytest.raises(Exception):
        get_template("nope")


# ---------------------------------------------------------------- service validation
def test_default_bot_is_created_and_cannot_be_deleted(container):
    default = container.bots.resolve_bot(None)
    assert default.id == "default" and default.slug == "default" and default.is_default
    assert default.language == "ar" and default.approval_policy == "inherit"
    assert default.workspace_subdir is None
    assert container.bots.store.get_default_bot().id == "default"
    bots = container.bots.list_bots()
    assert len(bots) == 1 and bots[0].is_default
    with pytest.raises(BotValidationError, match="default"):
        container.bots.delete_bot("default")
    with pytest.raises(BotValidationError, match="slug"):
        container.bots.update_bot("default", {"slug": "other"})


def test_service_rejects_unknown_disabled_revoked_and_untrusted_skills(container):
    with pytest.raises(BotValidationError, match="not found"):
        container.bots.create_bot({"slug": "missing-skill-bot", "name": "x", "skill_names": ["no-such-skill"]})

    container.skills.disable("daily-digest")
    with pytest.raises(BotValidationError, match="disabled"):
        container.bots.create_bot({"slug": "disabled-bot", "name": "x", "skill_names": ["daily-digest"]})
    container.skills.enable("daily-digest")

    user = container.data_dir / "skills"
    write_user_skill(user, "revoked-bot-skill")
    revoked_path = container.revoked_skills_path
    revoked_path.write_text(json.dumps({"schema": 1, "revoked": [
        {"name": "revoked-bot-skill", "reason": "سحب اختبار"},
    ]}), encoding="utf-8")
    container.reload_skills()
    with pytest.raises(BotValidationError, match="revoked"):
        container.bots.create_bot({"slug": "revoked-bot", "name": "x", "skill_names": ["revoked-bot-skill"]})

    write_user_skill(user, "untrusted-bot-skill", source="clawhub")
    container.reload_skills()
    assert container.skills.get("untrusted-bot-skill") is not None
    with pytest.raises(BotValidationError, match="untrusted"):
        container.bots.create_bot({"slug": "untrusted-bot", "name": "x", "skill_names": ["untrusted-bot-skill"]})
    # disabled_skills are validated with the same rules
    with pytest.raises(BotValidationError, match="not found"):
        container.bots.create_bot({"slug": "bad-disabled", "name": "x", "disabled_skills": ["ghost-skill"]})


def test_service_rejects_unknown_provider_model_and_tools_and_duplicate_slug(container):
    with pytest.raises(BotValidationError, match="provider"):
        container.bots.create_bot({"slug": "bad-provider", "name": "x", "provider": "ghost", "model": "m"})
    with pytest.raises(BotValidationError, match="model"):
        container.bots.create_bot({"slug": "bad-model", "name": "x", "provider": "fake", "model": "no-such-model"})
    with pytest.raises(BotValidationError, match="model"):
        container.bots.create_bot({"slug": "bad-model-2", "name": "x", "model": "no-such-model"})
    with pytest.raises(BotValidationError, match="unknown tools"):
        container.bots.create_bot({"slug": "bad-tool", "name": "x", "allowed_tools": ["file_manager", "not_a_tool"]})

    bot = container.bots.create_bot({
        "slug": "good-bot", "name": "جيد", "provider": "fake", "model": "fake-1",
        "skill_names": ["daily-digest"],
    })
    assert bot.provider == "fake" and bot.model == "fake-1"
    with pytest.raises(BotConflictError, match="slug"):
        container.bots.create_bot({"slug": "good-bot", "name": "مكرر"})
    with pytest.raises(BotValidationError, match="slug"):
        container.bots.create_bot({"slug": "Bad Slug", "name": "x"})

    # default profile builder is sane
    d = default_bot_profile().normalize()
    assert d.is_default and d.slug == "default" and d.workspace_subdir is None
