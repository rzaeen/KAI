"""Run budgets: hard bounds so the agent can never loop forever."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class RunBudget:
    max_steps: int = 12
    max_seconds: float = 180.0
    max_tool_calls: int = 24
    max_tokens: int = 60000
    started_at: float = 0.0
    steps: int = 0
    tool_calls: int = 0
    tokens: int = 0

    def start(self, now: float) -> None:
        self.started_at = now

    def elapsed(self, now: float) -> float:
        return now - self.started_at

    def remaining_seconds(self, now: float) -> float:
        """Seconds left until the wall-clock limit (never negative)."""
        if not self.started_at:
            return float(self.max_seconds)
        return max(0.0, self.max_seconds - self.elapsed(now))

    def can_step(self, now: float) -> tuple[bool, str]:
        if self.steps >= self.max_steps:
            return False, f"step limit reached ({self.max_steps})"
        if self.started_at and self.elapsed(now) > self.max_seconds:
            return False, f"time limit reached ({int(self.max_seconds)}s)"
        if self.tokens >= self.max_tokens:
            return False, f"token limit reached ({self.max_tokens})"
        return True, ""

    def can_tool_call(self) -> tuple[bool, str]:
        if self.tool_calls >= self.max_tool_calls:
            return False, f"tool call limit reached ({self.max_tool_calls})"
        return True, ""
