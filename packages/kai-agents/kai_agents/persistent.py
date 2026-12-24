"""Persistent goals: bounded rounds, evidence-gated completion, pause/resume/stop."""
from __future__ import annotations

import asyncio
import inspect
import json
import re
import time
import uuid
from contextlib import suppress
from typing import Any, Callable

from .store import (
    DEFAULT_GOAL_MAX_ROUNDS,
    DEFAULT_GOAL_MAX_SECONDS,
    DEFAULT_GOAL_MAX_TOKENS,
    GOAL_APPROACHES,
    GOAL_STATUSES,
    TERMINAL_GOAL_STATUSES,
    GoalNotFound,
    GoalValidationError,
    PlanStore,
    validate_goal_input,
)

GoalNodeRunner = Callable[..., Any]

APPROACH_INSTRUCTIONS: dict[str, str] = {
    "direct": (
        "Work directly and efficiently toward the goal. Use tools to produce real evidence "
        "and explicitly verify the done criteria before finishing."
    ),
    "stepwise": (
        "Break the work into explicit numbered steps. Perform and check each step in order, "
        "then run a concrete verification of the done criteria before finishing."
    ),
    "verify-first": (
        "Start by defining the exact verification check for the done criteria (a tool command "
        "or test). Then do the work and run that verification before finishing."
    ),
}

MAX_SUMMARY_CHARS = 1000


class PersistentGoalRunner:
    def __init__(self, store: PlanStore, runner: GoalNodeRunner | None = None, *,
                 node_runner: GoalNodeRunner | None = None,
                 child_runner: GoalNodeRunner | None = None,
                 summary_chars: int = MAX_SUMMARY_CHARS) -> None:
        self.store = store
        self.runner = node_runner or child_runner or runner
        self.summary_chars = max(100, min(4000, int(summary_chars or MAX_SUMMARY_CHARS)))
        self._tasks: dict[int, asyncio.Task] = {}
        self._pause_requested: set[int] = set()
        self._stopping: set[int] = set()

    # ------------------------------------------------------------ CRUD wrappers
    def create_goal(self, goal: Any, done_criteria: Any, *,
                    max_rounds: Any = DEFAULT_GOAL_MAX_ROUNDS,
                    max_seconds: Any = DEFAULT_GOAL_MAX_SECONDS,
                    max_tokens: Any = DEFAULT_GOAL_MAX_TOKENS) -> dict[str, Any]:
        return self.store.create_goal(
            goal, done_criteria, max_rounds=max_rounds,
            max_seconds=max_seconds, max_tokens=max_tokens,
        )

    def get_goal(self, goal_id: int) -> dict[str, Any] | None:
        return self.store.get_goal(int(goal_id))

    def list_goals(self, limit: int = 50) -> list[dict[str, Any]]:
        return self.store.list_goals(limit=limit)

    def active_goal_ids(self) -> list[int]:
        return [gid for gid, task in self._tasks.items() if not task.done()]

    # ------------------------------------------------------------ strategy/prompt
    @staticmethod
    def next_approach(rounds: list[dict[str, Any]]) -> str:
        approaches = list(GOAL_APPROACHES)
        if not rounds:
            return approaches[0]
        previous_approach = str(rounds[-1].get("approach") or approaches[0])
        if previous_approach not in approaches:
            previous_approach = approaches[0]
        if len(rounds) >= 2:
            last_sig = str(rounds[-1].get("failure_signature") or "")
            prev_sig = str(rounds[-2].get("failure_signature") or "")
            if last_sig and prev_sig and last_sig == prev_sig and rounds[-1].get("evidence_status") != "verified":
                index = approaches.index(previous_approach)
                return approaches[(index + 1) % len(approaches)]
        return previous_approach

    def build_round_prompt(self, goal_row: dict[str, Any], round_no: int, approach: str,
                           rounds: list[dict[str, Any]]) -> str:
        parts = [
            f"Goal:\n{goal_row.get('goal', '')}",
            f"Done criteria:\n{goal_row.get('done_criteria', '')}",
            f"Round: {round_no} of {goal_row.get('max_rounds', DEFAULT_GOAL_MAX_ROUNDS)}",
            f"Approach: {approach}",
            "Approach instructions:\n" + APPROACH_INSTRUCTIONS.get(approach, APPROACH_INSTRUCTIONS["direct"]),
        ]
        if rounds:
            lines = ["Previous rounds summary (learn from them; avoid repeating the same failed approach):"]
            for item in rounds[-6:]:
                output = re.sub(r"\s+", " ", str(item.get("output") or "")).strip()
                if len(output) > self.summary_chars:
                    output = output[: self.summary_chars] + "…"
                lines.append(
                    f"- Round {item.get('round_no')} [approach={item.get('approach')}] "
                    f"ok={bool(item.get('ok'))} evidence={item.get('evidence_status') or 'missing'} "
                    f"failure={item.get('failure_signature') or 'none'}: {output or '(no output)'}"
                )
            parts.append("\n".join(lines))
        else:
            parts.append("Previous rounds: none")
        return "\n\n".join(parts)

    # ------------------------------------------------------------ runner calls
    async def _call_runner(self, prompt: str, session_id: str, goal_row: dict[str, Any]) -> Any:
        if self.runner is None:
            raise RuntimeError("PersistentGoalRunner has no child runner configured")
        fn = self.runner
        call_args: list[Any]
        try:
            sig = inspect.signature(fn)
            positional = [
                p for p in sig.parameters.values()
                if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
            ]
            varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values())
            count = len(positional)
        except (TypeError, ValueError):
            count, varargs = 2, False
        if varargs:
            call_args = [prompt, session_id, goal_row]
        elif count <= 0:
            call_args = []
        elif count == 1:
            call_args = [prompt]
        elif count == 2:
            call_args = [prompt, session_id]
        else:
            call_args = [prompt, session_id, goal_row]
        result = fn(*call_args)
        if inspect.isawaitable(result):
            result = await result
        return result

    @staticmethod
    def _extract_tokens(raw: Any) -> int:
        if not isinstance(raw, dict):
            return 0
        for key in ("tokens", "total_tokens", "used_tokens"):
            value = raw.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return max(0, int(value))
        usage = raw.get("usage")
        if isinstance(usage, dict):
            total = usage.get("total_tokens")
            if isinstance(total, (int, float)) and not isinstance(total, bool):
                return max(0, int(total))
            prompt_t = usage.get("prompt_tokens") or 0
            completion_t = usage.get("completion_tokens") or 0
            try:
                return max(0, int(prompt_t) + int(completion_t))
            except (TypeError, ValueError):
                return 0
        return 0

    @staticmethod
    def _extract_seconds(raw: Any, elapsed: float) -> float:
        if isinstance(raw, dict):
            for key in ("seconds", "duration_seconds", "elapsed"):
                if key in raw:
                    value = raw.get(key)
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        return max(0.0, float(value))
        return max(0.0, float(elapsed))

    @staticmethod
    def _short_error(error: str) -> str:
        text = re.sub(r"\s+", " ", str(error or "")).strip()
        return text[:120]

    def _normalize_result(self, raw: Any, elapsed: float) -> dict[str, Any]:
        if isinstance(raw, dict):
            output = raw.get("output")
            if output is None:
                output = raw.get("content", "")
            output = "" if output is None else str(output)
            error = str(raw.get("error") or "")
            evidence_status = str(raw.get("evidence_status") or "")
            if "ok" in raw:
                ok = bool(raw.get("ok"))
            elif "success" in raw:
                ok = bool(raw.get("success"))
            else:
                ok = not bool(error)
            tokens = self._extract_tokens(raw)
            seconds = self._extract_seconds(raw, elapsed)
            explicit_sig = raw.get("failure_signature")
            signature = str(explicit_sig).strip()[:300] if isinstance(explicit_sig, str) else ""
        elif isinstance(raw, str):
            output, error, evidence_status, ok = raw, "", "answered", True
            tokens, seconds, signature = 0, max(0.0, float(elapsed)), ""
        elif raw is None:
            output, error, evidence_status, ok = "", "goal runner returned no result", "", False
            tokens, seconds, signature = 0, max(0.0, float(elapsed)), ""
        else:
            output, error, evidence_status, ok = str(raw), "", "answered", True
            tokens, seconds, signature = 0, max(0.0, float(elapsed)), ""
        if evidence_status == "verified":
            ok = True
            signature = ""
        elif not signature:
            if error:
                signature = "error:" + self._short_error(error)
            elif not ok:
                signature = "failed"
            else:
                signature = f"evidence:{evidence_status or 'missing'}"
        return {
            "ok": bool(ok),
            "output": output,
            "error": error,
            "evidence_status": evidence_status,
            "failure_signature": signature,
            "tokens": tokens,
            "seconds": seconds,
        }

    # ------------------------------------------------------------ lifecycle
    def _require_goal(self, goal_id: int) -> dict[str, Any]:
        goal = self.store.get_goal(int(goal_id))
        if goal is None:
            raise GoalNotFound(f"goal '{goal_id}' not found")
        return goal

    def start(self, goal_id: int) -> asyncio.Task | None:
        gid = int(goal_id)
        goal = self._require_goal(gid)
        existing = self._tasks.get(gid)
        if existing is not None and not existing.done():
            return existing
        if goal["status"] in TERMINAL_GOAL_STATUSES:
            return None
        # Start/resume from the persisted state; never reset existing rounds/usage.
        self._pause_requested.discard(gid)
        self._stopping.discard(gid)
        self.store.update_goal(gid, status="running", error="")
        task = asyncio.create_task(self._run_goal(gid), name=f"kai-goal-{gid}")
        self._tasks[gid] = task

        def _cleanup(done_task: asyncio.Task, key: int = gid) -> None:
            if self._tasks.get(key) is done_task:
                self._tasks.pop(key, None)
            self._pause_requested.discard(key)
            self._stopping.discard(key)

        task.add_done_callback(_cleanup)
        return task

    async def run(self, goal_id: int) -> dict[str, Any]:
        gid = int(goal_id)
        task = self.start(gid)
        if task is not None:
            try:
                await task
            except asyncio.CancelledError:
                current = self.store.get_goal(gid)
                if current is not None and current["status"] not in TERMINAL_GOAL_STATUSES:
                    self.store.update_goal(gid, status="stopped", error="goal stopped")
        return self.store.get_goal(gid) or {}

    async def pause(self, goal_id: int) -> dict[str, Any]:
        gid = int(goal_id)
        goal = self._require_goal(gid)
        if goal["status"] in TERMINAL_GOAL_STATUSES:
            return goal
        self._pause_requested.add(gid)
        updated = self.store.update_goal(gid, status="paused")
        return updated or goal

    async def resume(self, goal_id: int) -> dict[str, Any]:
        gid = int(goal_id)
        goal = self._require_goal(gid)
        if goal["status"] in TERMINAL_GOAL_STATUSES:
            return goal
        existing = self._tasks.get(gid)
        if existing is not None and not existing.done():
            # Already running; cancel a pending pause request and continue.
            self._pause_requested.discard(gid)
            return self.store.update_goal(gid, status="running") or goal
        self.start(gid)
        return self.store.get_goal(gid) or goal

    async def stop(self, goal_id: int) -> dict[str, Any]:
        gid = int(goal_id)
        goal = self._require_goal(gid)
        if goal["status"] in TERMINAL_GOAL_STATUSES:
            return goal
        self._stopping.add(gid)
        self._pause_requested.discard(gid)
        task = self._tasks.get(gid)
        if task is not None and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await task
        current = self.store.get_goal(gid)
        if current is not None and current["status"] not in TERMINAL_GOAL_STATUSES:
            current = self.store.update_goal(gid, status="stopped", error="goal stopped") or current
        self._stopping.discard(gid)
        return self.store.get_goal(gid) or current or goal

    async def stop_all(self) -> None:
        active = [(gid, task) for gid, task in self._tasks.items() if not task.done()]
        for gid, _ in active:
            self._stopping.add(gid)
            self._pause_requested.discard(gid)
        for _, task in active:
            task.cancel()
        if active:
            await asyncio.gather(*[task for _, task in active], return_exceptions=True)
        for gid, _ in active:
            current = self.store.get_goal(gid)
            if current is not None and current["status"] not in ("completed", "completed_unverified", "failed"):
                self.store.update_goal(
                    gid, status="interrupted",
                    error="interrupted: process stopped before the goal finished; resume to continue",
                )
        for gid, _ in active:
            self._tasks.pop(gid, None)
            self._stopping.discard(gid)
            self._pause_requested.discard(gid)

    # ------------------------------------------------------------ execution loop
    async def _run_goal(self, goal_id: int) -> dict[str, Any]:
        gid = int(goal_id)
        try:
            while True:
                goal = self.store.get_goal(gid)
                if goal is None:
                    raise GoalNotFound(f"goal '{gid}' not found")
                rounds = list(goal.get("rounds") or [])
                if gid in self._stopping:
                    return self.store.update_goal(gid, status="stopped", error="goal stopped") or goal
                if gid in self._pause_requested:
                    self._pause_requested.discard(gid)
                    return self.store.update_goal(gid, status="paused") or goal

                # Budget/round checks happen before starting a new round; a running
                # round may take usage over budget by at most one round.
                if len(rounds) >= int(goal["max_rounds"]):
                    reason = f"max_rounds reached ({goal['max_rounds']}) without verified evidence"
                    return self.store.update_goal(
                        gid, status="completed_unverified", error=reason
                    ) or goal
                if int(goal["used_tokens"]) >= int(goal["max_tokens"]):
                    reason = (
                        f"max_tokens budget exhausted ({goal['used_tokens']}/{goal['max_tokens']}) "
                        "without verified evidence"
                    )
                    return self.store.update_goal(
                        gid, status="completed_unverified", error=reason
                    ) or goal
                if float(goal["used_seconds"]) >= float(goal["max_seconds"]):
                    reason = (
                        f"max_seconds budget exhausted ({float(goal['used_seconds']):.1f}/"
                        f"{float(goal['max_seconds']):g}s) without verified evidence"
                    )
                    return self.store.update_goal(
                        gid, status="completed_unverified", error=reason
                    ) or goal

                round_no = len(rounds) + 1
                approach = self.next_approach(rounds)
                prompt = self.build_round_prompt(goal, round_no, approach, rounds)
                session_id = f"goal-{gid}-r{round_no}-{uuid.uuid4().hex[:6]}"
                started_at = time.time()
                started_mono = time.monotonic()
                try:
                    raw = await self._call_runner(prompt, session_id, goal)
                except asyncio.CancelledError:
                    self._pause_requested.discard(gid)
                    self._stopping.discard(gid)
                    return self.store.update_goal(gid, status="stopped", error="goal stopped") or goal
                except Exception as exc:
                    raw = {
                        "ok": False, "output": "", "error": f"{type(exc).__name__}: {exc}",
                        "evidence_status": "",
                    }
                elapsed = time.monotonic() - started_mono
                result = self._normalize_result(raw, elapsed)
                finished_at = time.time()
                self.store.add_goal_round(
                    gid, round_no=round_no, approach=approach, prompt=prompt,
                    output=result["output"], evidence_status=result["evidence_status"],
                    ok=result["ok"], failure_signature=result["failure_signature"],
                    tokens=result["tokens"], seconds=result["seconds"],
                    started_at=started_at, finished_at=finished_at,
                )
                used_tokens = int(goal["used_tokens"]) + int(result["tokens"])
                used_seconds = float(goal["used_seconds"]) + float(result["seconds"])
                history = list(goal.get("approach_history") or []) + [approach]
                if result["evidence_status"] == "verified":
                    return self.store.update_goal(
                        gid, status="completed", error="", current_round=round_no,
                        used_tokens=used_tokens, used_seconds=used_seconds,
                        approach_history=history,
                    ) or goal
                if gid in self._pause_requested:
                    self._pause_requested.discard(gid)
                    return self.store.update_goal(
                        gid, status="paused", current_round=round_no,
                        used_tokens=used_tokens, used_seconds=used_seconds,
                        approach_history=history,
                    ) or goal
                if gid in self._stopping:
                    return self.store.update_goal(
                        gid, status="stopped", current_round=round_no, error="goal stopped",
                        used_tokens=used_tokens, used_seconds=used_seconds,
                        approach_history=history,
                    ) or goal
                self.store.update_goal(
                    gid, status="running", current_round=round_no,
                    used_tokens=used_tokens, used_seconds=used_seconds,
                    approach_history=history,
                )
        except asyncio.CancelledError:
            self._pause_requested.discard(gid)
            self._stopping.discard(gid)
            current = self.store.get_goal(gid)
            if current is not None and current["status"] not in TERMINAL_GOAL_STATUSES:
                self.store.update_goal(gid, status="stopped", error="goal stopped")
            return self.store.get_goal(gid) or {}
        except Exception as exc:
            current = self.store.get_goal(gid)
            if current is not None and current["status"] not in TERMINAL_GOAL_STATUSES:
                safe = f"{type(exc).__name__}: {exc}"[:500]
                self.store.update_goal(gid, status="failed", error=safe)
            return self.store.get_goal(gid) or {}


__all__ = [
    "PersistentGoalRunner", "GoalNodeRunner", "APPROACH_INSTRUCTIONS", "MAX_SUMMARY_CHARS",
]
