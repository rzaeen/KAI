"""Security tests for the connections layer: token secrecy, auth, pending, failures."""
from __future__ import annotations

import json
import logging
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from kai_gateway import create_app
from kai_telegram import TelegramBridge, TelegramClient, TelegramConfig

TOKEN = "123456:SECURITY_TOKEN_QWERTY"
TOKEN2 = "654321:OTHER_SECRET_TOKEN_ZXCV"


class DummyClient:
    def __init__(self) -> None:
        self.answered: list[dict] = []
        self.sent: list[dict] = []
        self.closed = False

    async def send_message(self, chat_id, text, *, reply_markup=None):
        self.sent.append({"chat_id": chat_id, "text": text})
        return {"message_id": 1}

    async def edit_message_text(self, chat_id, message_id, text, *, reply_markup=None):
        return True

    async def answer_callback_query(self, callback_query_id, *, text=None, show_alert=False):
        self.answered.append({"id": callback_query_id, "text": text})
        return True

    async def close(self):
        self.closed = True


class DummyContainer:
    def __init__(self, path: Path) -> None:
        self.data_dir = path
        self.workspace = path
        self.calls: list[tuple] = []

    async def run_chat(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        yield {"type": "done", "content": "should not happen"}


@pytest.mark.asyncio
async def test_unauthorized_message_and_callback_only_record_ids(tmp_path, caplog):
    container = DummyContainer(tmp_path)
    client = DummyClient()
    seen: list[dict] = []
    bridge = TelegramBridge(
        container, TelegramConfig(token=TOKEN, allowed_users=frozenset({111}), allowed_chats=frozenset()),
        client=client, state_path=tmp_path / "state.json", on_unauthorized=seen.append,
    )
    caplog.set_level(logging.INFO)
    await bridge.handle_update({
        "update_id": 1,
        "message": {
            "message_id": 5,
            "chat": {"id": 555, "type": "private"},
            "from": {"id": 444, "username": "stranger", "first_name": "Str", "last_name": "Anger"},
            "text": "SUPER_SECRET_MESSAGE_TEXT",
        },
    })
    assert len(seen) == 1
    entry = seen[0]
    assert entry["kind"] == "message" and entry["user_id"] == 444 and entry["chat_id"] == 555
    assert entry["username"] == "stranger" and entry["first_name"] == "Str" and entry["last_name"] == "Anger"
    assert entry["seen_at"]
    assert "SUPER_SECRET_MESSAGE_TEXT" not in repr(entry)
    assert container.calls == [] and client.sent == []
    assert "SUPER_SECRET_MESSAGE_TEXT" not in caplog.text
    assert "stranger" not in caplog.text  # logs only ids for unauthorized attempts

    await bridge.handle_update({
        "update_id": 2,
        "callback_query": {
            "id": "cb-1", "data": "apr:ok:deadbeef",
            "from": {"id": 444, "username": "stranger", "first_name": "Str", "last_name": "Anger"},
            "message": {"message_id": 9, "chat": {"id": 555, "type": "private"}},
        },
    })
    assert len(seen) == 2 and seen[1]["kind"] == "callback"
    assert seen[1]["user_id"] == 444 and seen[1]["chat_id"] == 555
    assert client.answered and client.answered[0]["text"] == "غير مصرح لك"
    assert container.calls == []  # unauthorized cannot run tools or approve anything
    await bridge.close()
    assert client.closed is True


class FakeTelegram:
    def __init__(self) -> None:
        self.echo_path_error = False
        self.methods: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        self.methods.append(method)
        if method == "getMe":
            if self.echo_path_error:
                return httpx.Response(401, json={
                    "ok": False, "error_code": 401,
                    "description": f"invalid token in {request.url.path}",
                })
            return httpx.Response(200, json={"ok": True, "result": {
                "id": 42, "is_bot": True, "first_name": "KaiTest", "username": "kai_test_bot",
            }})
        if method == "getUpdates":
            return httpx.Response(200, json={"ok": True, "result": []})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    def factory(self, token: str) -> TelegramClient:
        return TelegramClient(token, client=httpx.AsyncClient(transport=httpx.MockTransport(self.handler)))


def test_token_never_returned_logged_or_echoed_in_errors(container, caplog):
    fake = FakeTelegram()
    container.channels.telegram.client_factory = fake.factory
    caplog.set_level(logging.INFO)
    with TestClient(create_app(container)) as client:
        r = client.put("/api/connections/telegram", json={"token": TOKEN, "enabled": False})
        assert r.status_code == 200
        assert TOKEN not in r.text
        assert "token" not in r.json()["connection"]
        assert client.get("/api/connections").json()["connections"][0]["token_set"] is True
        assert TOKEN not in client.get("/api/connections").text
        # empty token keeps the saved one
        r = client.put("/api/connections/telegram", json={"token": "", "enabled": False})
        assert r.status_code == 200 and r.json()["connection"]["token_set"] is True
        assert TOKEN not in r.text
        # successful test returns only bot identity
        r = client.post("/api/connections/telegram/test", json={})
        assert r.status_code == 200 and r.json()["ok"] is True
        assert set(r.json()) == {"ok", "bot_username", "bot_name", "bot_id", "error"}
        assert TOKEN not in r.text
        # an upstream error that echoes the request URL/token must be redacted
        fake.echo_path_error = True
        r = client.post("/api/connections/telegram/test", json={})
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is False and body["error"]
        assert TOKEN not in r.text and TOKEN not in str(body)
        assert "[REDACTED]" in body["error"] or "invalid token" in body["error"]
        # explicit bad token never echoes its secret either
        bad = "12 34:NOT_A_VALID_SECRET"
        r = client.put("/api/connections/telegram", json={"token": bad})
        assert r.status_code == 400 and "NOT_A_VALID_SECRET" not in r.text
        # test with a second valid token returns identity and never leaks either token
        fake.echo_path_error = False
        r = client.post("/api/connections/telegram/test", json={"token": TOKEN2})
        assert r.status_code == 200 and r.json()["ok"] is True
        assert TOKEN2 not in r.text and TOKEN not in r.text
    assert TOKEN not in caplog.text and TOKEN2 not in caplog.text


def test_connections_endpoints_require_auth_and_reject_placeholders(container):
    fake = FakeTelegram()
    container.channels.telegram.client_factory = fake.factory
    with TestClient(create_app(container, token="gate-secret")) as client:
        calls = [
            ("get", "/api/connections", None),
            ("put", "/api/connections/telegram", {"token": TOKEN, "enabled": False}),
            ("post", "/api/connections/telegram/test", {}),
            ("post", "/api/connections/telegram/allow", {"user_id": 111}),
            ("delete", "/api/connections/telegram", None),
        ]
        for method, path, body in calls:
            r = getattr(client, method)(path, json=body) if body is not None else getattr(client, method)(path)
            assert r.status_code == 401, (method, path)
        h = {"Authorization": "Bearer gate-secret"}
        assert client.get("/api/connections", headers=h).status_code == 200
        # unavailable placeholders reject every mutating/operational call
        for method, path, body in [
            ("put", "/api/connections/discord", {"token": TOKEN}),
            ("post", "/api/connections/whatsapp/test", {}),
            ("post", "/api/connections/slack/allow", {"user_id": 1}),
            ("delete", "/api/connections/email", None),
        ]:
            r = getattr(client, method)(path, json=body, headers=h) if body is not None else getattr(client, method)(path, headers=h)
            assert r.status_code == 400 and "not available" in r.json()["detail"], path
            assert TOKEN not in r.text
        for method, path, body in [
            ("put", "/api/connections/unknown", {"token": TOKEN}),
            ("post", "/api/connections/unknown/test", {}),
            ("post", "/api/connections/unknown/allow", {"user_id": 1}),
            ("delete", "/api/connections/unknown", None),
        ]:
            r = getattr(client, method)(path, json=body, headers=h) if body is not None else getattr(client, method)(path, headers=h)
            assert r.status_code == 404, path
        # nothing was written for the rejected operations
        assert not (container.data_dir / "telegram.json").exists()


def test_corrupt_config_does_not_crash_api_or_leak_content(container):
    secret_line = '{"token": "' + TOKEN + '", broken'
    (container.data_dir / "telegram.json").write_text(secret_line, encoding="utf-8")
    with TestClient(create_app(container)) as client:
        assert client.get("/api/system").status_code == 200
        r = client.get("/api/connections")
        assert r.status_code == 200
        assert TOKEN not in r.text and secret_line not in r.text
        tg = r.json()["connections"][0]
        assert tg["token_set"] is False and tg["configured"] is False
        assert tg["last_error"] and "cannot read channel config" in tg["last_error"]
        # a valid PUT repairs the config without returning the token
        r = client.put("/api/connections/telegram", json={"token": TOKEN, "enabled": False})
        assert r.status_code == 200 and r.json()["connection"]["token_set"] is True
        assert TOKEN not in r.text
        assert client.get("/api/connections").json()["connections"][0]["last_error"] is None


def test_delete_stops_bridge_and_removes_token_from_disk(container):
    fake = FakeTelegram()
    container.channels.telegram.client_factory = fake.factory
    with TestClient(create_app(container)) as client:
        r = client.put("/api/connections/telegram", json={"token": TOKEN, "enabled": True, "allowed_users": [111]})
        assert r.status_code == 200 and r.json()["connection"]["token_set"] is True
        r = client.delete("/api/connections/telegram")
        assert r.status_code == 200 and r.json()["deleted"] is True
        conn = r.json()["connection"]
        assert conn["token_set"] is False and conn["configured"] is False and conn["enabled"] is False
        assert conn["running"] is False
        assert TOKEN not in r.text
        raw = json.loads((container.data_dir / "telegram.json").read_text(encoding="utf-8"))
        assert raw.get("token", "") == "" and raw["enabled"] is False
        r = client.post("/api/connections/telegram/test", json={})
        assert r.status_code == 200 and r.json()["ok"] is False and r.json()["error"]
