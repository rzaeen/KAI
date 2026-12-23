"""Shared channel adapter protocol, errors and small helpers."""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


class ChannelError(Exception):
    """Base error for the channel layer (messages are safe to show to the owner)."""

    code = "channel_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class ChannelConfigError(ChannelError):
    code = "channel_config_error"


class ChannelNotFoundError(ChannelError):
    code = "channel_not_found"


class ChannelUnavailableError(ChannelError):
    code = "channel_unavailable"


@runtime_checkable
class ChannelAdapter(Protocol):
    """One messaging integration managed by the channel layer."""

    id: str
    name: str
    description: str
    available: bool

    @property
    def configured(self) -> bool: ...
    @property
    def enabled(self) -> bool: ...
    @property
    def running(self) -> bool: ...
    @property
    def token_set(self) -> bool: ...

    def status(self) -> dict[str, Any]: ...
    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def update_config(self, patch: dict[str, Any]) -> dict[str, Any]: ...
    async def test(self, token: str | None = None) -> dict[str, Any]: ...
    async def allow(self, *, user_id: int | None = None, chat_id: int | None = None) -> dict[str, Any]: ...
    async def delete(self) -> dict[str, Any]: ...
