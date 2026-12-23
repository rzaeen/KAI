"""Bot profile model and field validation for KAI."""
from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from .errors import BotValidationError

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
BOT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
CHANNEL_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")

MAX_PERSONA_CHARS = 8000
MAX_NAME_CHARS = 80
MAX_TITLE_CHARS = 160
MAX_DESCRIPTION_CHARS = 2000
MAX_AVATAR_CHARS = 500
MAX_WORKSPACE_SUBDIR_CHARS = 200
LANGUAGES = ("ar", "en")
APPROVAL_POLICIES = ("always_ask", "inherit")
DEFAULT_BOT_ID = "default"
DEFAULT_BOT_SLUG = "default"


def validate_slug(value: Any) -> str:
    slug = str(value or "").strip()
    if not SLUG_RE.fullmatch(slug):
        raise BotValidationError(
            "slug must be 1-64 chars: lowercase letters, digits, dot, underscore or hyphen, starting with a letter/digit"
        )
    return slug


def validate_bot_id(value: Any) -> str:
    bid = str(value or "").strip()
    if not BOT_ID_RE.fullmatch(bid):
        raise BotValidationError("bot id contains invalid characters")
    return bid


def validate_workspace_subdir(value: Any) -> str | None:
    """Validate the optional per-bot workspace subfolder.

    Only relative forward-slash paths made of safe plain segments are allowed.
    Absolute paths, drive letters, ``..``, empty segments, hidden control
    characters and NUL bytes are refused. Runtime containment is checked again
    against ``<workspace>/bots/<slug>`` when the folder is opened.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        raise BotValidationError("workspace_subdir must be a string or null")
    raw = value.strip()
    if not raw:
        return None
    if len(raw) > MAX_WORKSPACE_SUBDIR_CHARS:
        raise BotValidationError("workspace_subdir is too long")
    if "\x00" in raw or any(ord(ch) < 32 for ch in raw):
        raise BotValidationError("workspace_subdir contains invalid characters")
    if raw.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", raw):
        raise BotValidationError("workspace_subdir must be a relative path")
    norm = raw.replace("\\", "/")
    if ":" in norm:
        raise BotValidationError("workspace_subdir must be a relative path")
    parts = norm.split("/")
    for part in parts:
        if not part or part in (".", ".."):
            raise BotValidationError("workspace_subdir must stay inside the bot workspace")
        if part != part.strip() or part.endswith("."):
            raise BotValidationError("workspace_subdir contains an unsafe path segment")
        if any(ch in '<>"|?*' for ch in part):
            raise BotValidationError("workspace_subdir contains an unsafe path segment")
    return "/".join(parts)


def _str_list(value: Any, field_name: str, *, max_items: int = 64, item_max: int = 80) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        raise BotValidationError(f"{field_name} must be a list of strings")
    out: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise BotValidationError(f"{field_name} must be a list of strings")
        text = item.strip()
        if not text or len(text) > item_max:
            raise BotValidationError(f"{field_name} entries must be non-empty strings (max {item_max} chars)")
        if text not in out:
            out.append(text)
    if len(out) > max_items:
        raise BotValidationError(f"{field_name} has too many items (max {max_items})")
    return out


@dataclass
class BotProfile:
    """A KAI bot profile. Defaults make partial construction from templates easy."""

    id: str = ""
    slug: str = ""
    name: str = ""
    title: str = ""
    description: str = ""
    avatar: str = ""
    persona: str = ""
    provider: str | None = None
    model: str | None = None
    skill_names: list[str] = field(default_factory=list)
    disabled_skills: list[str] = field(default_factory=list)
    allowed_tools: list[str] | None = None
    workspace_subdir: str | None = None
    language: str = "ar"
    approval_policy: str = "inherit"
    channels: list[str] = field(default_factory=list)
    is_default: bool = False
    created_at: float = 0.0
    updated_at: float = 0.0

    def normalize(self) -> "BotProfile":
        """Return a validated, normalised copy of the profile fields.

        Registry/provider/tool checks are performed by BotService because they
        need the live container; this method validates types, lengths and enum
        values and normalises list/path fields.
        """
        bid = validate_bot_id(self.id) if self.id else ""
        slug = validate_slug(self.slug)
        name = str(self.name or "").strip()
        if not name or len(name) > MAX_NAME_CHARS:
            raise BotValidationError(f"name is required (max {MAX_NAME_CHARS} chars)")
        title = str(self.title or "").strip()
        if len(title) > MAX_TITLE_CHARS:
            raise BotValidationError(f"title is too long (max {MAX_TITLE_CHARS} chars)")
        description = str(self.description or "").strip()
        if len(description) > MAX_DESCRIPTION_CHARS:
            raise BotValidationError(f"description is too long (max {MAX_DESCRIPTION_CHARS} chars)")
        avatar = str(self.avatar or "").strip()
        if len(avatar) > MAX_AVATAR_CHARS:
            raise BotValidationError(f"avatar is too long (max {MAX_AVATAR_CHARS} chars)")
        if not isinstance(self.persona, str):
            raise BotValidationError("persona must be a string")
        persona = self.persona.strip()
        if len(persona) > MAX_PERSONA_CHARS:
            raise BotValidationError(f"persona must be at most {MAX_PERSONA_CHARS} characters")
        provider = None if self.provider in (None, "") else str(self.provider).strip()
        model = None if self.model in (None, "") else str(self.model).strip()
        if provider is not None and (not provider or len(provider) > 80 or any(ord(c) < 32 for c in provider)):
            raise BotValidationError("invalid provider name")
        if model is not None and (not model or len(model) > 200 or any(ord(c) < 32 for c in model)):
            raise BotValidationError("invalid model name")
        skill_names = _str_list(self.skill_names, "skill_names", max_items=64, item_max=60)
        disabled_skills = _str_list(self.disabled_skills, "disabled_skills", max_items=64, item_max=60)
        if self.allowed_tools is None:
            allowed_tools = None
        else:
            allowed_tools = _str_list(self.allowed_tools, "allowed_tools", max_items=64, item_max=80)
        workspace_subdir = validate_workspace_subdir(self.workspace_subdir)
        language = str(self.language or "").strip().lower()
        if language not in LANGUAGES:
            raise BotValidationError("language must be 'ar' or 'en'")
        approval_policy = str(self.approval_policy or "").strip().lower()
        if approval_policy not in APPROVAL_POLICIES:
            raise BotValidationError("approval_policy must be 'always_ask' or 'inherit'")
        channels = _str_list(self.channels, "channels", max_items=16, item_max=32)
        for ch in channels:
            if not CHANNEL_RE.fullmatch(ch.lower()):
                raise BotValidationError(f"invalid channel id '{ch}'")
        channels = [c.lower() for c in channels]
        return BotProfile(
            id=bid,
            slug=slug,
            name=name,
            title=title,
            description=description,
            avatar=avatar,
            persona=persona,
            provider=provider,
            model=model,
            skill_names=skill_names,
            disabled_skills=disabled_skills,
            allowed_tools=allowed_tools,
            workspace_subdir=workspace_subdir,
            language=language,
            approval_policy=approval_policy,
            channels=channels,
            is_default=bool(self.is_default),
            created_at=float(self.created_at or 0.0),
            updated_at=float(self.updated_at or 0.0),
        )

    def validate(self) -> "BotProfile":
        try:
            return self.normalize()
        except BotValidationError:
            raise
        except Exception as exc:
            raise BotValidationError(f"invalid bot profile: {type(exc).__name__}") from None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["is_default"] = bool(self.is_default)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BotProfile":
        allowed = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in (data or {}).items() if k in allowed})

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.id, "slug": self.slug, "name": self.name, "title": self.title,
            "description": self.description, "avatar": self.avatar,
            "provider": self.provider, "model": self.model,
            "skill_names": list(self.skill_names), "disabled_skills": list(self.disabled_skills),
            "allowed_tools": None if self.allowed_tools is None else list(self.allowed_tools),
            "workspace_subdir": self.workspace_subdir, "language": self.language,
            "approval_policy": self.approval_policy, "channels": list(self.channels),
            "is_default": bool(self.is_default), "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


def default_bot_profile(*, language: str = "ar", id: str = DEFAULT_BOT_ID,
                        slug: str = DEFAULT_BOT_SLUG) -> BotProfile:
    now = time.time()
    return BotProfile(
        id=id, slug=slug, name="KAI", title="المساعد الافتراضي",
        description="البوت الافتراضي المتوافق مع محادثات KAI الحالية.",
        persona="", provider=None, model=None, skill_names=[], disabled_skills=[],
        allowed_tools=None, workspace_subdir=None, language=language if language in LANGUAGES else "ar",
        approval_policy="inherit", channels=[], is_default=True,
        created_at=now, updated_at=now,
    )


def validate_profile(profile: BotProfile) -> BotProfile:
    return profile.validate()
