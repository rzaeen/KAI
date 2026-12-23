"""Tool primitives shared by kai-core and kai-tools."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from .types import ToolResult


@dataclass
class ToolContext:
    workspace: str
    session_id: str = ""
    call_id: str = ""
    cancel_event: asyncio.Event | None = None
    memory: Any | None = None
    allowed_roots: list[str] = field(default_factory=list)


class Tool:
    """Base class for every KAI tool.

    Subclasses set name, description, parameters (JSON Schema), permission and
    timeout, and implement `execute`. Optionally override `permission_for(args)`
    to return a finer-grained level for specific arguments.
    """
    name: str = ""
    description: str = ""
    parameters: dict[str, Any] = {"type": "object", "properties": {}, "additionalProperties": False}
    permission: str = "read"
    timeout: float = 30.0

    def spec(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def permission_for(self, args: dict[str, Any]) -> str:  # noqa: ARG002
        return self.permission

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:  # pragma: no cover
        raise NotImplementedError

    # small validation helper
    def require(self, args: dict[str, Any], *names: str) -> None:
        missing = [n for n in names if args.get(n) in (None, "")]
        if missing:
            raise ValueError("missing required argument(s): " + ", ".join(missing))
