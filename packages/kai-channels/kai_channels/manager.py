"""Channel manager: registry + lifecycle + REST-facing operations."""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Callable

from .base import ChannelError, ChannelNotFoundError, ChannelUnavailableError
from .extra import EXTRA_ADAPTERS
from .registry import ChannelRegistry
from .telegram import TelegramAdapter

logger = logging.getLogger("kai_channels")


class ChannelManager:
    """Owns the channel registry and runs available adapters inside the API process."""

    def __init__(
        self,
        container: Any,
        *,
        data_dir: str | Path | None = None,
        registry: ChannelRegistry | None = None,
        telegram_adapter: TelegramAdapter | None = None,
        telegram_client_factory: Callable[..., Any] | None = None,
        http_client_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.container = container
        base = Path(data_dir) if data_dir is not None else Path(getattr(container, "data_dir", "."))
        self.data_dir = base
        self.registry = registry or ChannelRegistry()
        if telegram_adapter is None:
            if self.registry.get("telegram") is not None:
                telegram_adapter = self.registry.get("telegram")
            else:
                telegram_adapter = TelegramAdapter(
                    container, data_dir=base, client_factory=telegram_client_factory,
                )
        self.telegram = telegram_adapter
        if self.registry.get("telegram") is None:
            self.registry.register(telegram_adapter)
        self.http_client_factory = http_client_factory
        for channel_id in ("discord", "whatsapp", "slack", "signal", "email", "homeassistant"):
            if self.registry.get(channel_id) is None:
                cls = EXTRA_ADAPTERS[channel_id]
                self.registry.register(cls(container, base, client_factory=http_client_factory))
        self.registry.register_planned()

    def set_http_client_factory(self, factory: Callable[..., Any] | None) -> None:
        self.http_client_factory = factory
        for item in self.registry.all():
            if hasattr(item, "_client_factory"):
                item._client_factory = factory

    async def send(self, channel_id: str, to: str, text: str) -> dict[str, Any]:
        adapter = self.registry.require(channel_id)
        sender = getattr(adapter, "send", None)
        if not callable(sender):
            raise ChannelUnavailableError(f"channel '{channel_id}' cannot send messages")
        return await sender(to, text)

    async def handle_webhook(self, channel_id: str, **kwargs: Any) -> dict[str, Any]:
        adapter = self.registry.require(channel_id)
        handler = getattr(adapter, "handle_webhook", None)
        if not callable(handler):
            raise ChannelUnavailableError(f"channel '{channel_id}' has no webhook receiver")
        return await handler(**kwargs)

    # -- aliases ------------------------------------------------------------
    @property
    def channels(self) -> list[Any]:
        return self.registry.all()

    def get(self, channel_id: str) -> Any | None:
        return self.registry.get(channel_id)

    def list_connections(self) -> list[dict[str, Any]]:
        return self.registry.statuses()

    def connection(self, channel_id: str) -> dict[str, Any]:
        item = self.registry.require(channel_id)
        return item.status()

    # -- operations ---------------------------------------------------------
    async def update_connection(self, channel_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        adapter = self.registry.require(channel_id)
        return await adapter.update_config(patch or {})

    async def test_connection(self, channel_id: str, token: str | None = None) -> dict[str, Any]:
        adapter = self.registry.require(channel_id)
        return await adapter.test(token)

    async def allow(self, channel_id: str, *, user_id: int | None = None, chat_id: int | None = None) -> dict[str, Any]:
        adapter = self.registry.require(channel_id)
        if user_id is None and chat_id is None:
            from .base import ChannelConfigError
            raise ChannelConfigError("user_id or chat_id is required")
        return await adapter.allow(user_id=user_id, chat_id=chat_id)

    async def delete_connection(self, channel_id: str) -> dict[str, Any]:
        adapter = self.registry.require(channel_id)
        return await adapter.delete()

    # short aliases used by internal callers/tests
    async def update(self, channel_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        return await self.update_connection(channel_id, patch)

    async def test(self, channel_id: str, token: str | None = None) -> dict[str, Any]:
        return await self.test_connection(channel_id, token)

    async def delete(self, channel_id: str) -> dict[str, Any]:
        return await self.delete_connection(channel_id)

    # -- lifecycle ----------------------------------------------------------
    async def start_all(self) -> None:
        for adapter in self.registry.available():
            try:
                if getattr(adapter, "enabled", False) or getattr(adapter, "any_enabled", False):
                    await adapter.start()
            except Exception as exc:  # a failing channel must never crash the server
                sanitizer = getattr(adapter, "_sanitize_error", None)
                message = sanitizer(exc) if callable(sanitizer) else type(exc).__name__
                try:
                    adapter._last_error = message
                    adapter._running = False
                except Exception:
                    pass
                logger.error("channel '%s' failed to start (%s)", getattr(adapter, "id", "?"), message[:200])

    async def stop_all(self) -> None:
        for adapter in self.registry.available():
            try:
                await adapter.stop()
            except Exception as exc:
                logger.warning("channel '%s' failed to stop (%s)", getattr(adapter, "id", "?"), type(exc).__name__)

    async def startup(self) -> None:
        await self.start_all()

    async def shutdown(self) -> None:
        await self.stop_all()
