"""End-to-end-ish tests for the native Telegram bridge using httpx.MockTransport (no network)."""
from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import httpx
import pytest

from kai_core import PermissionEngine, Tool, ToolResult
from kai_core.errors import ProviderError
from kai_core.types import ModelResponse, ToolCall
from kai_telegram import (
    TelegramBridge,
    TelegramClient,
    TelegramConfig,
    TelegramError,
    TelegramFatalError,
    split_message,
    utf16_len,
)
from tests.conftest import ScriptedProvider

TOKEN = "123456789:BRIDGE_TEST_abcdefghijklmnop"


class FakeTelegram:
    """In-memory Telegram Bot API responses captured through httpx.MockTransport."""

    def __init__(self, token: str = TOKEN) -> None:
        self.token = token
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.updates: list[list[dict[str, Any]]] = []
        self.sent: list[dict[str, Any]] = []
        self.edits: list[dict[str, Any]] = []
        self.callback_answers: list[dict[str, Any]] = []
        self.fail_once: dict[str, list[Any]] = {}
        self._next_message_id = 1000

    def handler(self, request: httpx.Request) -> httpx.Response:
        prefix = f"/bot{self.token}/"
        assert request.url.path.startswith(prefix), "request did not use the expected bot token path"
        method = request.url.path[len(prefix):]
        payload = json.loads(request.content.decode("utf-8") or "{}")
        self.calls.append((method, payload))
        failures = self.fail_once.get(method)
        if failures:
            item = failures.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        if method == "getUpdates":
            batch = self.updates.pop(0) if self.updates else []
            return httpx.Response(200, json={"ok": True, "result": batch})
        if method == "sendMessage":
            self._next_message_id += 1
            record = {"message_id": self._next_message_id, **payload}
            self.sent.append(record)
            return httpx.Response(200, json={"ok": True, "result": {
                "message_id": self._next_message_id,
                "chat": {"id": payload["chat_id"]},
                "text": payload["text"],
            }})
        if method == "editMessageText":
            self.edits.append(payload)
            return httpx.Response(200, json={"ok": True, "result": {"message_id": payload.get("message_id")}})
        if method == "answerCallbackQuery":
            self.callback_answers.append(payload)
            return httpx.Response(200, json={"ok": True, "result": True})
        if method == "getMe":
            return httpx.Response(200, json={"ok": True, "result": {"id": 1, "is_bot": True, "username": "kai_test_bot"}})
        return httpx.Response(404, json={"ok": False, "error_code": 404, "description": "Not Found"})

    def methods(self, name: str) -> list[dict[str, Any]]:
        return [payload for method, payload in self.calls if method == name]


def make_bridge(
    container: Any,
    fake: FakeTelegram,
    *,
    token: str = TOKEN,
    users: tuple[int, ...] = (111,),
    chats: tuple[int, ...] = (),
    approval_timeout: float = 2.0,
    poll_timeout: float = 0.01,
    state_path: Path | None = None,
) -> TelegramBridge:
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    client = TelegramClient(token, client=http)
    cfg = TelegramConfig(
        token=token,
        allowed_users=frozenset(users),
        allowed_chats=frozenset(chats),
        poll_timeout=poll_timeout,
        approval_timeout=approval_timeout,
    )
    return TelegramBridge(container, cfg, client=client, state_path=state_path or container.data_dir / "telegram_state.json")


def use_provider(container: Any, *responses: Any) -> ScriptedProvider:
    provider = ScriptedProvider(list(responses))
    container.router.register("fake", provider)
    return provider


def msg_update(update_id: int, user_id: int, chat_id: int, text: str, chat_type: str = "private") -> dict[str, Any]:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "date": 0,
            "text": text,
            "from": {"id": user_id, "is_bot": False, "first_name": "Tester"},
            "chat": {"id": chat_id, "type": chat_type},
        },
    }


def callback_update(update_id: int, user_id: int, chat_id: int, data: str, message_id: int = 1) -> dict[str, Any]:
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"cbq-{update_id}",
            "from": {"id": user_id, "is_bot": False, "first_name": "Tester"},
            "data": data,
            "message": {"message_id": message_id, "chat": {"id": chat_id, "type": "private"}},
        },
    }


async def wait_until(predicate: Any, timeout: float = 2.0, message: str = "condition not met") -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError(message)


def approval_message(fake: FakeTelegram) -> dict[str, Any]:
    messages = [s for s in fake.sent if s.get("reply_markup")]
    assert messages, "no approval message was sent"
    return messages[-1]


def approval_buttons(fake: FakeTelegram) -> tuple[str, str]:
    msg = approval_message(fake)
    row = msg["reply_markup"]["inline_keyboard"][0]
    return row[0]["callback_data"], row[1]["callback_data"]


class VaultProbeTool(Tool):
    name = "vault_probe"
    description = "Test-only write tool that echoes nothing"
    permission = "write"

    async def execute(self, args: dict[str, Any], ctx: Any) -> ToolResult:
        return ToolResult(ok=True, output="probed")


# ---------------------------------------------------------------- polling / offset / state
async def test_getupdates_receives_updates_and_persists_offset(tmp_path, container):
    fake = FakeTelegram()
    provider = use_provider(container, ModelResponse(content="رد أول"), ModelResponse(content="رد ثان"),
                            ModelResponse(content="رد ثالث"))
    state_path = tmp_path / "state.json"
    bridge = make_bridge(container, fake, state_path=state_path, poll_timeout=0.05)
    try:
        fake.updates.append([msg_update(10, 111, 555, "مرحبا"), msg_update(11, 111, 555, "ثاني")])
        assert await bridge.poll_once() == 2
        await bridge.wait_idle()
        assert bridge.offset == 12
        assert json.loads(state_path.read_text(encoding="utf-8"))["offset"] == 12
        first_poll = fake.methods("getUpdates")[0]
        assert "offset" not in first_poll and first_poll["timeout"] == 0
        assert len(provider.calls) == 2
        assert [s["text"] for s in fake.sent] == ["رد أول", "رد ثان"]
    finally:
        await bridge.close()

    # restart: a new bridge restores offset and never re-processes old updates
    fake2 = FakeTelegram()
    bridge2 = make_bridge(container, fake2, state_path=state_path, poll_timeout=0.05)
    try:
        fake2.updates.append([msg_update(11, 111, 555, "قديمة"), msg_update(12, 111, 555, "جديدة")])
        await bridge2.poll_once()
        await bridge2.wait_idle()
        payload = fake2.methods("getUpdates")[0]
        assert payload["offset"] == 12
        assert bridge2.offset == 13
        assert len(fake2.sent) == 1 and fake2.sent[0]["text"] == "رد ثالث"
        assert len(provider.calls) == 3
        assert [m.content for m in container.memory.get_messages("telegram-555") if m.role == "user"] == ["مرحبا", "ثاني", "جديدة"]
    finally:
        await bridge2.close()


async def test_offset_saved_after_full_batch_even_with_ignored_updates(tmp_path, container):
    fake = FakeTelegram()
    use_provider(container)
    bridge = make_bridge(container, fake, users=(111,), state_path=tmp_path / "state.json")
    try:
        fake.updates.append([msg_update(20, 999, 999, "stranger"), msg_update(21, 999, 999, "again")])
        assert await bridge.poll_once() == 2
        await bridge.wait_idle()
        assert bridge.offset == 22
        assert fake.sent == [] and fake.methods("sendMessage") == []
        assert container.memory.get_messages("telegram-999") == []
    finally:
        await bridge.close()


async def test_corrupt_state_file_is_ignored_and_rewritten(tmp_path, container, caplog):
    fake = FakeTelegram()
    state_path = tmp_path / "state.json"
    state_path.write_text("{broken", encoding="utf-8")
    use_provider(container, ModelResponse(content="مرحبا"))
    bridge = make_bridge(container, fake, state_path=state_path)
    try:
        assert bridge.offset is None
        await bridge.handle_update(msg_update(1, 111, 555, "أهلًا"))
        saved = json.loads(state_path.read_text(encoding="utf-8"))
        assert saved["sessions"]["555"] == "telegram-555"
        assert "ignored unreadable state file" in caplog.text
    finally:
        await bridge.close()


# ---------------------------------------------------------------- allowlist
async def test_allowlist_blocks_strangers_and_empty_allowlist(tmp_path, container):
    fake = FakeTelegram()
    provider = use_provider(container, ModelResponse(content="مسموح"), ModelResponse(content="مسموح"))
    bridge = make_bridge(container, fake, users=(111,), chats=())
    try:
        await bridge.handle_update(msg_update(1, 999, 999, "مرحبا"))
        await bridge.handle_update(msg_update(2, 111, 999, "نفس المحادثة غير مسموحة؟"))
        await bridge.handle_update({"update_id": 3, "message": {
            "message_id": 3, "text": "/start",
            "from": {"id": 999}, "chat": {"id": 999, "type": "private"},
        }})
        # user 111 in chat 999: chat isn't allowlisted, but user 111 IS allowlisted (DM/group rule)
        # Verify the stranger was fully ignored:
        assert all(s["chat_id"] != 999 or s["text"] == "مسموح" for s in fake.sent)
        assert not any(s["chat_id"] == 999 and "معرّف هذه المحادثة" in s["text"] for s in fake.sent)
    finally:
        await bridge.close()

    # explicit: stranger never causes sendMessage or a provider call
    fake2 = FakeTelegram()
    bridge2 = make_bridge(container, fake2, users=(111,), chats=())
    try:
        before = len(provider.calls)
        await bridge2.handle_update(msg_update(4, 999, 888, "دخيل"))
        assert fake2.sent == [] and len(provider.calls) == before
        assert container.memory.get_messages("telegram-888") == []
    finally:
        await bridge2.close()

    # empty allowlist: default deny for everyone
    fake3 = FakeTelegram()
    bridge3 = make_bridge(container, fake3, users=(), chats=())
    try:
        await bridge3.handle_update(msg_update(5, 111, 555, "حتى المالك لا يمر بدون قائمة سماح"))
        await bridge3.handle_update(msg_update(6, 999, 999, "/start"))
        assert fake3.sent == []
        assert container.memory.get_messages("telegram-555") == []
    finally:
        await bridge3.close()


async def test_allowlist_allows_listed_user_and_listed_chat(tmp_path, container):
    # listed user
    fake = FakeTelegram()
    use_provider(container, ModelResponse(content="أهلًا بك"))
    bridge = make_bridge(container, fake, users=(111,), chats=())
    try:
        await bridge.handle_update(msg_update(1, 111, 555, "مرحبا"))
        assert [s["text"] for s in fake.sent] == ["أهلًا بك"]
        assert fake.sent[0]["chat_id"] == 555
    finally:
        await bridge.close()

    # listed chat (e.g. an allowed group) lets its members through
    fake2 = FakeTelegram()
    use_provider(container, ModelResponse(content="رد المجموعة"))
    bridge2 = make_bridge(container, fake2, users=(), chats=(-100200300,))
    try:
        await bridge2.handle_update(msg_update(2, 888, -100200300, "سؤال", chat_type="group"))
        assert [s["text"] for s in fake2.sent] == ["رد المجموعة"]
        await bridge2.handle_update(msg_update(3, 888, -100999, "جروب غير مسموح", chat_type="group"))
        assert len(fake2.sent) == 1
    finally:
        await bridge2.close()


# ---------------------------------------------------------------- sessions
async def test_sessions_are_isolated_per_chat_and_new_rotates(tmp_path, container):
    fake = FakeTelegram()
    provider = use_provider(
        container,
        ModelResponse(content="رد 1"),
        ModelResponse(content="رد 2"),
        ModelResponse(content="رد 3"),
        ModelResponse(content="رد 4"),
    )
    bridge = make_bridge(container, fake, users=(111, 222), state_path=tmp_path / "state.json")
    try:
        await bridge.handle_update(msg_update(1, 111, 555, "الأولى"))
        await bridge.handle_update(msg_update(2, 222, 666, "خاصة أخرى"))
        await bridge.handle_update(msg_update(3, 111, 555, "تكملة"))
        # second chat session never sees the first chat's text, and vice versa
        assert [m.content for m in provider.calls[1]["messages"] if m.role == "user"] == ["خاصة أخرى"]
        chat555_turn2 = [m.content for m in provider.calls[2]["messages"] if m.role == "user"]
        assert chat555_turn2 == ["الأولى", "تكملة"]
        assert all("خاصة أخرى" not in (m.content or "") for m in provider.calls[2]["messages"])

        old_session = bridge.session_for(555)
        assert old_session == "telegram-555"
        assert bridge.session_for(666) == "telegram-666"
        assert [m.content for m in container.memory.get_messages("telegram-666") if m.role == "user"] == ["خاصة أخرى"]
        assert [m.content for m in container.memory.get_messages("telegram-555") if m.role == "user"] == ["الأولى", "تكملة"]

        await bridge.handle_update(msg_update(4, 111, 555, "/new"))
        new_session = bridge.session_for(555)
        assert new_session != old_session and new_session.startswith("telegram-555-")
        reply = fake.sent[-1]["text"]
        assert "محادثة جديدة" in reply

        await bridge.handle_update(msg_update(5, 111, 555, "جديدة"))
        assert [m.content for m in provider.calls[3]["messages"] if m.role == "user"] == ["جديدة"]
        assert [m.content for m in container.memory.get_messages(new_session) if m.role == "user"] == ["جديدة"]
        # old conversation remains stored in KAI memory
        assert [m.content for m in container.memory.get_messages(old_session) if m.role == "user"] == ["الأولى", "تكملة"]
        state = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
        assert state["sessions"]["555"] == new_session
        assert state["sessions"]["666"] == "telegram-666"
    finally:
        await bridge.close()


# ---------------------------------------------------------------- commands
async def test_start_help_new_and_unknown_commands(tmp_path, container):
    fake = FakeTelegram()
    provider = use_provider(container)
    bridge = make_bridge(container, fake)
    try:
        await bridge.handle_update(msg_update(1, 111, 555, "/start"))
        start = fake.sent[-1]["text"]
        assert "KAI" in start and "555" in start and "موافقة" in start

        await bridge.handle_update(msg_update(2, 111, 555, "/start@kai_test_bot"))
        assert "KAI" in fake.sent[-1]["text"]

        await bridge.handle_update(msg_update(3, 111, 555, "/help"))
        help_text = fake.sent[-1]["text"]
        assert "/new" in help_text and "/help" in help_text and "مساعدة" in help_text

        await bridge.handle_update(msg_update(4, 111, 555, "/wat"))
        assert "أمر غير معروف" in fake.sent[-1]["text"]
        assert provider.calls == []  # commands never call the model
        everything = "\n".join(s["text"] for s in fake.sent)
        assert TOKEN not in everything
        assert str(container.workspace) not in everything
        assert str(container.data_dir) not in everything
    finally:
        await bridge.close()


# ---------------------------------------------------------------- approvals
async def test_approval_approve_flow_and_owner_binding(tmp_path, container):
    container.settings["auto_approve"] = ["write", "execute"]  # must NOT bypass explicit Telegram approval
    fake = FakeTelegram()
    provider = use_provider(
        container,
        ModelResponse(tool_calls=[ToolCall(id="w1", name="file_manager",
                                          arguments={"action": "write", "path": "tg.txt", "content": "hi"})]),
        ModelResponse(content="تمت الكتابة"),
    )
    bridge = make_bridge(container, fake, users=(111, 222))
    try:
        turn = asyncio.create_task(bridge.handle_update(msg_update(1, 111, 555, "اكتب ملف tg.txt")))
        await wait_until(lambda: any(s.get("reply_markup") for s in fake.sent) and bridge._pending, message="no approval prompt")
        assert not (container.workspace / "tg.txt").exists()  # nothing runs before explicit approval
        msg = approval_message(fake)
        text = msg["text"]
        assert "file_manager" in text and "write" in text and "موافقة" in text and "رفض" in text
        ok_data, no_data = approval_buttons(fake)
        assert ok_data.startswith("apr:ok:") and no_data.startswith("apr:no:")
        approval_id = ok_data.split(":")[2]
        assert approval_id in bridge._pending

        # stranger (not allowlisted) tries to approve
        await bridge.handle_update(callback_update(2, 999, 555, ok_data, msg["message_id"]))
        assert fake.callback_answers[-1]["text"] == "غير مصرح لك"
        assert not turn.done() and not (container.workspace / "tg.txt").exists()

        # another allowlisted user is still not the owner of this approval
        await bridge.handle_update(callback_update(3, 222, 555, ok_data, msg["message_id"]))
        assert fake.callback_answers[-1]["text"] == "غير مصرح لك"
        assert not turn.done() and not (container.workspace / "tg.txt").exists()

        # the owner approves
        await bridge.handle_update(callback_update(4, 111, 555, ok_data, msg["message_id"]))
        assert fake.callback_answers[-1]["text"] == "تمت الموافقة"
        await asyncio.wait_for(turn, timeout=3.0)
        assert (container.workspace / "tg.txt").read_text(encoding="utf-8") == "hi"
        assert any("تمت الموافقة" in e["text"] for e in fake.edits)
        assert fake.edits[-1]["reply_markup"] == {"inline_keyboard": []}
        assert fake.sent[-1]["text"] == "تمت الكتابة"
        assert provider.calls[-1]["messages"]  # second model turn happened after the tool ran
        assert bridge._pending == {}
    finally:
        await bridge.close()


async def test_approval_reject_flow(tmp_path, container):
    fake = FakeTelegram()
    use_provider(
        container,
        ModelResponse(tool_calls=[ToolCall(id="w1", name="file_manager",
                                          arguments={"action": "write", "path": "no.txt", "content": "no"})]),
        ModelResponse(content="لم أكتب الملف"),
    )
    bridge = make_bridge(container, fake)
    try:
        turn = asyncio.create_task(bridge.handle_update(msg_update(1, 111, 555, "اكتب")))
        await wait_until(lambda: any(s.get("reply_markup") for s in fake.sent), message="no approval prompt")
        ok_data, no_data = approval_buttons(fake)
        msg = approval_message(fake)
        await bridge.handle_update(callback_update(2, 111, 555, no_data, msg["message_id"]))
        assert fake.callback_answers[-1]["text"] == "تم الرفض"
        await asyncio.wait_for(turn, timeout=3.0)
        assert not (container.workspace / "no.txt").exists()
        assert any("رفض الطلب" in e["text"] for e in fake.edits)
        assert fake.sent[-1]["text"] == "لم أكتب الملف"
        roles = [(m.role, m.content) for m in container.memory.get_messages("telegram-555")]
        assert any(role == "tool" and ("rejected" in content.lower() or "denied" in content.lower()) for role, content in roles)
    finally:
        await bridge.close()


async def test_approval_timeout_denies_and_late_callback_is_stale(tmp_path, container):
    fake = FakeTelegram()
    use_provider(
        container,
        ModelResponse(tool_calls=[ToolCall(id="w1", name="file_manager",
                                          arguments={"action": "write", "path": "late.txt", "content": "late"})]),
        ModelResponse(content="انتهت المهلة دون كتابة"),
    )
    bridge = make_bridge(container, fake, approval_timeout=0.15)
    try:
        turn = asyncio.create_task(bridge.handle_update(msg_update(1, 111, 555, "اكتب")))
        await wait_until(lambda: any(s.get("reply_markup") for s in fake.sent), message="no approval prompt")
        ok_data, _ = approval_buttons(fake)
        msg = approval_message(fake)
        await asyncio.wait_for(turn, timeout=3.0)
        assert not (container.workspace / "late.txt").exists()
        assert any("انتهت المهلة" in e["text"] for e in fake.edits)
        assert fake.sent[-1]["text"] == "انتهت المهلة دون كتابة"
        assert bridge._pending == {}

        # a late click after timeout is rejected as stale, never re-executes anything
        await bridge.handle_update(callback_update(2, 111, 555, ok_data, msg["message_id"]))
        assert "انتهت مهلة الطلب" in fake.callback_answers[-1]["text"]
        assert not (container.workspace / "late.txt").exists()
    finally:
        await bridge.close()


async def test_approval_prompt_hides_secrets_and_private_paths(tmp_path, container):
    container.tools.register(VaultProbeTool())
    fake = FakeTelegram()
    home = str(Path.home())
    ws = str(container.workspace)
    data = str(container.data_dir)
    args = {
        "api_key": "super-secret-value-12345",
        "Authorization": "Bearer topsecretbearertoken123",
        "note": "safe-note-value",
        "path": f"{home}/private/doc.txt",
        "workspace_file": f"{ws}/a.txt",
        "bot_copy": TOKEN,
        "cmd": f"echo {home}",
    }
    use_provider(
        container,
        ModelResponse(tool_calls=[ToolCall(id="v1", name="vault_probe", arguments=args)]),
        ModelResponse(content="تم الفحص"),
    )
    bridge = make_bridge(container, fake)
    try:
        turn = asyncio.create_task(bridge.handle_update(msg_update(1, 111, 555, "افحص")))
        await wait_until(lambda: any(s.get("reply_markup") for s in fake.sent), message="no approval prompt")
        text = approval_message(fake)["text"]
        for leak in ("super-secret-value-12345", "topsecretbearertoken123", TOKEN, home, ws, data):
            assert leak not in text, f"leaked {leak!r}"
        assert "[REDACTED]" in text and "safe-note-value" in text and "vault_probe" in text
        assert "<workspace>/a.txt" in text and "~/private/doc.txt" in text
        ok_data, _ = approval_buttons(fake)
        await bridge.handle_update(callback_update(2, 111, 555, ok_data, approval_message(fake)["message_id"]))
        await asyncio.wait_for(turn, timeout=3.0)
        assert fake.sent[-1]["text"] == "تم الفحص"
    finally:
        await bridge.close()


# ---------------------------------------------------------------- long messages
async def test_long_reply_is_chunked_within_telegram_limit(tmp_path, container):
    fake = FakeTelegram()
    long_text = (("سطر عربي طويل للاختبار " * 12) + "\n") * 25 + ("🎉" * 120)
    assert utf16_len(long_text) > 4096
    use_provider(container, ModelResponse(content=long_text))
    bridge = make_bridge(container, fake)
    try:
        await bridge.handle_update(msg_update(1, 111, 555, "أعطني نصًا طويلًا"))
        chunks = [s["text"] for s in fake.sent]
        assert len(chunks) >= 2
        assert "".join(chunks) == long_text
        assert all(0 < utf16_len(c) <= 4096 for c in chunks)
        assert all("parse_mode" not in s for s in fake.sent)
    finally:
        await bridge.close()


# ---------------------------------------------------------------- token / privacy
async def test_token_never_leaks_in_client_errors_or_httpx_logs(tmp_path, container, caplog):
    caplog.set_level(logging.DEBUG)
    fake = FakeTelegram()
    fake.fail_once["getUpdates"] = [
        httpx.Response(500, json={"ok": False, "error_code": 500, "description": f"server error near {TOKEN}"})
    ]
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    client = TelegramClient(TOKEN, client=http)
    try:
        with pytest.raises(TelegramError) as exc:
            await client.get_updates(timeout=0.01)
        assert TOKEN not in str(exc.value) and TOKEN not in repr(exc.value)
        assert exc.value.__cause__ is None
        assert exc.value.code == 500
        # successful request: httpx logs the URL at INFO but our filter must scrub the token
        assert await client.get_updates(timeout=0.01) == []
        assert TOKEN not in caplog.text
    finally:
        await client.close()

    def failing(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"failed https://api.telegram.org/bot{TOKEN}/getUpdates", request=request)

    http2 = httpx.AsyncClient(transport=httpx.MockTransport(failing))
    client2 = TelegramClient(TOKEN, client=http2)
    try:
        with pytest.raises(TelegramError) as exc2:
            await client2.get_updates(timeout=0.01)
        assert TOKEN not in str(exc2.value) and exc2.value.__cause__ is None
    finally:
        await client2.close()
    assert TOKEN not in caplog.text


async def test_bridge_fatal_401_is_sanitised(tmp_path, container, caplog):
    caplog.set_level(logging.DEBUG)
    fake = FakeTelegram()
    fake.fail_once["getUpdates"] = [
        httpx.Response(401, json={"ok": False, "error_code": 401, "description": f"Unauthorized {TOKEN}"})
    ]
    bridge = make_bridge(container, fake)
    with pytest.raises(TelegramFatalError) as exc:
        await bridge.run()
    assert exc.value.code == 401
    assert TOKEN not in str(exc.value)
    assert TOKEN not in caplog.text
    await bridge.close()


async def test_provider_error_and_final_output_are_sanitised(tmp_path, container, caplog):
    class FailingProvider:
        name = "fake"

        def __init__(self) -> None:
            self.calls = 0

        async def stream(self, messages, **kw):
            self.calls += 1
            raise ProviderError(f"upstream rejected key near {TOKEN}", code="provider_auth_error")
            yield  # pragma: no cover

        async def list_models(self):
            return []

    container.router.register("fake", FailingProvider())
    fake = FakeTelegram()
    bridge = make_bridge(container, fake)
    try:
        await bridge.handle_update(msg_update(1, 111, 555, "ثالوث"))
        assert TOKEN not in caplog.text
        assert fake.sent and TOKEN not in fake.sent[-1]["text"]
        assert "حاول مرة أخرى" in fake.sent[-1]["text"]
        state = json.loads((container.data_dir / "telegram_state.json").read_text(encoding="utf-8"))
        assert TOKEN not in json.dumps(state)
    finally:
        await bridge.close()

    # final output containing the token / private paths is scrubbed before sending
    use_provider(container, ModelResponse(content=f"التوكن {TOKEN} والمسار {container.workspace} و {Path.home()}"))
    fake2 = FakeTelegram()
    bridge2 = make_bridge(container, fake2)
    try:
        await bridge2.handle_update(msg_update(2, 111, 555, "أعد النص"))
        out = fake2.sent[-1]["text"]
        assert TOKEN not in out and str(container.workspace) not in out and str(Path.home()) not in out
        assert "<workspace>" in out and "~" in out
    finally:
        await bridge2.close()


async def test_control_characters_and_markup_are_sent_as_plain_text(tmp_path, container):
    fake = FakeTelegram()
    use_provider(container, ModelResponse(content="<b>عريض</b> & <script>alert(1)</script>"))
    bridge = make_bridge(container, fake)
    try:
        await bridge.handle_update(msg_update(1, 111, 555, "<b>رسالة المستخدم</b>"))
        assert fake.sent[-1]["text"] == "<b>عريض</b> & <script>alert(1)</script>"
        assert "parse_mode" not in fake.sent[-1]
    finally:
        await bridge.close()


# ---------------------------------------------------------------- native implementation check
def test_telegram_package_has_no_upstream_hermes_artifacts():
    pkg_root = Path(__file__).resolve().parents[2] / "packages" / "kai-telegram"
    files = [p for p in pkg_root.rglob("*") if p.is_file() and "__pycache__" not in p.parts and "egg-info" not in str(p)]
    assert files, "kai-telegram package files missing"
    for p in files:
        assert "hermes" not in p.name.lower()
        if p.suffix in (".py", ".toml", ".md", ".txt", ".json"):
            text = p.read_text(encoding="utf-8", errors="ignore").lower()
            assert "hermes" not in text, f"{p} references upstream"
            assert "oh-my-hermes" not in text
