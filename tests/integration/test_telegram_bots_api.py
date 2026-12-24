"""Integration tests for Telegram multi-bot REST API, legacy migration, groups and CLI."""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from kai_api.cli import main
from kai_core.types import ModelResponse
from kai_gateway import create_app
from kai_telegram import TelegramClient
from tests.conftest import ScriptedProvider

TOKEN_A = "111111:API_DEFAULT_TOKEN_abcdefghij"
TOKEN_B = "222222:API_SUPPORT_TOKEN_klmnopqrst"
TOKEN_C = "333333:API_THIRD_TOKEN_uvwxyzabcdef"


class FakeApi:
    def __init__(self) -> None:
        self.me = {
            TOKEN_A: {"id": 11, "is_bot": True, "first_name": "Default Bot", "username": "default_api_bot"},
            TOKEN_B: {"id": 22, "is_bot": True, "first_name": "Support Bot", "username": "support_api_bot"},
            TOKEN_C: {"id": 33, "is_bot": True, "first_name": "Third Bot", "username": "third_api_bot"},
        }
        self.updates: dict[str, list[dict]] = {}
        self.served: set[tuple[str, int]] = set()
        self.sent: list[dict] = []
        self._next_id = 500

    def push(self, token: str, update: dict) -> None:
        self.updates.setdefault(token, []).append(update)

    def sent_for(self, token: str) -> list[dict]:
        return [s for s in self.sent if s["token"] == token]

    def handler(self, request: httpx.Request) -> httpx.Response:
        parts = request.url.path.split("/")
        token = parts[1][3:] if len(parts) > 2 and parts[1].startswith("bot") else ""
        method = parts[-1]
        payload = json.loads(request.content.decode("utf-8") or "{}")
        if method == "getMe":
            info = self.me.get(token)
            if not info:
                return httpx.Response(401, json={"ok": False, "error_code": 401, "description": "Unauthorized"})
            return httpx.Response(200, json={"ok": True, "result": info})
        if method == "getUpdates":
            offset = payload.get("offset", 0) or 0
            out = []
            for upd in sorted(self.updates.get(token, []), key=lambda u: u["update_id"]):
                key = (token, upd["update_id"])
                if upd["update_id"] >= offset and key not in self.served:
                    self.served.add(key)
                    out.append(upd)
            return httpx.Response(200, json={"ok": True, "result": out})
        if method == "sendMessage":
            self._next_id += 1
            rec = {"message_id": self._next_id, "token": token, **payload}
            self.sent.append(rec)
            return httpx.Response(200, json={"ok": True, "result": {"message_id": self._next_id}})
        if method in ("editMessageText", "answerCallbackQuery"):
            return httpx.Response(200, json={"ok": True, "result": True})
        return httpx.Response(404, json={"ok": False, "error_code": 404, "description": "Not Found"})

    def factory(self, token: str) -> TelegramClient:
        return TelegramClient(token, client=httpx.AsyncClient(transport=httpx.MockTransport(self.handler)))


def wait_until(predicate, timeout: float = 5.0, interval: float = 0.03):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            last = predicate()
            if last:
                return last
        except Exception as exc:
            last = exc
        time.sleep(interval)
    raise AssertionError(f"condition not met (last={last!r})")


def msg_update(update_id: int, *, user_id: int, chat_id: int, text: str,
               chat_type: str = "private", message_thread_id: int | None = None) -> dict:
    message = {
        "message_id": update_id, "date": 0, "text": text,
        "from": {"id": user_id, "is_bot": False, "first_name": "User"},
        "chat": {"id": chat_id, "type": chat_type},
    }
    if message_thread_id is not None:
        message["message_thread_id"] = message_thread_id
    return {"update_id": update_id, "message": message}


def test_bots_api_auth_legacy_migration_crud_tokens_and_test(container):
    (container.data_dir / "telegram.json").write_text(json.dumps({
        "token": TOKEN_A, "allowed_users": [111], "allowed_chats": [-1001],
        "enabled": False, "poll_timeout": 20, "approval_timeout": 120,
    }), encoding="utf-8")
    fake = FakeApi()
    container.channels.telegram.client_factory = fake.factory
    with TestClient(create_app(container, token="tg-gate")) as client:
        h = {"Authorization": "Bearer tg-gate"}
        for method, path, body in [
            ("GET", "/api/telegram/bots", None),
            ("GET", "/api/telegram/bots/default", None),
            ("POST", "/api/telegram/bots", {"token": TOKEN_B}),
            ("PATCH", "/api/telegram/bots/default", {"allowed_users": [1]}),
            ("DELETE", "/api/telegram/bots/default", None),
            ("POST", "/api/telegram/bots/default/test", {}),
        ]:
            r = client.request(method, path, json=body)
            assert r.status_code == 401, (method, path)

        listing = client.get("/api/telegram/bots", headers=h)
        assert listing.status_code == 200
        body = listing.json()
        assert len(body["bots"]) == 1
        default = body["bots"][0]
        assert default["id"] == "default" and default["is_default"] is True
        assert default["token_set"] is True and default["last4"] == TOKEN_A[-4:]
        assert default["allowed_users"] == [111] and default["allowed_chats"] == [-1001]
        assert "token" not in default and TOKEN_A not in listing.text
        # legacy endpoint still reflects the same config
        legacy = client.get("/api/connections", headers=h).json()["connections"][0]
        assert legacy["id"] == "telegram" and legacy["token_set"] is True
        assert TOKEN_A not in json.dumps(legacy)

        # create extra bot; response hides token but persists it in the 0600 config
        r = client.post("/api/telegram/bots", headers=h, json={
            "id": "support", "name": "Support", "token": TOKEN_B,
            "allowed_users": [222], "allowed_chats": [-1002], "enabled": False,
            "poll_timeout": 15, "approval_timeout": 60, "bot_profile_id": "default",
        })
        assert r.status_code == 200, r.text
        bot = r.json()["bot"]
        assert bot["id"] == "support" and bot["name"] == "Support" and bot["is_default"] is False
        assert bot["token_set"] is True and bot["configured"] is True
        assert bot["last4"] == TOKEN_B[-4:] and bot["token_last4"] == TOKEN_B[-4:]
        assert bot["allowed_users"] == [222] and bot["allowed_chats"] == [-1002]
        assert bot["session_prefix"] == "telegram-support" and bot["session"] == "telegram-support"
        assert bot["bot_profile_id"] == "default" and bot["bot_id"] == "default"
        assert bot["enabled"] is False and bot["running"] is False
        assert "token" not in bot and TOKEN_B not in r.text
        raw = json.loads((container.data_dir / "telegram.json").read_text(encoding="utf-8"))
        assert raw["token"] == TOKEN_A
        assert raw["bots"][0]["id"] == "support" and raw["bots"][0]["token"] == TOKEN_B

        # auto-generated id when omitted
        auto = client.post("/api/telegram/bots", headers=h, json={
            "name": "Third Bot", "token": TOKEN_C,
        })
        assert auto.status_code == 200
        third = auto.json()["bot"]
        assert third["id"] == "third-bot" and third["last4"] == TOKEN_C[-4:]
        assert TOKEN_C not in auto.text
        third_id = third["id"]

        # duplicate ids/tokens, bad tokens, missing token, bad ids/profile/session rejected safely
        for bad in (
            {"id": "default", "token": TOKEN_C},
            {"id": "support", "token": TOKEN_C},
            {"id": "dup-token", "token": TOKEN_B},
            {"id": "bad-token", "token": "not a valid token " + TOKEN_C},
            {"id": "no-token"},
            {"id": "Bad ID", "token": "123:valid_format_token"},
            {"id": "bad-profile", "token": "123:valid_format_token", "bot_profile_id": "../escape"},
        ):
            resp = client.post("/api/telegram/bots", headers=h, json=bad)
            assert resp.status_code in (400, 409, 422), bad
            assert TOKEN_C not in resp.text and "not a valid token" not in resp.text
            assert "valid_format_token" not in resp.text
        assert client.get("/api/telegram/bots/support", headers=h).json()["bot"]["token_set"] is True
        assert client.get("/api/telegram/bots/ghost", headers=h).status_code == 404
        assert client.patch("/api/telegram/bots/ghost", headers=h, json={"name": "x"}).status_code == 404
        assert client.delete("/api/telegram/bots/ghost", headers=h).status_code == 404

        # updates preserve tokens on empty/omitted token and isolate allowlists
        u = client.patch("/api/telegram/bots/support", headers=h, json={
            "token": "", "allowed_users": [333], "name": "Support 2", "session": "custom-session",
        })
        assert u.status_code == 200
        ub = u.json()["bot"]
        assert ub["allowed_users"] == [333] and ub["name"] == "Support 2"
        assert ub["token_set"] is True and ub["last4"] == TOKEN_B[-4:]
        assert ub["session_prefix"] == "custom-session" and TOKEN_B not in u.text
        raw = json.loads((container.data_dir / "telegram.json").read_text(encoding="utf-8"))
        assert {b["id"]: b for b in raw["bots"]}["support"]["token"] == TOKEN_B
        # default legacy update via bots API (empty token keeps legacy token)
        du = client.put("/api/telegram/bots/default", headers=h, json={"allowed_users": [444], "token": ""})
        assert du.status_code == 200
        assert du.json()["bot"]["allowed_users"] == [444] and du.json()["bot"]["last4"] == TOKEN_A[-4:]
        raw = json.loads((container.data_dir / "telegram.json").read_text(encoding="utf-8"))
        assert raw["token"] == TOKEN_A and raw["allowed_users"] == [444]
        # legacy adapter route still shows updated allowlist
        assert client.get("/api/connections", headers=h).json()["connections"][0]["allowed_users"] == [444]

        # getMe test per bot; explicit token is used transiently and never saved/echoed
        tested = client.post("/api/telegram/bots/support/test", headers=h, json={})
        assert tested.status_code == 200
        assert tested.json() == {
            "ok": True, "bot_username": "support_api_bot", "bot_name": "Support Bot",
            "bot_id": 22, "error": None,
        }
        assert TOKEN_B not in tested.text
        tested_alt = client.post("/api/telegram/bots/support/test", headers=h, json={"token": TOKEN_C})
        assert tested_alt.status_code == 200 and tested_alt.json()["bot_username"] == "third_api_bot"
        assert TOKEN_C not in tested_alt.text
        assert container.channels.telegram.store.get_bot("support")["token"] == TOKEN_B
        assert client.post("/api/telegram/bots/ghost/test", headers=h, json={}).status_code == 404
        bad_test = client.post("/api/telegram/bots/support/test", headers=h, json={"token": "bad token " + TOKEN_C})
        assert bad_test.status_code == 200 and bad_test.json()["ok"] is False
        assert TOKEN_C not in bad_test.text

        # list never exposes tokens
        listing2 = client.get("/api/telegram/bots", headers=h)
        assert [b["id"] for b in listing2.json()["bots"]] == ["default", "support", third_id]
        for tok in (TOKEN_A, TOKEN_B, TOKEN_C):
            assert tok not in listing2.text

        # delete extra bot invalidates it; default remains
        deleted = client.delete("/api/telegram/bots/support", headers=h)
        assert deleted.status_code == 200 and deleted.json()["deleted"] is True
        assert deleted.json()["bot"]["id"] == "support"
        assert TOKEN_B not in deleted.text
        assert client.get("/api/telegram/bots/support", headers=h).status_code == 404
        raw = json.loads((container.data_dir / "telegram.json").read_text(encoding="utf-8"))
        assert [b["id"] for b in raw["bots"]] == [third_id]
        assert raw["token"] == TOKEN_A
        assert client.delete(f"/api/telegram/bots/{third_id}", headers=h).json()["deleted"] is True


def test_multi_bot_live_runtime_isolation_topics_and_linked_kaibot(container):
    (container.data_dir / "telegram.json").write_text(json.dumps({
        "token": TOKEN_A, "allowed_users": [111], "allowed_chats": [-1001], "enabled": False,
    }), encoding="utf-8")
    fake = FakeApi()
    container.channels.telegram.client_factory = fake.factory
    provider = ScriptedProvider([
        ModelResponse(content="support private reply"),
        ModelResponse(content="support group reply"),
        ModelResponse(content="default private reply"),
    ])
    container.router._providers["fake"] = provider
    # KAI bot profile linked to the Telegram extra bot
    kai_bot = container.bots.create_bot({"slug": "sales-bot", "name": "Sales Bot", "persona": "شخصية المبيعات"})
    with TestClient(create_app(container)) as client:
        r = client.post("/api/telegram/bots", json={
            "id": "support", "name": "Support", "token": TOKEN_B, "enabled": True,
            "allowed_users": [222], "allowed_chats": [-100300], "bot_profile_id": "sales-bot",
        })
        assert r.status_code == 200 and r.json()["bot"]["running"] is True
        assert client.get("/api/telegram/bots/default").json()["bot"]["running"] is False
        wait_until(lambda: client.get("/api/telegram/bots/support").json()["bot"]["bot_username"] == "support_api_bot")

        # unauthorized user on support is ignored; default allowlist does not leak
        fake.push(TOKEN_B, msg_update(1, user_id=111, chat_id=555, text="wrong user"))
        time.sleep(0.15)
        assert fake.sent_for(TOKEN_B) == [] and provider.calls == []

        # allowed user on support gets a reply and its own session namespace + linked KAI bot
        fake.push(TOKEN_B, msg_update(2, user_id=222, chat_id=555, text="support question"))
        wait_until(lambda: any(s["text"] == "support private reply" for s in fake.sent_for(TOKEN_B)))
        support_session = "telegram-support-555"
        msgs = container.memory.get_messages(support_session)
        assert any(m.content == "support question" for m in msgs if m.role == "user")
        session = container.bots.get_session(support_session)
        assert session and session["bot_id"] == kai_bot.id
        assert container.bots.get_session("telegram-555") is None

        # unmentioned group message is ignored; mention with topic thread replies in thread
        fake.push(TOKEN_B, msg_update(3, user_id=222, chat_id=-100300, text="group no mention",
                                      chat_type="supergroup", message_thread_id=7))
        time.sleep(0.15)
        assert len(fake.sent_for(TOKEN_B)) == 1
        fake.push(TOKEN_B, msg_update(4, user_id=222, chat_id=-100300, text="@support_api_bot topic question",
                                      chat_type="supergroup", message_thread_id=7))
        wait_until(lambda: len(fake.sent_for(TOKEN_B)) >= 2)
        sent_topic = fake.sent_for(TOKEN_B)[-1]
        assert sent_topic["text"] == "support group reply"
        assert sent_topic["message_thread_id"] == 7 and sent_topic["reply_to_message_id"] == 4
        topic_session = "telegram-support--100300-t7"
        assert any(m.content == "topic question" for m in container.memory.get_messages(topic_session))

        # enable the legacy default bot as well; both run with isolated sessions/tokens
        d = client.patch("/api/telegram/bots/default", json={"enabled": True})
        assert d.status_code == 200 and d.json()["bot"]["running"] is True
        wait_until(lambda: client.get("/api/telegram/bots/default").json()["bot"]["bot_username"] == "default_api_bot")
        fake.push(TOKEN_A, msg_update(5, user_id=111, chat_id=555, text="default question"))
        wait_until(lambda: any(s["text"] == "default private reply" for s in fake.sent_for(TOKEN_A)))
        default_msgs = [m.content for m in container.memory.get_messages("telegram-555") if m.role == "user"]
        assert default_msgs == ["default question"]
        assert "support question" not in default_msgs
        # same chat id on support still points to its separate session
        assert any(m.content == "support question" for m in container.memory.get_messages(support_session) if m.role == "user")
        # no token leaks in any listing/status response
        everything = json.dumps([client.get("/api/telegram/bots").json(), client.get("/api/connections").json()], ensure_ascii=False)
        assert TOKEN_A not in everything and TOKEN_B not in everything

        # deleting a running bot cancels its poller; old token produces no sends
        deleted = client.delete("/api/telegram/bots/support")
        assert deleted.status_code == 200 and deleted.json()["deleted"] is True
        before = len(fake.sent_for(TOKEN_B))
        fake.push(TOKEN_B, msg_update(6, user_id=222, chat_id=555, text="after delete"))
        time.sleep(0.15)
        assert len(fake.sent_for(TOKEN_B)) == before
        assert client.get("/api/telegram/bots/support").status_code == 404
        assert client.get("/api/telegram/bots/default").json()["bot"]["running"] is True
    assert container.channels.telegram._extra_tasks == {}


def test_cli_telegram_bots_list_add_show_update_delete_no_token_output(tmp_path, capsys):
    data = tmp_path / "data"; data.mkdir()
    ws = tmp_path / "ws"; ws.mkdir()
    (data / "telegram.json").write_text(json.dumps({
        "token": TOKEN_A, "allowed_users": [111], "enabled": False,
    }), encoding="utf-8")
    base = ["--data-dir", str(data), "--workspace", str(ws), "telegram", "bots"]
    assert main(base + ["list", "--json"]) == 0
    out = capsys.readouterr().out
    listed = json.loads(out)["bots"]
    assert listed[0]["id"] == "default" and listed[0]["token_set"] is True
    assert listed[0]["last4"] == TOKEN_A[-4:] and TOKEN_A not in out

    assert main(base + ["add", "support", "--name", "Support", "--token", TOKEN_B,
                        "--allowed-user", "222", "--bot-profile", "default", "--json"]) == 0
    out = capsys.readouterr().out
    added = json.loads(out)["bot"]
    assert added["id"] == "support" and added["token_set"] is True and added["last4"] == TOKEN_B[-4:]
    assert TOKEN_B not in out and "token" not in added
    raw = json.loads((data / "telegram.json").read_text(encoding="utf-8"))
    assert raw["bots"][0]["token"] == TOKEN_B

    assert main(base + ["show", "support", "--json"]) == 0
    shown_out = capsys.readouterr().out
    assert json.loads(shown_out)["bot"]["allowed_users"] == [222] and TOKEN_B not in shown_out

    assert main(base + ["update", "support", "--allowed-user", "333", "--json"]) == 0
    upd_out = capsys.readouterr().out
    assert json.loads(upd_out)["bot"]["allowed_users"] == [333] and TOKEN_B not in upd_out
    assert json.loads((data / "telegram.json").read_text(encoding="utf-8"))["bots"][0]["token"] == TOKEN_B

    assert main(base + ["list", "--json"]) == 0
    list_out = capsys.readouterr().out
    assert [b["id"] for b in json.loads(list_out)["bots"]] == ["default", "support"]
    assert TOKEN_A not in list_out and TOKEN_B not in list_out

    assert main(base + ["delete", "support", "--json"]) == 0
    del_out = capsys.readouterr().out
    assert json.loads(del_out)["deleted"] is True and TOKEN_B not in del_out
    assert json.loads((data / "telegram.json").read_text(encoding="utf-8"))["bots"] == []
    # missing bot returns 1 with safe error
    assert main(base + ["show", "ghost"]) == 1
    err = capsys.readouterr().err
    assert "ghost" in err and "Traceback" not in err
