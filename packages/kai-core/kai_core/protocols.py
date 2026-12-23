"""Protocols (structural interfaces) that keep kai-core free of concrete deps."""
from __future__ import annotations

from typing import Any, AsyncIterator, Protocol, runtime_checkable

from .types import Message, ModelInfo, ModelResponse, StreamEvent, ToolResult


@runtime_checkable
class ModelProvider(Protocol):
    name: str

    async def stream(
        self,
        messages: list[Message],
        *,
        model: str,
        tools: list[dict[str, Any]] | None = None,
        system: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 2048,
        cancel_event: Any | None = None,
    ) -> AsyncIterator[StreamEvent]:
        """Yield TextDelta chunks, then exactly one ResponseDone."""
        ...

    async def list_models(self) -> list[ModelInfo]:
        ...

    async def test_connection(self) -> dict[str, Any]:
        """Return {"ok": bool, "message": str, "latency_ms": int|None}."""
        ...


@runtime_checkable
class ToolProtocol(Protocol):
    name: str
    description: str
    parameters: dict[str, Any]
    permission: str
    timeout: float

    async def execute(self, args: dict[str, Any], ctx: Any) -> ToolResult:
        ...


@runtime_checkable
class MemoryProtocol(Protocol):
    def add_message(self, session_id: str, message: Message) -> int: ...
    def get_messages(self, session_id: str) -> list[Message]: ...


@runtime_checkable
class ToolRegistryProtocol(Protocol):
    def get(self, name: str) -> Any | None: ...
    def specs(self, allowed: list[str] | None = None) -> list[dict[str, Any]]: ...
    def names(self) -> list[str]: ...
