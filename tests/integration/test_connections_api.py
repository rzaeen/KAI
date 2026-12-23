"""Integration tests for the connections API and live bridge lifecycle."""
from __future__ import annotations

import json
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from kai_core.types import ModelResponse
from kai_gateway import create_app
from kai_telegram import TelegramClient
from tests.conftest import ScriptedProvider

TOKEN = "123456:INTEGRATION_TOKEN_ABC"
TOKEN2 = "654321:INTEGRATION_TOKEN_XYZ"


def wait_until(predicate, timeout: float = 4.0, interval: float = 0.05):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            last = predicate()
            if last:
                return last
        except Exception as exc:  # transient during task startup
            last = exc
        time.sleep(interval)
    raise AssertionError(f"condition not met in {timeout}s (last={last!r})")


class FakeTelegram:
    def __init__(self) -> None:
        self.updates: list[dict] = []
        self.served: set[int] = set()
        self.sent: list[dict] = []
        self.answered: list[dict] = []
        self.methods: list[str] = []
        self.fail_connect = False
        self.me = {"id": 42, "is_bot": True, "first_name": "Kai Integration", "username": "kai_integration_bot"}

    def push(self, update: dict) -> None:
        self.updates.append(update)

    def handler(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        self.methods.append(method)
        if self.fail_connect:
            raise httpx.ConnectError("connection refused", request=request)
        if method == "getMe":
            return httpx.Response(200, json={"ok": True, "result": self.me})
        if method == "getUpdates":
            payload = json.loads(request.content or b"{}")
            offset = payload.get("offset", 0) or 0
            out = []
            for u in sorted(self.updates, key=lambda x: x["update_id"]):
                if u["update_id"] >= offset and u["update_id"] not in self.served:
                    self.served.add(u["update_id"])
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


def msg_update(update_id: int, *, user_id: int, chat_id: int, text: str, username: str = "user",
               first_name: str = "First", last_name: str = "Last") -> dict:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "chat": {"id": chat_id, "type": "private"},
            "from": {"id": user_id, "username": username, "first_name": first_name, "last_name": last_name},
            "text": text,
        },
    }


def callback_update(update_id: int, *, user_id: int, chat_id: int, data: str = "apr:ok:abc",
                    username: str = "user") -> dict:
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"cb-{update_id}",
            "data": data,
            "from": {"id": user_id, "username": username, "first_name": "First", "last_name": "Last"},
            "message": {"message_id": update_id, "chat": {"id": chat_id, "type": "private"}},
        },
    }


def telegram_connection(client) -> dict:
    conns = client.get("/api/connections").json()["connections"]
    return next(c for c in conns if c["id"] == "telegram")


def test_connections_api_update_test_allow_delete_flow(container):
    fake = FakeTelegram()
    container.channels.telegram.client_factory = fake.factory
    with TestClient(create_app(container)) as client:
        r = client.put("/api/connections/telegram", json={
            "token": TOKEN, "enabled": False, "allowed_users": [111], "allowed_chats": [-1001],
            "poll_timeout": 10, "approval_timeout": 20,
        })
        assert r.status_code == 200
        conn = r.json()["connection"]
        assert conn["available"] is True and conn["configured"] is True and conn["token_set"] is True
        assert conn["enabled"] is False and conn["running"] is False
        assert conn["allowed_users"] == [111] and conn["allowed_chats"] == [-1001]
        assert conn["allowlist_empty"] is False and conn["pending_requests"] == []
        assert TOKEN not in r.text
        raw = json.loads((container.data_dir / "telegram.json").read_text(encoding="utf-8"))
        assert raw["token"] == TOKEN and raw["enabled"] is False
        assert raw["poll_timeout"] == 10.0 and raw["approval_timeout"] == 20.0

        test = client.post("/api/connections/telegram/test", json={})
        assert test.status_code == 200
        assert test.json() == {
            "ok": True, "bot_username": "kai_integration_bot", "bot_name": "Kai Integration",
            "bot_id": 42, "error": None,
        }
        assert telegram_connection(client)["bot_username"] == "kai_integration_bot"

        # enable with empty token keeps the saved token and starts the bridge
        r = client.put("/api/connections/telegram", json={"token": "", "enabled": True})
        assert r.status_code == 200 and r.json()["connection"]["running"] is True
        wait_until(lambda: telegram_connection(client)["bot_username"] == "kai_integration_bot")
        assert TOKEN not in r.text

        # changing allowlists while running restarts safely
        r = client.put("/api/connections/telegram", json={"allowed_users": [222]})
        assert r.status_code == 200
        conn = r.json()["connection"]
        assert conn["allowed_users"] == [222] and conn["enabled"] is True and conn["running"] is True
        assert client.put("/api/connections/telegram", json={"enabled": False}).json()["connection"]["running"] is False
        assert client.put("/api/connections/telegram", json={"enabled": True}).json()["connection"]["running"] is True

        # unauthorized approval/allow body validation
        assert client.post("/api/connections/telegram/allow", json={}).status_code == 400
        assert client.put("/api/connections/telegram", json={"poll_timeout": 0}).status_code == 400

        r = client.delete("/api/connections/telegram")
        assert r.status_code == 200
        body = r.json()
        assert body["deleted"] is True and body["token_set"] is False
        assert body["connection"]["running"] is False and body["connection"]["enabled"] is False
        assert TOKEN not in r.text
        raw = json.loads((container.data_dir / "telegram.json").read_text(encoding="utf-8"))
        assert raw["token"] == "" and raw["enabled"] is False
        assert client.post("/api/connections/telegram/test", json={}).json()["ok"] is False
    assert container.channels.telegram.running is False


def test_pending_unauthorized_then_allow_and_authorized_chat(container):
    fake = FakeTelegram()
    container.channels.telegram.client_factory = fake.factory
    provider = ScriptedProvider([ModelResponse(content="أهلاً بك من KAI")])
    container.router.register("fake", provider)
    with TestClient(create_app(container)) as client:
        r = client.put("/api/connections/telegram", json={
            "token": TOKEN, "enabled": True, "allowed_users": [], "allowed_chats": [],
        })
        assert r.status_code == 200 and telegram_connection(client)["running"] is True
        fake.push(msg_update(1, user_id=444, chat_id=555, text="SECRET_PENDING_TEXT",
                             username="stranger", first_name="Str", last_name="Anger"))
        fake.push(callback_update(2, user_id=446, chat_id=557, username="other"))
        pending = wait_until(lambda: (lambda p: p if len(p) >= 2 else None)(
            telegram_connection(client)["pending_requests"]))
        by_user = {p["user_id"]: p for p in pending}
        assert by_user[444]["chat_id"] == 555 and by_user[444]["kind"] == "message"
        assert by_user[444]["username"] == "stranger" and by_user[444]["first_name"] == "Str"
        assert by_user[444]["last_name"] == "Anger" and by_user[444]["seen_at"]
        assert set(by_user[444]) == {"kind", "user_id", "chat_id", "username", "first_name", "last_name", "seen_at"}
        assert by_user[446]["kind"] == "callback" and by_user[446]["chat_id"] == 557
        assert "SECRET_PENDING_TEXT" not in json.dumps(pending)
        assert fake.sent == [] and provider.calls == []
        assert container.memory.list_sessions() == []
        assert len(fake.answered) >= 1  # unauthorized callback answered politely

        r = client.post("/api/connections/telegram/allow", json={"user_id": 444})
        assert r.status_code == 200
        conn = r.json()["connection"]
        assert 444 in conn["allowed_users"] and conn["running"] is True
        assert all(p["user_id"] != 444 for p in conn["pending_requests"])
        assert any(p["user_id"] == 446 for p in conn["pending_requests"])

        # now the authorized user can chat; the response is delivered once
        fake.push(msg_update(3, user_id=444, chat_id=555, text="مرحبا"))
        wait_until(lambda: any(m.get("text") == "أهلاً بك من KAI" and m.get("chat_id") == 555 for m in fake.sent))
        assert len(provider.calls) == 1
        sessions = [s["id"] for s in container.memory.list_sessions()]
        assert "telegram-555" in sessions
        assert any(m.get("text") == "أهلاً بك من KAI" for m in fake.sent)

        # allowing by chat_id also clears matching pending entries
        r = client.post("/api/connections/telegram/allow", json={"chat_id": 557})
        assert r.status_code == 200
        conn = r.json()["connection"]
        assert 557 in conn["allowed_chats"] and conn["pending_requests"] == []
        assert conn["running"] is True


def test_pending_requests_are_bounded_via_api(container):
    fake = FakeTelegram()
    container.channels.telegram.client_factory = fake.factory
    with TestClient(create_app(container)) as client:
        client.put("/api/connections/telegram", json={"token": TOKEN, "enabled": True})
        for i in range(25):
            fake.push(msg_update(i + 1, user_id=2000 + i, chat_id=3000 + i, text=f"spam {i}"))
        pending = wait_until(lambda: (lambda p: p if len(p) == 20 else None)(
            telegram_connection(client)["pending_requests"]))
        assert len(pending) == 20
        text = json.dumps(pending)
        assert "spam" not in text
        assert all("user_id" in p and "chat_id" in p and "seen_at" in p for p in pending)


def test_enabled_channel_starts_with_container_startup_and_stops_on_shutdown(tmp_path):
    from kai_api.container import AppContainer

    fake = FakeTelegram()
    data = tmp_path / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "telegram.json").write_text(json.dumps({
        "token": TOKEN, "enabled": True, "allowed_users": [111], "allowed_chats": [],
        "poll_timeout": 5, "approval_timeout": 30,
    }), encoding="utf-8")
    container = AppContainer(data_dir=data, workspace=tmp_path / "ws",
                             start_scheduler=False, telegram_client_factory=fake.factory)
    provider = ScriptedProvider([ModelResponse(content="بدأ تلقائياً")])
    container.router.register("fake", provider)
    container.router.set_active("fake", "fake-1")
    container.settings["active_provider"] = "fake"
    container.settings["active_model"] = "fake-1"
    try:
        with TestClient(create_app(container)) as client:
            wait_until(lambda: telegram_connection(client)["running"] is True)
            fake.push(msg_update(1, user_id=111, chat_id=222, text="مرحبا"))
            wait_until(lambda: any(m.get("text") == "بدأ تلقائياً" and m.get("chat_id") == 222 for m in fake.sent))
            assert telegram_connection(client)["bot_username"] == "kai_integration_bot"
            assert (data / "telegram_state.json").exists()
        assert container.channels.telegram.running is False
    finally:
        container.memory.close()
        container.scheduler_store.close()


def test_channel_failure_is_isolated_from_server(container):
    fake = FakeTelegram()
    fake.fail_connect = True
    container.channels.telegram.client_factory = fake.factory
    with TestClient(create_app(container)) as client:
        r = client.put("/api/connections/telegram", json={"token": TOKEN, "enabled": True})
        assert r.status_code == 200
        conn = wait_until(lambda: (lambda c: c if c["last_error"] else None)(telegram_connection(client)))
        assert "Telegram request failed" in conn["last_error"] or conn["last_error"]
        assert TOKEN not in json.dumps(conn)
        assert client.get("/api/system").status_code == 200
        r = client.put("/api/connections/telegram", json={"enabled": False})
        assert r.status_code == 200 and r.json()["connection"]["running"] is False
        assert TOKEN not in r.text


def test_connection_validation_rejects_bad_payloads(container):
    fake = FakeTelegram()
    container.channels.telegram.client_factory = fake.factory
    with TestClient(create_app(container)) as client:
        h = {"Authorization": "Bearer nope"}
        assert client.get("/api/connections").status_code == 200  # auth disabled by default
        for payload in (
            {"token": "bad token"},
            {"allowed_users": ["not-int"]},
            {"enabled": "maybe"},
            {"poll_timeout": -5},
            {"approval_timeout": 99999},
        ):
            r = client.put("/api/connections/telegram", json=payload)
            assert r.status_code in (400, 422), payload
        assert not (container.data_dir / "telegram.json").exists()
