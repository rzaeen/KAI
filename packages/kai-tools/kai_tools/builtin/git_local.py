"""Git tool: safe read operations automatic, mutating commands need approval."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from kai_core.tools import Tool, ToolContext
from kai_core.types import ToolResult
from .terminal import run_process


class GitTool(Tool):
    name = "git"
    description = "Inspect or modify a git repository in the workspace: status, diff, log, branch, show (read); add, commit (write)."
    permission = "read"
    timeout = 30.0
    parameters = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["status", "diff", "log", "branch", "show", "add", "commit"]},
            "repo": {"type": "string", "description": "Repository folder relative to workspace (default '.')"},
            "message": {"type": "string", "description": "Commit message for commit"},
            "paths": {"type": "array", "items": {"type": "string"}, "description": "Paths to stage for add"},
            "count": {"type": "integer", "default": 10},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def permission_for(self, args: dict[str, Any]) -> str:
        return "write" if args.get("action") in ("add", "commit") else "read"

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        action = args.get("action")
        root = Path(ctx.workspace).resolve()
        repo = (root / str(args.get("repo") or ".")).resolve()
        try:
            repo.relative_to(root)
        except ValueError:
            return ToolResult(ok=False, error="repo is outside the workspace")
        if not repo.is_dir():
            return ToolResult(ok=False, error=f"repo folder not found: {args.get('repo')}")
        if action == "status":
            cmd = ["git", "status", "--short", "--branch"]
        elif action == "diff":
            cmd = ["git", "diff"]
        elif action == "log":
            n = max(1, min(int(args.get("count") or 10), 50))
            cmd = ["git", "log", f"-{n}", "--oneline", "--decorate"]
        elif action == "branch":
            cmd = ["git", "branch", "--show-current"]
        elif action == "show":
            cmd = ["git", "show", "--stat", "--oneline", "HEAD"]
        elif action == "add":
            paths = [str(p) for p in (args.get("paths") or [])]
            if not paths:
                return ToolResult(ok=False, error="paths is required for add")
            cmd = ["git", "add", "--", *paths]
        elif action == "commit":
            msg = str(args.get("message") or "").strip()
            if not msg:
                return ToolResult(ok=False, error="message is required for commit")
            cmd = ["git", "commit", "-m", msg]
        else:
            return ToolResult(ok=False, error=f"unknown action '{action}'")
        return await run_process(cmd, cwd=str(repo), timeout=25)
