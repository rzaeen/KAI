"""CLI integration tests for `kai tui --snapshot`, TTY launch decision and plain output."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path

import pytest
from rich.cells import cell_len

import kai_api.cli as cli_module
import kai_api.cli_commands as cli_commands
from kai_api.cli import main


def _fake_ollama(data_dir, timeout=0.9):
    return {"connected": True, "status": "connected", "url": "http://127.0.0.1:11434",
            "models": ["qwen2.5:3b"], "model_count": 1, "error": None}


def _base(tmp_path: Path) -> tuple[list[str], Path, Path]:
    data = tmp_path / "data"
    ws = tmp_path / "ws"
    ws.mkdir(parents=True, exist_ok=True)
    return ["--data-dir", str(data), "--workspace", str(ws)], data, ws


def _run(argv):
    out, err = io.StringIO(), io.StringIO()
    rc = 0
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = main(argv)
    except SystemExit as exc:
        rc = int(exc.code)
    return rc, out.getvalue(), err.getvalue()


def test_tui_snapshot_plain_is_ansi_free_sized_and_contains_real_ui(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_commands, "_probe_ollama", _fake_ollama)
    base, data, ws = _base(tmp_path)
    settings = data.parent / "seed"
    data.mkdir(parents=True, exist_ok=True)
    (data / "settings.json").write_text(json.dumps({
        "active_provider": "ollama", "active_model": "qwen2.5:3b",
    }), encoding="utf-8")

    rc, out, err = _run(base + ["tui", "--snapshot", "--plain", "--width", "80", "--height", "24"])
    assert rc == 0 and err == ""
    assert "\x1b[" not in out
    lines = out.splitlines()
    assert len(lines) == 24
    assert max(cell_len(line) for line in lines) <= 80
    assert "KAI" in out and "v0.1.0" in out
    assert "Dashboard" in out
    assert "Available Tools" in out and "Available Skills" in out
    assert "file_manager" in out and "terminal" in out and "file-management" in out
    assert "23 skills" in out and "11 tools" in out
    assert "ollama:qwen2.5:3b" in out
    assert "Workspace" in out and "المشروع" in out
    assert "● متصل" in out
    # Command bar and welcome/usage hint are part of the snapshot.
    assert "/help" in out and "/status" in out and "/new" in out and "/model" in out
    assert "/skills" in out and "/tools" in out and "/sessions" in out and "/stop" in out and "/quit" in out
    assert "Welcome" in out or "أهلاً بك" in out
    assert "جاهز · ready" in out
    assert "أدوات 11/11" in out
    # Snapshot must not start the interactive services/MCP startup loop.
    from kai_api.container import AppContainer

    def fail_startup(self):
        raise AssertionError("snapshot must not call startup")

    monkeypatch.setattr(AppContainer, "startup", fail_startup)
    rc2, out2, _ = _run(base + ["tui", "--snapshot", "--plain", "--width", "100", "--height", "32"])
    assert rc2 == 0 and len(out2.splitlines()) == 32 and "\x1b[" not in out2


def test_tui_snapshot_default_is_ansi_and_plain_flag_removes_ansi(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_commands, "_probe_ollama", _fake_ollama)
    base, data, ws = _base(tmp_path)
    rc, colored, err = _run(base + ["tui", "--snapshot", "--width", "100", "--height", "32"])
    assert rc == 0 and err == ""
    assert "\x1b[" in colored
    assert len(colored.splitlines()) == 32
    # KAI palette produces truecolor/cyan codes, not a plain monochrome frame.
    assert "38;2;" in colored or "36" in colored or "96" in colored
    rc2, plain, _ = _run(base + ["tui", "--snapshot", "--plain", "--width", "100", "--height", "32"])
    assert rc2 == 0 and "\x1b[" not in plain
    plain_lines = [line.rstrip() for line in plain.splitlines()]
    assert len(plain_lines) == 32
    # NO_COLOR and --no-color both suppress ANSI in snapshots.
    rc3, no_color_flag, _ = _run(["--no-color"] + base + ["tui", "--snapshot"])
    assert rc3 == 0 and "\x1b[" not in no_color_flag
    monkeypatch.setenv("NO_COLOR", "1")
    rc4, no_color_env, _ = _run(base + ["tui", "--snapshot"])
    assert rc4 == 0 and "\x1b[" not in no_color_env
    assert "Available Tools" in no_color_env


def test_tui_snapshot_tools_and_chat_screens(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_commands, "_probe_ollama", _fake_ollama)
    base, data, ws = _base(tmp_path)
    rc, tools, err = _run(base + ["tui", "--snapshot", "--screen", "tools", "--plain",
                                  "--width", "100", "--height", "32"])
    assert rc == 0 and err == ""
    assert "Tools for KAI · محدد الأدوات" in tools
    assert "[✓]" in tools
    assert "file_manager" in tools and "git" in tools and "terminal" in tools
    assert "Space" in tools and "Enter" in tools and "Esc" in tools
    assert "↑↓" in tools or "j k" in tools
    assert "settings.json" in tools
    assert len(tools.splitlines()) == 32

    rc2, chat, err2 = _run(base + ["tui", "--snapshot", "--screen", "chat", "--plain",
                                   "--width", "100", "--height", "32"])
    assert rc2 == 0 and err2 == ""
    assert "Chat · المحادثة" in chat and "المحادثة · Conversation" in chat
    assert "Welcome to KAI" in chat or "مرحباً بك في KAI" in chat
    assert "/help" in chat and "/tools" in chat
    assert len(chat.splitlines()) == 32


def test_piped_kai_without_args_stays_help_and_tui_falls_back_safely(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_commands, "_probe_ollama", _fake_ollama)
    # Piped stdout/stdin (pytest capture is not a TTY) keeps the formatted CLI help.
    rc, out, err = _run([])
    assert rc == 0 and err == ""
    assert "البدء · Start" in out and "Available Tools" not in out
    assert "\x1b[" not in out

    # Explicit `kai tui` without a TTY renders a plain deterministic snapshot instead of hanging.
    base, data, ws = _base(tmp_path)
    rc2, fallback, err2 = _run(base + ["tui"])
    assert rc2 == 0 and err2 == ""
    assert "Available Tools" in fallback and "Available Skills" in fallback
    assert "\x1b[" not in fallback
    assert len(fallback.splitlines()) == 32


def test_tui_launch_dispatch_when_interactive_tty(monkeypatch, tmp_path):
    base, data, ws = _base(tmp_path)
    called = {}

    def fake_cmd_tui(args):
        called["args"] = args
        return 0

    monkeypatch.setattr(cli_module, "cmd_tui", fake_cmd_tui)
    monkeypatch.setattr("kai_api.tui_app._tui_can_run_interactive", lambda: True)
    rc, _, _ = _run([])
    assert rc == 0
    assert "args" in called
    assert called["args"].data_dir is None
    # `kai tui` is always wired to the TUI entry point.
    parser = cli_module.build_parser()
    ns = parser.parse_args(["tui", "--snapshot", "--plain", "--width", "90", "--height", "26",
                            "--screen", "tools"])
    assert ns.func.__name__ in ("cmd_tui", "fake_cmd_tui") and ns.snapshot is True and ns.plain is True
    assert ns.width == 90 and ns.height == 26 and ns.screen == "tools"


def test_tui_help_lists_snapshot_options_and_root_help_lists_tui(tmp_path):
    rc, out, err = _run(["--help"])
    assert rc == 0 and "tui" in out and "واجهة طرفية" in out
    rc2, help_out, err2 = _run(["tui", "--help"])
    assert rc2 == 0 and err2 == ""
    for flag in ("--snapshot", "--width", "--height", "--plain", "--screen"):
        assert flag in help_out
    assert "kai tui" in help_out
