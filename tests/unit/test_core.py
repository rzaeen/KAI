"""Unit tests for kai-core: types, permissions, context, budget, router."""
from __future__ import annotations

import time

import pytest

from kai_core import (
    AgentLoop, ContextManager, Message, ModelInfo, ModelRouter, PermissionEngine,
    Tool, ToolContext, ToolCall, ToolResult, Usage,
)
from kai_core.context import estimate_tokens
from kai_core.errors import ProviderNotFound, ToolDenied
from kai_core.types import ModelResponse, ResponseDone, TextDelta


class EchoTool(Tool):
    name = "echo"
    description = "echo text"
    permission = "read"
    timeout = 5.0
    parameters = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}

    async def execute(self, args, ctx):
        return ToolResult(ok=True, output=str(args.get("text", "")))


class WriteTool(Tool):
    name = "write_thing"
    description = "write"
    permission = "write"
    timeout = 5.0

    async def execute(self, args, ctx):
        return ToolResult(ok=True, output="written")


class DangerTool(Tool):
    name = "delete_thing"
    description = "delete"
    permission = "dangerous"

    async def execute(self, args, ctx):
        return ToolResult(ok=True, output="deleted")


def test_message_roundtrip():
    m = Message(role="assistant", content="hi", tool_calls=[ToolCall(id="a", name="echo", arguments={"text": "x"})])
    d = m.to_dict()
    back = Message.from_dict(d)
    assert back.role == "assistant"
    assert back.content == "hi"
    assert back.tool_calls[0].name == "echo"
    assert back.tool_calls[0].arguments == {"text": "x"}
    tool = Message.from_dict({"role": "tool", "content": "x", "tool_call_id": "a", "name": "echo", "tool_calls": '[{"id":"z","name":"n","arguments":{}}]'})
    assert tool.tool_calls[0].id == "z"


def test_usage_and_model_response():
    u = Usage(10, 5, 15)
    u.add(Usage(3, 2, 5))
    assert u.to_dict() == {"prompt_tokens": 13, "completion_tokens": 7, "total_tokens": 20}
    assert TextDelta("a").text == "a"
    assert ResponseDone(ModelResponse(content="x")).message.content == "x"


async def test_permissions_read_is_auto_without_approver():
    eng = PermissionEngine(workspace=".", approval_callback=None)
    d = await eng.check(EchoTool(), {"text": "hi"})
    assert d.allowed and not d.requires_approval and d.level == "read"
    assert eng.audit[-1].decision == "allowed"


async def test_permissions_write_requires_approval_and_respects_callback():
    calls = []

    async def approve(req):
        calls.append(req)
        return True

    eng = PermissionEngine(workspace=".", approval_callback=approve)
    d = await eng.check(WriteTool(), {"x": 1}, session_id="s1", call_id="c1")
    assert d.allowed and d.requires_approval
    assert calls and calls[0].tool == "write_thing" and calls[0].id == "c1" and calls[0].session_id == "s1"
    assert eng.audit[-1].decision == "approved"


async def test_permissions_rejected_and_no_approver_fail_closed():
    async def reject(req):
        return False

    eng = PermissionEngine(workspace=".", approval_callback=reject)
    d = await eng.check(WriteTool(), {})
    assert not d.allowed and d.requires_approval
    with pytest.raises(ToolDenied):
        await eng.require(WriteTool(), {})
    eng2 = PermissionEngine(workspace=".", approval_callback=None)
    d2 = await eng2.check(WriteTool(), {})
    assert not d2.allowed and not d2.requires_approval
    assert "approver" in d2.reason


async def test_permissions_auto_approve_and_dangerous():
    eng = PermissionEngine(workspace=".", auto_approve={"write"}, approval_callback=None)
    assert (await eng.check(WriteTool(), {})).allowed
    d = await eng.check(DangerTool(), {})
    assert not d.allowed
    eng2 = PermissionEngine(workspace=".", auto_approve={"dangerous"})
    # dangerous can never be auto-approved through settings (container filters it), but engine honours the set
    assert (await eng2.check(DangerTool(), {})).allowed


async def test_permissions_hard_deny_terminal():
    class Term(Tool):
        name = "terminal"
        description = "term"
        permission = "execute"

        async def execute(self, args, ctx):
            return ToolResult(ok=True)

    async def approve(req):
        return True

    eng = PermissionEngine(workspace=".", approval_callback=approve)
    d = await eng.check(Term(), {"command": "rm -rf /"})
    assert not d.allowed and "hard-deny" in d.reason
    d2 = await eng.check(Term(), {"command": "echo hi"})
    assert d2.allowed and d2.requires_approval


async def test_permission_for_argument_specific_level():
    class Fm(Tool):
        name = "fm"
        description = "fm"
        permission = "read"

        def permission_for(self, args):
            return "dangerous" if args.get("action") == "delete" else "read"

        async def execute(self, args, ctx):
            return ToolResult(ok=True)

    eng = PermissionEngine(workspace=".", approval_callback=None)
    assert (await eng.check(Fm(), {"action": "read"})).allowed
    assert not (await eng.check(Fm(), {"action": "delete"})).allowed


def test_context_fit_trims_history_and_tool_orphans():
    cm = ContextManager(max_context_tokens=120, reserve_output=20)
    msgs = [Message(role="user", content="u1 " + "x" * 100)]
    for i in range(10):
        msgs.append(Message(role="assistant", content="answer " + "y" * 60, tool_calls=[ToolCall(id=f"c{i}", name="echo", arguments={})]))
        msgs.append(Message(role="tool", tool_call_id=f"c{i}", name="echo", content="result " + "z" * 40))
        msgs.append(Message(role="user", content=f"q{i}"))
    fitted = cm.fit(msgs, system="sys", extra="")
    assert fitted
    assert fitted[0].role == "user"
    assert fitted[-1].content == "q9"
    assert all(estimate_tokens(m.content) >= 0 for m in fitted)


def test_budget_limits():
    from kai_core import RunBudget

    b = RunBudget(max_steps=2, max_seconds=1.0, max_tool_calls=1, max_tokens=100)
    b.start(time.monotonic())
    assert b.can_step(time.monotonic())[0]
    b.steps = 2
    assert not b.can_step(time.monotonic())[0]
    b.steps = 0
    b.started_at = time.monotonic() - 5
    assert "time limit" in b.can_step(time.monotonic())[1]
    b.started_at = time.monotonic()
    b.tokens = 100
    assert "token limit" in b.can_step(time.monotonic())[1]
    assert b.can_tool_call()[0]
    b.tool_calls = 1
    assert not b.can_tool_call()[0]


async def test_router_resolution_and_partial_failure():
    class BadProvider:
        name = "bad"

        async def list_models(self):
            raise RuntimeError("boom")

    class GoodProvider:
        name = "good"

        async def list_models(self):
            return [ModelInfo(provider="", id="m1")]

    r = ModelRouter()
    r.register("good", GoodProvider())
    r.register("bad", BadProvider())
    r.set_active("good", "m1")
    assert r.resolve() == ("good", "m1")
    assert r.resolve("good:m1") == ("good", "m1")
    assert r.resolve("other") == ("good", "other")
    models, errors = await r.list_models_with_errors()
    assert [m.id for m in models] == ["m1"] and models[0].provider == "good"
    assert errors == [{"provider": "bad", "error": "boom"}]
    with pytest.raises(ProviderNotFound):
        r.provider("missing")
    with pytest.raises(ProviderNotFound):
        r.resolve(None) if not r.active_model else r.set_active("nope", "x")
