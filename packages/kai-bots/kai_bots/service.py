"""Bot service: CRUD, validation, templates, sessions, resolution and workspaces."""
from __future__ import annotations

import re
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .errors import (
    BotAccessDenied,
    BotConflictError,
    BotError,
    BotNotFoundError,
    BotValidationError,
    BotWorkspaceError,
)
from .profile import (
    APPROVAL_POLICIES,
    DEFAULT_BOT_ID,
    LANGUAGES,
    BotProfile,
    default_bot_profile,
    validate_workspace_subdir,
)
from .resolver import BotResolver
from .store import BotStore
from .templates import get_template, list_templates

_CREATE_FIELDS = {
    "id", "slug", "name", "title", "description", "avatar", "persona", "provider",
    "model", "skill_names", "disabled_skills", "allowed_tools", "workspace_subdir",
    "language", "approval_policy", "channels",
}
_PATCH_FIELDS = _CREATE_FIELDS - {"id"}


def _slugify(text: str) -> str:
    value = re.sub(r"[^a-z0-9._-]+", "-", str(text or "").strip().lower()).strip("-._")
    value = re.sub(r"-{2,}", "-", value)
    if not value or not re.match(r"^[a-z0-9]", value):
        value = "bot"
    return value[:64]


def _unique_suffix(base: str, tries: set[str]) -> str:
    for _ in range(20):
        suffix = uuid.uuid4().hex[:4]
        candidate = f"{base[:58]}-{suffix}"
        if candidate not in tries:
            return candidate
    return f"bot-{uuid.uuid4().hex[:8]}"


class BotService:
    def __init__(self, container: Any, store: BotStore | None = None) -> None:
        self.container = container
        self.store = store or BotStore(self._db_path(container), ensure_default=False)
        self.resolver = BotResolver(self.store, default_id=DEFAULT_BOT_ID)
        self._ensure_default_bot()

    @staticmethod
    def _db_path(container: Any) -> str | Path:
        memory = getattr(container, "memory", None)
        db_path = getattr(memory, "db_path", None) if memory is not None else None
        if db_path:
            return db_path
        data_dir = getattr(container, "data_dir", None) or "."
        return Path(data_dir) / "kai.db"

    # ------------------------------------------------------------ default bot
    def _ensure_default_bot(self) -> BotProfile:
        existing = self.store.get_default_bot()
        if existing is not None:
            return existing
        settings = getattr(self.container, "settings", {}) or {}
        language = str(settings.get("language") or "ar").lower()
        if language not in LANGUAGES:
            language = "ar"
        profile = default_bot_profile(language=language)
        try:
            return self.store.ensure_default_bot(profile)
        except BotConflictError:
            existing = self.store.get_default_bot()
            if existing is not None:
                return existing
            raise

    def close(self) -> None:
        try:
            self.store.close()
        except Exception:
            pass

    # ------------------------------------------------------------ templates
    def templates(self) -> list[dict[str, Any]]:
        return list_templates()

    list_templates = templates
    get_templates = templates

    def get_template(self, template_id: str) -> dict[str, Any]:
        try:
            return get_template(template_id).to_dict()
        except BotNotFoundError:
            raise BotValidationError(f"bot template '{template_id}' not found") from None

    # ------------------------------------------------------------ validation
    def _known_models(self, provider_id: str) -> set[str]:
        models: set[str] = set()
        router = getattr(self.container, "router", None)
        providers = router.providers() if router is not None and hasattr(router, "providers") else {}
        prov = providers.get(provider_id)
        if prov is not None:
            for attr in ("default_models", "models"):
                value = getattr(prov, attr, None)
                if isinstance(value, dict):
                    models.update(str(k) for k in value.keys())
                elif isinstance(value, (list, tuple, set)):
                    models.update(str(x) for x in value if isinstance(x, str))
            if router is not None and getattr(router, "active_provider", None) == provider_id:
                active_model = getattr(router, "active_model", "")
                if active_model:
                    models.add(str(active_model))
        store = getattr(self.container, "provider_store", None)
        cfg = store.get(provider_id) if store is not None and hasattr(store, "get") else None
        if cfg is not None and getattr(cfg, "models", None):
            models.update(str(x) for x in cfg.models if isinstance(x, str))
        return models

    def _validate_profile(self, profile: BotProfile) -> BotProfile:
        p = profile.normalize()
        skills = getattr(self.container, "skills", None)
        for name in list(dict.fromkeys(p.skill_names + p.disabled_skills)):
            if skills is None:
                raise BotValidationError("skill registry is not available")
            skill = skills.get(name)
            if skill is None:
                reason = ""
                reason_fn = getattr(skills, "revocation_reason", None)
                if callable(reason_fn):
                    reason = str(reason_fn(name) or "")
                if reason:
                    raise BotValidationError(f"skill '{name}' is revoked: {reason}")
                if skills.is_disabled(name) or skills.get_any(name) is not None:
                    raise BotValidationError(f"skill '{name}' is disabled")
                raise BotValidationError(f"skill '{name}' not found")
            if not bool(getattr(skill, "source_trusted", True)):
                raise BotValidationError(f"skill '{name}' is from an untrusted source")

        tools = getattr(self.container, "tools", None)
        if p.allowed_tools is not None:
            known_tools = set(tools.names()) if tools is not None else set()
            unknown = [t for t in p.allowed_tools if t not in known_tools]
            if unknown:
                raise BotValidationError("unknown tools: " + ", ".join(unknown))

        router = getattr(self.container, "router", None)
        providers = router.providers() if router is not None and hasattr(router, "providers") else {}
        if p.provider is not None and p.provider not in providers:
            raise BotValidationError(f"provider '{p.provider}' not found")
        effective_provider = p.provider
        if effective_provider is None and p.model is not None and router is not None:
            active = getattr(router, "active_provider", None)
            effective_provider = active if active in providers else None
        if p.model is not None and effective_provider is not None:
            known_models = self._known_models(effective_provider)
            if known_models and p.model not in known_models:
                raise BotValidationError(f"model '{p.model}' not found for provider '{effective_provider}'")
        return p

    def validate_bot(self, profile: BotProfile) -> BotProfile:
        return self._validate_profile(profile)

    # ------------------------------------------------------------ CRUD
    def list_bots(self) -> list[BotProfile]:
        return self.store.list_bots()

    def get_bot(self, identifier: str | None) -> BotProfile:
        if identifier is None:
            raise BotNotFoundError("bot not specified")
        profile = self.resolver.get(identifier)
        if profile is None:
            raise BotNotFoundError(f"bot '{identifier}' not found")
        return profile

    # Friendly aliases
    list = list_bots
    all = list_bots
    get = get_bot

    def _compose_create_data(self, data: BotProfile | dict[str, Any] | None,
                             template_id: str | None, fields: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        raw: dict[str, Any] = {}
        if isinstance(data, BotProfile):
            raw = {k: v for k, v in asdict(data).items() if k in _CREATE_FIELDS}
            raw["is_default"] = False
        elif isinstance(data, dict):
            raw = dict(data)
        elif data is not None:
            raise BotValidationError("bot data must be a mapping or BotProfile")
        if template_id is None and "template_id" in raw:
            template_id = raw.pop("template_id")
        else:
            raw.pop("template_id", None)
        raw.update({k: v for k, v in fields.items() if k in _CREATE_FIELDS or k == "template_id"})
        if template_id is None and "template_id" in raw:
            template_id = raw.pop("template_id")

        values: dict[str, Any] = {}
        if template_id:
            tpl = self.get_template(template_id)
            for key in _CREATE_FIELDS:
                if key in ("id", "slug"):
                    continue
                if key in tpl and tpl[key] is not None:
                    values[key] = tpl[key]
        for key, value in raw.items():
            if key not in _CREATE_FIELDS:
                continue
            if value is None and key not in ("allowed_tools", "workspace_subdir"):
                continue
            values[key] = value

        explicit_slug = bool(str(values.get("slug") or "").strip())
        if not values.get("id"):
            values["id"] = f"bot-{uuid.uuid4().hex[:10]}"
        if not str(values.get("name") or "").strip():
            if template_id:
                values["name"] = values.get("name") or self.get_template(template_id)["name"]
        if not str(values.get("slug") or "").strip():
            base = _slugify(str(template_id or values.get("name") or "bot"))
            existing = {b.slug for b in self.store.list_bots()}
            values["slug"] = base if base not in existing else _unique_suffix(base, existing)
        return values, explicit_slug

    def create_bot(self, data: BotProfile | dict[str, Any] | None = None, *,
                   template_id: str | None = None, **fields: Any) -> BotProfile:
        values, explicit_slug = self._compose_create_data(data, template_id, fields)
        values["is_default"] = False
        candidate = BotProfile(**{k: v for k, v in values.items() if k in _CREATE_FIELDS})
        candidate = self._validate_profile(candidate)
        candidate.is_default = False
        candidate.created_at = candidate.created_at or __import__("time").time()
        candidate.updated_at = candidate.created_at
        try:
            return self.store.create_bot(candidate)
        except BotConflictError:
            if explicit_slug:
                raise
            # Auto-generated slug collided (rare): retry once with a suffix.
            existing = {b.slug for b in self.store.list_bots()}
            candidate.slug = _unique_suffix(candidate.slug, existing)
            return self.store.create_bot(candidate)

    def create(self, data: BotProfile | dict[str, Any] | None = None, **kwargs: Any) -> BotProfile:
        return self.create_bot(data, **kwargs)

    def update_bot(self, identifier: str, patch: dict[str, Any] | None = None,
                   **fields: Any) -> BotProfile:
        current = self.get_bot(identifier)
        updates: dict[str, Any] = {}
        if isinstance(patch, dict):
            updates.update(patch)
        updates.update(fields)
        merged = asdict(current)
        for key, value in updates.items():
            if key not in _PATCH_FIELDS:
                continue
            if key == "slug" and current.is_default and value != current.slug:
                raise BotValidationError("default bot slug cannot be changed")
            merged[key] = value
        merged["id"] = current.id
        merged["is_default"] = current.is_default
        merged["created_at"] = current.created_at
        candidate = BotProfile(**{k: merged[k] for k in _CREATE_FIELDS if k in merged} | {
            "is_default": current.is_default,
            "created_at": current.created_at,
            "updated_at": current.updated_at,
        })
        candidate = self._validate_profile(candidate)
        candidate.is_default = current.is_default
        candidate.created_at = current.created_at
        return self.store.update_bot(candidate)

    def update(self, identifier: str, patch: dict[str, Any] | None = None, **fields: Any) -> BotProfile:
        return self.update_bot(identifier, patch, **fields)

    def delete_bot(self, identifier: str) -> bool:
        profile = self.get_bot(identifier)
        if profile.is_default:
            raise BotValidationError("default bot cannot be deleted")
        # Remove this bot's linked conversations (messages cascade via sessions)
        # so they cannot surface later as unowned/default sessions.
        for link in self.store.list_bot_sessions(profile.id):
            sid = link.get("session_id")
            if sid:
                try:
                    self.store.unlink_session(str(sid))
                except Exception:
                    pass
                try:
                    self.container.memory.delete_session(str(sid))
                except Exception:
                    pass
        return self.store.delete_bot(profile.id)

    delete = delete_bot

    def apply_template(self, identifier: str, template_id: str) -> BotProfile:
        profile = self.get_bot(identifier)
        tpl = self.get_template(template_id)
        patch: dict[str, Any] = {
            "persona": tpl.get("persona", ""),
            "skill_names": list(tpl.get("skill_names") or []),
            "language": tpl.get("language", "ar"),
            "approval_policy": tpl.get("approval_policy", "inherit"),
            "title": tpl.get("title", profile.title),
            "description": tpl.get("description", profile.description),
        }
        if tpl.get("allowed_tools") is not None:
            patch["allowed_tools"] = list(tpl["allowed_tools"])
        if tpl.get("workspace_subdir") is not None:
            patch["workspace_subdir"] = tpl["workspace_subdir"]
        if tpl.get("channels"):
            patch["channels"] = list(tpl["channels"])
        return self.update_bot(profile.id, patch)

    # ------------------------------------------------------------ resolution
    def resolve_bot(self, bot_id: str | None = None, *, channel: str | None = None,
                    external_bot_id: str | None = None, chat_id: str | None = None) -> BotProfile:
        if isinstance(bot_id, BotProfile):
            return bot_id
        return self.resolver.resolve(bot_id, channel=channel, external_bot_id=external_bot_id, chat_id=chat_id)

    resolve = resolve_bot

    def resolve_bot_id(self, bot_id: str | None = None, **kwargs: Any) -> str:
        return self.resolve_bot(bot_id, **kwargs).id

    def bind_channel(self, bot_id: str, channel: str, *, external_bot_id: str | None = None,
                     chat_id: str | None = None) -> dict[str, Any]:
        profile = self.get_bot(bot_id)
        return self.store.bind_channel(profile.id, channel, external_bot_id=external_bot_id, chat_id=chat_id)

    # ------------------------------------------------------------ sessions
    def _default_id(self) -> str:
        try:
            return self.resolver.default_bot().id
        except Exception:
            return DEFAULT_BOT_ID

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        session = self.container.memory.get_session(session_id)
        if not session:
            return None
        owner = self.store.get_session_owner(session_id) or self._default_id()
        session = dict(session)
        session["bot_id"] = owner
        return session

    get_session_info = get_session

    def list_sessions(self, *, bot_id: str | None = None, include_subagents: bool = False) -> list[dict[str, Any]]:
        rows = self.container.memory.list_sessions(include_subagents=include_subagents)
        default_id = self._default_id()
        owners = self.store.session_owner_map()
        target_id: str | None = None
        if bot_id is not None and str(bot_id).strip():
            profile = self.resolver.get(str(bot_id).strip())
            target_id = profile.id if profile is not None else str(bot_id).strip()
        out: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["bot_id"] = owners.get(str(item["id"]), default_id)
            if target_id is not None and item["bot_id"] != target_id:
                continue
            out.append(item)
        return out

    def create_session(self, title: str | None = None, *, bot_id: str | None = None,
                       channel: str = "chat", chat_id: str | None = None,
                       session_source: str = "chat") -> dict[str, Any]:
        profile = self.resolve_bot(bot_id)
        sid = uuid.uuid4().hex[:16]
        self.container.memory.ensure_session(sid, title or "New chat", source=session_source)
        self.store.link_session(profile.id, channel, str(chat_id if chat_id is not None else sid), sid)
        return self.get_session(sid) or {"id": sid, "title": title or "New chat", "bot_id": profile.id}

    def prepare_session(self, session_id: str, bot_id: str, *, title: str | None = None,
                        session_source: str = "chat") -> str:
        sid = str(session_id or "")
        if not sid:
            raise BotValidationError("session_id is required")
        profile = self.get_bot(bot_id)
        existing = self.container.memory.get_session(sid)
        owner = self.store.get_session_owner(sid)
        if existing is not None:
            if owner is None:
                owner = self._default_id()
            if owner != profile.id:
                raise BotAccessDenied("session belongs to another bot")
            if self.store.get_session_owner(sid) is None:
                self.store.link_session(profile.id, "chat", sid, sid)
            return sid
        self.container.memory.ensure_session(sid, title or "New chat", source=session_source)
        self.store.link_session(profile.id, "chat", sid, sid)
        return sid

    def resolve_channel_session(self, bot_id: str, channel: str, chat_id: str, *,
                                title: str | None = None) -> str:
        profile = self.get_bot(bot_id)
        ch = str(channel or "").strip().lower()
        cid = str(chat_id or "")
        if not ch or not cid:
            raise BotValidationError("channel and chat_id are required")
        existing = self.store.get_session_for_channel(profile.id, ch, cid)
        if existing and self.container.memory.get_session(existing) is not None:
            return existing
        sid = uuid.uuid4().hex[:16]
        self.container.memory.ensure_session(sid, title or "New chat", source=ch)
        self.store.link_session(profile.id, ch, cid, sid)
        return sid

    def delete_session(self, session_id: str) -> bool:
        try:
            self.store.unlink_session(session_id)
        except Exception:
            pass
        return self.container.memory.delete_session(session_id)

    def conversations(self, bot_id: str) -> list[dict[str, Any]]:
        profile = self.get_bot(bot_id)
        return self.list_sessions(bot_id=profile.id)

    # ------------------------------------------------------------ workspace
    def workspace_for(self, bot_or_id: BotProfile | str, *, create: bool = False) -> Path:
        profile = bot_or_id if isinstance(bot_or_id, BotProfile) else self.get_bot(bot_or_id)
        main = Path(self.container.workspace).resolve()
        subdir = validate_workspace_subdir(profile.workspace_subdir)
        if profile.is_default and not subdir:
            if create:
                main.mkdir(parents=True, exist_ok=True)
            return main

        raw_bots = main / "bots"
        if raw_bots.is_symlink():
            raise BotWorkspaceError("bots workspace root must not be a symlink")
        raw_base = raw_bots / profile.slug
        if raw_base.is_symlink():
            raise BotWorkspaceError("bot workspace must not be a symlink")
        raw_target = raw_base
        if subdir:
            for part in subdir.split("/"):
                raw_target = raw_target / part
                if raw_target.exists() and raw_target.is_symlink():
                    raise BotWorkspaceError("bot workspace must not contain symlinks")
        if raw_base.exists() and not raw_base.is_dir():
            raise BotWorkspaceError("bot workspace path is not a directory")
        if create:
            raw_base.mkdir(parents=True, exist_ok=True)
            if subdir:
                raw_target.mkdir(parents=True, exist_ok=True)
        # Resolve and re-check containment after optional creation.
        base_resolved = raw_base.resolve()
        expected_root = (main / "bots" / profile.slug).resolve()
        try:
            base_resolved.relative_to(expected_root)
        except ValueError:
            raise BotWorkspaceError("bot workspace escapes its allowed folder") from None
        target = raw_target.resolve() if raw_target.exists() else raw_target
        try:
            target.relative_to(expected_root)
        except ValueError:
            raise BotWorkspaceError("bot workspace escapes its allowed folder") from None
        if target.exists() and not target.is_dir():
            raise BotWorkspaceError("bot workspace path is not a directory")
        return target


__all__ = ["BotService", "BotError"]
