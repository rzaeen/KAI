"""Example: a read-only KAI tool that returns the current UTC time.

Copy this file into your own package or import it in a custom AppContainer:

    from examples.tools.custom_tool import UtcClockTool
    container.tools.register(UtcClockTool())
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from kai_core.tools import Tool, ToolContext
from kai_core.types import ToolResult


class UtcClockTool(Tool):
    name = "utc_clock"
    description = "Return the current date and time in UTC (ISO 8601)."
    permission = "read"          # read = automatic; write/execute need approval; dangerous always asks
    timeout = 5.0
    parameters = {"type": "object", "properties": {}, "additionalProperties": False}

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return ToolResult(ok=True, output=now, metadata={"workspace": ctx.workspace})
