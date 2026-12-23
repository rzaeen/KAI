"""Python runner: executes a code snippet in an isolated interpreter, in the workspace only."""
from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Any

from kai_core.tools import Tool, ToolContext
from kai_core.types import ToolResult
from .terminal import run_process


class PythonRunnerTool(Tool):
    name = "python_runner"
    description = "Run a short Python script in an isolated interpreter (python -I) inside the workspace and return its output."
    permission = "execute"
    timeout = 65.0
    parameters = {
        "type": "object",
        "properties": {
            "code": {"type": "string", "description": "Python source code to run"},
            "timeout": {"type": "number", "default": 30, "description": "Seconds (max 60)"},
        },
        "required": ["code"],
        "additionalProperties": False,
    }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        code = str(args.get("code") or "")
        if not code.strip():
            return ToolResult(ok=False, error="code is required")
        if len(code) > 100_000:
            return ToolResult(ok=False, error="code too large")
        root = Path(ctx.workspace).resolve()
        tmp_dir = root / ".kai-tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        path = tmp_dir / f"run_{uuid.uuid4().hex[:10]}.py"
        try:
            path.write_text(code, encoding="utf-8")
            timeout = max(1.0, min(float(args.get("timeout") or 30), 60.0))
            result = await run_process([sys.executable, "-I", "-X", "utf8", str(path)], cwd=str(root), timeout=timeout, cancel_event=ctx.cancel_event)
        finally:
            try:
                path.unlink(missing_ok=True)
            except Exception:
                pass
        return result
