"""Channel registry: available adapters and clearly-labelled upcoming channels."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .base import ChannelNotFoundError, ChannelUnavailableError


@dataclass
class UnavailableChannel:
    """An announced channel that has no adapter yet (shown as 'coming soon', no actions)."""

    id: str
    name: str
    description: str
    available: bool = False

    def status(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "description": self.description, "available": False}


PLANNED_CHANNELS: tuple[tuple[str, str, str], ...] = (
    ("discord", "Discord", "دردشة Discord — قناة قادمة، غير مفعّلة بعد."),
    ("whatsapp", "WhatsApp", "واتساب — قناة قادمة، غير مفعّلة بعد."),
    ("slack", "Slack", "Slack — قناة قادمة، غير مفعّلة بعد."),
    ("signal", "Signal", "Signal — قناة قادمة، غير مفعّلة بعد."),
    ("email", "Email", "البريد الإلكتروني — قناة قادمة، غير مفعّلة بعد."),
    ("sms", "SMS", "الرسائل النصية SMS — قناة قادمة، غير مفعّلة بعد."),
    ("matrix", "Matrix", "Matrix — قناة قادمة، غير مفعّلة بعد."),
    ("teams", "Microsoft Teams", "Microsoft Teams — قناة قادمة، غير مفعّلة بعد."),
)


class ChannelRegistry:
    """Ordered collection of channel adapters and placeholders."""

    def __init__(self) -> None:
        self._items: dict[str, Any] = {}

    def register(self, adapter: Any) -> None:
        channel_id = str(getattr(adapter, "id", "") or "")
        if not channel_id:
            raise ValueError("channel adapter must define an id")
        self._items[channel_id] = adapter

    def register_unavailable(self, channel_id: str, name: str, description: str) -> UnavailableChannel:
        item = UnavailableChannel(id=channel_id, name=name, description=description)
        self.register(item)
        return item

    def register_planned(self) -> None:
        for channel_id, name, description in PLANNED_CHANNELS:
            if channel_id not in self._items:
                self.register_unavailable(channel_id, name, description)

    def get(self, channel_id: str) -> Any | None:
        return self._items.get(channel_id)

    def require(self, channel_id: str) -> Any:
        item = self._items.get(channel_id)
        if item is None:
            raise ChannelNotFoundError(f"channel '{channel_id}' not found")
        if not getattr(item, "available", False):
            raise ChannelUnavailableError(f"channel '{channel_id}' is not available yet")
        return item

    def all(self) -> list[Any]:
        return list(self._items.values())

    def ids(self) -> list[str]:
        return list(self._items)

    def available(self) -> list[Any]:
        return [item for item in self._items.values() if getattr(item, "available", False)]

    def statuses(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for item in self._items.values():
            if getattr(item, "available", False):
                out.append(item.status())
            else:
                out.append(item.status())
        return out
