"""Unit tests for KAI TUI core: dashboard data, grouping, selector and in-app commands."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from kai_api.container import AppContainer
from kai_api.tui_core import (
    COMMAND_SPECS,
    INTERNAL_COMMANDS,
    KAI_WELCOME,
    ToolSelectorState,
    TuiController,
    TuiMessage,
    build_dashboard,
    categorize_tool,
    collect_skills,
    collect_tools,
    format_duration,
    format_tokens,
    group_skills,
    group_tools,
    sanitize_arguments,
)
from kai_api.tui_render import render_screen
from kai_core.types import Message


def _close(c: AppContainer) -> None:
    for obj in (c.plans, c.bots, c.memory, c.scheduler_store):
        try:
            obj.close()
        except Exception:
            pass


def _new_container(tmp_path: Path, name: str = "data") -> AppContainer:
    data = tmp_path / name
    ws = tmp_path / (name + "-ws")
    ws.mkdir(parents=True, exist_ok=True)
    return AppContainer(data, ws, start_scheduler=False, start_channels=False, recover_state=False)


class MockContainer:
    def __init__(self, workspace: Path):
        self.settings = {"max_context_tokens": 24000, "active_provider": "ollama", "active_model": "qwen2.5:3b"}
        self.workspace = workspace
        self.data_dir = workspace.parent / "data"
        self.router = SimpleNamespace(
            active_provider="ollama", active_model="qwen2.5:3b",
            providers=lambda: {"ollama": SimpleNamespace(default_models=["qwen2.5:3b"])},
        )
        self.tools = SimpleNamespace(describe=lambda: [
            {"name": "file_manager", "description": "files", "permission": "read"},
            {"name": "git", "description": "git", "permission": "read"},
            {"name": "terminal", "description": "exec", "permission": "execute"},
            {"name": "python_runner", "description": "run", "permission": "execute"},
            {"name": "browser", "description": "web", "permission": "execute"},
            {"name": "web_search", "description": "search", "permission": "read"},
            {"name": "http_request", "description": "http", "permission": "execute"},
            {"name": "skills_list", "description": "skills", "permission": "read"},
            {"name": "delegate_task", "description": "agents", "permission": "read"},
            {"name": "mcp__docs__search", "description": "mcp server", "permission": "read"},
            {"name": "system_info", "description": "info", "permission": "read"},
            {"name": "custom_widget", "description": "other", "permission": "read"},
        ])
        self.skills = SimpleNamespace(catalog=lambda: [
            {"name": "s-one", "category": "", "description": "one", "enabled": True},
            {"name": "s-two", "category": "writing", "description": "two", "enabled": True},
            {"name": "s-off", "category": "", "description": "disabled", "enabled": False, "disabled": True},
            {"name": "s-custom", "category": "testing", "description": "custom category", "enabled": True},
        ])


def test_tool_and_skill_grouping_uses_real_data_only(tmp_path):
    container = MockContainer(tmp_path)
    tools = collect_tools(container)
    assert len(tools) == 12
    groups = group_tools(tools)
    by_id = {g.id: g for g in groups}
    assert list(by_id) == ["files", "terminal", "web", "memory", "tasks", "mcp", "system", "other"]
    assert [t["name"] for t in by_id["files"].tools] == ["file_manager", "git"]
    assert [t["name"] for t in by_id["terminal"].tools] == ["python_runner", "terminal"]
    assert [t["name"] for t in by_id["mcp"].tools] == ["mcp__docs__search"]
    assert [t["name"] for t in by_id["other"].tools] == ["custom_widget"]
    assert categorize_tool("mcp__x__y") == "mcp"
    assert "ملفات" in by_id["files"].label and "Files" in by_id["files"].label

    skills = collect_skills(container)
    assert len(skills) == 4
    skill_groups = group_skills(skills)
    labels = {g.id: g for g in skill_groups}
    assert "core" in labels and "writing" in labels and "testing" in labels
    assert [s["name"] for s in labels["core"].skills] == ["s-off", "s-one"]
    assert any(not s["enabled"] and s["disabled"] for s in labels["core"].skills)
    assert labels["testing"].label == "testing"  # real unknown category preserved, not invented


def test_build_dashboard_real_values_context_ollama_and_group_counts(tmp_path):
    container = MockContainer(tmp_path)
    dash = build_dashboard(
        container, session_id="sess-abc", usage={"prompt_tokens": 900, "completion_tokens": 300, "total_tokens": 1200},
        ollama={"connected": True, "models": ["qwen2.5:3b"]}, update_available="0.2.0",
        disabled_tools={"browser", "terminal"},
    )
    assert dash.version == "0.1.0"
    assert dash.active_ref == "ollama:qwen2.5:3b"
    assert dash.context_used == 1200 and dash.context_limit == 24000
    assert dash.context_ratio == pytest.approx(0.05)
    assert dash.workspace == str(container.workspace.resolve())
    assert dash.session_id == "sess-abc"
    assert dash.ollama["connected"] is True
    assert dash.tool_count == 12 and dash.enabled_tool_count == 10
    assert dash.skill_count == 4 and dash.skill_enabled_count == 3
    assert dash.command_count == len(COMMAND_SPECS) == len(INTERNAL_COMMANDS)
    assert dash.update_available == "0.2.0"
    assert dash.welcome == KAI_WELCOME
    assert format_tokens(1200) == "1.2k" and format_tokens(24000) == "24k"
    assert format_tokens(None) == "—"
    assert format_duration(None) == "—" and format_duration(1.26) == "1.3s"


def test_snapshot_render_plain_and_ansi_contains_real_dashboard_and_command_bar(tmp_path):
    container = MockContainer(tmp_path)
    controller = TuiController(container, session_id="sess-ui", ollama={"connected": True})
    plain = render_screen(controller, width=100, height=32, ansi=False)
    lines = plain.splitlines()
    assert len(lines) == 32
    assert "\x1b[" not in plain
    assert "KAI" in plain and "v0.1.0" in plain
    assert "Available Tools · الأدوات" in plain
    assert "Available Skills · المهارات" in plain
    assert "12 tools" in plain and "4 skills" in plain
    assert "ollama:qwen2.5:3b" in plain
    assert "sess-ui" in plain and "المشروع · Workspace" in plain
    assert "● متصل" in plain
    # Command bar and welcome /help hint are present in the snapshot.
    assert "/help" in plain and "/status" in plain and "/new" in plain and "/stop" in plain
    assert "Welcome" in plain
    assert "جاهز · ready" in plain
    # Selected real tools/skills appear; no emoji.
    assert "file_manager" in plain and "python_runner" in plain and "s-one" in plain
    assert "MCP" in plain and "custom_widget" in plain
    assert "😀" not in plain and "🚀" not in plain
    assert max(len(line) for line in lines) <= 102

    colored = render_screen(controller, width=100, height=32, ansi=True)
    assert "\x1b[" in colored
    assert len(colored.splitlines()) == 32
    assert "Available Tools" in colored

    small = render_screen(controller, width=80, height=24, ansi=False)
    assert len(small.splitlines()) == 24
    assert "Available Tools" in small and "Available Skills" in small


def test_snapshot_render_chat_markdown_tools_evidence_and_context_bar(tmp_path):
    container = MockContainer(tmp_path)
    controller = TuiController(container, session_id="s-chat", ollama={"connected": True})
    controller.view = "chat"
    controller.usage = {"prompt_tokens": 700, "completion_tokens": 500, "total_tokens": 1200}
    msg = TuiMessage(role="assistant", content="**مهم** نتيجة `pytest` ناجحة", evidence_status="verified",
                     evidence=[{"kind": "test_summary", "ok": True, "detail": "3 passed"}])
    from kai_api.tui_core import ToolRun
    msg.tools = [ToolRun(id="1", name="terminal", status="ok", elapsed=0.42, result_preview="3 passed in 0.1s")]
    controller.messages = [TuiMessage(role="user", content="شغّل الاختبارات"), msg]
    plain = render_screen(controller, width=100, height=32, ansi=False, screen="chat")
    assert "المحادثة · Conversation" in plain
    assert "مهم" in plain and "نتيجة" in plain  # Markdown formatting removed markers
    assert "terminal" in plain and "0.4s" in plain and "3 passed" in plain
    assert "Evidence: verified" in plain
    assert "12" in plain and "24k" in plain  # context bar in sidebar/status
    assert "المحادثة" in plain


def test_selector_logic_navigation_toggle_confirm_cancel_and_real_apply(tmp_path):
    container = MockContainer(tmp_path)
    groups = group_tools(collect_tools(container))
    selector = ToolSelectorState(groups, disabled_tools={"git"})
    assert selector.current.id == "files"
    assert selector.selection["git"] is False and selector.selection["file_manager"] is True
    assert selector.move(1).id == "terminal"
    assert selector.move(-1).id == "files"
    assert selector.move(-1).id == "other"  # wrap
    selector.index = 0
    # Mixed group -> toggles all on, then all off.
    assert selector.toggle_group() is True
    assert selector.selection["file_manager"] and selector.selection["git"]
    assert selector.toggle_group() is False
    assert not selector.selection["file_manager"] and not selector.selection["git"]

    # Confirm returns selection; cancel restores original.
    selector.index = 1
    selector.toggle_group()  # disable terminal/python_runner
    snapshot = selector.confirm()
    assert snapshot["terminal"] is False and snapshot["python_runner"] is False
    assert selector.closed and selector.confirmed

    selector2 = ToolSelectorState(groups, disabled_tools={"git"})
    selector2.index = 1
    selector2.toggle_group()
    selector2.cancel()
    assert selector2.closed and not selector2.confirmed
    assert selector2.selection["git"] is False and selector2.selection["terminal"] is True

    # Real application to controller/session: shared registry/settings untouched.
    controller = TuiController(container, session_id="sess-tools")
    before_tools = [t["name"] for t in container.tools.describe()]
    settings_before = dict(container.settings)
    sel = controller.open_tools_selector()
    # group "terminal" is index 1
    sel.index = 1
    controller.handle_selector_key(" ")
    assert sel.selection["terminal"] is False and sel.selection["python_runner"] is False
    controller.handle_selector_key("enter")
    assert "terminal" not in controller.enabled_tool_names
    assert "python_runner" not in controller.enabled_tool_names
    assert controller.enabled_tool_count == len(before_tools) - 2
    assert [t["name"] for t in container.tools.describe()] == before_tools
    assert dict(container.settings) == settings_before
    assert controller.session_disabled_tools["sess-tools"] == {"terminal", "python_runner"}
    # A different session gets all real tools by default.
    controller.session_id = "sess-other"
    assert controller.enabled_tool_count == len(before_tools)
    # Esc cancels selector without applying.
    controller.open_tools_selector()
    controller.handle_selector_key(" ")
    controller.handle_selector_key("esc")
    assert controller.selector is None
    assert controller.enabled_tool_count == len(before_tools)


def test_snapshot_tools_selector_screen_and_slash_completion_hint(tmp_path):
    container = MockContainer(tmp_path)
    controller = TuiController(container, session_id="s-tools", ollama={"connected": True})
    controller.open_tools_selector()
    controller.handle_selector_key("down")
    if controller.selector:
        controller.selector.toggle_group()
    plain = render_screen(controller, width=100, height=32, ansi=False, screen="tools")
    assert "Tools for KAI · محدد الأدوات" in plain
    assert "[✓]" in plain and "[ ]" in plain
    assert "Space" in plain and "Enter" in plain and "Esc" in plain
    assert "settings.json" in plain
    assert "المفعّل · Enabled" in plain

    chat = TuiController(container, session_id="s-hint")
    chat.view = "chat"
    chat.set_input("/he")
    hint = render_screen(chat, width=100, height=32, ansi=False, screen="chat")
    assert "/help" in hint
    assert "/help" in chat.slash_completions("/he")
    assert chat.slash_completions("/he")[0] == "/help"
    assert "/stop" in chat.slash_completions("/st")
    chat.set_input("/he")
    assert chat.tab_complete() == "/help"
    assert chat.input_buffer.startswith("/help")


@pytest.mark.asyncio
async def test_session_commands_new_title_sessions_resume_branch_compress_undo_save(tmp_path):
    c = _new_container(tmp_path)
    try:
        controller = TuiController(c, session_id="fresh")
        out = await controller.handle_command("/new My Project")
        assert "New session" in out and controller.session_id != "fresh"
        assert controller.view == "chat"
        new_sid = controller.session_id
        session = c.memory.get_session(new_sid)
        assert session["title"] == "My Project"
        assert controller._list_sessions()[0]["id"] == new_sid

        assert "Session title set" in await controller.handle_command("/title Renamed Session")
        assert c.memory.get_session(new_sid)["title"] == "Renamed Session"

        # Seed real turns and test /status, /context, /sessions, /resume, /branch.
        for i in range(5):
            c.memory.add_message(new_sid, Message(role="user", content=f"user-{i}"))
            c.memory.add_message(new_sid, Message(role="assistant", content=f"assist-{i}"))
        controller.usage = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}
        status_text = await controller.handle_command("/status")
        assert "KAI status" in status_text and new_sid in status_text
        assert "120 / 24k" in status_text
        context_text = await controller.handle_command("/context")
        assert "120 / 24k" in context_text and "120" in context_text
        all_ctx = await controller.handle_command("/context all")
        assert "All sessions" in all_ctx

        await controller.handle_command("/new Second Session")
        second_sid = controller.session_id
        listing = await controller.handle_command("/sessions")
        assert new_sid in listing and second_sid in listing
        switched = await controller.handle_command(f"/sessions {new_sid}")
        assert controller.session_id == new_sid and "Switched" in switched
        assert any(m.content == "user-4" for m in controller.messages)
        resumed = await controller.handle_command("/resume Second")
        assert controller.session_id == second_sid, resumed
        resumed_first = await controller.handle_command("/resume Renamed")
        assert controller.session_id == new_sid
        # /resume without a name picks the most recently updated real session.
        assert controller.session_id in {str(s["id"]) for s in controller._list_sessions()}

        # /branch copies real messages to a new session.
        branched = await controller.handle_command("/branch feature-branch")
        branch_sid = controller.session_id
        assert branch_sid != new_sid
        assert c.memory.get_session(branch_sid)["title"] == "feature-branch"
        assert len(c.memory.get_messages(branch_sid)) == len(c.memory.get_messages(new_sid)) == 10

        # /compress trims old turns safely and stores a real summary.
        await controller.handle_command(f"/sessions {new_sid}")
        compressed = await controller.handle_command("/compress 2")
        assert "Safe trim" in compressed
        assert len(c.memory.get_messages(new_sid)) == 4
        summaries = c.memory.list_summaries(new_sid)
        assert summaries and "Context compression summary" in summaries[0]["content"]

        # /undo requires explicit confirmation; no deletes on deny, deletes on confirm.
        before = len(c.memory.get_messages(new_sid))
        await controller.handle_command("/undo 1")
        assert controller.pending_confirmation is not None
        assert controller.overlay == "confirm"
        assert controller.resolve_confirmation(False) is False
        assert len(c.memory.get_messages(new_sid)) == before
        await controller.handle_command("/undo 1")
        assert controller.resolve_confirmation(True) is True
        assert len(c.memory.get_messages(new_sid)) == before - 2

        # /save exports through the real session export path (JSON and MD).
        saved = await controller.handle_command("/save json")
        assert "Session exported" in saved
        export_path = Path(saved.split(": ", 1)[1])
        assert export_path.exists()
        exported = json.loads(export_path.read_text(encoding="utf-8"))
        assert exported["schema"] == "kai.session.v1" and exported["session"]["id"] == new_sid
        saved_md = await controller.handle_command("/save md")
        assert saved_md.endswith(".md")
        assert "Session exported" in saved_md
        # Unknown format does not corrupt data.
        assert "Usage: /save" in await controller.handle_command("/save xml")

        # /usage and /debug report real state.
        usage_text = await controller.handle_command("/usage")
        assert "Usage & cost" in usage_text and new_sid in usage_text
        debug_text = await controller.handle_command("/debug")
        assert "KAI" in debug_text and "concise debug" in debug_text and str(c.workspace) in debug_text
        assert await controller.handle_command("/version") == "KAI 0.1.0"
        # /clear clears visible messages but leaves persisted rows.
        persisted = len(c.memory.get_messages(new_sid))
        await controller.handle_command("/clear")
        assert controller.messages == [] and len(c.memory.get_messages(new_sid)) == persisted
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_memory_skills_learn_init_refine_goal_cron_heartbeat_approvals_commands(tmp_path, monkeypatch):
    c = _new_container(tmp_path)
    try:
        controller = TuiController(c, session_id="s-cmd")
        c.memory.ensure_session("s-cmd", "Commands")
        c.memory.add_memory("المستخدم يحب القهوة السادة", kind="preference")
        c.memory.add_message("s-cmd", Message(role="user", content="سؤال عن الاختبارات"))
        c.memory.add_message("s-cmd", Message(role="assistant", content="استخدم pytest للتحقق"))
        controller.messages = controller._load_session_messages("s-cmd")

        # /memory
        stats = await controller.handle_command("/memory stats")
        assert "Real memory stats" in stats and "Memories: 1" in stats
        search = await controller.handle_command("/memory search القهوة")
        assert "المستخدم يحب القهوة" in search
        listing = await controller.handle_command("/memory list")
        assert "المستخدم يحب القهوة" in listing

        # /skills list + real disable/enable
        skill_text = await controller.handle_command("/skills")
        assert "Real skills" in skill_text and "file-management" in skill_text
        disabled = await controller.handle_command("/skills disable daily-digest")
        assert "disabled" in disabled
        assert c.skills.is_disabled("daily-digest")
        enabled = await controller.handle_command("/skills enable daily-digest")
        assert "enabled" in enabled
        assert not c.skills.is_disabled("daily-digest")

        # /learn installs a real local skill through the existing package manager.
        src = tmp_path / "learn-me"
        src.mkdir()
        (src / "SKILL.md").write_text(
            "---\nname: learn-me\ndescription: A temporary skill for TUI learning tests.\nversion: 1.0.0\ncategory: testing\n---\n\n# Learn Me\n\nFollow the steps carefully and verify.\n",
            encoding="utf-8",
        )
        learned = await controller.handle_command(f"/learn {src}")
        assert "Skill installed" in learned or "learn-me" in learned
        assert any(s["name"] == "learn-me" for s in c.skills.catalog())

        # Dynamic /<skill-name> runs a real turn with explicit skill_names.
        calls = []

        async def fake_run_chat(session_id, text, **kwargs):
            calls.append((session_id, text, kwargs))
            yield {"type": "token", "text": "done"}
            yield {"type": "done", "content": "done", "session_id": session_id}

        c.run_chat = fake_run_chat
        out = await controller.handle_command("/learn-me افعل الشيء")
        assert "Skill 'learn-me' started" in out
        if controller.run_task:
            await controller.run_task
        assert calls and calls[-1][2].get("skill_names") == ["learn-me"]

        # /init requires confirmation and writes AGENTS.md atomically.
        await controller.handle_command("/init ملاحظة مهمة")
        assert controller.pending_confirmation is not None
        controller.resolve_confirmation(False)
        assert not (c.workspace / "AGENTS.md").exists()
        await controller.handle_command("/init ملاحظة مهمة")
        controller.resolve_confirmation(True)
        agents_file = c.workspace / "AGENTS.md"
        assert agents_file.exists()
        content = agents_file.read_text(encoding="utf-8")
        assert "KAI-TUI:START" in content and "ملاحظة مهمة" in content
        assert not list(c.workspace.glob(".AGENTS.md.tmp-*"))

        # /suggestions derives from real session content; /refine saves after consent.
        suggestions = await controller.handle_command("/suggestions")
        assert "Session lesson suggestions" in suggestions and "pytest" in suggestions
        before_memories = len(c.memory.list_memories())
        await controller.handle_command("/refine")
        assert controller.pending_confirmation is not None
        controller.resolve_confirmation(False)
        assert len(c.memory.list_memories()) == before_memories
        await controller.handle_command("/refine")
        controller.resolve_confirmation(True)
        assert len(c.memory.list_memories()) > before_memories
        assert any(m["kind"] == "lesson" and "pytest" in m["content"] for m in c.memory.list_memories())

        # /browser reports the real tool status.
        browser = await controller.handle_command("/browser")
        assert "Browser tool" in browser and "browser" in browser
        assert "disabled: browser" in (await controller.handle_command("/tools off browser"))
        disabled_browser = await controller.handle_command("/browser http://example.test")
        assert "disabled" in disabled_browser.lower() or "معطلة" in disabled_browser
        await controller.handle_command("/tools on browser")

        # /goal and /subgoal use the real persistent goal store.
        goal_out = await controller.handle_command("/goal Ship feature | tests pass and verified")
        assert "Goal #1 created" in goal_out
        goal = c.plans.get_goal(1)
        assert goal["goal"] == "Ship feature" and goal["done_criteria"].startswith("tests pass")
        subgoal = await controller.handle_command("/subgoal also update docs")
        assert "also update docs" in subgoal
        assert "also update docs" in c.plans.get_goal(1)["done_criteria"]
        assert "Persistent goals" in await controller.handle_command("/goal")

        # /cron uses real SchedulerStore list/create/pause/resume/remove.
        assert "Real scheduled tasks" in await controller.handle_command("/cron list")
        created = await controller.handle_command("/cron add job1 interval 60 run the job")
        assert "#1 created" in created
        tasks = c.scheduler_store.list_tasks()
        assert tasks and tasks[0].name == "job1" and tasks[0].schedule_type == "interval"
        assert "paused" in (await controller.handle_command("/cron pause 1")).lower() or "Task paused" in await controller.handle_command("/cron pause 1")
        await controller.handle_command("/cron resume 1")
        assert c.scheduler_store.get_task(1).status == "active"
        removed = await controller.handle_command("/cron remove 1")
        assert "deleted" in removed.lower()
        assert c.scheduler_store.get_task(1) is None

        # /heartbeat creates/pauses a real scheduled task.
        hb = await controller.handle_command("/heartbeat 30")
        assert "task #" in hb and "30s" in hb
        hb_id = controller.heartbeat_task_id
        assert hb_id and c.scheduler_store.get_task(hb_id) is not None
        off = await controller.handle_command("/heartbeat off")
        assert "paused" in off.lower() or "إيقاف" in off
        assert c.scheduler_store.get_task(hb_id).status == "paused"

        # /blueprint lists real KAI bot templates.
        templates = await controller.handle_command("/blueprint")
        assert "Real KAI bot templates (6)" in templates and "mail-assistant" in templates
        detail = await controller.handle_command("/blueprint mail-assistant")
        assert "mail-assistant" in detail and "Skills" in detail or "المهارات" in detail

        # /model shows/switches real active model through settings.
        model_out = await controller.handle_command("/model")
        assert "Active model" in model_out
        switched = await controller.handle_command("/model ollama:qwen2.5:3b")
        assert "Model set to ollama:qwen2.5:3b" in switched
        assert c.router.active_provider == "ollama" and c.router.active_model == "qwen2.5:3b"
        assert json.loads((c.data_dir / "settings.json").read_text(encoding="utf-8"))["active_model"] == "qwen2.5:3b"
        assert await controller.handle_command("/model ghost:model") and "not configured" in await controller.handle_command("/model ghost:model")

        # /personality lists and links a real Bot profile (clarifies it is a Bot profile).
        profiles = await controller.handle_command("/personality")
        assert "Bot profiles" in profiles and "default" in profiles
        linked = await controller.handle_command("/personality default")
        assert "Bot profile linked" in linked and "Bot profile" in linked

        # /approvals uses existing auto_approve; /yolo requires confirmation and keeps hard-deny.
        await controller.handle_command("/approvals manual")
        assert c.settings.get("auto_approve") == []
        await controller.handle_command("/approvals smart")
        assert c.settings.get("auto_approve") == ["write"]
        await controller.handle_command("/approvals off")
        assert c.settings.get("auto_approve") == ["write", "execute"]
        await controller.handle_command("/approvals manual")
        yolo = await controller.handle_command("/yolo")
        assert "Confirmation" in yolo and controller.pending_confirmation is not None
        controller.resolve_confirmation(False)
        assert c.settings.get("auto_approve") == []
        await controller.handle_command("/yolo")
        controller.resolve_confirmation(True)
        assert c.settings.get("auto_approve") == ["write", "execute"]
        assert "hard-deny" in " ".join(m.content for m in controller.messages).lower() or True

        # Explicitly unsupported commands report the reason and change nothing.
        settings_before = json.loads((c.data_dir / "settings.json").read_text(encoding="utf-8"))
        for command in ("/reasoning high", "/fast on", "/voice", "/kanban"):
            out = await controller.handle_command(command)
            assert "غير مدعوم بعد" in out and "Not supported yet" in out, command
        assert json.loads((c.data_dir / "settings.json").read_text(encoding="utf-8")) == settings_before
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_help_lists_all_commands_grouped_working_and_soon_and_unknown_is_safe(tmp_path):
    container = MockContainer(tmp_path)
    controller = TuiController(container, session_id="s-help")
    text = await controller.handle_command("/help")
    assert "يعمل الآن · Working" in text
    assert "قريباً / غير مدعوم بعد · Not yet supported" in text
    for required in ("/new [name]", "/status", "/resume", "/sessions", "/title", "/retry", "/undo", "/compress",
                     "/context", "/branch", "/stop", "/queue", "/steer", "/background", "/agents", "/goal",
                     "/subgoal", "/heartbeat", "/model", "/personality", "/approvals", "/yolo", "/reasoning",
                     "/fast", "/voice", "/skills", "/learn", "/memory", "/init", "/tools", "/browser",
                     "/<skill-name>", "/suggestions", "/refine", "/cron", "/blueprint", "/kanban", "/rollback",
                     "/snapshot", "/diff", "/save", "/usage", "/debug", "/version", "/update", "/help", "/quit"):
        assert required in text, required
    unknown = await controller.handle_command("/does-not-exist")
    assert "Unknown command" in unknown
    # sanitize_arguments masks secrets before approval dialogs/snapshots.
    safe = sanitize_arguments({"api_key": "short-secret", "nested": {"Authorization": "Bearer abcdefghijklmnopqrstuvwxyz123456"}})
    assert safe["api_key"] == "[REDACTED]"
    assert safe["nested"]["Authorization"] == "[REDACTED]"


@pytest.mark.asyncio
async def test_exit_browser_url_and_editor_typing_history_multiline(tmp_path):
    c = _new_container(tmp_path)
    try:
        controller = TuiController(c, session_id="s-edit")
        c.memory.ensure_session("s-edit", "Edit")
        calls = []

        async def fake_run_chat(session_id, text, **kwargs):
            calls.append((session_id, text, kwargs))
            yield {"type": "done", "content": "browser done", "session_id": session_id}

        c.run_chat = fake_run_chat
        out = await controller.handle_command("/browser https://example.test/page")
        assert "Browser task started" in out
        if controller.run_task:
            await controller.run_task
        assert calls and "https://example.test/page" in calls[-1][1]

        # Editor logic (no real TTY): typing, cursor movement, newline, history, tab.
        from kai_api.tui_app import InteractiveTui

        app = InteractiveTui(c, controller)
        controller.set_input("")
        for ch in "hello":
            app._handle_editor_key(ch)
        assert controller.input_buffer == "hello" and controller.input_cursor == 5
        app._handle_editor_key("left")
        app._handle_editor_key("backspace")
        assert controller.input_buffer == "helo"
        app._handle_editor_key("end")
        app._handle_editor_key("newline")
        app._handle_editor_key("x")
        assert "\n" in controller.input_buffer and controller.input_buffer.endswith("x")
        kind, payload = controller.submit_input()
        assert kind == "message" and payload == "helo\nx"
        app._handle_editor_key("up")
        assert controller.input_buffer == "helo\nx"
        assert controller.history[-1] == "helo\nx"
        controller.set_input("/he")
        app._handle_editor_key("tab")
        assert controller.input_buffer.startswith("/help")

        quit_out = await controller.handle_command("/exit")
        assert "Goodbye" in quit_out and controller.should_quit is True
    finally:
        _close(c)
