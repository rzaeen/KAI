"""Agent loop tests with a scripted provider: streaming, tools, approvals, budgets, memory."""
from __future__ import annotations

import asyncio

import pytest

from kai_core import AgentLoop, ContextManager, ModelRouter, PermissionEngine, Tool, ToolContext, ToolResult
from kai_core.types import Message, ModelResponse, ToolCall, Usage
from kai_memory import MemoryStore
from kai_tools import ToolRegistry, FileManagerTool
from tests.conftest import ScriptedProvider


def make_loop(provider, tools=None, memory=None, approval_callback=None, **kw):
    router = ModelRouter()
    router.register("fake", provider)
    router.set_active("fake", "fake-1")
    reg = tools or ToolRegistry()
    reg.register(FileManagerTool())
    workspace = kw.pop("workspace", "E:/KAI/.devdata/workspace")
    return AgentLoop(
        router=router, tools=reg, memory=memory,
        permissions=PermissionEngine(workspace=workspace, approval_callback=approval_callback),
        context=ContextManager(), workspace=workspace, **kw,
    )


async def collect(loop, session_id, text, **kw):
    return [ev async for ev in loop.run(session_id, text, **kw)]


async def test_streaming_answer_and_memory(tmp_path):
    mem = MemoryStore(tmp_path / "m.db")
    provider = ScriptedProvider([ModelResponse(content="مرحبا بك يا صديقي", usage=Usage(10, 4, 14))])
    loop = make_loop(provider, memory=mem)
    events = await collect(loop, "s1", "مرحبا")
    types = [e["type"] for e in events]
    assert types[0] == "start" and types[1] == "status"
    tokens = "".join(e["text"] for e in events if e["type"] == "token")
    assert tokens == "مرحبا بك يا صديقي"
    done = events[-1]
    assert done["type"] == "done" and done["content"] == "مرحبا بك يا صديقي" and done["steps"] == 1
    assert done["usage"]["total_tokens"] == 14
    msgs = mem.get_messages("s1")
    assert [m.role for m in msgs] == ["user", "assistant"]
    assert mem.get_session("s1")["title"] == "مرحبا"
    assert mem.stats()["sessions"] == 1
    mem.close()


async def test_tool_call_roundtrip(tmp_path):
    ws = tmp_path / "ws"; ws.mkdir()
    (ws / "hello.txt").write_text("content-here", encoding="utf-8")
    provider = ScriptedProvider([
        ModelResponse(content="", tool_calls=[ToolCall(id="c1", name="file_manager", arguments={"action": "read", "path": "hello.txt"})], usage=Usage(5, 2, 7)),
        ModelResponse(content="الملف يحتوي على content-here", usage=Usage(8, 3, 11)),
    ])
    ws = str(ws)
    loop = make_loop(provider, workspace=ws)
    events = await collect(loop, "s1", "اقرأ hello.txt")
    tc = [e for e in events if e["type"] == "tool_call"][0]
    tr = [e for e in events if e["type"] == "tool_result"][0]
    assert tc["name"] == "file_manager" and tc["arguments"]["path"] == "hello.txt"
    assert tr["ok"] is True and tr["output"] == "content-here"
    assert events[-1]["content"] == "الملف يحتوي على content-here"
    assert events[-1]["steps"] == 2
    # second model call must contain the assistant tool_call and the tool result
    second_messages = provider.calls[1]["messages"]
    assert any(m.role == "assistant" and m.tool_calls for m in second_messages)
    assert any(m.role == "tool" and "content-here" in m.content for m in second_messages)


async def test_write_requires_approval_granted(tmp_path):
    ws = tmp_path / "ws"; ws.mkdir()
    reqs = []

    async def approve(req):
        reqs.append(req)
        return True

    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="w1", name="file_manager", arguments={"action": "write", "path": "out.txt", "content": "مرحبا"})]),
        ModelResponse(content="كتبت الملف"),
    ])
    loop = make_loop(provider, workspace=str(ws), approval_callback=approve)
    events = await collect(loop, "s", "اكتب ملف")
    tr = [e for e in events if e["type"] == "tool_result"][0]
    assert tr["ok"] is True
    assert reqs[0].tool == "file_manager" and reqs[0].level == "write"
    assert (ws / "out.txt").read_text(encoding="utf-8") == "مرحبا"
    assert events[-1]["content"] == "كتبت الملف"


async def test_write_approval_rejected_does_not_touch_disk(tmp_path):
    ws = tmp_path / "ws"; ws.mkdir()

    async def reject(req):
        return False

    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="w1", name="file_manager", arguments={"action": "write", "path": "out.txt", "content": "x"})]),
        ModelResponse(content="لم أتمكن من الكتابة لأنك رفضت"),
    ])
    loop = make_loop(provider, workspace=str(ws), approval_callback=reject)
    events = await collect(loop, "s", "اكتب")
    tr = [e for e in events if e["type"] == "tool_result"][0]
    assert tr["ok"] is False and "reject" in tr["error"].lower()
    assert tr["metadata"]["denied"] is True
    assert not (ws / "out.txt").exists()
    assert events[-1]["type"] == "done"


async def test_dangerous_delete_requires_approval_and_no_approver_denies(tmp_path):
    ws = tmp_path / "ws"; ws.mkdir()
    victim = ws / "victim.txt"; victim.write_text("data")
    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="d1", name="file_manager", arguments={"action": "delete", "path": "victim.txt"})]),
        ModelResponse(content="مرفوض"),
    ])
    loop = make_loop(provider, workspace=str(ws), approval_callback=None)
    events = await collect(loop, "s", "احذف")
    tr = [e for e in events if e["type"] == "tool_result"][0]
    assert tr["ok"] is False and tr["metadata"]["level"] == "dangerous"
    assert victim.exists()


async def test_unknown_tool_returns_error_to_model(tmp_path):
    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="x", name="does_not_exist", arguments={})]),
        ModelResponse(content="أداة غير موجودة"),
    ])
    loop = make_loop(provider)
    events = await collect(loop, "s", "hi")
    tr = [e for e in events if e["type"] == "tool_result"][0]
    assert tr["ok"] is False and "unknown tool" in tr["error"]
    assert events[-1]["content"] == "أداة غير موجودة"


async def test_hard_denied_terminal_command(tmp_path):
    from kai_tools import TerminalTool
    reg = ToolRegistry(); reg.register(TerminalTool())

    async def approve(req):
        return True

    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="t1", name="terminal", arguments={"command": "rm -rf /"})]),
        ModelResponse(content="ممنوع"),
    ])
    loop = make_loop(provider, tools=reg, workspace=str(tmp_path), approval_callback=approve)
    events = await collect(loop, "s", "نفذ")
    tr = [e for e in events if e["type"] == "tool_result"][0]
    assert tr["ok"] is False and "hard-deny" in tr["error"]


async def test_step_budget_stops_endless_tool_loops(tmp_path):
    provider = ScriptedProvider([ModelResponse(tool_calls=[ToolCall(id=f"c{i}", name="file_manager", arguments={"action": "list", "path": "."})]) for i in range(5)])
    loop = make_loop(provider, workspace=str(tmp_path), max_steps=2, max_tool_calls=10)
    events = await collect(loop, "s", "loop")
    errs = [e for e in events if e["type"] == "error"]
    assert errs and errs[0]["code"] == "budget_exceeded" and "step limit" in errs[0]["message"]
    assert len(provider.calls) == 2
    assert events[-1]["type"] == "done"


async def test_tool_call_budget(tmp_path):
    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id=f"c{i}", name="file_manager", arguments={"action": "list", "path": "."}) for i in range(4)]),
        ModelResponse(content="unused"),
    ])
    loop = make_loop(provider, workspace=str(tmp_path), max_steps=5, max_tool_calls=2)
    events = await collect(loop, "s", "many")
    trs = [e for e in events if e["type"] == "tool_result"]
    assert len(trs) == 2
    assert any(e["type"] == "error" and e["code"] == "budget_exceeded" for e in events)


async def test_cancel_before_run(tmp_path):
    provider = ScriptedProvider([ModelResponse(content="never")])
    loop = make_loop(provider, workspace=str(tmp_path))
    cancel = asyncio.Event(); cancel.set()
    events = await collect(loop, "s", "hi", cancel_event=cancel)
    assert any(e["type"] == "cancelled" for e in events)
    assert not any(e["type"] == "token" for e in events)
    assert provider.calls == []


async def test_agent_mode_off_passes_no_tools(tmp_path):
    provider = ScriptedProvider([ModelResponse(content="just chatting")])
    loop = make_loop(provider, workspace=str(tmp_path))
    events = await collect(loop, "s", "hi", agent_mode=False)
    assert provider.calls[0]["tools"] is None
    assert events[-1]["content"] == "just chatting"


async def test_provider_error_is_reported_and_still_done(tmp_path):
    class FailingProvider:
        name = "fake"

        async def stream(self, messages, **kw):
            raise RuntimeError("connection refused")
            yield  # pragma: no cover

        async def list_models(self):
            return []

    loop = make_loop(FailingProvider(), workspace=str(tmp_path))
    events = await collect(loop, "s", "hi")
    errs = [e for e in events if e["type"] == "error"]
    assert errs and "connection refused" in errs[0]["message"]
    assert events[-1]["type"] == "done"


async def test_relevant_memories_injected_into_system_prompt(tmp_path):
    mem = MemoryStore(tmp_path / "m.db")
    mem.add_memory("المستخدم يحب القهوة السادة", kind="preference")
    provider = ScriptedProvider([ModelResponse(content="القهوة السادة")])
    loop = make_loop(provider, memory=mem, workspace=str(tmp_path))
    await collect(loop, "s", "ما هو مشروبي المفضل؟ القهوة")
    system = provider.calls[0]["system"]
    assert "المستخدم يحب القهوة السادة" in system
    mem.close()
