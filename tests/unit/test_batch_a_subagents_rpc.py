"""Batch A: subagent profiles, auto-resume/effect fence, trajectories and RPC scripts."""
from __future__ import annotations

import asyncio
import gzip
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kai_agents.rpc import (
    RpcError, RpcToolRegistry, dispatch_request, run_script_rpc, serve_stdio,
)
from kai_api.container import AppContainer
from kai_tools import ToolRegistry
from kai_core import AgentLoop, ContextManager, EffectFence, Message, PermissionEngine, Tool, ToolContext, ToolResult
from kai_core.errors import ProviderError
from kai_core.types import ModelResponse, ResponseDone, TextDelta, ToolCall, Usage
from tests.conftest import ScriptedProvider


def _close(c: AppContainer) -> None:
    for obj in (c.approval_leases, c.plans, c.bots, c.memory, c.scheduler_store):
        try:
            obj.close()
        except Exception:
            pass


class RawProvider(ScriptedProvider):
    """Script items may be ModelResponse or an Exception to raise."""

    async def stream(self, messages, **kwargs):
        self.calls.append({"messages": messages, **kwargs})
        item = self.script.pop(0) if self.script else ModelResponse(content="(no script)")
        if isinstance(item, BaseException):
            raise item
        for i in range(0, len(item.content or ""), 8):
            yield TextDelta(text=(item.content or "")[i:i + 8])
            await asyncio.sleep(0)
        yield ResponseDone(message=item)


class CountingWriteTool(Tool):
    name = "counter_write"
    description = "count writes"
    permission = "write"
    parameters = {"type": "object", "properties": {"value": {"type": "string"}}}

    def __init__(self):
        self.count = 0

    async def execute(self, args, ctx):
        self.count += 1
        return ToolResult(ok=True, output=f"wrote:{args.get('value')}:{self.count}")


@pytest.mark.asyncio
async def test_subagent_profile_provider_model_and_limits(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        provider = ScriptedProvider([ModelResponse(content="نتيجة الملف الشخصي")])
        c.router.register("fake", provider)
        c.router.set_active("fake", "fake-1")
        c.update_settings({
            "subagent_profiles": {
                "researcher": {"provider": "fake", "model": "profile-model", "max_steps": 2,
                               "max_tool_calls": 3, "max_seconds": 20, "temperature": 0.2},
            },
        })
        out = await c._run_subagent("ابحث", "sub-profile-1", profile_name="researcher")
        assert out == "نتيجة الملف الشخصي"
        assert provider.calls[0]["model"] == "profile-model"
        run = c.plans.get_subagent_run("sub-profile-1")
        assert run["status"] == "completed" and run["profile_name"] == "researcher"
        assert run["model_ref"] == "fake:profile-model" and run["attempts"] == 1
        assert c.memory.get_session("sub-profile-1")["source"] == "subagent"
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_effect_fence_prevents_duplicate_tool_execution_on_retry(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        tool = CountingWriteTool()
        c.tools.register(tool)
        c.settings["auto_approve"] = ["write"]
        call = ModelResponse(tool_calls=[ToolCall(id="dup1", name="counter_write", arguments={"value": "x"})])
        provider = RawProvider([
            call,
            ProviderError("auth failed", code="provider_auth_error"),
            call,
            ModelResponse(content="اكتمل بعد الاستئناف"),
        ])
        c.router.register("fake", provider)
        c.router.set_active("fake", "fake-1")
        out = await c._run_subagent("نفّذ مرة واحدة", "sub-resume-1")
        assert out == "اكتمل بعد الاستئناف"
        assert tool.count == 1  # the duplicate tool call reused the fence, no second side effect
        run = c.plans.get_subagent_run("sub-resume-1")
        assert run["status"] == "completed" and run["attempts"] == 2
        fence = json.loads(run["effect_fence_json"])
        assert "dup1" in fence and fence["dup1"]["ok"] is True
        # only one persisted tool result message for the fenced call
        tool_msgs = [m for m in c.memory.get_messages("sub-resume-1") if m.role == "tool" and m.tool_call_id == "dup1"]
        assert len(tool_msgs) == 2  # one per attempt from history, execution happened once
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_effect_fence_direct_loop_resume(tmp_path):
    counter = {"n": 0}

    class CountTool(Tool):
        name = "side"
        description = "side effect"
        permission = "read"

        async def execute(self, args, ctx):
            counter["n"] += 1
            return ToolResult(ok=True, output="side-done")

    from kai_core import ModelRouter
    router = ModelRouter()
    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="same", name="side", arguments={})]),
        ModelResponse(content="done"),
    ])
    router.register("fake", provider)
    router.set_active("fake", "fake-1")
    tools = ToolRegistry()
    tools.register(CountTool())
    fence = EffectFence()
    loop = AgentLoop(
        router=router, tools=tools, memory=None, permissions=PermissionEngine(workspace="."),
        context=ContextManager(), workspace=".", max_steps=4, max_seconds=30,
        max_tool_calls=5, max_tokens=10000, temperature=0.1, effect_fence=fence,
    )
    events1 = [e async for e in loop.run("s1", "go", model_ref="fake:fake-1")]
    assert counter["n"] == 1 and any(e["type"] == "done" for e in events1)
    # Simulate a resumed run re-emitting the same call id: fence returns cached result
    fence2 = EffectFence(json.loads(fence.to_json()))
    provider2 = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="same", name="side", arguments={})]),
        ModelResponse(content="resumed"),
    ])
    router.register("fake", provider2)
    loop2 = AgentLoop(
        router=router, tools=tools, memory=None, permissions=PermissionEngine(workspace="."),
        context=ContextManager(), workspace=".", max_steps=4, max_seconds=30,
        max_tool_calls=5, max_tokens=10000, temperature=0.1, effect_fence=fence2,
    )
    events2 = [e async for e in loop2.run("s2", "go", model_ref="fake:fake-1")]
    assert counter["n"] == 1
    tr = [e for e in events2 if e["type"] == "tool_result"][0]
    assert tr["ok"] is True and tr["metadata"].get("fenced") is True


@pytest.mark.asyncio
async def test_trajectory_export_jsonl_gzip_and_redaction(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        c.memory.ensure_session("s-tra", title="جلسة")
        c.memory.add_message("s-tra", Message(role="user", content="api_key=sk-abcdefghijklmnopqrstuvwx please"))
        c.memory.add_message("s-tra", Message(role="assistant", content="تم"))
        c.plans.create_subagent_run("sub-tra", "مهمة فرعية", parent_session_id="s-tra",
                                    profile_name="p1", model_ref="fake:m")
        c.plans.update_subagent_run("sub-tra", status="completed", output="نتيجة", steps=2, tool_calls=1)
        res = c.export_trajectories(compress=False)
        assert res["path"] and Path(res["path"]).is_file() and res["count"] >= 2
        lines = [json.loads(line) for line in Path(res["path"]).read_text(encoding="utf-8").splitlines()]
        assert all(item["schema"] == "kai.trajectory.v1" for item in lines)
        assert any(item["source"] == "chat" and item["session_id"] == "s-tra" for item in lines)
        assert any(item["source"] == "subagent" and item["session_id"] == "sub-tra" for item in lines)
        raw = Path(res["path"]).read_text(encoding="utf-8")
        assert "sk-abcdefghijklmnopqrstuvwx" not in raw
        res_gz = c.export_trajectories(compress=True, session_id="s-tra", include_subagents=False)
        assert res_gz["path"].endswith(".jsonl.gz") and res_gz["compressed"] is True
        gz_lines = [json.loads(line) for line in gzip.decompress(Path(res_gz["path"]).read_bytes()).decode("utf-8").splitlines()]
        assert len(gz_lines) == 1 and gz_lines[0]["session_id"] == "s-tra"
    finally:
        _close(c)


def test_python_rpc_scripts_describe_call_and_isolation(tmp_path, monkeypatch):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "echo_tool.py").write_text(
        'import os\n'
        'TOOL_SPEC = {"name": "rpc_echo", "description": "echo args", '
        '"parameters": {"type": "object", "properties": {"text": {"type": "string"}}}}\n'
        'def run(arguments):\n'
        '    return {"text": arguments.get("text", ""), "secret": os.environ.get("KAI_TEST_SECRET")}\n',
        encoding="utf-8",
    )
    (scripts / "fail_tool.py").write_text(
        'TOOL_SPEC = {"name": "rpc_fail", "description": "fails"}\n'
        'def run(arguments):\n'
        '    raise ValueError("boom")\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("KAI_TEST_SECRET", "must-not-leak")
    reg = RpcToolRegistry(scripts, timeout=10)
    tools = reg.list_tools()
    names = {t["name"] for t in tools}
    assert names == {"rpc_echo", "rpc_fail"}
    res = reg.call_tool("rpc_echo", {"text": "مرحبا"})
    assert res["ok"] is True and res["result"] == {"text": "مرحبا", "secret": None}
    bad = reg.call_tool("rpc_fail", {})
    assert bad["ok"] is False and "ValueError" in bad["error"]
    # JSON-RPC dispatch + stdio server
    req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
           "params": {"name": "rpc_echo", "arguments": {"text": "hi"}}}
    resp = dispatch_request(reg, req)
    assert resp["result"]["content"] == {"text": "hi", "secret": None}
    err = dispatch_request(reg, {"jsonrpc": "2.0", "id": 2, "method": "no/such"})
    assert err["error"]["code"] == -32601
    import io
    inp = io.StringIO(json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/list"}) + "\n"
                      + json.dumps(req) + "\n" + "not-json\n")
    out = io.StringIO()
    assert serve_stdio(reg, stdin=inp, stdout=out) == 0
    lines = [json.loads(line) for line in out.getvalue().splitlines()]
    assert lines[0]["result"]["tools"] and lines[1]["result"]["content"]["text"] == "hi"
    assert lines[2]["error"]["code"] == -32700
    # CLI describe/call/list in subprocess
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "WINDIR", "PYTHONIOENCODING")}
    env["PYTHONIOENCODING"] = "utf-8"
    desc = subprocess.run([sys.executable, "-m", "kai_agents.rpc", "describe", str(scripts / "echo_tool.py")],
                          capture_output=True, text=True, env=env, timeout=30)
    assert desc.returncode == 0 and json.loads(desc.stdout)["spec"]["name"] == "rpc_echo"
    call = subprocess.run([sys.executable, "-m", "kai_agents.rpc", "call", str(scripts / "echo_tool.py"),
                           '{"text":"cli"}'], capture_output=True, text=True, env=env, timeout=30)
    assert call.returncode == 0 and json.loads(call.stdout)["result"] == {"text": "cli", "secret": None}
    # path containment rejects a script outside the registered directory
    outside = tmp_path / "outside.py"
    outside.write_text("TOOL_SPEC = {'name':'x'}\ndef run(a): return 1\n", encoding="utf-8")
    with pytest.raises(RpcError):
        run_script_rpc(outside, "describe", allow_dir=scripts)


def test_python_rpc_timeout(tmp_path):
    slow = tmp_path / "slow.py"
    slow.write_text("import time\ndef run(a):\n    time.sleep(3)\n    return 1\n", encoding="utf-8")
    res = run_script_rpc(slow, "call", {}, timeout=0.2)
    assert res["ok"] is False and "timed out" in res["error"]
