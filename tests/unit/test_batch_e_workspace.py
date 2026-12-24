"""Phase 1 workspace unit tests: threads state machine, rooms, terminals, TUI commands/snapshots."""
from __future__ import annotations

import asyncio, json, sys, time
from pathlib import Path

import httpx, pytest

from kai_api.container import AppContainer
from kai_api.terminals import TerminalError, TerminalManager, parse_ssh_hosts
from kai_api.tui_core import TuiController
from kai_api.tui_render import render_screen
from kai_api.workspace import WorkspaceError, WorkspaceRateLimited
from kai_memory.store import RoomRevisionConflict
from kai_core.types import ModelResponse
from tests.conftest import ScriptedProvider


def _close(c):
    for obj in (getattr(c, "plans", None), getattr(c, "bots", None), getattr(c, "memory", None),
                getattr(c, "scheduler_store", None)):
        try: obj.close()
        except Exception: pass


@pytest.mark.asyncio
async def test_threads_state_transitions_archive_and_old_sessions(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        bot = c.bots.resolve_bot(None)
        ws = c.workspace_service
        thread = ws.create_thread(bot.id, title="مهمة اختبار")
        assert thread["state"] == "done" and thread["archived"] is False and thread["bot_id"] == bot.id
        assert c.memory.get_session(thread["session_id"]) is not None
        # explicit event transitions
        ws.observe_thread_event(thread["id"], {"type": "start"})
        assert c.memory.get_thread(thread["id"])["state"] == "running"
        ws.observe_thread_event(thread["id"], {"type": "approval_required"})
        assert c.memory.get_thread(thread["id"])["state"] == "needs"
        ws.observe_thread_event(thread["id"], {"type": "done", "content": "ok"})
        assert c.memory.get_thread(thread["id"])["state"] == "done"
        ws.observe_thread_event(thread["id"], {"type": "error", "message": "boom"})
        assert c.memory.get_thread(thread["id"])["state"] == "failed"
        # send message through fake model: running -> done
        c.router.register("fake", ScriptedProvider([ModelResponse(content="رد الموضوع")]))
        c.router.set_active("fake", "fake-1")
        c.settings["active_provider"] = "fake"; c.settings["active_model"] = "fake-1"
        res = await ws.send_thread_message(thread["id"], "مرحبا")
        assert res["content"] == "رد الموضوع" and res["thread"]["state"] == "done"
        # failure state
        c.router.register("fake", ScriptedProvider([ModelResponse(content="")]))
        # provider empty still succeeds; simulate error event via observer
        ws.observe_thread_event(thread["id"], {"type": "error", "message": "down"}, had_error=True)
        assert c.memory.get_thread(thread["id"])["state"] == "failed"
        # archive does not delete session/messages
        archived = ws.archive_thread(thread["id"])
        assert archived["archived"] is True and archived["state"] == "archived"
        assert ws.list_threads(bot.id, include_archived=False) == []
        assert c.memory.get_thread(thread["id"]) is not None
        with pytest.raises(WorkspaceError):
            await ws.send_thread_message(thread["id"], "بعد الأرشفة")
        # unarchive restores done
        restored = ws.update_thread(thread["id"], {"archived": False})
        assert restored["archived"] is False and restored["state"] == "done"
        # old legacy session without thread still works and untouched
        c.memory.ensure_session("legacy-session", "قديمة")
        c.memory.add_message("legacy-session", __import__("kai_core").Message(role="user", content="hi"))
        assert c.memory.get_session("legacy-session") is not None
        assert len(c.memory.get_messages("legacy-session")) == 1
        # child thread parent relation
        child = ws.create_thread(bot.id, title="فرعي", parent_thread_id=thread["id"])
        assert child["parent_thread_id"] == thread["id"]
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_rooms_members_revision_mentions_memory_and_rate(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        bot = c.bots.resolve_bot(None)
        second = c.bots.create_bot({"name": "Room Bot", "slug": "room-bot", "persona": "helper"})
        provider = ScriptedProvider([ModelResponse(content="رد البوت الأول"), ModelResponse(content="رد البوت الثاني")])
        c.router.register("fake", provider); c.router.set_active("fake", "fake-1")
        c.settings["active_provider"] = "fake"; c.settings["active_model"] = "fake-1"
        ws = c.workspace_service
        room = ws.create_room("غرفة العمل", [bot.id])
        assert room["revision"] == 1 and room["members"] == [bot.id]
        # add member with matching revision bumps revision; stale revision conflicts
        room2 = ws.add_member(room["id"], second.id, revision=1)
        assert room2["revision"] == 2 and set(room2["members"]) == {bot.id, second.id}
        with pytest.raises(RoomRevisionConflict):
            ws.add_member(room["id"], bot.id, revision=1)
        with pytest.raises(RoomRevisionConflict):
            ws.remove_member(room["id"], second.id, revision=1)
        # memory requires service; add/list/delete and secret reject
        mem = ws.add_room_memory(room["id"], "قاعدة مشتركة: اكتب اختبارات", kind="rule")
        assert any(m["id"] == mem["id"] for m in c.memory.list_room_memory(room["id"]))
        with pytest.raises(WorkspaceError):
            ws.add_room_memory(room["id"], "token: sk-abcdefghijklmnopqrstuvwx")
        assert ws.delete_room_memory(room["id"], mem["id"]) is True
        ws.add_room_memory(room["id"], "ذاكرة الغرفة للاختبار")
        # mention bot-id routes to bot and records reply with memory context
        res = await ws.post_room_message(room["id"], f"مرحبا @{bot.id} راجع المهمة")
        assert res["mentioned"] == [bot.id] and len(res["replies"]) == 1
        assert res["replies"][0]["sender_type"] == "bot" and "رد البوت الأول" in res["replies"][0]["content"]
        assert "ذاكرة الغرفة للاختبار" in provider.calls[0]["messages"][-1].content
        # mention by slug works for second bot; unknown mention reported
        res2 = await ws.post_room_message(room["id"], "يا @room-bot و @ghost")
        assert res2["mentioned"] == [second.id] and res2["unmatched_mentions"] == ["ghost"]
        assert "رد البوت الثاني" in res2["replies"][0]["content"]
        msgs = c.memory.list_room_messages(room["id"])
        assert any(m["sender_type"] == "bot" for m in msgs) and any(m["sender_type"] == "user" for m in msgs)
        # SSE snapshot mode
        chunks = []
        async for chunk in ws.stream_room_events(room["id"], once=True):
            chunks.append(chunk)
        joined = "".join(chunks)
        assert "event: snapshot" in joined and "ذاكرة" not in joined or "messages" in joined
        # rate limit raises
        limited = False
        for i in range(25):
            try:
                await ws.post_room_message(room["id"], f"spam {i}")
            except WorkspaceRateLimited:
                limited = True
                break
        assert limited is True
        # long message rejected
        with pytest.raises(WorkspaceError):
            await ws.post_room_message(room["id"], "x" * 4001)
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_terminal_tree_create_input_output_delete_and_validation(tmp_path, monkeypatch):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        mgr = c.terminals
        assert "devices" in mgr.tree() and mgr.tree()["devices"][0]["id"] == "local"
        # invalid device/command/folder injection rejected
        with pytest.raises(TerminalError):
            await mgr.create(device="ssh:unknown")
        with pytest.raises(TerminalError):
            await mgr.create(device="local", command="python; rm -rf /")
        with pytest.raises(TerminalError):
            await mgr.create(device="local", command="curl")
        with pytest.raises(TerminalError):
            await mgr.create(device="local", folder=str(tmp_path.parent))
        with pytest.raises(TerminalError):
            await mgr.create(device="local", cols=10, rows=2)
        # local pipes/pty session with python command
        info = await mgr.create(device="local", folder=str(c.workspace), command="python", title="py term")
        sid = info["id"]
        assert info["state"] == "running" and info["mode"] in ("pty", "pipes")
        assert info["cols"] == 100 and info["rows"] == 30
        tree = mgr.tree()
        local = tree["devices"][0]
        sess_node = [s for f in local["folders"] for s in f["sessions"] if s["id"] == sid][0]
        assert sess_node["state"] == "running" and set(sess_node) == {"id", "title", "state", "created_at"}
        await mgr.send_input(sid, "print('term-ok'); import sys; sys.stdout.flush()\n")
        deadline = time.time() + 6.0
        output = ""
        while time.time() < deadline:
            cur = mgr.get(sid)
            output = cur.get("output") or ""
            if "term-ok" in output:
                break
            await asyncio.sleep(0.05)
        assert "term-ok" in output
        # resize validation
        r = await mgr.resize(sid, 120, 40)
        assert r["cols"] == 120 and r["rows"] == 40
        with pytest.raises(TerminalError):
            await mgr.resize(sid, 500, 40)
        # input caps
        with pytest.raises(TerminalError):
            await mgr.send_input(sid, "x" * 5000)
        assert await mgr.delete(sid) is True
        with pytest.raises(Exception):
            mgr.get(sid)
        assert all(not f["sessions"] for dev in mgr.tree()["devices"] if dev["id"] == "local" for f in dev["folders"])
        # ssh host parsing + injection validation
        cfg = tmp_path / "ssh_config"
        cfg.write_text("Host prod staging\n  HostName example.test\nHost *.internal\nHost prod\n", encoding="utf-8")
        hosts = [h["alias"] for h in parse_ssh_hosts(cfg)]
        assert hosts == ["prod", "staging"]
        monkeypatch.setattr(mgr, "_ssh_hosts", lambda: ["prod"])
        with pytest.raises(TerminalError):
            await mgr.create(device="ssh:prod", folder='~/x"; rm -rf /')
        with pytest.raises(TerminalError):
            await mgr.create(device="ssh:prod", folder="ok; whoami")
        # fake spawn for safe SSH argv via monkeypatch of _spawn
        spawned = []
        class FakeProc:
            returncode = 0
            async def wait(self): return 0
        async def fake_spawn(session):
            spawned.append((session.kind, session.device, session.folder, list(session.argv)))
            return FakeProc()
        monkeypatch.setattr(mgr, "_spawn", fake_spawn)
        orig_start = __import__("kai_api.terminals", fromlist=["TerminalSession"]).TerminalSession.start
        async def fake_start(self):
            self.proc = await mgr._spawn(self)
        monkeypatch.setattr(__import__("kai_api.terminals", fromlist=["TerminalSession"]).TerminalSession, "start", fake_start)
        ssh_info = await mgr.create(device="ssh:prod", folder="/srv/app", command="python")
        assert ssh_info["kind"] == "ssh" and ssh_info["folder"] == "/srv/app"
        assert spawned and spawned[-1][0] == "ssh" and spawned[-1][2] == "/srv/app"
        await mgr.shutdown()
    finally:
        try:
            await mgr.shutdown()
        except Exception:
            pass
        _close(c)


def test_tui_workspace_commands_screens_and_snapshots(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        bot = c.bots.resolve_bot(None)
        thread = c.workspace_service.create_thread(bot.id, title="موضوع كانبان")
        c.workspace_service.update_thread(thread["id"], {"state": "needs"})
        room = c.workspace_service.create_room("غرفة TUI", [bot.id])
        c.workspace_service.add_room_memory(room["id"], "ذاكرة الغرفة")
        controller = TuiController(c, session_id="tui-main")
        import asyncio as _asyncio
        out = _asyncio.run(controller.handle_command("/threads"))
        assert "موضوع كانبان" in out and controller.view == "threads"
        snap = render_screen(controller, width=90, height=28, ansi=False, screen="threads")
        assert "موضوع كانبان" in snap and "Threads" in snap and "؟ مساعدة" in snap
        assert "\\x1b[" not in snap and len(snap.splitlines()) == 28
        # open thread without losing draft
        controller.set_input("مسودة محفوظة")
        opened = _asyncio.run(controller.handle_command(f"/thread {thread['id']}"))
        assert "موضوع كانبان" in opened and controller.session_id == thread["session_id"]
        assert controller.input_buffer == "مسودة محفوظة" and controller.active_thread_id == thread["id"]
        # rooms list/open and command
        rooms_out = _asyncio.run(controller.handle_command("/rooms"))
        assert "غرفة TUI" in rooms_out and controller.view == "rooms"
        room_out = _asyncio.run(controller.handle_command(f"/room {room['id']}"))
        assert "غرفة TUI" in room_out and controller.active_room_id == room["id"]
        snap_rooms = render_screen(controller, width=90, height=28, ansi=False, screen="rooms")
        assert "غرفة TUI" in snap_rooms and "ذاكرة الغرفة" in snap_rooms and "Rooms" in snap_rooms
        assert "؟ مساعدة" in snap_rooms and len(snap_rooms.splitlines()) == 28
        # new room
        new_room = _asyncio.run(controller.handle_command("/room new غرفة جديدة"))
        assert "غرفة جديدة" in new_room and controller.active_room_id is not None
        # terminal screen + command
        term_out = _asyncio.run(controller.handle_command("/terminal"))
        assert "Terminal" not in term_out or "الطرفيات" in term_out
        assert controller.view == "terminal"
        snap_term = render_screen(controller, width=90, height=28, ansi=False, screen="terminal")
        assert "الأجهزة" in snap_term and "Terminal" in snap_term and "؟ مساعدة" in snap_term
        assert len(snap_term.splitlines()) == 28
        # tasks command
        tasks_out = _asyncio.run(controller.handle_command("/tasks"))
        assert "Tasks" in tasks_out
        # dashboard still contains original panels and board at taller height
        dash = render_screen(controller, width=100, height=32, ansi=False, screen="dashboard")
        assert "Available Tools" in dash and "Available Skills" in dash and "مواضيع · Threads" in dash
        assert "موضوع كانبان" in dash and "؟ مساعدة" in snap_term
        # /help includes new commands and remains working
        help_text = controller.help_text()
        for cmd in ("/threads", "/thread", "/rooms", "/room", "/terminal", "/tasks"):
            assert cmd in help_text
    finally:
        _close(c)
