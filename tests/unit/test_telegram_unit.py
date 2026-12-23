"""Unit tests for kai-telegram: config, redaction, chunking, CLI safety, doctor."""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from kai_telegram import (
    DEFAULT_MESSAGE_LIMIT,
    REDACTED,
    TelegramConfig,
    TelegramConfigError,
    config_summary,
    load_config,
    redact_text,
    redact_value,
    sanitize_display_text,
    sanitize_display_value,
    split_message,
    utf16_len,
)
from kai_telegram.security import TokenLogFilter

TOKEN = "123456789:UNIT_TEST_abcdefghijklmnop"


# ---------------------------------------------------------------- config
def test_config_from_file_env_and_cli_flags(tmp_path):
    data = tmp_path / "data"; data.mkdir()
    file_token = "987654321:FILE_TOKEN_abcdefghijklmnop"
    (data / "telegram.json").write_text(json.dumps({
        "token": file_token,
        "allowed_users": [1],
        "allowed_chats": [-100],
        "poll_timeout": 5,
        "approval_timeout": 60,
    }), encoding="utf-8")

    cfg = load_config(data, env={})
    assert cfg.token == file_token
    assert cfg.allowed_users == frozenset({1})
    assert cfg.allowed_chats == frozenset({-100})
    assert cfg.poll_timeout == 5.0 and cfg.approval_timeout == 60.0
    assert cfg.configured is True and cfg.allowlist_empty is False

    # env token overrides file token; allowlists are the union of file + env + flags
    cfg2 = load_config(
        data,
        env={
            "KAI_TELEGRAM_TOKEN": TOKEN,
            "KAI_TELEGRAM_ALLOWED_USERS": "2, 3",
            "KAI_TELEGRAM_ALLOWED_CHATS": "-100 -200",
        },
        allow_users=[4],
        allow_chats=[-300],
        poll_timeout=1.5,
        approval_timeout=7,
    )
    assert cfg2.token == TOKEN
    assert cfg2.allowed_users == frozenset({1, 2, 3, 4})
    assert cfg2.allowed_chats == frozenset({-100, -200, -300})
    assert cfg2.poll_timeout == 1.5 and cfg2.approval_timeout == 7.0

    # explicit config path
    custom = tmp_path / "custom.json"
    custom.write_text(json.dumps({"token": TOKEN}), encoding="utf-8")
    assert load_config(data, config_path=custom, env={}).token == TOKEN
    assert load_config(data, config_path=tmp_path / "missing.json", env={"KAI_TELEGRAM_TOKEN": TOKEN}).token == TOKEN


@pytest.mark.parametrize("env,file_data,fragment", [
    ({}, {}, "KAI_TELEGRAM_TOKEN"),
    ({"KAI_TELEGRAM_TOKEN": "bad token with spaces"}, {}, "format is invalid"),
    ({"KAI_TELEGRAM_TOKEN": "bad/token"}, {}, "format is invalid"),
    ({"KAI_TELEGRAM_TOKEN": TOKEN, "KAI_TELEGRAM_ALLOWED_USERS": "abc"}, {}, "KAI_TELEGRAM_ALLOWED_USERS"),
    ({"KAI_TELEGRAM_TOKEN": TOKEN, "KAI_TELEGRAM_ALLOWED_CHATS": "1;drop"}, {}, "KAI_TELEGRAM_ALLOWED_CHATS"),
])
def test_config_errors_never_echo_token(tmp_path, env, file_data, fragment):
    data = tmp_path / "data"; data.mkdir()
    if file_data:
        (data / "telegram.json").write_text(json.dumps(file_data), encoding="utf-8")
    with pytest.raises(TelegramConfigError) as exc:
        load_config(data, env=env)
    msg = str(exc.value)
    assert fragment in msg
    for candidate in (TOKEN, "bad token with spaces", "bad/token"):
        assert candidate not in msg


def test_config_invalid_shapes_and_bad_json_do_not_leak(tmp_path):
    data = tmp_path / "data"; data.mkdir()
    (data / "telegram.json").write_text("{not json " + TOKEN, encoding="utf-8")
    with pytest.raises(TelegramConfigError) as exc:
        load_config(data, env={})
    assert "invalid JSON" in str(exc.value) and TOKEN not in str(exc.value)

    for payload, fragment in [
        ([], "must be a JSON object"),
        ({"token": TOKEN, "allowed_users": "123abc"}, "numeric ids"),
        ({"token": TOKEN, "allowed_users": [True]}, "numeric ids"),
        ({"token": TOKEN, "poll_timeout": 0}, "poll_timeout"),
        ({"token": TOKEN, "approval_timeout": -5}, "approval_timeout"),
    ]:
        (data / "telegram.json").write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(TelegramConfigError) as exc:
            load_config(data, env={})
        assert fragment in str(exc.value)
        assert TOKEN not in str(exc.value)


def test_config_repr_and_summary_redact_token(tmp_path):
    cfg = TelegramConfig(token=TOKEN, allowed_users=frozenset({1}))
    assert TOKEN not in repr(cfg) and TOKEN not in str(cfg)
    assert "[REDACTED]" in repr(cfg)
    summary = config_summary(tmp_path, env={"KAI_TELEGRAM_TOKEN": TOKEN, "KAI_TELEGRAM_ALLOWED_USERS": "1,2"})
    assert summary == {"configured": True, "allowed_users": 2, "allowed_chats": 0, "allowlist_empty": False}
    assert TOKEN not in json.dumps(summary)
    missing = config_summary(tmp_path, env={})
    assert missing["configured"] is False and "KAI_TELEGRAM_TOKEN" in missing["error"]


# ---------------------------------------------------------------- redaction / sanitising
def test_redact_text_masks_credentials_and_token():
    text = (
        f"Bearer abcdef123456 token={TOKEN} sk-abcdefghijklmnop "
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdef123456 "
        "ghp_abcdefghijklmnop Basic dXNlcjpwYXNz"
    )
    out = redact_text(text, TOKEN)
    for leak in [TOKEN, "abcdef123456", "sk-abcdefghijklmnop", "eyJhbGci", "ghp_abcdefghijklmnop", "dXNlcjpwYXNz"]:
        assert leak not in out
    assert out.count(REDACTED) >= 5


def test_redact_value_masks_sensitive_keys_recursively():
    value = {
        "api_key": "secretvalue",
        "nested": {"password": "p", "authorization": "Bearer xyz123456", "note": "ok Bearer xyz123456"},
        "max_tokens": 512,
        "items": [{"token": "abc"}],
    }
    out = redact_value(value, secret=TOKEN)
    assert out["api_key"] == REDACTED
    assert out["nested"]["password"] == REDACTED and out["nested"]["authorization"] == REDACTED
    assert out["nested"]["note"] == f"ok Bearer {REDACTED}"
    assert out["max_tokens"] == 512  # counts are not credentials
    assert out["items"][0]["token"] == REDACTED


def test_sanitize_display_replaces_private_paths(tmp_path):
    ws = str(tmp_path / "work"); data = str(tmp_path / "data"); home = str(tmp_path / "home")
    text = f"{ws}/a.txt {home}/b.txt {data}/c.json Bearer abcdef123456 {TOKEN}"
    out = sanitize_display_text(text, secret=TOKEN, workspace=ws, data_dir=data, home=home)
    assert ws not in out and home not in out and data not in out and TOKEN not in out and "abcdef123456" not in out
    assert "<workspace>/a.txt" in out and "~/b.txt" in out and "<data_dir>/c.json" in out
    nested = sanitize_display_value(
        {"path": f"{ws}/x", "api_key": "k", "list": [f"{data}/y"]},
        secret=TOKEN, workspace=ws, data_dir=data, home=home,
    )
    assert nested["path"] == "<workspace>/x" and nested["api_key"] == REDACTED and nested["list"] == ["<data_dir>/y"]


def test_token_log_filter_removes_token():
    flt = TokenLogFilter(TOKEN)
    rec = logging.LogRecord("httpx", logging.INFO, __file__, 1, "HTTP Request: POST https://api.telegram.org/bot%s/getUpdates", (TOKEN,), None)
    assert flt.filter(rec) is True
    msg = rec.getMessage()
    assert TOKEN not in msg and REDACTED in msg


# ---------------------------------------------------------------- chunking
def test_split_message_preserves_content_and_utf16_limit():
    assert split_message("", 10) == []
    assert split_message("short", 10) == ["short"]
    text = ("سطر عربي جميل " * 40 + "\n") * 3 + "🎉" * 60
    chunks = split_message(text, 100)
    assert len(chunks) > 1
    assert "".join(chunks) == text
    for chunk in chunks:
        assert chunk and utf16_len(chunk) <= 100
        chunk.encode("utf-8")  # valid unicode, no split surrogate pairs

    # prefers newlines when splitting long text
    t2 = "a" * 40 + "\n" + "b" * 40
    assert split_message(t2, 50)[0] == "a" * 40 + "\n"

    # default Telegram limit for a long message
    long_text = "x" * 9000
    parts = split_message(long_text)
    assert len(parts) >= 3
    assert all(utf16_len(p) <= DEFAULT_MESSAGE_LIMIT for p in parts)
    assert "".join(parts) == long_text


# ---------------------------------------------------------------- CLI
def test_cli_telegram_help_and_parser(capsys):
    from kai_api.cli import build_parser, main

    with pytest.raises(SystemExit) as exc:
        main(["telegram", "--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "telegram" in out.lower()
    assert "--allow-user" in out and "--allow-chat" in out
    assert "KAI_TELEGRAM_TOKEN" in out and "--once" in out and "--approval-timeout" in out
    assert TOKEN not in out

    parser = build_parser()
    args = parser.parse_args([
        "--data-dir", "d", "--workspace", "w",
        "telegram", "--allow-user", "123", "--allow-chat", "-100", "--poll-timeout", "1.5", "--once",
    ])
    assert args.command == "telegram" and args.func.__name__ == "cmd_telegram"
    assert args.allow_user == [123] and args.allow_chat == [-100]
    assert args.poll_timeout == 1.5 and args.once is True

    # existing commands are untouched
    with pytest.raises(SystemExit) as exc2:
        main(["serve", "--help"])
    assert exc2.value.code == 0
    assert "--port" in capsys.readouterr().out
    with pytest.raises(SystemExit) as exc3:
        main(["chat", "--help"])
    assert exc3.value.code == 0
    assert "--session" in capsys.readouterr().out


def test_cli_telegram_without_token_returns_2_without_network(tmp_path, monkeypatch, capsys):
    from kai_api.cli import main

    monkeypatch.delenv("KAI_TELEGRAM_TOKEN", raising=False)
    monkeypatch.delenv("KAI_TELEGRAM_ALLOWED_USERS", raising=False)
    monkeypatch.delenv("KAI_TELEGRAM_ALLOWED_CHATS", raising=False)
    data = tmp_path / "data"; data.mkdir()
    ws = tmp_path / "ws"; ws.mkdir()
    (data / "settings.json").write_text(json.dumps({"active_model": "fake:fake-1"}), encoding="utf-8")
    rc = main(["--data-dir", str(data), "--workspace", str(ws), "telegram"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "KAI_TELEGRAM_TOKEN" in err
    assert "Traceback" not in err


def test_cli_telegram_once_with_stubbed_bridge(tmp_path, monkeypatch, capsys):
    import kai_telegram
    from kai_api.cli import main

    calls = {}

    async def fake_run_bridge(container, cfg, *, client=None, state_path=None, once=False):
        calls.update({"token": cfg.token, "users": cfg.allowed_users, "chats": cfg.allowed_chats,
                      "once": once, "container": container})

    monkeypatch.setattr(kai_telegram, "run_bridge", fake_run_bridge)
    monkeypatch.setenv("KAI_TELEGRAM_TOKEN", TOKEN)
    monkeypatch.setenv("KAI_TELEGRAM_ALLOWED_USERS", "111")
    monkeypatch.delenv("KAI_TELEGRAM_ALLOWED_CHATS", raising=False)
    data = tmp_path / "data"; data.mkdir()
    ws = tmp_path / "ws"; ws.mkdir()
    (data / "settings.json").write_text(json.dumps({"active_model": "fake:fake-1"}), encoding="utf-8")

    rc = main(["--data-dir", str(data), "--workspace", str(ws), "telegram", "--once", "--approval-timeout", "12"])
    assert rc == 0
    assert calls["once"] is True and calls["users"] == frozenset({111})
    out = capsys.readouterr()
    combined = out.out + out.err
    assert TOKEN not in combined
    assert "Telegram bridge" in out.out
    assert "1 user(s)" in out.out


def test_doctor_reports_telegram_status_without_token_or_network(tmp_path, monkeypatch, capsys):
    from kai_api.cli import main
    from kai_api.container import AppContainer

    async def fake_test_provider(self, provider_id):
        return {"ok": True, "message": "stub provider"}

    monkeypatch.setattr(AppContainer, "test_provider", fake_test_provider)
    monkeypatch.delenv("KAI_TELEGRAM_ALLOWED_CHATS", raising=False)
    data = tmp_path / "data"; data.mkdir()
    ws = tmp_path / "ws"; ws.mkdir()

    monkeypatch.setenv("KAI_TELEGRAM_TOKEN", TOKEN)
    monkeypatch.setenv("KAI_TELEGRAM_ALLOWED_USERS", "111,222")
    rc = main(["--data-dir", str(data), "--workspace", str(ws), "doctor"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "telegram: configured" in out
    assert "allowed users: 2" in out
    assert TOKEN not in out

    monkeypatch.delenv("KAI_TELEGRAM_TOKEN", raising=False)
    monkeypatch.delenv("KAI_TELEGRAM_ALLOWED_USERS", raising=False)
    rc2 = main(["--data-dir", str(data), "--workspace", str(ws), "doctor", "--json"])
    payload = json.loads(capsys.readouterr().out)
    tg = [c for c in payload["checks"] if c["name"] == "telegram"][0]
    assert rc2 == 0 and tg["ok"] is False and "not configured (optional)" in tg["detail"]
    assert TOKEN not in json.dumps(payload)
