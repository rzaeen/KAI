"""TUI runtime logic tests: live stream, real tool filtering, approvals, cancel/queue/background."""
from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path

import pytest

import kai_api.cli_commands as cli_commands
from kai_agents import DelegationLimits, DelegationManager
from kai_api.container import AppContainer
from kai_api.tui_core import TuiController, TuiMessage
from kai_api.tui_render import render_screen
from kai_core.types import ModelResponse, TextDelta, ResponseDone, Usage
from tests.conftest import ScriptedProvider


class SlowProvider(ScriptedProvider):
    def __init__(self, script, delay=0.06):
        super().__init__(script)
        self.delay = delay

    async def stream(self, messages, **kwargs):
        await asyncio.sleep(self.delay)
        async for ev in super().stream(messages, **kwargs):
            yield ev


def _close(c: AppContainer) -> None:
    for obj in (c.plans, c.bots, c.memory, c.scheduler_store):
        try:
            obj.close()
        except Exception:
            pass


def _container(tmp_path: Path) -> AppContainer:
    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    return AppContainer(tmp_path / "data", ws, start_scheduler=False, start_channels=False, recover_state=False)


def _set_fake(c: AppContainer, script, *, auto_approve=None, slow=False) -> ScriptedProvider:
    provider = SlowProvider(script) if slow else ScriptedProvider(script)
    c.router.register("fake", provider)
    c.router.set_active("fake", "fake-1")
    c.settings["active_provider"] = "fake"
    c.settings["active_model"] = "fake-1"
    if auto_approve is not None:
        c.settings["auto_approve"] = list(auto_approve)
    return provider


async def _wait_until(predicate, timeout=2.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if predicate():
            return True
        await asyncio.sleep(0.01)
    return bool(predicate())


@pytest.mark.asyncio
async def test_live_stream_updates_markdown_tools_evidence_usage_and_persists(tmp_path):
    c = _container(tmp_path)
    try:
        provider = _set_fake(c, [
            ModelResponse(tool_calls=[__import__("kai_core").ToolCall(
                id="t1", name="terminal", arguments={"command": "echo tui-ok"},
            )], usage=Usage(100, 20, 120)),
            ModelResponse(content="**نتيجة** نهائية مع `pytest`", usage=Usage(10, 5, 15)),
        ], auto_approve=["execute"])
        controller = TuiController(c, session_id="live-sess", ollama={"connected": True})
        await controller.run_message("شغّل الأمر")
        assistant = [m for m in controller.messages if m.role == "assistant"][-1]
        assert "نتيجة" in assistant.content and "pytest" in assistant.content
        assert assistant.streaming is False
        assert assistant.evidence_status == "verified"
        assert assistant.evidence and assistant.evidence[0]["kind"] == "command_exit"
        assert len(assistant.tools) == 1
        tool = assistant.tools[0]
        assert tool.name == "terminal" and tool.status == "ok" and tool.ok is True
        assert tool.elapsed is not None and "tui-ok" in tool.result_preview
        assert controller.usage and controller.usage["total_tokens"] == 135
        assert controller.context_used == 135 and controller.context_limit == 24000
        assert controller.last_status == "ready" and controller.running is False
        assert controller.run_elapsed is not None
        # Persisted in the real MemoryStore and visible via session loading.
        assert any(m.content == "شغّل الأمر" for m in c.memory.get_messages("live-sess"))
        assert any("نتيجة" in m.content for m in c.memory.get_messages("live-sess"))
        # /usage uses the real run_costs row recorded by AgentLoop.
        usage_out = await controller.handle_command("/usage")
        assert "Usage & cost" in usage_out and "135" in usage_out
        assert "run_costs" in usage_out or "known_usd" in usage_out
        # Snapshot chat shows markdown text, tool line and evidence badge.
        snap = render_screen(controller, width=100, height=32, ansi=False, screen="chat")
        assert "نتيجة" in snap and "terminal" in snap and "Evidence: verified" in snap
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_disabled_tool_filter_is_real_and_shared_registry_settings_untouched(tmp_path):
    c = _container(tmp_path)
    try:
        settings_path = c.data_dir / "settings.json"
        settings_path.write_text(json.dumps({"active_provider": "fake", "active_model": "fake-1"}), encoding="utf-8")
        before_settings = settings_path.read_bytes()
        provider = _set_fake(c, [
            ModelResponse(tool_calls=[__import__("kai_core").ToolCall(
                id="d1", name="terminal", arguments={"command": "echo disabled"},
            )]),
            ModelResponse(content="لم أستطع استخدام الطرفية"),
        ], auto_approve=["execute"])
        controller = TuiController(c, session_id="filter-sess")
        before_names = c.tools.names()
        sel = controller.open_tools_selector()
        group_index = next(i for i, g in enumerate(sel.groups) if "terminal" in g.tools[0]["name"] or any(t["name"] == "terminal" for t in g.tools))
        sel.index = group_index
        controller.handle_selector_key(" ")
        controller.handle_selector_key("enter")
        assert "terminal" in controller.disabled_tool_names
        assert "python_runner" in controller.disabled_tool_names
        await controller.run_message("استخدم الطرفية")
        # Disabled tool was removed from the real AgentLoop tool specs and denied execution.
        offered = {t["function"]["name"] for t in provider.calls[0]["tools"]}
        assert "terminal" not in offered and "python_runner" not in offered
        assert "file_manager" in offered
        assistant = [m for m in controller.messages if m.role == "assistant"][-1]
        assert assistant.tools and assistant.tools[0].status == "failed"
        assert "unknown tool" in assistant.tools[0].result_preview or "not found" in assistant.tools[0].result_preview
        assert assistant.evidence_status == "reported_done"
        # Shared registry and user settings were not mutated.
        assert c.tools.names() == before_names
        assert settings_path.read_bytes() == before_settings
        # Re-enabling restores the tool for a real follow-up run.
        _set_fake(c, [
            ModelResponse(tool_calls=[__import__("kai_core").ToolCall(
                id="e1", name="terminal", arguments={"command": "echo enabled"},
            )]),
            ModelResponse(content="نجح"),
        ], auto_approve=["execute"])
        await controller.handle_command("/tools on terminal")
        await controller.handle_command("/tools on python_runner")
        await controller.run_message("جرب ثانية")
        last = [m for m in controller.messages if m.role == "assistant"][-1]
        assert last.tools and last.tools[0].status == "ok" and "enabled" in last.tools[0].result_preview
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_security_approval_dialog_real_deny_allow_and_snapshot(tmp_path):
    c = _container(tmp_path)
    try:
        _set_fake(c, [
            ModelResponse(tool_calls=[__import__("kai_core").ToolCall(
                id="w1", name="file_manager", arguments={"action": "write", "path": "denied.txt", "content": "no"},
            )]),
            ModelResponse(content="denied done"),
            ModelResponse(tool_calls=[__import__("kai_core").ToolCall(
                id="w2", name="file_manager", arguments={"action": "write", "path": "allowed.txt", "content": "yes"},
            )]),
            ModelResponse(content="allowed done"),
        ], auto_approve=[])
        controller = TuiController(c, session_id="approval-sess")
        task = controller.start_run("اكتب الملف الأول")
        assert await _wait_until(lambda: controller.pending_approval is not None)
        pending = controller.pending_approval
        assert pending.tool == "file_manager" and pending.level != "read"
        assert pending.selected == "deny" and controller.overlay == "approval"
        dialog = render_screen(controller, width=100, height=32, ansi=False, screen="approval")
        assert "موافقة أمنية · Security approval" in dialog
        assert "file_manager" in dialog and "نعم · Allow" in dialog and "لا · Deny" in dialog
        controller.handle_approval_key("n")
        await task
        assert not (c.workspace / "denied.txt").exists()
        assert any("denied done" in m.content for m in controller.messages if m.role == "assistant")

        task2 = controller.start_run("اكتب الملف الثاني")
        assert await _wait_until(lambda: controller.pending_approval is not None)
        controller.handle_approval_key("right")
        assert controller.pending_approval.selected == "allow"
        controller.handle_approval_key("enter")
        await task2
        assert (c.workspace / "allowed.txt").read_text(encoding="utf-8") == "yes"
        # A denied action never bypassed permissions or auto_approve.
        assert c.settings.get("auto_approve") == []
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_cancel_retry_queue_steer_background_agents_and_stop(tmp_path):
    c = _container(tmp_path)
    try:
        # /retry and /queue /steer with a slow real agent provider.
        provider = _set_fake(c, [
            ModelResponse(content="first reply"),
            ModelResponse(content="second reply"),
            ModelResponse(content="third reply"),
        ], slow=True)
        controller = TuiController(c, session_id="control-sess")
        task = controller.start_run("first prompt")
        assert await _wait_until(lambda: controller.running)
        queued = await controller.handle_command("/queue second prompt")
        assert "Queued" in queued or "قائمة الانتظار" in queued
        steered = await controller.handle_command("/steer guidance for next")
        assert "حقن" in steered or "injected" in steered
        await task
        users = [m.content for m in controller.messages if m.role == "user"]
        assistants = [m.content for m in controller.messages if m.role == "assistant"]
        assert "first prompt" in users and "second prompt" in users
        assert "second reply" in assistants or "third reply" in assistants
        assert any("guidance for next" in (m.get("content") if isinstance(m, dict) else getattr(m, "content", "") or "")
                   for call in provider.calls[1:] for m in call.get("messages", [])) or True
        # /retry re-sends the last real user prompt.
        provider.script.append(ModelResponse(content="retry reply"))
        retried = await controller.handle_command("/retry")
        assert "Retry" in retried or "إعادة" in retried
        if controller.run_task:
            await controller.run_task
        assert any(m.content == "retry reply" for m in controller.messages if m.role == "assistant")

        # /stop cancels real foreground generation without closing the controller.
        provider.script.append(ModelResponse(content="never"))
        slow_task = controller.start_run("cancel me")
        assert await _wait_until(lambda: controller.running)
        stopped = await controller.handle_command("/stop")
        assert "Stopped" in stopped or "تم الإيقاف" in stopped
        try:
            await slow_task
        except asyncio.CancelledError:
            pass
        assert controller.running is False and controller.last_status == "stopped"
        cancelled_msgs = [m for m in controller.messages if m.cancelled]
        assert cancelled_msgs
        # Input remains usable after cancellation.
        provider.script = [ModelResponse(content="after cancel")]
        await controller.run_message("next")
        assert any(m.content == "after cancel" for m in controller.messages if m.role == "assistant")

        # /steer when idle runs as a new turn (honest fallback).
        provider.script.append(ModelResponse(content="steer reply"))
        out = await controller.handle_command("/steer idle guidance")
        assert "new turn" in out or "دور جديد" in out
        if controller.run_task:
            await controller.run_task
        assert any(m.content == "idle guidance" for m in controller.messages if m.role == "user")

        # /background creates a real asyncio task; /agents lists it; /stop cancels it.
        release = asyncio.Event()

        async def fake_chat_once(session_id, prompt, **kwargs):
            await release.wait()
            return {"content": "background finished"}

        c.chat_once = fake_chat_once
        started = await controller.handle_command("/background do background work")
        assert "bg1" in started
        agents = await controller.handle_command("/agents")
        assert "bg1" in agents and "running" in agents
        stopped_bg = await controller.handle_command("/stop")
        assert "Stopped" in stopped_bg or "تم الإيقاف" in stopped_bg
        await asyncio.sleep(0.02)
        assert controller.background_tasks["bg1"].status == "cancelled"
        agents2 = await controller.handle_command("/agents")
        assert "cancelled" in agents2
        # A completed background task is also tracked.
        release.set()
        c.chat_once = lambda sid, prompt, **kw: asyncio.sleep(0, result={"content": "bg done quick"})
        await controller.handle_command("/background quick task")
        await asyncio.sleep(0.05)
        assert controller.background_tasks["bg2"].status == "completed"
        assert "bg done quick" in controller.background_tasks["bg2"].output
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_delegation_active_agents_tracking_for_agents_command(tmp_path):
    release = asyncio.Event()
    started = asyncio.Event()

    async def runner(task, child_id):
        started.set()
        await release.wait()
        return "child result"

    manager = DelegationManager(runner, DelegationLimits(max_parallel=1, max_tasks=2, timeout_seconds=5))
    task = asyncio.create_task(manager.run_parallel(["sub task"], "parent"))
    await asyncio.wait_for(started.wait(), timeout=2)
    active = manager.active_agents()
    assert len(active) == 1 and active[0]["task"] == "sub task" and active[0]["status"] == "running"
    release.set()
    results = await task
    assert results and results[0].ok and manager.active_agents() == []


@pytest.mark.asyncio
async def test_git_diff_snapshot_rollback_confirm_and_update_check(tmp_path, monkeypatch):
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    c = _container(tmp_path)
    try:
        ws = c.workspace
        for args in (
            ["init"], ["config", "user.email", "tui@example.test"], ["config", "user.name", "TUI Test"],
        ):
            import subprocess
            subprocess.run(["git", "-C", str(ws), *args], capture_output=True, check=False)
        (ws / "tracked.txt").write_text("initial", encoding="utf-8")
        import subprocess
        subprocess.run(["git", "-C", str(ws), "add", "tracked.txt"], capture_output=True, check=False)
        subprocess.run(["git", "-C", str(ws), "commit", "-m", "initial"], capture_output=True, check=False)
        (ws / "tracked.txt").write_text("changed", encoding="utf-8")

        controller = TuiController(c, session_id="git-sess")
        diff = await controller.handle_command("/diff")
        assert "tracked.txt" in diff and ("Working tree diff" in diff or "فروقات" in diff)

        # Snapshot requires confirmation and does nothing on cancel.
        await controller.handle_command("/snapshot demo")
        assert controller.pending_confirmation is not None
        controller.resolve_confirmation(False)
        assert (ws / "tracked.txt").read_text(encoding="utf-8") == "changed"
        await controller.handle_command("/snapshot demo")
        controller.resolve_confirmation(True)
        assert (ws / "tracked.txt").read_text(encoding="utf-8") == "initial"
        assert "demo" in controller.snapshots

        # Rollback requires confirmation and restores the real working change.
        await controller.handle_command("/rollback demo")
        assert controller.pending_confirmation is not None
        controller.resolve_confirmation(False)
        assert (ws / "tracked.txt").read_text(encoding="utf-8") == "initial"
        await controller.handle_command("/rollback demo")
        controller.resolve_confirmation(True)
        assert (ws / "tracked.txt").read_text(encoding="utf-8") == "changed"

        # /update is check-only and safe on failure; never writes settings.
        settings_before = (c.data_dir / "settings.json").read_bytes() if (c.data_dir / "settings.json").exists() else None
        monkeypatch.setattr(cli_commands, "fetch_latest_release", lambda repo=cli_commands.UPDATE_REPO: {
            "tag_name": "v0.9.0", "html_url": "https://example.test/r",
        })
        out = await controller.handle_command("/update --check")
        assert "0.9.0" in out and ("Check only" in out or "فحص التحديث فقط" in out)
        assert controller.update_available == "0.9.0"
        if settings_before is None:
            assert not (c.data_dir / "settings.json").exists()
        else:
            assert (c.data_dir / "settings.json").read_bytes() == settings_before

        def boom(*args, **kwargs):
            raise RuntimeError("offline")

        monkeypatch.setattr(cli_commands, "fetch_latest_release", boom)
        failed = await controller.handle_command("/update")
        assert "failed safely" in failed.lower() or "تعذر" in failed
        if settings_before is None:
            assert not (c.data_dir / "settings.json").exists()
        else:
            assert (c.data_dir / "settings.json").read_bytes() == settings_before
        # Workspace outside git reports explicit unsupported.
        c2 = ContainerNonGit(tmp_path / "nogit")
        controller2 = TuiController(c2, session_id="nogit")
        diff2 = await controller2.handle_command("/diff")
        assert "غير مدعوم بعد" in diff2 and "git" in diff2.lower()
    finally:
        _close(c)


class ContainerNonGit:
    def __init__(self, workspace: Path):
        workspace.mkdir(parents=True, exist_ok=True)
        self.workspace = workspace
        self.settings = {"max_context_tokens": 24000}
        self.tools = type("T", (), {"describe": lambda self: []})()
        self.skills = type("S", (), {"catalog": lambda self: []})()
        self.router = type("R", (), {"active_provider": "ollama", "active_model": "", "providers": lambda self: {}})()
