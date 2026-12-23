"""Lightweight evidence ledger for KAI agent runs.

The ledger records only what actually happened during a run (tool results and
process/test outcomes). It does not execute tools, call a model, or invent
results. Run status rules:

- ``answered``: no action/tool entry was recorded at all.
- ``verified``: a successful verification entry (``command_exit``,
  ``test_summary`` or ``user_accepted``) exists after the last failure and no
  failure came after it. Successful read/write ``tool_result`` entries alone
  never mark a run verified.
- ``reported_done``: any other case where actions were attempted/recorded.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, asdict
from typing import Any, Iterable

EVIDENCE_KINDS = ("tool_result", "command_exit", "test_summary", "user_accepted")
VERIFICATION_KINDS = frozenset({"command_exit", "test_summary", "user_accepted"})
RUN_STATUSES = ("answered", "reported_done", "verified")

# KAI's execution-capable tools (plus common aliases/test runners for direct use).
EXECUTION_TOOLS = frozenset({
    "terminal", "python_runner", "run_python", "run_command", "shell", "bash",
    "test_runner", "run_tests", "pytest",
})

_PYTEST_SUMMARY_RE = re.compile(
    r"(?i)\b\d+\s+(?:passed|failed|errors?|skipped|xfailed|xpassed)\b"
)
_UNITTEST_SUMMARY_RE = re.compile(r"(?i)\bRan\s+\d+\s+tests?\s+in\b")
_FAILURE_SUMMARY_RE = re.compile(r"(?i)\b[1-9]\d*\s+(?:failed|errors?)\b|\bFAILED\b")
_MAX_DETAIL = 400


class _CallableStr(str):
    """String that can also be called for callers preferring ``status()``."""

    def __call__(self) -> str:
        return str(self)


@dataclass
class EvidenceEntry:
    kind: str
    source: str
    ok: bool
    detail: str = ""
    ts: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "source": self.source,
            "ok": bool(self.ok),
            "detail": self.detail,
            "ts": float(self.ts),
        }


def _entry_field(entry: Any, key: str, default: Any = None) -> Any:
    if isinstance(entry, dict):
        return entry.get(key, default)
    return getattr(entry, key, default)


def compute_run_status(entries: Iterable[Any]) -> str:
    """Compute KAI's evidence status from an ordered list of entries."""
    if hasattr(entries, "entries") and not isinstance(entries, (list, tuple, dict, str)):
        entries = entries.entries  # accept an EvidenceLedger as well as a list
    items = list(entries)
    if not items:
        return "answered"
    last_failure = -1
    for index, entry in enumerate(items):
        if not bool(_entry_field(entry, "ok", False)):
            last_failure = index
    window = items[last_failure + 1:] if last_failure >= 0 else items
    for entry in window:
        if bool(_entry_field(entry, "ok", False)) and str(_entry_field(entry, "kind", "")) in VERIFICATION_KINDS:
            return "verified"
    return "reported_done"


# Module-level alias for convenience in tests/callers.
run_status = compute_run_status
is_verified_status = lambda status: status == "verified"  # noqa: E731


def classify_tool_result(tool_name: str, result: Any) -> tuple[str, bool, str]:
    """Derive (kind, ok, detail) from a real ToolResult without inventing outcomes."""
    name = str(tool_name or "").strip().lower()
    ok_flag = bool(getattr(result, "ok", False))
    output = str(getattr(result, "output", "") or "")
    error = str(getattr(result, "error", "") or "")
    combined = (output + ("\n" + error if error else "")).strip()
    is_execution = name in EXECUTION_TOOLS or "test" in name or name in ("run_python", "python")
    if ok_flag:
        raw_detail = output or error or "ok"
    else:
        parts = [part for part in (output, error) if part]
        raw_detail = " | ".join(parts) or "failed"
    detail = " ".join(raw_detail.split())[:_MAX_DETAIL]
    if not is_execution:
        return "tool_result", ok_flag, detail
    looks_test = bool(_PYTEST_SUMMARY_RE.search(combined) or _UNITTEST_SUMMARY_RE.search(combined))
    if looks_test:
        # A test summary that visibly reports failures is recorded as a failure
        # even if a wrapper returned ok=True; we never invent a passing result.
        failed_summary = bool(_FAILURE_SUMMARY_RE.search(combined))
        return "test_summary", bool(ok_flag and not failed_summary), detail
    return "command_exit", ok_flag, detail


class EvidenceLedger:
    """Per-run ordered evidence records with a deterministic status property."""

    def __init__(self) -> None:
        self._entries: list[dict[str, Any]] = []

    @property
    def entries(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._entries]

    def to_entries(self) -> list[dict[str, Any]]:
        return self.entries

    def record(self, kind: str, source: str, ok: bool, detail: str = "", ts: float | None = None) -> dict[str, Any]:
        if kind not in EVIDENCE_KINDS:
            raise ValueError(f"unknown evidence kind '{kind}'")
        entry = {
            "kind": str(kind),
            "source": str(source or ""),
            "ok": bool(ok),
            "detail": " ".join(str(detail or "").split())[:_MAX_DETAIL],
            "ts": float(ts if ts is not None else time.time()),
        }
        self._entries.append(entry)
        return dict(entry)

    add = record

    def record_tool_result(self, tool_name: str | None = None, result: Any = None, **kwargs: Any) -> dict[str, Any]:
        name = tool_name or kwargs.get("source") or kwargs.get("name") or ""
        if result is None:
            result = kwargs.get("tool_result")
        kind, ok, detail = classify_tool_result(str(name), result)
        return self.record(kind, str(name), ok, detail)

    def clear(self) -> None:
        self._entries.clear()

    def __len__(self) -> int:
        return len(self._entries)

    @property
    def run_status(self) -> _CallableStr:
        return _CallableStr(compute_run_status(self._entries))

    @property
    def status(self) -> _CallableStr:
        return self.run_status

    def compute_status(self) -> str:
        return str(compute_run_status(self._entries))

    compute_run_status = compute_status

    @property
    def records(self) -> list[dict[str, Any]]:
        return self.entries

    def to_dict(self) -> dict[str, Any]:
        return {"entries": self.entries, "status": self.compute_status()}


__all__ = [
    "EVIDENCE_KINDS", "VERIFICATION_KINDS", "RUN_STATUSES", "EXECUTION_TOOLS",
    "EvidenceEntry", "EvidenceLedger", "compute_run_status", "run_status",
    "is_verified_status", "classify_tool_result",
]
