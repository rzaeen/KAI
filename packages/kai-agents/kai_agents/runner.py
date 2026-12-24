"""TaskGraphRunner: bounded parallel DAG execution with evidence gating and stop."""
from __future__ import annotations

import asyncio
import inspect
import json
import time
import uuid
from contextlib import suppress
from typing import Any, Awaitable, Callable

from .graph import GraphNode, TaskGraph
from .store import PlanNotFound, PlanStore, TERMINAL_RUN_STATUSES

NodeRunner = Callable[..., Any]

DEFAULT_DEPENDENCY_OUTPUT_CHARS = 4000


class TaskGraphRunner:
    def __init__(self, store: PlanStore, runner: NodeRunner | None = None, *,
                 node_runner: NodeRunner | None = None,
                 dependency_output_chars: int = DEFAULT_DEPENDENCY_OUTPUT_CHARS) -> None:
        self.store = store
        self.runner = node_runner or runner
        try:
            self.dependency_output_chars = max(100, min(20000, int(dependency_output_chars)))
        except (TypeError, ValueError):
            self.dependency_output_chars = DEFAULT_DEPENDENCY_OUTPUT_CHARS
        self._tasks: dict[int, asyncio.Task] = {}
        self._stop_events: dict[int, asyncio.Event] = {}

    # ------------------------------------------------------------ prompt/result helpers
    def build_node_prompt(self, graph: TaskGraph, node: GraphNode,
                          dependency_outputs: dict[str, str] | None = None) -> str:
        """Build the child prompt with goal + node + ONLY declared dependency outputs."""
        deps = dependency_outputs or {}
        node_map = graph.node_map()
        parts = [
            f"Goal:\n{graph.goal}",
            f"Node: {node.title} ({node.id})",
            f"Task:\n{node.prompt}",
        ]
        if node.depends_on:
            parts.append("Declared dependency outputs (use only these):")
            for dep_id in node.depends_on:
                raw = str(deps.get(dep_id) or "")
                if len(raw) > self.dependency_output_chars:
                    raw = raw[: self.dependency_output_chars] + "\n...[dependency output truncated]"
                dep_node = node_map.get(dep_id)
                title = dep_node.title if dep_node is not None else dep_id
                parts.append(f"### {title} ({dep_id})\n{raw}")
        else:
            parts.append("Dependencies: none")
        return "\n\n".join(parts)

    async def _call_runner(self, prompt: str, session_id: str, node: GraphNode) -> Any:
        if self.runner is None:
            raise RuntimeError("TaskGraphRunner has no node runner configured")
        fn = self.runner
        positional: list[Any] = [prompt, session_id]
        has_varargs = False
        try:
            sig = inspect.signature(fn)
            params = list(sig.parameters.values())
            has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
            positional_params = [
                p for p in params
                if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
            ]
            count = len(positional_params)
        except (TypeError, ValueError):
            count = 2
        if has_varargs:
            call_args = [prompt, session_id, node.to_dict()]
        elif count <= 0:
            call_args = []
        elif count == 1:
            call_args = [prompt]
        elif count == 2:
            call_args = [prompt, session_id]
        else:
            call_args = [prompt, session_id, node.to_dict()]
        result = fn(*call_args)
        if inspect.isawaitable(result):
            result = await result
        return result

    def _normalize_result(self, node: GraphNode, result: Any) -> dict[str, Any]:
        if isinstance(result, dict):
            output = result.get("output")
            if output is None:
                output = result.get("content", "")
            output = "" if output is None else str(output)
            error = str(result.get("error") or "")
            evidence_status = str(result.get("evidence_status") or "")
            if "ok" in result:
                ok = bool(result.get("ok"))
            elif "success" in result:
                ok = bool(result.get("success"))
            else:
                ok = not bool(error)
        elif isinstance(result, str):
            ok, output, error, evidence_status = True, result, "", ""
        elif result is None:
            ok, output, error, evidence_status = False, "", "node returned no result", ""
        else:
            ok, output, error, evidence_status = True, str(result), "", ""
        if node.verify and not (ok and evidence_status == "verified"):
            if ok:
                error = (
                    f"verification node '{node.id}' requires evidence_status=verified "
                    f"(got '{evidence_status or 'missing'}')"
                )
            else:
                base = error or "no evidence"
                error = (
                    f"verification node '{node.id}' failed "
                    f"(requires evidence_status=verified): {base}"
                )
            ok = False
        return {
            "ok": bool(ok),
            "output": output,
            "error": error,
            "evidence_status": evidence_status,
        }

    # ------------------------------------------------------------ lifecycle
    def active_run_ids(self) -> list[int]:
        return [rid for rid, task in self._tasks.items() if not task.done()]

    def start(self, run_id: int) -> asyncio.Task:
        rid = int(run_id)
        existing = self._tasks.get(rid)
        if existing is not None and not existing.done():
            return existing
        plan = self.store.get_plan(rid)
        if plan is None:
            raise PlanNotFound(f"plan '{rid}' not found")
        self.store.prepare_run(rid)
        self.store.update_run(rid, status="running", error="")
        stop_event = asyncio.Event()
        self._stop_events[rid] = stop_event
        task = asyncio.create_task(self._execute_plan(rid, stop_event), name=f"kai-plan-{rid}")
        self._tasks[rid] = task

        def _cleanup(done_task: asyncio.Task, key: int = rid) -> None:
            if self._tasks.get(key) is done_task:
                self._tasks.pop(key, None)
                self._stop_events.pop(key, None)

        task.add_done_callback(_cleanup)
        return task

    async def run(self, run_id: int) -> dict[str, Any]:
        rid = int(run_id)
        task = self.start(rid)
        try:
            await task
        except asyncio.CancelledError:
            self._mark_stopped(rid, "plan cancelled")
        return self.store.get_plan(rid) or {}

    def _mark_stopped(self, run_id: int, error: str = "plan stopped") -> None:
        plan = self.store.get_plan(run_id)
        if plan is None:
            return
        now = time.time()
        for node in plan["nodes"]:
            if node["status"] in ("pending", "running"):
                self.store.update_node(
                    run_id, node["node_id"], status="skipped", error=error, finished_at=now
                )
        if plan["status"] not in TERMINAL_RUN_STATUSES:
            self.store.update_run(run_id, status="stopped", error=error)

    async def stop(self, run_id: int) -> dict[str, Any]:
        rid = int(run_id)
        plan = self.store.get_plan(rid)
        if plan is None:
            raise PlanNotFound(f"plan '{rid}' not found")
        if plan["status"] in TERMINAL_RUN_STATUSES:
            return plan
        event = self._stop_events.get(rid)
        if event is not None:
            event.set()
        task = self._tasks.get(rid)
        if task is not None and not task.done():
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=10.0)
            except asyncio.TimeoutError:
                task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await task
            except (asyncio.CancelledError, Exception):
                pass
        current = self.store.get_plan(rid)
        if current is not None and current["status"] not in TERMINAL_RUN_STATUSES:
            self._mark_stopped(rid)
        return self.store.get_plan(rid) or {}

    async def stop_all(self) -> None:
        active = [(rid, task) for rid, task in self._tasks.items() if not task.done()]
        for rid, _ in active:
            event = self._stop_events.get(rid)
            if event is not None:
                event.set()
        for _, task in active:
            task.cancel()
        if active:
            await asyncio.gather(*[task for _, task in active], return_exceptions=True)
        for rid, _ in active:
            current = self.store.get_plan(rid)
            if current is not None and current["status"] not in ("completed", "verified", "reported_done", "failed"):
                now = time.time()
                message = "interrupted: process stopped before the plan finished; manual re-run required"
                for node in current.get("nodes") or []:
                    if node["status"] in ("pending", "running") or (
                        node["status"] == "skipped" and "interrupted" not in str(node.get("error") or "").lower()
                    ):
                        self.store.update_node(
                            rid, node["node_id"], status="skipped", error=message,
                            finished_at=node.get("finished_at") or now,
                        )
                self.store.update_run(rid, status="interrupted", error=message)

    async def _run_node(self, node: GraphNode, prompt: str, session_id: str) -> dict[str, Any]:
        try:
            result = await self._call_runner(prompt, session_id, node)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            result = {"ok": False, "output": "", "error": f"{type(exc).__name__}: {exc}", "evidence_status": ""}
        return self._normalize_result(node, result)

    async def _record_result(self, run_id: int, node: GraphNode, result: dict[str, Any],
                             statuses: dict[str, str], outputs: dict[str, str]) -> None:
        now = time.time()
        if result["ok"]:
            statuses[node.id] = "done"
            outputs[node.id] = result["output"]
            self.store.update_node(
                run_id, node.id, status="done", output=result["output"], error="",
                evidence_status=result["evidence_status"], finished_at=now,
            )
        else:
            statuses[node.id] = "failed"
            self.store.update_node(
                run_id, node.id, status="failed", output=result["output"],
                error=result["error"] or "node failed", evidence_status=result["evidence_status"],
                finished_at=now,
            )

    # ------------------------------------------------------------ execution
    async def _execute_plan(self, run_id: int, stop_event: asyncio.Event) -> dict[str, Any]:
        plan = self.store.get_plan(run_id)
        if plan is None:
            raise PlanNotFound(f"plan '{run_id}' not found")
        graph = self.store.get_graph(run_id)
        nodes = graph.nodes
        node_map = graph.node_map()
        statuses: dict[str, str] = {n.id: "pending" for n in nodes}
        outputs: dict[str, str] = {}
        running: dict[str, asyncio.Task] = {}
        stopped = False

        try:
            while True:
                if stop_event.is_set():
                    stopped = True
                    break
                # Propagate failures: any pending node with failed/skipped parent is skipped.
                changed = True
                while changed:
                    changed = False
                    for node in nodes:
                        if statuses[node.id] != "pending":
                            continue
                        bad_dep = next(
                            (d for d in node.depends_on if statuses.get(d) in ("failed", "skipped")),
                            None,
                        )
                        if bad_dep is not None:
                            statuses[node.id] = "skipped"
                            self.store.update_node(
                                run_id, node.id, status="skipped",
                                error=f"dependency '{bad_dep}' did not complete", finished_at=time.time(),
                            )
                            changed = True

                ready = [
                    node for node in nodes
                    if statuses[node.id] == "pending"
                    and all(statuses.get(dep) == "done" for dep in node.depends_on)
                ]
                slots = max(0, graph.max_parallel - len(running))
                for node in ready[:slots]:
                    statuses[node.id] = "running"
                    now = time.time()
                    self.store.update_node(
                        run_id, node.id, status="running", started_at=now,
                        output="", error="", evidence_status="",
                    )
                    dep_outputs = {dep: outputs.get(dep, "") for dep in node.depends_on}
                    prompt = self.build_node_prompt(graph, node, dep_outputs)
                    session_id = f"plan-{run_id}-{node.id}-{uuid.uuid4().hex[:6]}"
                    running[node.id] = asyncio.create_task(
                        self._run_node(node, prompt, session_id), name=f"kai-plan-{run_id}-{node.id}"
                    )

                if not running:
                    if all(statuses[n.id] in ("done", "failed", "skipped") for n in nodes):
                        break
                    # Safety net (should be unreachable after graph validation).
                    for node in nodes:
                        if statuses[node.id] == "pending":
                            statuses[node.id] = "failed"
                            self.store.update_node(
                                run_id, node.id, status="failed",
                                error="dependency resolution failed", finished_at=time.time(),
                            )
                    break

                stop_wait = asyncio.create_task(stop_event.wait())
                try:
                    await asyncio.wait(
                        set(running.values()) | {stop_wait}, return_when=asyncio.FIRST_COMPLETED
                    )
                finally:
                    if not stop_wait.done():
                        stop_wait.cancel()
                    with suppress(asyncio.CancelledError):
                        await stop_wait

                if stop_event.is_set():
                    stopped = True
                    break

                for node_id, task in list(running.items()):
                    if task.done():
                        running.pop(node_id, None)
                        node = node_map[node_id]
                        try:
                            result = task.result()
                        except asyncio.CancelledError:
                            result = {
                                "ok": False, "output": "", "error": "node task cancelled",
                                "evidence_status": "",
                            }
                        except Exception as exc:
                            result = {
                                "ok": False, "output": "",
                                "error": f"{type(exc).__name__}: {exc}", "evidence_status": "",
                            }
                        await self._record_result(run_id, node, result, statuses, outputs)

            if stopped:
                for task in list(running.values()):
                    if not task.done():
                        task.cancel()
                if running:
                    await asyncio.gather(*running.values(), return_exceptions=True)
                running.clear()
                now = time.time()
                for node in nodes:
                    if statuses[node.id] not in ("done", "failed", "skipped"):
                        statuses[node.id] = "skipped"
                        self.store.update_node(
                            run_id, node.id, status="skipped", error="plan stopped", finished_at=now
                        )
                self.store.update_run(run_id, status="stopped", error="plan stopped")
                return self.store.get_plan(run_id) or {}

            failed = [n for n in nodes if statuses[n.id] == "failed"]
            verify_nodes = [n for n in nodes if n.verify]
            if failed:
                first = failed[0]
                saved = self.store.get_node(run_id, first.id) or {}
                error = f"node '{first.id}' failed: {saved.get('error') or 'failed'}"
                self.store.update_run(run_id, status="failed", error=error)
            elif verify_nodes:
                self.store.update_run(run_id, status="verified", error="")
            else:
                self.store.update_run(run_id, status="completed", error="")
            return self.store.get_plan(run_id) or {}
        except asyncio.CancelledError:
            for task in list(running.values()):
                if not task.done():
                    task.cancel()
            if running:
                await asyncio.gather(*running.values(), return_exceptions=True)
            running.clear()
            now = time.time()
            for node in nodes:
                if statuses.get(node.id) not in ("done", "failed", "skipped"):
                    statuses[node.id] = "skipped"
                    self.store.update_node(
                        run_id, node.id, status="skipped", error="plan cancelled", finished_at=now
                    )
            self.store.update_run(run_id, status="stopped", error="plan cancelled")
            raise
        finally:
            # Ensure no child task leaks if anything unexpected happened.
            for task in list(running.values()):
                if not task.done():
                    task.cancel()


__all__ = ["TaskGraphRunner", "NodeRunner", "DEFAULT_DEPENDENCY_OUTPUT_CHARS"]
