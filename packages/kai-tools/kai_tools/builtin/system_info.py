"""System information tool (read-only)."""
from __future__ import annotations

import json
import os
import platform
import shutil
import sys
from pathlib import Path
from typing import Any

from kai_core.tools import Tool, ToolContext
from kai_core.types import ToolResult


def collect_system_info(workspace: str) -> dict[str, Any]:
    info: dict[str, Any] = {
        "os": platform.system(),
        "os_release": platform.release(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "cpu_count": os.cpu_count(),
        "workspace": str(Path(workspace).resolve()),
        "cwd": os.getcwd(),
    }
    try:
        usage = shutil.disk_usage(workspace)
        info["disk"] = {"total_gb": round(usage.total / 1e9, 1), "free_gb": round(usage.free / 1e9, 1)}
    except Exception:
        pass
    try:
        import psutil  # optional
        vm = psutil.virtual_memory()
        info["ram"] = {"total_gb": round(vm.total / 1e9, 1), "available_gb": round(vm.available / 1e9, 1), "percent": vm.percent}
    except Exception:
        info["ram"] = None
    return info


class SystemInfoTool(Tool):
    name = "system_info"
    description = "Return basic information about the operating system, Python, CPU, memory and disk."
    permission = "read"
    timeout = 10.0
    parameters = {"type": "object", "properties": {}, "additionalProperties": False}

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        info = collect_system_info(ctx.workspace)
        return ToolResult(ok=True, output=json.dumps(info, ensure_ascii=False, indent=2), metadata=info)
