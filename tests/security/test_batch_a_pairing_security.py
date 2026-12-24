"""Batch A security: DM pairing codes and Telegram /pair flow."""
from __future__ import annotations

import asyncio
import json
import time

import httpx
import pytest

from kai_api.container import AppContainer
from kai_channels.pairing import PairingError, PairingStore
from kai_core.types import ModelResponse
from kai_telegram import TelegramBridge, TelegramClient, TelegramConfig
from tests.conftest import ScriptedProvider

TOKEN = "123456789:PAIRING_TEST_abcdefghijklmnop"


def _msg(update_id: int, user_id: int, chat_id: int, text: str, chat_type: str = "private") -> dict:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id, "date": 0, "text": text,
            "from": {"id": user_id, "is_bot": False, "first_name": "Tester"},
            "chat": {"id": chat_id, "type": chat_type},
        },
    }


class FakeTelegram:
    def __init__(self):
        self.sent = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        payload = json.loads(request.content.decode("utf-8") or "{}")
        if method == "sendMessage":
            self.sent.append(payload)
            return httpx.Response(200, json={"ok": True, "result": {
                "message_id": len(self.sent) + 1, "chat": {"id": payload["chat_id"]}, "text": payload["text"],
            }})
        if method == "getMe":
            return httpx.Response(200, json={"ok": True, "result": {"id": 1, "is_bot": True, "username": "kai_test_bot"}})
        return httpx.Response(200, json={"ok": True, "result": []})


def test_pairing_store_expiry_revocation_and_hash_only(tmp_path):
    store = PairingStore(tmp_path / "pairing.db")
    try:
        issued = store.issue(501, 601, ttl_seconds=30)
        code = issued["code"]
        assert len(code) == 8
        raw = (tmp_path / "pairing.db").read_bytes()
        assert code.encode() not in raw
        # code is bound to user and chat
        assert store.redeem(code, 999, chat_id=601)[0] is False
        assert store.redeem(code, 501, chat_id=999)[0] is False
        ok, info = store.redeem("/pair " + code.lower(), 501, chat_id=601)
        assert ok is True and info["user_id"] == 501
        assert store.redeem(code, 501, chat_id=601)[0] is False
        # revoke
        issued2 = store.issue(502, ttl_seconds=30)
        assert store.revoke(issued2["id"]) is True
        assert store.redeem(issued2["code"], 502)[0] is False
        # expiration
        issued3 = store.issue(503, ttl_seconds=30)
        with store._conn:
            store._conn.execute("UPDATE pairing_codes SET expires_at=? WHERE id=?", (time.time() - 1, issued3["id"]))
        ok3, info3 = store.redeem(issued3["code"], 503)
        assert ok3 is False and info3["error"] == "invalid_or_expired_code"
        with pytest.raises(PairingError):
            store.issue(True)
        with pytest.raises(PairingError):
            store.issue(504, ttl_seconds=True)
        with pytest.raises(PairingError):
            store.issue(505, chat_id=True)
    finally:
        store.close()


@pytest.mark.asyncio
async def test_telegram_unauthorized_dm_pairs_with_code_and_does_not_echo_it(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    provider = ScriptedProvider([ModelResponse(content="رد بعد الربط")])
    c.router.register("fake", provider)
    c.router.set_active("fake", "fake-1")
    c.settings["active_provider"] = "fake"
    c.settings["active_model"] = "fake-1"
    fake = FakeTelegram()
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    client = TelegramClient(TOKEN, client=http)
    pairing = PairingStore(tmp_path / "pairing.db")
    paired = []
    bridge = TelegramBridge(
        c, TelegramConfig(token=TOKEN, allowed_users=frozenset({111}), poll_timeout=0.01),
        client=client, state_path=tmp_path / "state.json", pairing=pairing,
        on_pair=lambda u, ch: paired.append((u, ch)),
    )
    try:
        # unauthorized normal message stays silent and gets a pending pairing code
        await bridge.handle_update(_msg(1, 444, 555, "hello secret"))
        assert fake.sent == []
        codes = pairing.list_codes(platform="telegram")
        assert len(codes) == 1 and codes[0]["user_id"] == 444 and codes[0]["chat_id"] == 555
        # groups cannot self-pair
        await bridge.handle_update(_msg(2, 445, -100777, "/pair AAAAAAAA", chat_type="supergroup"))
        assert fake.sent == []
        assert bridge.is_authorized(445, -100777) is False
        # wrong code rejected without details
        await bridge.handle_update(_msg(3, 444, 555, "/pair WRONGCODE"))
        assert fake.sent and "غير صالح" in fake.sent[-1]["text"]
        # valid code pairs the user, does not echo the code, and authorizes chat
        code = pairing.issue(446, 556, platform="telegram")["code"]
        await bridge.handle_update(_msg(4, 446, 556, "/pair " + code))
        assert fake.sent[-1]["chat_id"] == 556 and "تم ربط" in fake.sent[-1]["text"]
        assert code not in fake.sent[-1]["text"]
        assert paired == [(446, 556)]
        assert bridge.is_authorized(446, 556) is True
        await bridge.handle_update(_msg(5, 446, 556, "مرحبا"))
        deadline = asyncio.get_running_loop().time() + 2.0
        while asyncio.get_running_loop().time() < deadline and not any(
            s.get("text") == "رد بعد الربط" for s in fake.sent
        ):
            await asyncio.sleep(0.01)
        assert any(s.get("text") == "رد بعد الربط" for s in fake.sent)
        assert provider.calls
    finally:
        await client.close()
        pairing.close()
        for obj in (c.approval_leases, c.plans, c.bots, c.memory, c.scheduler_store):
            try:
                obj.close()
            except Exception:
                pass
