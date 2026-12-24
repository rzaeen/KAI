"""Unit tests for the unified channel layer, config store and Telegram adapter."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from kai_channels import (
    ChannelAdapter,
    ChannelConfigError,
    ChannelConfigStore,
    ChannelManager,
    ChannelNotFoundError,
    ChannelRegistry,
    ChannelUnavailableError,
    TelegramAdapter,
)
from kai_telegram import TelegramClient

TOKEN = "123456:UNIT_TEST_TOKEN_ABC"
TOKEN2 = "987654:OTHER_TOKEN_XYZ"


class FakeTelegram:
    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.answered: list[dict] = []
        self.methods: list[str] = []
        self.fail_status: int | None = None
        self.me = {"id": 42, "is_bot": True, "first_name": "KaiTest", "username": "kai_test_bot"}
        self.updates: list[dict] = []
        self._served: set[int] = set()

    def handler(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        self.methods.append(method)
        if self.fail_status == 401:
            return httpx.Response(401, json={"ok": False, "error_code": 401, "description": "Unauthorized"})
        if method == "getMe":
            return httpx.Response(200, json={"ok": True, "result": self.me})
        if method == "getUpdates":
            payload = json.loads(request.content or b"{}")
            offset = payload.get("offset", 0) or 0
            out = []
            for u in self.updates:
                if u["update_id"] >= offset and u["update_id"] not in self._served:
                    self._served.add(u["update_id"])
                    out.append(u)
            return httpx.Response(200, json={"ok": True, "result": out})
        if method == "sendMessage":
            body = json.loads(request.content)
            self.sent.append(body)
            return httpx.Response(200, json={"ok": True, "result": {"message_id": len(self.sent)}})
        if method == "answerCallbackQuery":
            self.answered.append(json.loads(request.content))
            return httpx.Response(200, json={"ok": True, "result": True})
        return httpx.Response(200, json={"ok": True, "result": True})

    def factory(self, token: str) -> TelegramClient:
        return TelegramClient(token, client=httpx.AsyncClient(transport=httpx.MockTransport(self.handler)))


# ---------------------------------------------------------------- config store
def test_config_store_defaults_and_atomic_update(tmp_path):
    store = ChannelConfigStore(tmp_path)
    cfg, errors = store.load()
    assert errors == [] and cfg["token"] == "" and cfg["enabled"] is False
    assert cfg["poll_timeout"] == 30.0 and cfg["approval_timeout"] == 300.0
    updated = store.update({
        "token": TOKEN, "allowed_users": [111, 111], "allowed_chats": [-1001],
        "enabled": True, "poll_timeout": 45, "approval_timeout": 120,
    })
    assert updated["allowed_users"] == [111] and updated["allowed_chats"] == [-1001]
    raw = json.loads((tmp_path / "telegram.json").read_text(encoding="utf-8"))
    assert raw["token"] == TOKEN and raw["enabled"] is True and raw["poll_timeout"] == 45.0
    assert not list(tmp_path.glob("*.tmp"))
    # empty/absent token keeps the saved token
    kept = store.update({"token": "", "enabled": False})
    assert kept["token"] == TOKEN and kept["enabled"] is False
    kept2 = store.update({"allowed_users": [222]})
    assert kept2["token"] == TOKEN and kept2["allowed_users"] == [222]
    added = store.add_allow(user_id=333)
    assert added["allowed_users"] == [222, 333]
    added2 = store.add_allow(chat_id=-1002)
    assert added2["allowed_chats"] == [-1002, -1001]
    cleared = store.clear_token()
    assert cleared["token"] == "" and cleared["enabled"] is False
    assert cleared["allowed_users"] == [222, 333]
    reloaded, errors = store.load()
    assert errors == [] and reloaded["token"] == ""
    with pytest.raises(ChannelConfigError):
        store.add_allow()


def test_config_store_validation_errors_never_include_token(tmp_path):
    store = ChannelConfigStore(tmp_path)
    for patch in (
        {"token": "not a valid token with spaces"},
        {"token": "x"},
        {"allowed_users": ["abc"]},
        {"allowed_users": [True]},
        {"allowed_chats": "123"},
        {"enabled": "yes"},
        {"poll_timeout": 0},
        {"approval_timeout": 9999},
        {"poll_timeout": True},
    ):
        with pytest.raises(ChannelConfigError) as exc:
            store.update(patch)
        assert "not a valid token" not in str(exc.value)
    # failed validation never wrote a partial config
    assert not (tmp_path / "telegram.json").exists()


def test_corrupt_config_is_reported_without_leaking_content(tmp_path):
    path = tmp_path / "telegram.json"
    path.write_text("{broken " + TOKEN, encoding="utf-8")
    store = ChannelConfigStore(tmp_path)
    cfg, errors = store.load()
    assert cfg["token"] == "" and errors and "cannot read channel config" in errors[0]
    assert TOKEN not in "\n".join(errors)
    # a valid update repairs the file
    store.update({"token": TOKEN, "enabled": False})
    cfg, errors = store.load()
    assert errors == [] and cfg["token"] == TOKEN


# ---------------------------------------------------------------- registry
def test_registry_available_and_placeholders():
    reg = ChannelRegistry()
    reg.register_unavailable("discord", "Discord", "قناة قادمة")
    with pytest.raises(ChannelUnavailableError):
        reg.require("discord")
    with pytest.raises(ChannelNotFoundError):
        reg.require("nope")
    assert reg.statuses() == [{"id": "discord", "name": "Discord", "description": "قناة قادمة", "available": False}]
    with pytest.raises(ValueError):
        reg.register(object())


def test_manager_exposes_telegram_and_planned_channels(container):
    manager = container.channels
    assert manager is not None
    ids = [c["id"] for c in manager.list_connections()]
    assert ids == ["telegram", "discord", "whatsapp", "slack", "signal", "email", "homeassistant", "sms", "matrix", "teams"]
    conns = {c["id"]: c for c in manager.list_connections()}
    telegram = conns["telegram"]
    for key in ("configured", "enabled", "running", "token_set", "configured_enabled",
                "allowed_users", "allowed_chats", "allowlist_empty", "pending_requests", "last_error"):
        assert key in telegram
    assert telegram["available"] is True and telegram["token_set"] is False
    for cid in ("discord", "whatsapp", "slack", "signal", "email", "homeassistant"):
        assert conns[cid]["available"] is True and "secrets" in conns[cid]
    for cid in ("sms", "matrix", "teams"):
        assert conns[cid] == {**conns[cid], "available": False}
        assert set(conns[cid]) == {"id", "name", "description", "available"}
    adapter = manager.get("telegram")
    assert isinstance(adapter, TelegramAdapter)
    assert isinstance(adapter, ChannelAdapter)
    assert manager.get("discord").available is True


# ---------------------------------------------------------------- adapter
@pytest.mark.asyncio
async def test_adapter_test_getme_and_token_persistence(container, tmp_path):
    fake = FakeTelegram()
    adapter = TelegramAdapter(container, data_dir=tmp_path, client_factory=fake.factory)
    res = await adapter.test()
    assert res["ok"] is False and "not configured" in res["error"]
    res = await adapter.test("bad token with spaces")
    assert res["ok"] is False and res["error"] and "bad token" not in res["error"]
    res = await adapter.test(TOKEN2)
    assert res == {"ok": True, "bot_username": "kai_test_bot", "bot_name": "KaiTest", "bot_id": 42, "error": None}
    assert adapter.token_set is False and adapter.status()["token_set"] is False  # test never saves
    status = await adapter.update_config({"token": TOKEN, "enabled": False})
    assert status["configured"] is True and status["token_set"] is True and status["enabled"] is False
    assert status["running"] is False and status["bot_username"] is None
    res = await adapter.test()  # saved token
    assert res["ok"] is True and adapter.status()["bot_username"] == "kai_test_bot"
    assert adapter.status()["bot_name"] == "KaiTest"
    status = await adapter.update_config({"token": "", "poll_timeout": 12, "approval_timeout": 20})
    assert status["token_set"] is True and status["enabled"] is False
    raw = json.loads((tmp_path / "telegram.json").read_text(encoding="utf-8"))
    assert raw["token"] == TOKEN and raw["poll_timeout"] == 12.0 and raw["approval_timeout"] == 20.0


@pytest.mark.asyncio
async def test_adapter_lifecycle_start_stop_restart_disable(container):
    fake = FakeTelegram()
    adapter = container.channels.telegram
    adapter.client_factory = fake.factory
    status = await adapter.update_config({"token": TOKEN, "enabled": True, "allowed_users": [111]})
    assert status["enabled"] is True and status["running"] is True
    await asyncio.sleep(0.05)
    task = adapter._task
    assert adapter.running and task is not None and not task.done()
    # restarting when running swaps the bridge task safely
    status = await adapter.update_config({"allowed_users": [111, 222]})
    assert adapter.running and adapter._task is not task
    # stop_all / start_all lifecycle
    await container.channels.stop_all()
    assert adapter.running is False
    assert adapter.status()["enabled"] is True and adapter.status()["running"] is False
    await container.channels.start_all()
    assert adapter.running is True
    status = await adapter.update_config({"enabled": False})
    assert status["enabled"] is False and status["running"] is False
    await container.channels.start_all()  # disabled channels must not start
    assert adapter.running is False
    await container.channels.stop_all()


@pytest.mark.asyncio
async def test_adapter_allow_clears_pending_and_restarts(container, tmp_path):
    fake = FakeTelegram()
    adapter = TelegramAdapter(container, data_dir=tmp_path, client_factory=fake.factory)
    await adapter.update_config({"token": TOKEN, "enabled": True, "allowed_users": []})
    adapter._on_unauthorized({"kind": "message", "user_id": 444, "chat_id": 555, "username": "s",
                              "first_name": "Str", "last_name": "Anger", "seen_at": "2026-01-01T00:00:00+00:00"})
    adapter._on_unauthorized({"kind": "callback", "user_id": 666, "chat_id": 777, "username": "t",
                              "first_name": "T", "last_name": "", "seen_at": "2026-01-01T00:00:01+00:00"})
    assert len(adapter.status()["pending_requests"]) == 2
    old_task = adapter._task
    status = await adapter.allow(user_id=444)
    assert 444 in status["allowed_users"] and status["running"] is True
    assert adapter._task is not old_task
    remaining = status["pending_requests"]
    assert len(remaining) == 1 and remaining[0]["user_id"] == 666
    status = await adapter.allow(chat_id=777)
    assert 777 in status["allowed_chats"] and status["pending_requests"] == []
    assert status["allowlist_empty"] is False
    with pytest.raises(ChannelConfigError):
        await adapter.allow()
    await adapter.stop()


@pytest.mark.asyncio
async def test_adapter_failure_does_not_crash_and_sanitizes_errors(container, tmp_path):
    fake = FakeTelegram()
    fake.fail_status = 401
    adapter = TelegramAdapter(container, data_dir=tmp_path, client_factory=fake.factory)
    status = await adapter.update_config({"token": TOKEN, "enabled": True})
    assert status["running"] is True
    for _ in range(50):
        if not adapter.running and adapter.status()["last_error"]:
            break
        await asyncio.sleep(0.02)
    assert adapter.running is False
    last_error = adapter.status()["last_error"]
    assert last_error and TOKEN not in last_error
    # a failed getMe/test never includes the token either
    res = await adapter.test(TOKEN)
    assert res["ok"] is False and res["error"] and TOKEN not in res["error"]
    await adapter.stop()


def test_adapter_pending_list_is_bounded_deduplicated_and_sanitized(container, tmp_path):
    adapter = TelegramAdapter(container, data_dir=tmp_path, client_factory=FakeTelegram().factory)
    for i in range(25):
        adapter._on_unauthorized({"kind": "message", "user_id": 1000 + i, "chat_id": 1000 + i,
                                  "username": f"u{i}", "first_name": "N", "last_name": "L",
                                  "seen_at": f"2026-01-01T00:00:{i:02d}+00:00"})
    pending = adapter.status()["pending_requests"]
    assert len(pending) == 20
    assert [p["user_id"] for p in pending] == list(range(1005, 1025))
    assert set(pending[0]) == {"kind", "user_id", "chat_id", "username", "first_name", "last_name", "seen_at"}
    # duplicate user/chat replaces the older attempt
    adapter._on_unauthorized({"kind": "callback", "user_id": 1024, "chat_id": 1024, "username": "new",
                              "first_name": "New", "last_name": "", "seen_at": "2026-01-02T00:00:00+00:00"})
    pending = adapter.status()["pending_requests"]
    assert len(pending) == 20 and pending[-1]["username"] == "new" and pending[-1]["kind"] == "callback"
    assert sum(1 for p in pending if p["user_id"] == 1024) == 1
    # returned list is a copy
    pending[0]["username"] = "mutated"
    assert adapter.status()["pending_requests"][0]["username"] != "mutated"
    adapter._clear_pending(user_id=1024)
    assert all(p["user_id"] != 1024 for p in adapter.status()["pending_requests"])
    adapter._clear_pending(chat_id=1005)
    assert all(p["chat_id"] != 1005 for p in adapter.status()["pending_requests"])
    adapter._clear_pending()
    assert adapter.status()["pending_requests"] == []
