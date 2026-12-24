"""Terminal tool: approval-gated shell with timeout and scrubbed environment."""
from __future__ import annotations

import asyncio
import os
import re
import shlex
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from kai_core.tools import Tool, ToolContext
from kai_core.types import ToolResult

SECRET_ENV = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|COOKIE|CREDENTIAL|AUTH)", re.IGNORECASE)

# Agent jobs yield CPU to the gateway/server: a busy build or test run must not make
# KAI's own server sluggish. It is a share, not a cap: idle cores are still used fully.
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
CREATE_NO_WINDOW = 0x08000000
_AGENT_JOB_NICE = 10
_SERVER_COMMAND_RE = re.compile(
    r"(?:^|[;&|]\s*)(?:kai(?:\.exe)?\s+serve\b|uvicorn\b|python[\w.]*\s+-m\s+(?:kai_api|kai_gateway|uvicorn)\b)",
    re.IGNORECASE,
)


def child_priority_enabled() -> bool:
    """KAI_CHILD_PRIORITY=normal turns the lowering off (default: enabled)."""
    return (os.environ.get("KAI_CHILD_PRIORITY") or "").strip().lower() not in ("normal", "off", "0", "none")


def starts_server_command(command: str) -> bool:
    """True for shell commands that start/gateway our own server (must stay normal priority)."""
    return bool(_SERVER_COMMAND_RE.search(command or ""))


def _win_creationflags() -> int:
    flags = CREATE_NO_WINDOW
    if child_priority_enabled():
        flags |= BELOW_NORMAL_PRIORITY_CLASS
    return flags


def agent_job_prefix(command: str = "", *, program: str = "") -> list[str]:
    """argv prefix that starts an agent command at lower CPU priority on POSIX.

    Uses ``nice -n 10``: it execs in place (same pid, exit code, stdio) and the whole
    process tree inherits it; no preexec_fn (unsafe in threaded servers). Empty on
    Windows (creation flags do the job), when disabled, when ``nice`` is missing, when
    ``program`` does not exist (let the spawn fail and name it), or for a command that
    starts KAI's own server.
    """
    if sys.platform == "win32" or not child_priority_enabled():
        return []
    if command and starts_server_command(command):
        return []
    if program:
        exists = os.path.exists(program) if os.path.isabs(program) else bool(shutil.which(program))
        if not exists:
            return []
    nice = shutil.which("nice")
    if not nice:
        return []
    return [nice, "-n", str(_AGENT_JOB_NICE)]


def scrubbed_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not SECRET_ENV.search(k)}
    env["KAI_TERMINAL"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _decode(data: bytes | None) -> str:
    if not data:
        return ""
    return data.decode("utf-8", errors="replace")


async def _terminate_tree(proc: asyncio.subprocess.Process) -> None:
    """Kill a process and its children (cmd.exe children survive proc.kill on Windows)."""
    if proc.returncode is not None:
        return
    if sys.platform == "win32":
        try:
            killer = await asyncio.create_subprocess_exec(
                "taskkill", "/F", "/T", "/PID", str(proc.pid),
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
                creationflags=0x08000000,
            )
            await asyncio.wait_for(killer.wait(), timeout=5)
        except Exception:
            pass
    else:
        try:
            import signal
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            pass
    try:
        proc.kill()
    except (ProcessLookupError, Exception):
        pass
    try:
        await asyncio.wait_for(proc.wait(), timeout=5)
    except Exception:
        pass


async def run_process(cmd: list[str] | str, *, cwd: str, timeout: float, shell: bool = False,
                      cancel_event: Any | None = None) -> ToolResult:
    kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = _win_creationflags()  # no window + below-normal priority
    else:
        kwargs["start_new_session"] = True  # own process group, so the whole tree can be killed
    lowered = False
    if shell:
        command = str(cmd)
        prefix = agent_job_prefix(command)
        if prefix:
            command = " ".join(shlex.quote(p) for p in prefix) + " " + command
            lowered = True
        proc = await asyncio.create_subprocess_shell(
            command, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, cwd=cwd, env=scrubbed_env(), **kwargs,
        )
    else:
        argv = [cmd] if isinstance(cmd, str) else list(cmd)
        prefix = agent_job_prefix(program=argv[0] if argv else "")
        if prefix:
            argv = [*prefix, *argv]
            lowered = True
        proc = await asyncio.create_subprocess_exec(
            *argv, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, cwd=cwd, env=scrubbed_env(), **kwargs,
        )
    if sys.platform != "win32" and not lowered and child_priority_enabled():
        try:
            os.setpriority(os.PRIO_PROCESS, proc.pid, _AGENT_JOB_NICE)
        except Exception:
            pass  # best effort: never fail a command because priority could not be lowered
    comm = asyncio.ensure_future(proc.communicate())
    deadline = time.monotonic() + timeout
    timed_out = False
    was_cancelled = False
    try:
        while not comm.done():
            if cancel_event is not None and cancel_event.is_set():
                was_cancelled = True
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            await asyncio.wait({comm}, timeout=min(0.2, remaining))
    finally:
        if (timed_out or was_cancelled or comm.cancelled()) and not comm.done():
            await _terminate_tree(proc)
            try:
                await asyncio.wait_for(asyncio.shield(comm), timeout=5)
            except Exception:
                comm.cancel()
    if timed_out:
        return ToolResult(ok=False, error=f"command timed out after {timeout:.0f}s")
    if was_cancelled:
        return ToolResult(ok=False, error="command cancelled", metadata={"cancelled": True})
    try:
        out_b, err_b = comm.result()
    except Exception as e:
        return ToolResult(ok=False, error=f"command failed: {type(e).__name__}: {e}")
    out = _decode(out_b)
    err = _decode(err_b)
    code = proc.returncode or 0
    combined = out + (("\n[stderr]\n" + err) if err else "")
    if len(combined) > 20000:
        combined = combined[:20000] + "\n...[truncated]"
    return ToolResult(ok=code == 0, output=combined, error=("" if code == 0 else f"exit code {code}"), metadata={"returncode": code})


class TerminalTool(Tool):
    name = "terminal"
    description = "Run a command inside the workspace via the configured terminal backend. Requires user approval; destructive commands are blocked."
    permission = "execute"
    timeout = 60.0
    parameters = {
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "Shell command to run"},
            "cwd": {"type": "string", "description": "Optional working folder relative to workspace"},
            "timeout": {"type": "number", "description": "Seconds (max 120)", "default": 30},
        },
        "required": ["command"],
        "additionalProperties": False,
    }

    def __init__(self, settings_getter: Any = None) -> None:
        self._settings_getter = settings_getter

    def _settings(self) -> dict[str, Any]:
        try:
            value = self._settings_getter() if callable(self._settings_getter) else {}
            return value if isinstance(value, dict) else {}
        except Exception:
            return {}

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        command = str(args.get("command") or "").strip()
        if not command:
            return ToolResult(ok=False, error="command is required")
        root = Path(ctx.workspace).resolve()
        cwd = root
        if args.get("cwd"):
            cwd = (root / str(args["cwd"])).resolve()
            try:
                cwd.relative_to(root)
            except ValueError:
                return ToolResult(ok=False, error="cwd is outside the workspace")
            if not cwd.is_dir():
                return ToolResult(ok=False, error=f"cwd not found: {args['cwd']}")
        timeout = max(1.0, min(float(args.get("timeout") or 30), 120.0))
        settings = self._settings()
        backend = str(settings.get("terminal_backend") or "local").strip().lower()
        if backend and backend != "local":
            from ..terminal_backends import run_terminal_backend
            return await run_terminal_backend(command, cwd, timeout, settings=settings,
                                              workspace=root, cancel_event=ctx.cancel_event)
        return await run_process(command, cwd=str(cwd), timeout=timeout, shell=True, cancel_event=ctx.cancel_event)
