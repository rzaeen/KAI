"""Integration tests for EvidenceLedger wired into AgentLoop events and prompt."""
from __future__ import annotations

import asyncio
import json

import pytest

from kai_core import AgentLoop, ModelRouter, PermissionEngine, Tool, ToolContext, ToolResult
from kai_core.types import ModelResponse, ToolCall
from kai_tools import ToolRegistry
from tests.conftest import ScriptedProvider


class FakeTool(Tool):
    permission = "read"
    timeout = 5.0

    def __init__(self, name):
        self.name = name

    async def execute(self, args, ctx):  # noqa: ARG002
        return ToolResult(
            ok=bool(args.get("ok", True)),
            output=str(args.get("output") or ""),
            error=str(args.get("error") or ""),
        )


def make_loop(provider, *, tool_names=("terminal", "python_runner", "file_manager"), **kw):
    router = ModelRouter()
    router.register("fake", provider)
    router.set_active("fake", "fake-1")
    registry = ToolRegistry()
    for name in tool_names:
        registry.register(FakeTool(name))
    return AgentLoop(
        router=router,
        tools=registry,
        permissions=PermissionEngine(workspace="."),
        workspace=".",
        **kw,
    )


async def collect(loop, text, **kw):
    return [ev async for ev in loop.run("s-evidence", text, **kw)]


def evidence_events(events):
    return [ev for ev in events if ev["type"] == "evidence"]


@pytest.mark.asyncio
async def test_answered_without_tools_emits_evidence_once_before_done():
    provider = ScriptedProvider([ModelResponse(content="مرحبا")])
    loop = make_loop(provider)
    events = await collect(loop, "مرحبا")
    evs = evidence_events(events)
    assert len(evs) == 1
    assert evs[0] == {"type": "evidence", "entries": [], "status": "answered"}
    assert events[-1]["type"] == "done"
    assert events.index(evs[0]) < events.index(events[-1])
    done = events[-1]
    assert done["evidence_status"] == "answered" and done["evidence"] == []
    # existing fields remain intact
    for key in ("content", "session_id", "usage", "steps", "run_id", "active_skills", "bot_id", "task_class"):
        assert key in done
    assert "tool_call" not in [e["type"] for e in events]
    assert "tool_result" not in [e["type"] for e in events]


@pytest.mark.asyncio
async def test_file_read_and_write_only_are_reported_done_not_verified():
    provider = ScriptedProvider([
        ModelResponse(tool_calls=[
            ToolCall(id="f1", name="file_manager", arguments={"ok": True, "output": "read ok"}),
            ToolCall(id="f2", name="file_manager", arguments={"ok": True, "output": "Wrote file"}),
        ]),
        ModelResponse(content="تمت القراءة والكتابة"),
    ])
    loop = make_loop(provider)
    events = await collect(loop, "read and write a file")
    ev = evidence_events(events)
    assert len(ev) == 1
    assert ev[0]["status"] == "reported_done"
    assert len(ev[0]["entries"]) == 2
    assert all(e["kind"] == "tool_result" and e["ok"] is True and e["source"] == "file_manager" for e in ev[0]["entries"])
    done = events[-1]
    assert done["evidence_status"] == "reported_done"
    assert len(done["evidence"]) == 2
    assert done["evidence"] == ev[0]["entries"]


@pytest.mark.asyncio
async def test_execution_success_and_test_summary_are_verified():
    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="t1", name="terminal", arguments={"ok": True, "output": "done"})]),
        ModelResponse(content="تم"),
    ])
    loop = make_loop(provider)
    events = await collect(loop, "run the command")
    ev = evidence_events(events)
    assert len(ev) == 1 and ev[0]["status"] == "verified"
    assert ev[0]["entries"][0]["kind"] == "command_exit"
    assert ev[0]["entries"][0]["source"] == "terminal" and ev[0]["entries"][0]["ok"] is True
    assert events[-1]["evidence_status"] == "verified"

    provider2 = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="p1", name="python_runner", arguments={
            "ok": True, "output": "3 passed in 0.12s"})]),
        ModelResponse(content="تم"),
    ])
    loop2 = make_loop(provider2)
    events2 = await collect(loop2, "run tests")
    ev2 = evidence_events(events2)[0]
    assert ev2["status"] == "verified"
    assert ev2["entries"][0]["kind"] == "test_summary" and ev2["entries"][0]["ok"] is True
    assert events2[-1]["evidence_status"] == "verified"


@pytest.mark.asyncio
async def test_failure_then_verification_is_verified_and_later_failure_reverts():
    # first tool fails, second (later) execution succeeds -> verified
    provider = ScriptedProvider([
        ModelResponse(tool_calls=[
            ToolCall(id="t1", name="terminal", arguments={"ok": False, "error": "exit code 1"}),
            ToolCall(id="t2", name="terminal", arguments={"ok": True, "output": "fixed"}),
        ]),
        ModelResponse(content="أصلحت الخطأ"),
    ])
    events = await collect(make_loop(provider), "fix it")
    ev = evidence_events(events)[0]
    assert [(e["kind"], e["ok"]) for e in ev["entries"]] == [("command_exit", False), ("command_exit", True)]
    assert ev["status"] == "verified"
    assert events[-1]["evidence_status"] == "verified"

    # success then a later failure -> reported_done (never verified)
    provider2 = ScriptedProvider([
        ModelResponse(tool_calls=[
            ToolCall(id="t1", name="terminal", arguments={"ok": True, "output": "tests passed"}),
            ToolCall(id="t2", name="file_manager", arguments={"ok": False, "error": "save failed"}),
        ]),
        ModelResponse(content="حدث فشل لاحق"),
    ])
    events2 = await collect(make_loop(provider2), "run and save")
    ev2 = evidence_events(events2)[0]
    assert [(e["kind"], e["ok"]) for e in ev2["entries"]] == [("command_exit", True), ("tool_result", False)]
    assert ev2["status"] == "reported_done"
    assert events2[-1]["evidence_status"] == "reported_done"

    # later failure followed by a fresh verification restores verified
    provider3 = ScriptedProvider([
        ModelResponse(tool_calls=[
            ToolCall(id="t1", name="terminal", arguments={"ok": True, "output": "ok"}),
            ToolCall(id="t2", name="terminal", arguments={"ok": False, "error": "boom"}),
            ToolCall(id="t3", name="python_runner", arguments={"ok": True, "output": "1 passed in 0.01s"}),
        ]),
        ModelResponse(content="أعدت التحقق"),
    ])
    events3 = await collect(make_loop(provider3), "run tests twice")
    ev3 = evidence_events(events3)[0]
    assert ev3["status"] == "verified"
    assert ev3["entries"][-1]["kind"] == "test_summary"
    assert len(evidence_events(events3)) == 1


@pytest.mark.asyncio
async def test_denied_or_failed_tool_is_recorded_not_answered():
    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="x1", name="missing_tool", arguments={})]),
        ModelResponse(content="لم أستطع"),
    ])
    loop = make_loop(provider)
    events = await collect(loop, "use a missing tool")
    ev = evidence_events(events)[0]
    assert ev["status"] == "reported_done"
    assert len(ev["entries"]) == 1 and ev["entries"][0]["ok"] is False
    assert ev["entries"][0]["source"] == "missing_tool"
    assert events[-1]["evidence_status"] == "reported_done"


@pytest.mark.asyncio
async def test_prompt_contains_verification_rule_and_early_error_still_has_done_fields():
    provider = ScriptedProvider([ModelResponse(content="ok")])
    loop = make_loop(provider)
    events = await collect(loop, "hello")
    system = provider.calls[0]["system"]
    assert "Evidence rule" in system and "verified" in system
    assert "قاعدة الدليل" in system and "لم تتحقق" in system

    class FailingProvider:
        name = "fake"

        async def stream(self, messages, **kw):
            raise RuntimeError("connection refused")
            yield  # pragma: no cover

        async def list_models(self):
            return []

    loop2 = make_loop(FailingProvider())
    events2 = await collect(loop2, "hello")
    evs = evidence_events(events2)
    assert len(evs) == 1 and evs[0]["status"] == "answered" and evs[0]["entries"] == []
    done = events2[-1]
    assert done["type"] == "done" and done["evidence_status"] == "answered" and done["evidence"] == []
    # event stream remains JSON-serializable
    json.dumps(events2, ensure_ascii=False)
