"""EvidenceLedger unit tests: status rules, tool-result classification and helpers."""
from __future__ import annotations

import pytest

from kai_core import EvidenceEntry, EvidenceLedger
from kai_core.evidence import (
    EVIDENCE_KINDS,
    RUN_STATUSES,
    VERIFICATION_KINDS,
    classify_tool_result,
    compute_run_status,
    is_verified_status,
    run_status,
)
from kai_core.types import ToolResult


def test_status_constants_and_answered_when_no_actions():
    assert EVIDENCE_KINDS == ("tool_result", "command_exit", "test_summary", "user_accepted")
    assert RUN_STATUSES == ("answered", "reported_done", "verified")
    assert VERIFICATION_KINDS == {"command_exit", "test_summary", "user_accepted"}
    ledger = EvidenceLedger()
    assert ledger.run_status == "answered"
    assert ledger.run_status() == "answered"
    assert ledger.status == "answered"
    assert ledger.compute_status() == "answered"
    assert ledger.entries == []
    assert ledger.to_dict() == {"entries": [], "status": "answered"}
    assert run_status([]) == "answered" and compute_run_status([]) == "answered"
    assert is_verified_status("verified") and not is_verified_status("answered")


def test_successful_read_or_write_tool_result_is_not_verified():
    ledger = EvidenceLedger()
    entry = ledger.record("tool_result", "file_manager", True, "Wrote file.txt")
    assert set(entry) == {"kind", "source", "ok", "detail", "ts"}
    assert entry["kind"] == "tool_result" and entry["source"] == "file_manager"
    assert entry["ok"] is True and entry["ts"] > 0
    assert ledger.run_status == "reported_done"
    # even several successful non-execution tool results stay reported_done
    ledger.record("tool_result", "web_search", True, "results")
    assert ledger.run_status == "reported_done"


def test_execution_and_test_and_user_acceptance_verify_and_failures_reset():
    for kind in ("command_exit", "test_summary", "user_accepted"):
        ledger = EvidenceLedger()
        ledger.record(kind, "terminal", True, "ok")
        assert ledger.run_status == "verified", kind

    # failed action -> reported_done; successful verification after the failure -> verified
    ledger = EvidenceLedger()
    ledger.record("tool_result", "file_manager", False, "file not found")
    assert ledger.run_status == "reported_done"
    ledger.record("command_exit", "terminal", True, "tests fixed")
    assert ledger.run_status == "verified"

    # a later failure after verification turns status back to reported_done
    ledger.record("tool_result", "file_manager", False, "later failure")
    assert ledger.run_status == "reported_done"
    # another failure followed by a successful check restores verified
    ledger.record("test_summary", "terminal", True, "2 passed")
    assert ledger.run_status == "verified"

    # a failure after the last success even if both are verification kinds
    ledger2 = EvidenceLedger()
    ledger2.record("command_exit", "terminal", True, "ok")
    ledger2.record("command_exit", "terminal", False, "exit code 1")
    assert ledger2.run_status == "reported_done"

    # only non-verification failures also count as failures
    ledger3 = EvidenceLedger()
    ledger3.record("command_exit", "terminal", True, "ok")
    ledger3.record("tool_result", "terminal", False, "denied")
    assert ledger3.run_status == "reported_done"


def test_record_validation_clear_and_copying():
    ledger = EvidenceLedger()
    ledger.record("tool_result", "file_manager", True, "line1\nline2", ts=123.5)
    assert ledger.entries[0]["ts"] == 123.5 and ledger.entries[0]["detail"] == "line1 line2"
    copied = ledger.to_entries()
    copied[0]["ok"] = False
    assert ledger.entries[0]["ok"] is True  # defensive copy
    assert ledger.entries is not ledger._entries
    with pytest.raises(ValueError):
        ledger.record("invented_kind", "x", True, "")
    assert len(ledger) == 1
    ledger.clear()
    assert len(ledger) == 0 and ledger.run_status == "answered"


def test_tool_result_classification_uses_actual_tool_and_output():
    # execution tools succeed -> command_exit
    assert classify_tool_result("terminal", ToolResult(ok=True, output="hello"))[0:2] == ("command_exit", True)
    assert classify_tool_result("python_runner", ToolResult(ok=True, output="hello"))[0:2] == ("command_exit", True)
    assert classify_tool_result("run_python", ToolResult(ok=True, output="hello"))[0:2] == ("command_exit", True)
    assert classify_tool_result("terminal", ToolResult(ok=False, error="exit code 1"))[0:2] == ("command_exit", False)

    # test summaries are recognized from actual output
    kind, ok, detail = classify_tool_result("terminal", ToolResult(ok=True, output="3 passed in 0.12s"))
    assert kind == "test_summary" and ok is True and "3 passed" in detail
    kind, ok, _ = classify_tool_result("python_runner", ToolResult(ok=True, output="Ran 2 tests in 0.01s\nOK"))
    assert kind == "test_summary" and ok is True
    # a failed tool result with a failing summary is never treated as passing
    kind, ok, detail = classify_tool_result(
        "terminal", ToolResult(ok=False, output="1 failed, 2 passed in 0.2s", error="pytest failed"))
    assert kind == "test_summary" and ok is False and "1 failed" in detail
    # even if a wrapper returned ok=True, a visible failed summary is recorded as failure
    kind, ok, _ = classify_tool_result("terminal", ToolResult(ok=True, output="1 failed, 0 passed in 0.1s"))
    assert kind == "test_summary" and ok is False

    # non-execution tools stay tool_result regardless of output
    for tool in ("file_manager", "web_search", "http_request", "skills_list"):
        kind, ok, _ = classify_tool_result(tool, ToolResult(ok=True, output="3 passed in 0.1s"))
        assert kind == "tool_result" and ok is True, tool


def test_ledger_record_tool_result_builds_ordered_entries():
    ledger = EvidenceLedger()
    ledger.record_tool_result("file_manager", ToolResult(ok=True, output="read"))
    ledger.record_tool_result("terminal", ToolResult(ok=False, error="boom"))
    ledger.record_tool_result("terminal", ToolResult(ok=True, output="2 passed in 0.1s"))
    kinds = [(e["kind"], e["ok"]) for e in ledger.entries]
    assert kinds == [("tool_result", True), ("command_exit", False), ("test_summary", True)]
    assert ledger.run_status == "verified"
    assert compute_run_status(ledger.entries) == "verified"
    # accepting dataclass-like entries as well as dicts
    entries = [EvidenceEntry("command_exit", "terminal", False, "fail", 1.0),
               EvidenceEntry("test_summary", "terminal", True, "ok", 2.0)]
    assert compute_run_status(entries) == "verified"
    assert compute_run_status(entries[:1]) == "reported_done"
