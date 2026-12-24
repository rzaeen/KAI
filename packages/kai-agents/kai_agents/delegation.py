"""Subagent delegation: isolated child runs, bounded parallelism, timeouts."""
from __future__ import annotations

import asyncio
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
        """Snapshot of real in-flight subagent child runs (for TUI /agents)."""
        return [dict(item) for item in list(self._active.values())]

    async def _run_one(self, task: str, parent_session_id: str, sem: asyncio.Semaphore) -> DelegationResult:
        child_id = f"{parent_session_id}-sub-{uuid.uuid4().hex[:8]}"
        async with sem:
            self._active[child_id] = {
                "id": child_id,
                "task": str(task or "")[:160],
                "parent_session_id": str(parent_session_id or ""),
                "started_at": time.time(),
                "status": "running",
            }
            try:
                output = await asyncio.wait_for(self.runner(task, child_id), timeout=self.limits.timeout_seconds)
                return DelegationResult(task=task, ok=True, output=output, child_session_id=child_id)
            except asyncio.TimeoutError:
                return DelegationResult(task=task, ok=False, error=f"subagent timed out after {self.limits.timeout_seconds:.0f}s", child_session_id=child_id)
            except Exception as e:
                return DelegationResult(task=task, ok=False, error=f"{type(e).__name__}: {e}", child_session_id=child_id)
            finally:
                self._active.pop(child_id, None)

    async def run_parallel(self, tasks: list[str], parent_session_id: str) -> list[DelegationResult]:
        clean = [t.strip() for t in tasks if t and t.strip()]
        if not clean:
            return []
        if len(clean) > self.limits.max_tasks:
            raise ValueError(f"too many parallel tasks (max {self.limits.max_tasks})")
        sem = asyncio.Semaphore(self.limits.max_parallel)
        return list(await asyncio.gather(*[self._run_one(t, parent_session_id, sem) for t in clean]))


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
        try:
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
