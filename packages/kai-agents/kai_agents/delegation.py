"""Subagent delegation: isolated child runs, bounded parallelism, timeouts."""
from __future__ import annotations

import asyncio
import inspect
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from kai_core.tools import Tool, ToolContext
from kai_core.types import ToolResult

ChildRunner = Callable[[str, str], Awaitable[str]]


@dataclass
class DelegationLimits:
    max_parallel: int = 3
    max_tasks: int = 6
    timeout_seconds: float = 120.0


@dataclass
class DelegationResult:
    task: str
    ok: bool
    output: str = ""
    error: str = ""
    child_session_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"task": self.task, "ok": self.ok, "output": self.output, "error": self.error, "child_session_id": self.child_session_id}


class DelegationManager:
    def __init__(self, runner: ChildRunner, limits: DelegationLimits | None = None) -> None:
        self.runner = runner
        self.limits = limits or DelegationLimits()
        self._active: dict[str, dict[str, Any]] = {}

    def active_agents(self) -> list[dict[str, Any]]:
        """Snapshot of real in-flight subagent child runs (for /agents)."""
        return [dict(item) for item in list(self._active.values())]

    def _call_runner(self, task: str, child_id: str, profile: str | None) -> Any:
        fn = self.runner
        if profile is None:
            return fn(task, child_id)
        try:
            sig = inspect.signature(fn)
            params = list(sig.parameters.values())
            has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
            has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params)
            positional = [p for p in params if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)]
            if "profile_name" in sig.parameters or has_varkw:
                return fn(task, child_id, profile_name=profile)
            if has_varargs or len(positional) >= 3:
                return fn(task, child_id, profile)
        except (TypeError, ValueError):
            pass
        return fn(task, child_id)

    async def _run_one(self, task: str, parent_session_id: str, sem: asyncio.Semaphore,
                       profile: str | None = None) -> DelegationResult:
        child_id = f"{parent_session_id}-sub-{uuid.uuid4().hex[:8]}"
        async with sem:
            self._active[child_id] = {
                "id": child_id,
                "task": str(task or "")[:160],
                "parent_session_id": str(parent_session_id or ""),
                "profile": str(profile or "default"),
                "started_at": time.time(),
                "status": "running",
            }
            try:
                call = self._call_runner(task, child_id, profile)
                if inspect.isawaitable(call):
                    output = await asyncio.wait_for(call, timeout=self.limits.timeout_seconds)
                else:
                    output = call
                return DelegationResult(task=task, ok=True, output=output, child_session_id=child_id)
            except asyncio.TimeoutError:
                return DelegationResult(task=task, ok=False, error=f"subagent timed out after {self.limits.timeout_seconds:.0f}s", child_session_id=child_id)
            except Exception as e:
                return DelegationResult(task=task, ok=False, error=f"{type(e).__name__}: {e}", child_session_id=child_id)
            finally:
                self._active.pop(child_id, None)

    async def run_parallel(self, tasks: list[str], parent_session_id: str, *,
                           profile: str | None = None) -> list[DelegationResult]:
        clean = [t.strip() for t in tasks if t and t.strip()]
        if not clean:
            return []
        if len(clean) > self.limits.max_tasks:
            raise ValueError(f"too many parallel tasks (max {self.limits.max_tasks})")
        sem = asyncio.Semaphore(self.limits.max_parallel)
        return list(await asyncio.gather(*[self._run_one(t, parent_session_id, sem, profile=profile) for t in clean]))


class DelegateTaskTool(Tool):
    name = "delegate_task"
    description = ("Delegate one or more self-contained tasks to subagents that work in parallel and return their answers. "
                   "Use for independent research or multi-part work. Subagents cannot delegate further.")
    permission = "read"
    timeout = 130.0
    parameters = {
        "type": "object",
        "properties": {
            "task": {"type": "string", "description": "A single self-contained task"},
            "tasks": {"type": "array", "items": {"type": "string"}, "description": "Several independent tasks to run in parallel"},
        },
        "additionalProperties": False,
    }

    def __init__(self, manager: DelegationManager) -> None:
        self.manager = manager

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        tasks: list[str] = []
        if args.get("task"):
            tasks.append(str(args["task"]))
        tasks.extend(str(t) for t in (args.get("tasks") or []) if str(t).strip())
        if not tasks:
            return ToolResult(ok=False, error="provide 'task' or 'tasks'")
        profile = args.get("profile")
        profile_name = str(profile).strip() if isinstance(profile, str) and str(profile).strip() else None
        try:
            if profile_name:
                results = await self.manager.run_parallel(tasks, ctx.session_id or "default", profile=profile_name)
            else:
                results = await self.manager.run_parallel(tasks, ctx.session_id or "default")
        except ValueError as e:
            return ToolResult(ok=False, error=str(e))
        lines = []
        for i, r in enumerate(results, 1):
            if r.ok:
                lines.append(f"### Task {i}: {r.task}\n{r.output}")
            else:
                lines.append(f"### Task {i}: {r.task}\nFAILED: {r.error}")
        return ToolResult(
            ok=all(r.ok for r in results),
            output="\n\n".join(lines),
            error="" if all(r.ok for r in results) else "one or more subagents failed",
            metadata={"results": [r.to_dict() for r in results]},
        )
