"""File manager tool with a workspace jail and graded permissions."""
from __future__ import annotations

import fnmatch
import os
from pathlib import Path
from typing import Any

from kai_core.tools import Tool, ToolContext
from kai_core.types import ToolResult

MAX_READ_BYTES = 200_000
MAX_WRITE_CHARS = 2_000_000


class FileManagerTool(Tool):
    name = "file_manager"
    description = (
        "Read, write, list, search, move, create folders or delete files. "
        "Paths are relative to the KAI workspace. Reading is automatic; writing needs approval; "
        "deleting is dangerous and always needs explicit approval."
    )
    permission = "read"
    timeout = 20.0
    parameters = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["list", "read", "write", "append", "delete", "move", "mkdir", "search"]},
            "path": {"type": "string", "description": "File path (for read/write/append/delete) or folder path (for list/mkdir/search), relative to the workspace"},
            "content": {"type": "string", "description": "Content for write/append"},
            "destination": {"type": "string", "description": "Destination path for move"},
            "pattern": {"type": "string", "description": "Glob pattern for search, e.g. *.py"},
            "max_results": {"type": "integer", "default": 50},
        },
        "required": ["action", "path"],
        "additionalProperties": False,
    }

    def permission_for(self, args: dict[str, Any]) -> str:
        action = args.get("action")
        if action in ("write", "append", "mkdir", "move"):
            return "write"
        if action == "delete":
            return "dangerous"
        return "read"

    def _resolve(self, ctx: ToolContext, raw: str) -> Path:
        if not raw:
            raise ValueError("path is required")
        p = Path(raw).expanduser()
        root = Path(ctx.workspace).resolve()
        target = (root / p).resolve() if not p.is_absolute() else p.resolve()
        allowed = [root] + [Path(r).expanduser().resolve() for r in (ctx.allowed_roots or [])]
        for base in allowed:
            try:
                target.relative_to(base)
                return target
            except ValueError:
                continue
        raise PermissionError(f"path '{raw}' is outside the allowed workspace")

    @staticmethod
    def _roots(ctx: ToolContext) -> list[Path]:
        root = Path(ctx.workspace).resolve()
        return [root] + [Path(r).expanduser().resolve() for r in (ctx.allowed_roots or [])]

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        action = args.get("action")
        try:
            target = self._resolve(ctx, str(args.get("path") or ""))
            roots = self._roots(ctx)
            if action in ("delete", "move") and target in roots:
                return ToolResult(ok=False, error=f"refusing to {action} the workspace root")
            if action == "list":
                if not target.exists():
                    return ToolResult(ok=False, error=f"not found: {args.get('path')}")
                if target.is_file():
                    return ToolResult(ok=True, output=f"{target.name} ({target.stat().st_size} bytes)")
                entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
                lines = [f"{'[DIR] ' if e.is_dir() else ''}{e.name}" + ("" if e.is_dir() else f"  ({e.stat().st_size} B)") for e in entries]
                return ToolResult(ok=True, output="\n".join(lines) or "(empty folder)")
            if action == "read":
                if not target.is_file():
                    return ToolResult(ok=False, error=f"file not found: {args.get('path')}")
                data = target.read_bytes()
                truncated = len(data) > MAX_READ_BYTES
                text = data[:MAX_READ_BYTES].decode("utf-8", errors="replace")
                return ToolResult(ok=True, output=text + ("\n...[truncated]" if truncated else ""),
                                  metadata={"path": str(target), "bytes": len(data)})
            if action in ("write", "append"):
                raw_target = str(args.get("path") or "").replace("\\", "/")
                folder_intent = target.is_dir() or raw_target.endswith("/")
                if folder_intent:
                    # forgiving: a model may pass the folder in `path` and the file in `destination`
                    dest = args.get("destination")
                    if dest:
                        target = self._resolve(ctx, str(dest))
                        if target.is_dir():
                            return ToolResult(ok=False, error=f"destination '{dest}' is a folder; pass the full file path")
                    else:
                        return ToolResult(ok=False, error=f"path '{args.get('path')}' is a folder; for '{action}' pass the full file path, e.g. '{raw_target.rstrip('/')}/file.txt'")
                content = str(args.get("content") if args.get("content") is not None else "")
                if len(content) > MAX_WRITE_CHARS:
                    return ToolResult(ok=False, error="content too large")
                target.parent.mkdir(parents=True, exist_ok=True)
                mode = "a" if action == "append" else "w"
                with open(target, mode, encoding="utf-8", newline="") as f:
                    f.write(content)
                return ToolResult(ok=True, output=f"{'Appended to' if action == 'append' else 'Wrote'} {target.name} ({len(content)} chars)",
                                  metadata={"path": str(target)})
            if action == "mkdir":
                target.mkdir(parents=True, exist_ok=True)
                return ToolResult(ok=True, output=f"Folder ready: {args.get('path')}")
            if action == "delete":
                if not target.exists():
                    return ToolResult(ok=False, error=f"not found: {args.get('path')}")
                if target.is_dir():
                    import shutil
                    shutil.rmtree(target)
                else:
                    target.unlink()
                return ToolResult(ok=True, output=f"Deleted {args.get('path')}")
            if action == "move":
                dest_raw = args.get("destination")
                if not dest_raw:
                    return ToolResult(ok=False, error="destination is required")
                dest = self._resolve(ctx, str(dest_raw))
                if dest in roots:
                    return ToolResult(ok=False, error="refusing to move onto a workspace root")
                if dest == target:
                    return ToolResult(ok=False, error="source and destination are the same path")
                if not target.exists():
                    return ToolResult(ok=False, error=f"not found: {args.get('path')}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                target.rename(dest)
                return ToolResult(ok=True, output=f"Moved to {dest_raw}")
            if action == "search":
                pat = str(args.get("pattern") or "*").lower()
                limit = max(1, min(int(args.get("max_results") or 50), 200))
                base = target if target.is_dir() else target.parent
                matches = []
                for p in base.rglob("*"):
                    if len(matches) >= limit:
                        break
                    if p.is_file() and fnmatch.fnmatch(p.name.lower(), pat):
                        try:
                            matches.append(str(p.relative_to(roots[0])))
                        except ValueError:  # inside an allowed root outside the workspace
                            matches.append(str(p))
                return ToolResult(ok=True, output="\n".join(matches) or "(no matches)")
            return ToolResult(ok=False, error=f"unknown action '{action}'")
        except PermissionError as e:
            return ToolResult(ok=False, error=str(e))
        except Exception as e:
            return ToolResult(ok=False, error=f"{type(e).__name__}: {e}")
