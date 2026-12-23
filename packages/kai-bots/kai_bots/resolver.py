"""Resolve which KAI bot handles a request or conversation."""
from __future__ import annotations

from typing import Any

from .errors import BotNotFoundError
from .profile import BotProfile
from .store import BotStore


class BotResolver:
    """Resolution precedence: explicit id/slug, channel external id, channel chat id, default."""

    def __init__(self, store: BotStore, default_id: str = "default") -> None:
        self.store = store
        self.default_id = default_id

    def get(self, identifier: str | None) -> BotProfile | None:
        if identifier is None:
            return None
        key = str(identifier).strip()
        if not key:
            return None
        profile = self.store.get_bot(key)
        if profile is None:
            profile = self.store.get_bot_by_slug(key)
        return profile

    def require(self, identifier: str) -> BotProfile:
        profile = self.get(identifier)
        if profile is None:
            raise BotNotFoundError(f"bot '{identifier}' not found")
        return profile

    def default_bot(self) -> BotProfile:
        profile = self.store.get_default_bot()
        if profile is None:
            profile = self.store.get_bot(self.default_id)
        if profile is None:
            raise BotNotFoundError("default bot is not initialized")
        return profile

    def resolve(self, bot_id: str | None = None, *, channel: str | None = None,
                external_bot_id: str | None = None, chat_id: str | None = None) -> BotProfile:
        if bot_id is not None and str(bot_id).strip():
            return self.require(str(bot_id).strip())
        if channel:
            ch = str(channel).strip().lower()
            if external_bot_id not in (None, ""):
                found = self.store.find_bot_for_external(ch, str(external_bot_id))
                if found:
                    profile = self.store.get_bot(found)
                    if profile is not None:
                        return profile
            if chat_id not in (None, ""):
                found = self.store.find_bot_for_chat(ch, str(chat_id))
                if found:
                    profile = self.store.get_bot(found)
                    if profile is not None:
                        return profile
        return self.default_bot()

    def resolve_id(self, bot_id: str | None = None, **kwargs: Any) -> str:
        return self.resolve(bot_id, **kwargs).id

    resolve_bot = resolve


__all__ = ["BotResolver"]
