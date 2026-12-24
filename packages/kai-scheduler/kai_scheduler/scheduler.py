"""Async scheduler loop: claims due tasks and runs them at-most-once."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Awaitable, Callable

from .store import SchedulerStore, TaskRow, compute_next

Executor = Callable[[TaskRow], Awaitable[str]]

logger = logging.getLogger(__name__)


class Scheduler:
    def __init__(self, store: SchedulerStore, executor: Executor, *, tick_interval: float = 1.0) -> None:
        self.store = store
        self.executor = executor
        self.tick_interval = tick_interval
        self._task: asyncio.Task[None] | None = None
        self._running_ids: set[int] = set()
        self._stopping = False
        self.on_run: Callable[[dict[str, Any]], Awaitable[None] | None] | None = None
        self.on_deliver: Callable[[TaskRow, dict[str, Any]], Awaitable[Any]] | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        self._stopping = False
        if not self.running:
            # Resolve anything a dead process left 'running' before ticking again.
            try:
                recovered = self.store.recover_interrupted()
                if recovered:
                    logger.warning("scheduler recovered %d interrupted task(s); not re-run", recovered)
            except Exception:
                logger.exception("scheduler recovery failed")
            self._task = asyncio.create_task(self._loop(), name="kai-scheduler")

    async def stop(self) -> None:
        self._stopping = True
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("scheduler tick failed; will retry next tick")
            await asyncio.sleep(self.tick_interval)

    async def tick(self, now: float | None = None) -> int:
        """Claim and run all due tasks once. Returns the number of tasks executed."""
        now = now or time.time()
        count = 0
        for task in self.store.due_tasks(now):
            if task.id in self._running_ids:
                continue
            # Declared missed-run policy: "skip" records a missed run and reschedules
            # without executing when the task is overdue beyond its grace window.
            if (getattr(task, "missed_policy", "run_once") == "skip"
                    and task.next_run_at is not None
                    and now - float(task.next_run_at) > int(getattr(task, "missed_grace_seconds", 60) or 0)):
                if not self.store.claim_task(task.id):
                    continue
                finished = time.time()
                next_run = None if task.schedule_type == "webhook" else compute_next(
                    task.schedule_type, task.schedule_expr, after=finished)
                self.store.mark_finished(task.id, next_run_at=next_run, status="active", run_at=finished)
                run_id = self.store.add_run(
                    task.id, float(task.next_run_at), finished, "missed", "",
                    "missed run skipped by policy 'skip' (grace window exceeded)",
                )
                record = {"id": run_id, "task_id": task.id, "task_name": task.name,
                          "status": "missed", "output": "", "error": "missed run skipped by policy 'skip'",
                          "started_at": float(task.next_run_at), "finished_at": finished}
                if self.on_run is not None:
                    try:
                        res = self.on_run(record)
                        if asyncio.iscoroutine(res):
                            await res
                    except Exception:
                        logger.exception("scheduler on_run callback failed")
                continue
            # At-most-once: the claim clears next_run_at and flips status to 'running'
            # BEFORE any side effect. A crash mid-run never re-fires the task.
            if not self.store.claim_task(task.id):
                continue
            self._running_ids.add(task.id)
            try:
                await self._execute_claimed(task, now, prior_status="active")
                count += 1
            finally:
                self._running_ids.discard(task.id)
        try:
            await self._retry_due_deliveries(now)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("scheduler delivery retry pass failed")
        return count

    async def run_task(self, task: TaskRow, now: float | None = None) -> dict[str, Any]:
        """Run one task now (manual run-now). Refuses a task that is already running."""
        if task.id in self._running_ids:
            raise RuntimeError("task is already running")
        prior_status = task.status
        if not self.store.claim_task(task.id, allow_states=("active", "paused", "failed", "completed", "cancelled")):
            raise RuntimeError("task is already running")
        self._running_ids.add(task.id)
        try:
            return await self._execute_claimed(task, now or time.time(), prior_status=prior_status)
        finally:
            self._running_ids.discard(task.id)

    async def run_now(self, task_id: int) -> dict[str, Any] | None:
        """Manual trigger by id; None when the task does not exist."""
        task = self.store.get_task(task_id)
        if task is None:
            return None
        return await self.run_task(task)

    async def _execute_claimed(self, task: TaskRow, now: float | None, *, prior_status: str) -> dict[str, Any]:
        started = time.time()
        status, output, error = "success", "", ""
        try:
            output = await self.executor(task)
        except asyncio.CancelledError:
            if self._stopping:
                status = "interrupted"
                error = "interrupted: process stopped before completion; not re-run (at-most-once)"
            else:
                status, error = "cancelled", "task cancelled"
            finished = time.time()
            self._finalize(task, prior_status=prior_status, finished=finished, status=status)
            self.store.add_run(task.id, started, finished, status, output, error)
            raise
        except Exception as e:
            status, error = "failed", f"{type(e).__name__}: {e}"
        finished = time.time()
        self._finalize(task, prior_status=prior_status, finished=finished, status=status)
        run_id = self.store.add_run(task.id, started, finished, status, output, error)
        record = {"id": run_id, "task_id": task.id, "task_name": task.name, "status": status,
                  "output": output, "error": error, "started_at": started, "finished_at": finished}
        if self.on_run is not None:
            try:
                res = self.on_run(record)
                if asyncio.iscoroutine(res):
                    await res
            except Exception:
                logger.exception("scheduler on_run callback failed")
        channel = str(getattr(task, "delivery_channel", "") or "").strip()
        if channel and status == "success" and self.on_deliver is not None:
            target = str(getattr(task, "delivery_target", "") or "").strip()
            max_attempts = int(getattr(task, "delivery_max_attempts", 3) or 3)
            backoff = float(getattr(task, "delivery_retry_backoff", 30.0) or 0.0)
            delivery_id = self.store.claim_delivery(run_id, task.id, channel, target, max_attempts=max_attempts)
            if delivery_id is not None:
                ok, err = False, ""
                try:
                    res = await self.on_deliver(task, record)
                    if isinstance(res, dict):
                        ok = bool(res.get("ok"))
                        err = str(res.get("error") or ("delivery failed" if not ok else ""))
                    else:
                        ok, err = bool(res), ("" if res else "delivery failed")
                except Exception as exc:
                    ok, err = False, f"delivery failed ({type(exc).__name__})"
                if ok:
                    self.store.finish_delivery(delivery_id, True, "")
                else:
                    self.store.record_delivery_failure(delivery_id, err, now=finished, backoff=backoff)
                record["delivery"] = {"channel": channel, "target": target, "ok": ok, "error": err or None}
        return record

    async def _retry_due_deliveries(self, now: float) -> int:
        if self.on_deliver is None:
            return 0
        count = 0
        for row in self.store.due_deliveries(now):
            did = int(row["id"])
            if not self.store.claim_retry_delivery(did, now):
                continue
            task = self.store.get_task(int(row["task_id"]))
            if task is None:
                self.store.record_delivery_failure(did, "task no longer exists", now=now, backoff=0.0)
                continue
            run = self.store.get_run(int(row["run_id"])) or {}
            record = {"id": int(row["run_id"]), "task_id": task.id, "task_name": task.name,
                      "status": run.get("status", "success"), "output": run.get("output", ""),
                      "error": run.get("error", ""), "started_at": run.get("started_at"),
                      "finished_at": run.get("finished_at")}
            ok, err = False, ""
            try:
                res = await self.on_deliver(task, record)
                if isinstance(res, dict):
                    ok = bool(res.get("ok"))
                    err = str(res.get("error") or ("delivery failed" if not ok else ""))
                else:
                    ok, err = bool(res), ("" if res else "delivery failed")
            except Exception as exc:
                ok, err = False, f"delivery failed ({type(exc).__name__})"
            if ok:
                self.store.finish_delivery(did, True, "")
            else:
                self.store.record_delivery_failure(did, err, now=now,
                                                    backoff=float(getattr(task, "delivery_retry_backoff", 30.0) or 0.0))
            count += 1
        return count

    def _finalize(self, task: TaskRow, *, prior_status: str, finished: float, status: str) -> None:
        if task.schedule_type == "webhook":
            # Webhook tasks stay callable; a manual pause stays paused.
            new_state = "paused" if prior_status == "paused" else "active"
            next_run = None
        elif task.schedule_type == "once":
            new_state = "completed" if status == "success" else "failed"
            next_run = None
        elif prior_status == "paused":
            # A manual run of a paused task must not silently resume it.
            new_state = "paused"
            next_run = compute_next(task.schedule_type, task.schedule_expr, after=finished)
        else:
            new_state = "active"
            next_run = compute_next(task.schedule_type, task.schedule_expr, after=finished)
        self.store.mark_finished(task.id, next_run_at=next_run, status=new_state, run_at=finished)
