"""Persona composition and bot-scoped skill indexing for KAI bots."""
from __future__ import annotations

from typing import Any

from kai_core.prompt import build_system_prompt
from kai_skills.index import (
    DEFAULT_INDEX_TOKEN_BUDGET,
    build_index_entries,
    build_skill_index,
    estimate_index_tokens,
)

from .profile import BotProfile


def _base_skills(base: Any) -> list[Any]:
    if base is None:
        return []
    all_fn = getattr(base, "all", None)
    if callable(all_fn):
        try:
            return list(all_fn())
        except Exception:
            return []
    names_fn = getattr(base, "names", None)
    get_fn = getattr(base, "get", None)
    if callable(names_fn) and callable(get_fn):
        out = []
        for name in names_fn():
            try:
                skill = get_fn(name)
            except Exception:
                skill = None
            if skill is not None:
                out.append(skill)
        return out
    return []


class BotSkillView:
    """A read-only view over the global skills registry restricted to one bot.

    Agent routing, prompt indexing and the read-only ``skills_list`` /
    ``skill_view`` tools all receive this view so a bot can never discover,
    route to or read another bot's skills. Disabled/revoked/untrusted skills
    are excluded dynamically.
    """

    def __init__(self, base: Any, profile: BotProfile) -> None:
        self.base = base
        self.profile = profile

    def _active_base_map(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for skill in _base_skills(self.base):
            name = str(getattr(skill, "name", "") or "")
            if not name:
                continue
            if not bool(getattr(skill, "source_trusted", True)):
                continue
            # Registry.all() already excludes disabled/revoked; double-check
            # providers that expose status methods directly.
            for method_name in ("is_disabled", "is_revoked"):
                fn = getattr(self.base, method_name, None)
                if callable(fn):
                    try:
                        if fn(name):
                            name = ""
                            break
                    except Exception:
                        pass
            if name:
                out[name] = skill
        return out

    def _effective_map(self) -> dict[str, Any]:
        active = self._active_base_map()
        profile = self.profile
        if profile.skill_names:
            allowed = [n for n in profile.skill_names if n in active]
        elif profile.is_default:
            allowed = sorted(active)
        else:
            allowed = []
        blocked = set(profile.disabled_skills or [])
        result: dict[str, Any] = {}
        for name in allowed:
            if name in blocked:
                continue
            skill = active.get(name)
            if skill is not None:
                result[name] = skill
        return result

    def all(self) -> list[Any]:
        data = self._effective_map()
        return [data[n] for n in sorted(data)]

    def names(self) -> list[str]:
        return sorted(self._effective_map())

    def get(self, name: str) -> Any | None:
        return self._effective_map().get(str(name))

    def get_any(self, name: str) -> Any | None:
        return self.get(name)

    def _in_scope(self, name: str) -> bool:
        """Whether a skill name belongs to this bot's declarations at all."""
        key = str(name)
        if self.profile.skill_names:
            return key in self.profile.skill_names
        return bool(self.profile.is_default)

    def is_disabled(self, name: str) -> bool:
        # A skill outside this bot's scope is not "disabled"; it is simply not
        # available to this bot (tools report it as not found).
        if not self._in_scope(name):
            return False
        fn = getattr(self.base, "is_disabled", None)
        return bool(fn(name)) if callable(fn) else False

    def is_revoked(self, name: str) -> bool:
        if not self._in_scope(name):
            return False
        fn = getattr(self.base, "is_revoked", None)
        return bool(fn(name)) if callable(fn) else False

    def revocation_reason(self, name: str) -> str:
        if not self._in_scope(name):
            return ""
        fn = getattr(self.base, "revocation_reason", None)
        return str(fn(name) or "") if callable(fn) else ""

    def files(self, name: str) -> list[dict[str, Any]]:
        skill = self.get(name)
        if skill is None:
            return []
        files = getattr(skill, "files", None)
        if isinstance(files, list):
            return list(files)
        return []

    def index_entries(self) -> list[dict[str, Any]]:
        return build_index_entries(self.all())

    def index_text(self, *, max_tokens: int = DEFAULT_INDEX_TOKEN_BUDGET) -> str:
        skills = self.all()
        if not skills:
            return ""
        return build_skill_index(skills, max_tokens=max_tokens)

    def build_index(self, *, max_tokens: int = DEFAULT_INDEX_TOKEN_BUDGET) -> str:
        return self.index_text(max_tokens=max_tokens)

    def index_tokens(self, *, max_tokens: int = DEFAULT_INDEX_TOKEN_BUDGET) -> int:
        return estimate_index_tokens(self.index_text(max_tokens=max_tokens))

    def list(self, *, include_disabled: bool = False) -> list[dict[str, Any]]:  # noqa: ARG002
        out = []
        for skill in self.all():
            data = skill.summary() if hasattr(skill, "summary") else dict(getattr(skill, "__dict__", {}))
            data.update({"enabled": True, "disabled": False, "revoked": False, "revocation_reason": ""})
            out.append(data)
        return out


def bot_skill_provider(profile: BotProfile, base: Any) -> BotSkillView:
    return BotSkillView(base, profile)


def language_instruction(profile: BotProfile) -> str:
    if profile.language == "en":
        return "## Bot language\nReply in English (en) unless the user explicitly asks for another language."
    return "## لغة البوت\nأجب بالعربية (ar) ما لم يطلب المستخدم صراحةً لغة أخرى."


def build_persona_prompt(profile: BotProfile) -> str:
    """Return the extra system instruction block for a bot profile."""
    blocks: list[str] = []
    if profile.persona:
        blocks.append(
            f"## Bot persona — {profile.name}\n{profile.persona}\n"
            "Keep KAI's safety rules above; this persona only adjusts focus, style and workflow."
        )
    blocks.append(language_instruction(profile))
    return "\n\n".join(blocks)


def build_bot_system_prompt(profile: BotProfile, base_skills: Any, *, workspace: str,
                            tools: list[str] | None = None, extra: str = "") -> str:
    """Compose KAI identity + persona + language + this bot's skills index only."""
    view = bot_skill_provider(profile, base_skills)
    index_text = view.index_text()
    persona_extra = build_persona_prompt(profile)
    if extra:
        persona_extra = extra + "\n\n" + persona_extra
    return build_system_prompt(
        workspace=workspace,
        tools=list(tools or []),
        skills_index=index_text,
        extra=persona_extra,
    )


# Friendly aliases used by callers/tests.
compose_persona = build_persona_prompt
build_persona = build_persona_prompt
persona_prompt = build_persona_prompt

__all__ = [
    "BotSkillView",
    "bot_skill_provider",
    "language_instruction",
    "build_persona_prompt",
    "build_bot_system_prompt",
    "compose_persona",
    "build_persona",
    "persona_prompt",
]
