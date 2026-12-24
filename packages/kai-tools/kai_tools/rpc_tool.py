"""Zero-context Python RPC tool: runs a script from <data_dir>/rpc_scripts."""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any

from kai_core.tools import Tool, ToolContext
from kai_core.types import ToolResult

_SCRIPT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}\.py$")


class RpcTool(Tool):
    name = "rpc_tool"
    description = "Run a local Python RPC tool script (in data_dir/rpc_scripts) with JSON arguments in an isolated subprocess."
    permission = "execute"
    timeout = 30.0
    parameters = {
        "type": "object",
        "properties": {
            "script": {"type": "string", "description": "Script file name inside rpc_scripts (e.g. echo_tool.py)"},
            "arguments": {"type": "object", "description": "JSON object passed to the script run(arguments)"},
        },
        "required": ["script"],
        "additionalProperties": False,
    }

    def __init__(self, settings_getter: Any = None, data_dir: str | Path | None = None) -> None:
        self._settings_getter = settings_getter
        self._data_dir = Path(data_dir) if data_dir is not None else None

    def _settings(self) -> dict[str, Any]:
        try:
            value = self._settings_getter() if callable(self._settings_getter) else {}
            return value if isinstance(value, dict) else {}
        except Exception:
            return {}

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        script = str(args.get("script") or "").strip()
        if not script or not _SCRIPT_RE.match(script) or ".." in script:
            return ToolResult(ok=False, error="script must be a safe .py file name inside rpc_scripts")
        payload = args.get("arguments")
        if payload is not None and not isinstance(payload, dict):
            return ToolResult(ok=False, error="arguments must be a JSON object")
        settings = self._settings()
        root = settings.get("rpc_scripts_dir")
        base = Path(str(root)).expanduser() if isinstance(root, str) and root.strip() else (
            (self._data_dir if self._data_dir is not None else Path(ctx.workspace) / ".kai") / "rpc_scripts"
        )
        target = base / script
        if target.is_symlink() or not target.is_file():
            return ToolResult(ok=False, error="RPC tool script not found in rpc_scripts")
        try:
            from kai_agents.rpc import RpcError, run_script_rpc
            timeout = float(settings.get("rpc_timeout") or 10.0)
            timeout = max(0.2, min(timeout, 30.0))
            res = await asyncio.to_thread(run_script_rpc, target, "call", payload or {},
                                          timeout=timeout, allow_dir=base)
        except Exception as exc:
            return ToolResult(ok=False, error=f"RPC tool failed ({type(exc).__name__})")
        if not res.get("ok"):
            return ToolResult(ok=False, error=str(res.get("error") or "RPC tool failed")[:300])
        result = res.get("result")
        text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)
        return ToolResult(ok=True, output=text[:20000], metadata={"script": script})


__all__ = ["RpcTool"]
