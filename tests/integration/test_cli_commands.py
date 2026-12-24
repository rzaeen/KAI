"""Integration tests for the new real-backend KAI CLI commands."""
from __future__ import annotations

import json
import time
from pathlib import Path

import httpx

import kai_api.cli_commands as commands
from kai_api.cli import main
from kai_api.container import AppContainer
from kai_core.types import Message
from kai_memory import MemoryStore
from kai_scheduler import SchedulerStore


class FakeResponse:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def fake_network_get(url: str, **kwargs):
    if url.endswith("/api/tags"):
        return FakeResponse(200, {"models": [
            {"name": "qwen2.5:3b"}, {"name": "llama3:8b"},
        ]})
    if url.endswith("/api/health"):
        return FakeResponse(200, {"name": "KAI", "version": "0.1.0"})
    raise AssertionError(f"unexpected network URL in CLI test: {url}")


def close_container(c: AppContainer) -> None:
    for obj in (c.plans, c.bots, c.memory, c.scheduler_store):
        try:
            obj.close()
        except Exception:
            pass


def _base(data: Path, ws: Path) -> list[str]:
    return ["--data-dir", str(data), "--workspace", str(ws)]


def _seed_status_data(tmp_path: Path) -> tuple[Path, Path]:
    data, ws = tmp_path / "data", tmp_path / "ws"
    ws.mkdir(parents=True, exist_ok=True)
    c = AppContainer(data, ws, start_scheduler=False, start_channels=False, recover_state=False)
    try:
        c.memory.ensure_session("s-status", "حالة")
        c.memory.add_message("s-status", Message(role="user", content="سؤال حالة"))
        c.memory.add_memory("المستخدم يفضل القهوة السادة", kind="preference", tags="drink")
        c.plans.create_goal("هدف حالة", "معيار")
        c.plans.create_plan({"goal": "خطة حالة", "nodes": [{"id": "a", "title": "A", "prompt": "p"}]})
        c.scheduler_store.create_task("مهمة حالة", "نفذ", "interval", "120")
        c.set_active_model("ollama", "qwen2.5:3b")
    finally:
        close_container(c)
    return data, ws


def test_status_json_and_human_with_real_counts_and_no_writes(tmp_path, monkeypatch, capsys):
    data, ws = _seed_status_data(tmp_path)
    monkeypatch.setattr(commands.httpx, "get", fake_network_get)
    before_entries = sorted(p.name for p in data.iterdir())
    before_settings = (data / "settings.json").read_bytes()

    assert main(_base(data, ws) + ["status", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["version"] == "0.1.0"
    assert payload["data_dir"] == str(data.resolve())
    assert payload["workspace"] == str(ws.resolve())
    assert payload["active_provider"] == "ollama"
    assert payload["active_model"] == "ollama:qwen2.5:3b"
    assert payload["active"]["model"] == "qwen2.5:3b"
    assert payload["ollama_connected"] is True
    assert payload["ollama"]["models"] == ["qwen2.5:3b", "llama3:8b"]
    assert payload["sessions"] == 1 and payload["messages"] == 1 and payload["memories"] == 1
    assert payload["skills"] == 23
    assert payload["bots"] >= 1
    assert payload["plans"] == 1 and payload["goals"] == 1 and payload["tasks"] == 1
    assert payload["mcp_servers"] == 0
    assert payload["counts"]["sessions"] == 1
    assert payload["memory"]["memories"] == 1
    assert payload["telegram"]["configured"] is False
    assert "traceback" not in payload
    # status must not modify data or settings
    assert sorted(p.name for p in data.iterdir()) == before_entries
    assert (data / "settings.json").read_bytes() == before_settings

    assert main(_base(data, ws) + ["status"]) == 0
    human = capsys.readouterr().out
    assert "KAI" in human and "v0.1.0" in human
    assert "●" in human and "متصل" in human
    assert str(data.resolve()) in human
    assert "ollama:qwen2.5:3b" in human
    assert "23" in human and "الجلسات · Sessions" in human
    assert "\x1b[" not in human

    # Offline Ollama is reported honestly, not fabricated.
    def offline_get(url: str, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(commands.httpx, "get", offline_get)
    assert main(_base(data, ws) + ["status", "--json"]) == 0
    offline = json.loads(capsys.readouterr().out)
    assert offline["ollama_connected"] is False
    assert offline["ollama"]["models"] == []
    assert offline["ollama"]["error"]


def test_setup_check_readonly_and_noninteractive_model_selection(tmp_path, monkeypatch, capsys):
    data, ws = tmp_path / "data", tmp_path / "ws"
    data.mkdir(); ws.mkdir()
    settings = data / "settings.json"
    settings.write_text(json.dumps({
        "active_provider": "ollama", "active_model": "old-model", "theme": "light",
    }), encoding="utf-8")
    before = settings.read_bytes()
    monkeypatch.setattr(commands.httpx, "get", fake_network_get)

    assert main(_base(data, ws) + ["setup", "--check", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True and payload["check_only"] is True
    assert payload["version"] == "0.1.0"
    assert payload["data_dir"] == str(data.resolve())
    assert payload["workspace"] == str(ws.resolve())
    assert payload["ollama_connected"] is True
    assert payload["models"] == ["qwen2.5:3b", "llama3:8b"]
    assert payload["active_model"] == "ollama:old-model"
    assert payload["changed"] is False
    assert "Check only" in payload["message"] or "الفحص" in payload["message"]
    assert settings.read_bytes() == before
    assert not (data / "kai.db").exists()

    assert main(_base(data, ws) + ["setup", "--check"]) == 0
    human = capsys.readouterr().out
    assert "فحص الإعداد" in human and "Check only" in human and "llama3:8b" in human
    assert settings.read_bytes() == before and not (data / "kai.db").exists()

    # Non-interactive without --model: prints guidance, writes nothing.
    assert main(_base(data, ws) + ["setup", "--json"]) == 0
    no_model = json.loads(capsys.readouterr().out)
    assert no_model["selected_model"] is None and no_model["changed"] is False
    assert settings.read_bytes() == before and not (data / "kai.db").exists()

    # Non-interactive --model uses the real settings path and preserves other settings.
    assert main(_base(data, ws) + ["setup", "--model", "ollama:llama3:8b", "--json"]) == 0
    saved = json.loads(capsys.readouterr().out)
    assert saved["ok"] is True and saved["changed"] is True
    assert saved["selected_model"]["provider"] == "ollama"
    assert saved["selected_model"]["model"] == "llama3:8b"
    disk = json.loads(settings.read_text(encoding="utf-8"))
    assert disk["active_provider"] == "ollama" and disk["active_model"] == "llama3:8b"
    assert disk["theme"] == "light"
    # Second call is a no-op and reports changed=False.
    assert main(_base(data, ws) + ["setup", "--model", "ollama:llama3:8b", "--json"]) == 0
    again = json.loads(capsys.readouterr().out)
    assert again["changed"] is False

    # Invalid/non-installed models fail cleanly and never write.
    snapshot = settings.read_bytes()
    assert main(_base(data, ws) + ["setup", "--model", "ghost:model"]) == 1
    assert "provider" in capsys.readouterr().err
    assert main(_base(data, ws) + ["setup", "--model", "ollama:missing-tag"]) == 1
    assert "not installed" in capsys.readouterr().err
    assert settings.read_bytes() == snapshot
    # --check with --model also writes nothing.
    assert main(_base(data, ws) + ["setup", "--check", "--model", "ollama:qwen2.5:3b", "--json"]) == 0
    checked = json.loads(capsys.readouterr().out)
    assert checked["check_only"] is True and checked["changed"] is False
    assert settings.read_bytes() == snapshot


def test_tools_and_memory_commands_real_data(tmp_path, capsys):
    data = tmp_path / "data"
    ws = tmp_path / "ws"
    ws.mkdir()
    mem = MemoryStore(data / "kai.db")
    try:
        mem.ensure_session("s-mem", "ذاكرة")
        mem.add_message("s-mem", Message(role="user", content="أحب القهوة السادة"))
        mem.add_memory("المستخدم يحب القهوة السادة", kind="preference", tags="drink")
        mem.add_memory("المشروع يستخدم pytest", kind="fact", tags="dev", scope="project")
    finally:
        mem.close()
    base = _base(data, ws)

    assert main(base + ["tools", "--json"]) == 0
    tools_payload = json.loads(capsys.readouterr().out)
    names = {t["name"]: t for t in tools_payload["tools"]}
    assert {"terminal", "file_manager", "web_search", "http_request", "delegate_task"} <= set(names)
    assert names["terminal"]["permission"] == "execute"
    assert names["file_manager"]["permission"] == "read"
    assert tools_payload["count"] == len(tools_payload["tools"])
    assert all(t.get("description") for t in tools_payload["tools"])

    assert main(base + ["tools", "list"]) == 0
    tools_human = capsys.readouterr().out
    assert "terminal" in tools_human and "execute" in tools_human and "read" in tools_human
    assert "الأدوات المسجلة" in tools_human
    # argparse rejects unknown action with code 2
    import pytest
    with pytest.raises(SystemExit) as exc:
        main(base + ["tools", "bogus"])
    assert exc.value.code == 2

    assert main(base + ["memory", "stats", "--json"]) == 0
    stats = json.loads(capsys.readouterr().out)
    assert stats["sessions"] == 1 and stats["messages"] == 1 and stats["memories"] == 2
    assert stats["stats"]["memories"] == 2
    assert stats["summary"]["total_active"] == 2

    assert main(base + ["memory", "search", "القهوة", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert found["query"] == "القهوة" and found["count"] == 1
    assert found["results"][0]["content"].startswith("المستخدم يحب")

    assert main(base + ["memory", "search", "pytest", "--limit", "1"]) == 0
    search_human = capsys.readouterr().out
    assert "pytest" in search_human and "المشروع" in search_human

    assert main(base + ["memory", "list", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed["count"] == 2 and len(listed["memories"]) == 2
    assert main(base + ["memory", "list", "--scope", "project", "--json"]) == 0
    project_only = json.loads(capsys.readouterr().out)
    assert project_only["count"] == 1 and project_only["memories"][0]["scope"] == "project"

    assert main(base + ["memory", "search"]) == 2
    assert "query is required" in capsys.readouterr().err
    assert main(base + ["memory", "search", "x", "--scope", "galaxy"]) == 1
    assert "scope" in capsys.readouterr().err

    # Missing database reads as real zeros and does not create files.
    fresh = tmp_path / "fresh"
    assert main(["--data-dir", str(fresh), "memory", "stats", "--json"]) == 0
    zeros = json.loads(capsys.readouterr().out)
    assert zeros["memories"] == 0 and zeros["sessions"] == 0
    assert not (fresh / "kai.db").exists()


def test_tasks_schedule_connections_gateway_logs_real_data(tmp_path, monkeypatch, capsys):
    data, ws = tmp_path / "data", tmp_path / "ws"
    data.mkdir(); ws.mkdir()
    sched = SchedulerStore(data / "scheduler.db")
    try:
        task = sched.create_task("مراجعة يومية", "لخّص", "interval", "120")
    finally:
        sched.close()
    token = "123456789:AAFakeTelegramSecretToken_ForCli"
    (data / "telegram.json").write_text(json.dumps({
        "enabled": True, "token": token, "allowed_users": [1, 2], "allowed_chats": [-100],
    }), encoding="utf-8")
    monkeypatch.setenv("KAI_GATEWAY_PORT", "18765")
    monkeypatch.setattr(commands.httpx, "get", fake_network_get)
    base = _base(data, ws)

    assert main(base + ["tasks", "--json"]) == 0
    tasks_payload = json.loads(capsys.readouterr().out)
    assert tasks_payload["count"] == 1
    item = tasks_payload["tasks"][0]
    assert item["id"] == task.id and item["name"] == "مراجعة يومية"
    assert item["schedule_type"] == "interval" and item["status"] == "active"

    assert main(base + ["schedule", "list"]) == 0
    schedule_human = capsys.readouterr().out
    assert "مراجعة يومية" in schedule_human and "interval 120" in schedule_human
    assert "الجدولة" in schedule_human

    assert main(base + ["tasks"]) == 0
    assert "مراجعة يومية" in capsys.readouterr().out

    assert main(base + ["connections", "--json"]) == 0
    conn_text = capsys.readouterr().out
    assert token not in conn_text
    conns = json.loads(conn_text)
    tg = conns["telegram"]
    assert tg["configured"] is True and tg["token_set"] is True
    assert tg["last4"] == token[-4:] and tg["allowed_users"] == 2 and tg["allowed_chats"] == 1
    by_id = {c["id"]: c for c in conns["connections"]}
    assert by_id["discord"]["available"] is False

    assert main(base + ["connections", "status"]) == 0
    conn_human = capsys.readouterr().out
    assert "Telegram" in conn_human and "token_set=yes" in conn_human
    assert token not in conn_human and "not available" in conn_human

    assert main(base + ["gateway", "--json"]) == 0
    gw = json.loads(capsys.readouterr().out)
    assert gw["running"] is True and gw["status"] == "running"
    assert gw["port"] == 18765 and gw["version"] == "0.1.0"
    assert gw["gateway"]["host"] == "127.0.0.1"
    assert main(base + ["gateway"]) == 0
    gw_human = capsys.readouterr().out
    assert "●" in gw_human and "يعمل" in gw_human and "18765" in gw_human

    def offline_get(url: str, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(commands.httpx, "get", offline_get)
    assert main(base + ["gateway", "status", "--json"]) == 0
    offline = json.loads(capsys.readouterr().out)
    assert offline["running"] is False and offline["status"] == "not_running"
    assert "not running" in offline["detail"]
    assert main(base + ["gateway"]) == 0
    human_offline = capsys.readouterr().out
    assert "○" in human_offline and "لا يعمل" in human_offline

    # Logs: explicit honest "no file" state, then real tail from a real file.
    assert main(base + ["logs", "--json"]) == 0
    no_log = json.loads(capsys.readouterr().out)
    assert no_log["available"] is False and no_log["lines"] == []
    assert "not enabled" in no_log["message"] or "no log" in no_log["message"]
    assert main(base + ["logs"]) == 0
    no_log_human = capsys.readouterr().out
    assert "No log file" in no_log_human or "لا يوجد ملف سجل" in no_log_human

    logs_dir = data / "logs"
    logs_dir.mkdir()
    (logs_dir / "kai.log").write_text("first line\nsecond line\nthird line\n", encoding="utf-8")
    assert main(base + ["logs", "--lines", "2", "--json"]) == 0
    tail = json.loads(capsys.readouterr().out)
    assert tail["available"] is True and tail["lines"] == ["second line", "third line"]
    assert tail["path"].endswith("kai.log")
    assert main(base + ["logs", "--lines", "2"]) == 0
    log_human = capsys.readouterr().out
    assert "second line" in log_human and "third line" in log_human and "first line" not in log_human
    # Explicit KAI_LOG_FILE works too.
    explicit = tmp_path / "explicit.log"
    explicit.write_text("explicit entry\n", encoding="utf-8")
    monkeypatch.setenv("KAI_LOG_FILE", str(explicit))
    assert main(base + ["logs", "--json"]) == 0
    explicit_payload = json.loads(capsys.readouterr().out)
    assert explicit_payload["lines"] == ["explicit entry"]


def test_config_show_get_set_validation_and_secret_masking(tmp_path, capsys):
    data, ws = tmp_path / "data", tmp_path / "ws"
    data.mkdir(); ws.mkdir()
    secret_api = "sk-super-secret-config-value-123456"
    secret_token = "123456789:SECRETTELEGRAMTOKEN"
    (data / "settings.json").write_text(json.dumps({
        "theme": "dark", "max_steps": 12,
        "api_key": secret_api, "telegram_token": secret_token,
    }), encoding="utf-8")
    base = _base(data, ws)

    assert main(base + ["config", "show", "--json"]) == 0
    shown_text = capsys.readouterr().out
    assert secret_api not in shown_text and secret_token not in shown_text
    shown = json.loads(shown_text)
    assert shown["settings"]["theme"] == "dark"
    assert shown["settings"]["api_key"] == "[REDACTED]"
    assert shown["settings"]["telegram_token"] == "[REDACTED]"
    assert "theme" in shown["editable"]

    assert main(base + ["config", "show"]) == 0
    human = capsys.readouterr().out
    assert secret_api not in human and secret_token not in human
    assert "theme" in human and "[REDACTED]" in human and "dark" in human

    assert main(base + ["config", "get", "theme"]) == 0
    assert capsys.readouterr().out.strip() == "dark"
    assert main(base + ["config", "get", "theme", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got == {"key": "theme", "value": "dark", "editable": True}
    assert main(base + ["config", "get", "api_key", "--json"]) == 0
    get_secret = json.loads(capsys.readouterr().out)
    assert get_secret["value"] == "[REDACTED]"
    assert main(base + ["config", "get", "missing-key"]) == 1
    assert "unknown setting" in capsys.readouterr().err
    assert main(base + ["config", "get"]) == 2

    assert main(base + ["config", "set", "theme", "light", "--json"]) == 0
    updated = json.loads(capsys.readouterr().out)
    assert updated["ok"] is True and updated["key"] == "theme" and updated["value"] == "light"
    disk = json.loads((data / "settings.json").read_text(encoding="utf-8"))
    assert disk["theme"] == "light"

    # Read-only/unknown keys and invalid values are rejected without changing settings.
    before = (data / "settings.json").read_bytes()
    for argv in (
        ["config", "set", "active_model", "x"],
        ["config", "set", "api_key", "new-secret"],
        ["config", "set", "theme", "neon"],
        ["config", "set", "max_steps", "0"],
        ["config", "set", "max_steps", "abc"],
        ["config", "set", "temperature", "5"],
        ["config", "set", "memory_recall_tokens", "10"],
        ["config", "set", "auto_approve", '["dangerous"]'],
        ["config", "set", "routing_chains", '{"bad": ["x"]}'],
        ["config", "set", "model_prices", '{"m": {"input": -1}}'],
        ["config", "set", "theme"],
    ):
        rc = main(base + argv)
        err = capsys.readouterr().err
        assert rc in (1, 2), argv
        assert "Traceback" not in err
        assert (data / "settings.json").read_bytes() == before, argv
        assert secret_api not in err and secret_token not in err

    # Valid typed settings persist through the existing settings path.
    for key, raw, expected in (
        ("max_steps", "7", 7),
        ("temperature", "0.2", 0.2),
        ("reduce_motion", "yes", True),
        ("skills_auto_route", "false", False),
        ("auto_approve", '["write", "execute"]', ["write", "execute"]),
        ("allowed_roots", '["/tmp/a"]', ["/tmp/a"]),
        ("memory_recall_tokens", "1200", 1200),
        ("model_prices", '{"m": {"input": 1, "output": 2}}',
         {"m": {"input": 1.0, "output": 2.0}}),
    ):
        assert main(base + ["config", "set", key, raw, "--json"]) == 0, key
        result = json.loads(capsys.readouterr().out)
        assert result["ok"] is True and result["value"] == expected, key
    disk2 = json.loads((data / "settings.json").read_text(encoding="utf-8"))
    assert disk2["max_steps"] == 7 and disk2["reduce_motion"] is True
    assert disk2["auto_approve"] == ["write", "execute"]


def test_version_and_exit_codes_and_quiet_config(tmp_path, capsys):
    data, ws = tmp_path / "data", tmp_path / "ws"
    data.mkdir(); ws.mkdir()
    base = _base(data, ws)
    assert main(base + ["version"]) == 0
    assert capsys.readouterr().out.strip() == "KAI 0.1.0"

    assert main(base + ["config", "set", "theme", "system", "--quiet"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == ""
    assert json.loads((data / "settings.json").read_text(encoding="utf-8"))["theme"] == "system"

    assert main(["help", "does-not-exist"]) == 2
    assert "unknown command" in capsys.readouterr().err
    assert main(base + ["memory", "search"]) == 2
    assert "query is required" in capsys.readouterr().err
    assert main(base + ["config", "set", "bogus", "x"]) == 1
    assert "read-only or unknown" in capsys.readouterr().err


def test_setup_interactive_choice_uses_input_and_saves_model(tmp_path, monkeypatch, capsys):
    data, ws = tmp_path / "data", tmp_path / "ws"
    data.mkdir(); ws.mkdir()
    settings = data / "settings.json"
    settings.write_text(json.dumps({"active_provider": "ollama", "active_model": "old"}), encoding="utf-8")
    monkeypatch.setattr(commands.httpx, "get", fake_network_get)
    monkeypatch.setattr("builtins.input", lambda prompt="": "2")
    assert main(_base(data, ws) + ["setup", "--no-color"]) == 0
    out = capsys.readouterr().out
    assert "1." in out and "2." in out and "llama3:8b" in out
    disk = json.loads(settings.read_text(encoding="utf-8"))
    assert disk["active_provider"] == "ollama" and disk["active_model"] == "llama3:8b"

    # Invalid interactive choice fails cleanly without changing settings.
    monkeypatch.setattr("builtins.input", lambda prompt="": "99")
    before = settings.read_bytes()
    assert main(_base(data, ws) + ["setup", "--no-color"]) == 1
    assert "invalid model number" in capsys.readouterr().err
    assert settings.read_bytes() == before
