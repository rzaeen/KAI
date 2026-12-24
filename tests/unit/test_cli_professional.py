"""CLI presentation: branded help, groups, completion, colors and update safety."""
from __future__ import annotations

import json

import httpx
import pytest

from kai_api import cli_ui
from kai_api.cli import build_parser, main
from kai_api.cli_completion import generate_completion


def _run_main(argv, *, expect_exit=False):
    if expect_exit:
        with pytest.raises(SystemExit) as exc:
            main(argv)
        return exc.value.code
    return main(argv)


def test_branded_help_has_logo_groups_commands_version_and_80_columns(capsys):
    code = _run_main(["--help"], expect_exit=True)
    assert code == 0
    out = capsys.readouterr().out
    assert "KAI" in out and "v0.1.0" in out
    assert "██╗" in out and "╚═╝" in out  # original ASCII logo
    assert "Local-first, Arabic-first" in out and "عربية أولاً" in out
    for title in ("البدء", "Start", "الوكيل", "Agent", "الأتمتة", "Automation",
                  "التكاملات", "Integrations", "البيانات والاسترداد", "Data & recovery",
                  "الخدمة", "Service"):
        assert title in out
    for command in ("status", "setup", "tools", "memory", "tasks", "schedule",
                    "connections", "gateway", "config", "logs", "update", "completion",
                    "chat", "skills", "backup", "restore", "serve"):
        assert command in out
    assert "--no-color" in out and "--quiet" in out and "--data-dir" in out
    assert "\x1b[" not in out
    assert max(len(line) for line in out.splitlines()) <= 80
    assert "help" in out and "config set theme light" in out
    # No emoji pictographs in the brand/help.
    assert "😀" not in out and "🚀" not in out and "⚡" not in out


def test_no_args_shows_home_help_and_help_subcommand(capsys):
    assert main([]) == 0
    home = capsys.readouterr().out
    assert "KAI" in home and "البدء · Start" in home

    assert main(["help", "config"]) == 0
    cfg = capsys.readouterr().out
    assert "kai config" in cfg and "show" in cfg and "get" in cfg and "set" in cfg
    assert "--json" in cfg and "--no-color" in cfg

    assert main(["help", "telegram"]) == 0
    tg = capsys.readouterr().out
    assert "--allow-user" in tg and "KAI_TELEGRAM_TOKEN" in tg

    assert main(["help", "nope"]) == 2
    err = capsys.readouterr().err
    assert "unknown command" in err and "Traceback" not in err


def test_existing_help_contracts_and_flags_still_work(capsys):
    assert _run_main(["telegram", "--help"], expect_exit=True) == 0
    out = capsys.readouterr().out
    assert "telegram" in out.lower() and "--allow-user" in out and "--allow-chat" in out
    assert "KAI_TELEGRAM_TOKEN" in out and "--once" in out and "--approval-timeout" in out

    assert _run_main(["serve", "--help"], expect_exit=True) == 0
    assert "--port" in capsys.readouterr().out
    assert _run_main(["chat", "--help"], expect_exit=True) == 0
    assert "--session" in capsys.readouterr().out
    assert _run_main(["mcp-memory", "--help"], expect_exit=True) == 0
    out = capsys.readouterr().out
    assert "mcp-memory" in out.lower() and "data-dir" in out.lower()
    assert _run_main(["telegram", "bots", "--help"], expect_exit=True) == 0
    out = capsys.readouterr().out
    assert "bots" in out.lower() and "list" in out and "add" in out


def test_no_color_flag_and_env_and_interactive_colors(monkeypatch):
    parser = build_parser()
    monkeypatch.setattr(cli_ui, "_stdout_is_tty", lambda: True)
    monkeypatch.delenv("NO_COLOR", raising=False)

    # Interactive mode uses rich colors by default.
    cli_ui.set_no_color_override(None)
    colored = cli_ui.render_help_text(parser)
    assert "\x1b[" in colored

    # Explicit --no-color anywhere wins.
    assert _run_main(["--no-color", "--help"], expect_exit=True) == 0
    # Use parser render with override set as main would.
    cli_ui.set_no_color_override(True)
    plain_flag = cli_ui.render_help_text(parser)
    assert "\x1b[" not in plain_flag
    cli_ui.set_no_color_override(None)

    monkeypatch.setenv("NO_COLOR", "1")
    plain_env = cli_ui.render_help_text(parser)
    assert "\x1b[" not in plain_env
    monkeypatch.delenv("NO_COLOR", raising=False)
    cli_ui.set_no_color_override(None)


def test_no_color_accepted_before_or_after_commands(tmp_path, monkeypatch, capsys):
    import kai_api.cli_commands as commands

    monkeypatch.setattr(commands.httpx, "get", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("offline")))
    data_dir = tmp_path / "data"
    # status without database is still deterministic and plain under pytest capture.
    assert main(["--no-color", "--data-dir", str(data_dir), "status", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["version"] == "0.1.0"

    assert main(["--data-dir", str(data_dir), "status", "--no-color"]) == 0
    out = capsys.readouterr().out
    assert "\x1b[" not in out and "KAI" in out

    # --quiet suppresses non-essential success output for new commands.
    assert main(["--data-dir", str(data_dir), "config", "set", "theme", "dark",
                 "--no-color", "--quiet"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == ""


def test_completion_scripts_for_all_shells_and_invalid_shell(capsys):
    for shell, marker in (
        ("bash", "complete -F _kai_completions kai"),
        ("zsh", "#compdef kai"),
        ("powershell", "Register-ArgumentCompleter"),
    ):
        assert main(["completion", shell]) == 0
        script = capsys.readouterr().out
        assert marker in script
        assert "kai" in script
        for command in ("status", "config", "memory", "setup", "completion"):
            assert command in script
        assert "--data-dir" in script and "--json" in script

    assert main(["completion", "bash", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["shell"] == "bash" and "complete -F" in payload["script"]

    assert main(["completion", "fish"]) == 2
    err = capsys.readouterr().err
    assert "powershell" in err and "Traceback" not in err

    # Bash script generated from the tree must be syntactically valid.
    import subprocess
    import sys
    from pathlib import Path
    import tempfile

    script = generate_completion("bash", build_parser())
    result = subprocess.run(["bash", "-n"], input=script.encode("utf-8"), capture_output=True)
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")


def test_update_check_json_success_failure_and_no_install(monkeypatch, tmp_path, capsys):
    import kai_api.cli_commands as commands

    monkeypatch.setattr(commands, "fetch_latest_release", lambda repo=commands.UPDATE_REPO: {
        "tag_name": "v0.2.0", "html_url": "https://example.test/releases/v0.2.0",
        "published_at": "2026-01-02T03:04:05Z",
    })
    data = tmp_path / "data"
    assert main(["--data-dir", str(data), "update", "--check", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True and payload["current_version"] == "0.1.0"
    assert payload["latest_version"] == "0.2.0" and payload["update_available"] is True
    assert payload["install_supported"] is False
    assert "automatic installation is not supported" in payload["install_note"].lower()
    assert not data.exists()  # update check never mutates user data

    assert main(["--data-dir", str(data), "update"]) == 0
    human = capsys.readouterr().out
    assert "v0.1.0" in human and "0.2.0" in human and "Automatic installation" in human
    assert not data.exists()

    # Same version -> up to date.
    monkeypatch.setattr(commands, "fetch_latest_release", lambda repo=commands.UPDATE_REPO: {
        "tag_name": "v0.1.0", "html_url": "https://example.test/releases/v0.1.0",
    })
    assert main(["--data-dir", str(data), "update", "--json"]) == 0
    same = json.loads(capsys.readouterr().out)
    assert same["ok"] is True and same["update_available"] is False

    # Network failure is safe, clear and does not install or create files.
    def boom(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(commands, "fetch_latest_release", boom)
    assert main(["--data-dir", str(data), "update", "--json"]) == 1
    failed = json.loads(capsys.readouterr().out)
    assert failed["ok"] is False and failed["checked"] is True
    assert failed["install_supported"] is False and failed["error"]
    assert not data.exists()
    assert main(["--data-dir", str(data), "update"]) == 1
    err = capsys.readouterr().err
    assert "التثبيت" in err or "Nothing" in err or "update:" in err
    assert "Traceback" not in err
