"""Unit tests for Telegram multi-bot storage, group rules, topics, dedup and rate limits."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from kai_channels import ChannelConfigError, ChannelConfigStore, TelegramAdapter
from kai_telegram import TelegramBridge, TelegramClient, TelegramConfig
from tests.conftest import ScriptedProvider

TOKEN_A = "111111:TOKEN_DEFAULT_abcdefghijklmnop"
TOKEN_B = "222222:TOKEN_EXTRA_xyzw_abcdefghij"
TOKEN_C = "333333:TOKEN_THIRD_qrst_abcdefghij"


class FakeBotApi:
    """Telegram Bot API mock that routes per-token paths independently."""

    def __init__(self, bots: dict[str, dict] | None = None) -> None:
        self.bots = bots or {
            TOKEN_A: {"id": 11, "is_bot": True, "first_name": "Default Bot", "username": "default_bot"},
            TOKEN_B: {"id": 22, "is_bot": True, "first_name": "Extra Bot", "username": "extra_bot"},
            TOKEN_C: {"id": 33, "is_bot": True, "first_name": "Third Bot", "username": "third_bot"},
        }
        self.updates: dict[str, list[dict]] = {}
        self.served: set[tuple[str, int]] = set()
        self.sent: list[dict] = []
        self.answered: list[dict] = []
        self.methods: list[tuple[str, str]] = []
        self.fail_tokens: dict[str, int] = {}
        self._next_id = 100

    def push(self, token: str, *updates: dict) -> None:
        self.updates.setdefault(token, []).extend(updates)

    def sent_for(self, token: str) -> list[dict]:
        return [s for s in self.sent if s["token"] == token]

    def handler(self, request: httpx.Request) -> httpx.Response:
        parts = request.url.path.split("/")
        # /bot<token>/<method>
        token = parts[1][3:] if len(parts) > 2 and parts[1].startswith("bot") else ""
        method = parts[-1]
        self.methods.append((token, method))
        if token in self.fail_tokens:
            return httpx.Response(self.fail_tokens[token], json={
                "ok": False, "error_code": self.fail_tokens[token], "description": f"Unauthorized {token}",
            })
        payload = json.loads(request.content.decode("utf-8") or "{}")
        if method == "getMe":
            info = self.bots.get(token)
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
            record = {"message_id": self._next_id, "token": token, **payload}
            self.sent.append(record)
            return httpx.Response(200, json={"ok": True, "result": {"message_id": self._next_id}})
        if method == "editMessageText":
            return httpx.Response(200, json={"ok": True, "result": True})
        if method == "answerCallbackQuery":
            self.answered.append({"token": token, **payload})
            return httpx.Response(200, json={"ok": True, "result": True})
        return httpx.Response(404, json={"ok": False, "error_code": 404, "description": "Not Found"})

    def factory(self, token: str) -> TelegramClient:
        return TelegramClient(token, client=httpx.AsyncClient(transport=httpx.MockTransport(self.handler)))


def msg(update_id: int, *, user_id: int = 111, chat_id: int = 555, text: str = "hello",
        chat_type: str = "private", message_id: int | None = None, **extra) -> dict:
    message = {
        "message_id": message_id if message_id is not None else update_id,
        "date": 0,
        "text": text,
        "from": {"id": user_id, "is_bot": False, "first_name": "Human", "username": "human"},
        "chat": {"id": chat_id, "type": chat_type},
    }
    message.update(extra)
    return {"update_id": update_id, "message": message}


def group_msg(update_id: int, text: str, **extra) -> dict:
    return msg(update_id, text=text, chat_id=-100200, chat_type="supergroup", **extra)


def make_bridge(container, fake: FakeBotApi, *, token: str = TOKEN_A, users=(111, 222),
                chats=(), username: str = "default_bot", bot_id: int | None = 11,
                bot_key: str = "", session_prefix: str | None = None, rate_limit: int = 20) -> TelegramBridge:
    cfg = TelegramConfig(
        token=token, allowed_users=frozenset(users), allowed_chats=frozenset(chats),
        poll_timeout=0.05, approval_timeout=2.0, bot_username=username or "",
        telegram_bot_id=bot_id, rate_limit=rate_limit, rate_window=60.0,
    )
    state_path = container.data_dir / (f"telegram_state_{bot_key}.json" if bot_key else "telegram_state.json")
    return TelegramBridge(
        container, cfg, client=fake.factory(token), state_path=state_path,
        bot_key=bot_key, session_prefix=session_prefix,
    )


async def wait_until(predicate, timeout: float = 3.0):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition not met")


# ---------------------------------------------------------------- group rules + dedup + topics
async def test_group_replies_only_on_mention_entities_reply_or_special_command(container, tmp_path):
    fake = FakeBotApi()
    provider = ScriptedProvider([__import__("kai_core").types.ModelResponse(content=f"reply {i}") for i in range(6)])
    container.router._providers["fake"] = provider
    bridge = make_bridge(container, fake)
    try:
        # 1) unmentioned group message is ignored
        await bridge.handle_update(group_msg(1, "nothing for the bot"))
        assert provider.calls == [] and fake.sent == []
        # 2) @username mention in text replies, mention stripped from prompt
        await bridge.handle_update(group_msg(2, "@default_bot first question"))
        assert len(provider.calls) == 1 and fake.sent[-1]["text"] == "reply 0"
        last_user = [m.content for m in provider.calls[-1]["messages"] if m.role == "user"]
        assert last_user == ["first question"]
        assert fake.sent[-1]["chat_id"] == -100200
        assert fake.sent[-1].get("reply_to_message_id") == 2
        # 3) mention entity (UTF-16 offset/length) works with emoji before mention
        text3 = "😀 @default_bot entity question"
        entity_offset = len("😀 ".encode("utf-16-le")) // 2
        mention_len = len("@default_bot".encode("utf-16-le")) // 2
        await bridge.handle_update(group_msg(3, text3, entities=[
            {"type": "mention", "offset": entity_offset, "length": mention_len},
        ]))
        assert len(provider.calls) == 2 and fake.sent[-1]["text"] == "reply 1"
        last_user = [m.content for m in provider.calls[-1]["messages"] if m.role == "user"]
        assert last_user[-1] == "😀 entity question"
        # 4) text_mention entity by bot id works
        await bridge.handle_update(group_msg(4, "via text mention", entities=[
            {"type": "text_mention", "offset": 0, "length": 4, "user": {"id": 11, "is_bot": True}},
        ]))
        assert len(provider.calls) == 3
        # 5) reply to the bot's own message works
        await bridge.handle_update(group_msg(5, "replying to bot", reply_to_message={
            "message_id": 99, "from": {"id": 11, "is_bot": True, "username": "default_bot"},
        }))
        assert len(provider.calls) == 4
        # 6) reply to another user is ignored
        await bridge.handle_update(group_msg(6, "replying to human", reply_to_message={
            "message_id": 98, "from": {"id": 999, "is_bot": False, "username": "other"},
        }))
        assert len(provider.calls) == 4
        # 7) bare special command and command with own mention work; command for other bot ignored
        await bridge.handle_update(group_msg(7, "/help"))
        assert "مساعدة KAI" in fake.sent[-1]["text"] and len(provider.calls) == 4
        await bridge.handle_update(group_msg(8, "/help@default_bot"))
        assert "مساعدة KAI" in fake.sent[-1]["text"]
        sent_before = len(fake.sent)
        await bridge.handle_update(group_msg(9, "/help@other_bot"))
        await bridge.handle_update(group_msg(10, "@other_bot hello there"))
        assert len(fake.sent) == sent_before and len(provider.calls) == 4
        # 8) duplicate (chat, message_id) is ignored even with a new update_id
        await bridge.handle_update(group_msg(11, "@default_bot duplicate", message_id=3))
        assert len(provider.calls) == 4
        # 9) messages from bots are ignored silently (no provider, no pending)
        await bridge.handle_update(msg(12, text="@default_bot from a bot", chat_id=555,
                                       **{"from": {"id": 77, "is_bot": True, "username": "other_bot"}}))
        assert len(provider.calls) == 4
        # 10) mentioned message with only mention gets a short acknowledgement, no model call
        await bridge.handle_update(group_msg(13, "@default_bot"))
        assert fake.sent[-1]["text"] == "نعم؟" and len(provider.calls) == 4
        # 11) explicit reply-to-message/thread payload includes message_thread_id for topics
        await bridge.handle_update(group_msg(14, "@default_bot topic question", message_thread_id=77))
        assert len(provider.calls) == 5
        topic_sent = fake.sent[-1]
        assert topic_sent["message_thread_id"] == 77 and topic_sent["reply_to_message_id"] == 14
        topic_session = bridge.session_for(-100200, 77)
        assert topic_session == "telegram--100200-t77"
        assert [m.content for m in provider.calls[-1]["messages"] if m.role == "user"][-1] == "topic question"
        # separate topic uses a separate session and messages do not mix
        await bridge.handle_update(group_msg(15, "@default_bot other topic", message_thread_id=88))
        assert len(provider.calls) == 6
        assert bridge.session_for(-100200, 88) == "telegram--100200-t88"
        assert bridge.session_for(-100200, 88) != topic_session
        topic_msgs = container.memory.get_messages(topic_session)
        assert any(m.content == "topic question" for m in topic_msgs)
        assert not any(m.content == "other topic" for m in topic_msgs)
    finally:
        await bridge.close()


async def test_rate_limit_ignores_excess_messages_and_client_send_supports_thread(container):
    fake = FakeBotApi()
    provider = ScriptedProvider([__import__("kai_core").types.ModelResponse(content=f"ok {i}") for i in range(6)])
    container.router._providers["fake"] = provider
    bridge = make_bridge(container, fake, rate_limit=2)
    try:
        for i in range(5):
            await bridge.handle_update(msg(100 + i, text=f"msg {i}", message_id=100 + i))
        assert len(provider.calls) == 2
        assert [s["text"] for s in fake.sent] == ["ok 0", "ok 1"]
        # a different chat has its own bucket (still works after one limit reached)
        await bridge.handle_update(msg(120, chat_id=556, text="other chat", message_id=120))
        assert len(provider.calls) == 3 and fake.sent[-1]["text"] == "ok 2"
    finally:
        await bridge.close()
    # direct client call carries topic/reply parameters exactly when given
    client = fake.factory(TOKEN_A)
    try:
        await client.send_message(555, "topic text", message_thread_id=12, reply_to_message_id=34)
        payload = fake.sent[-1]
        assert payload["message_thread_id"] == 12 and payload["reply_to_message_id"] == 34
        assert payload["allow_sending_without_reply"] is True
    finally:
        await client.close()


async def test_group_requires_identity_for_new_rules_but_legacy_config_still_permissive(container):
    fake = FakeBotApi()
    provider = ScriptedProvider([__import__("kai_core").types.ModelResponse(content="legacy ok")])
    container.router._providers["fake"] = provider
    # Legacy-style bridge config without bot identity keeps pre-existing open-group behaviour.
    cfg = TelegramConfig(token=TOKEN_A, allowed_users=frozenset({111}), allowed_chats=frozenset({-100200}))
    bridge = TelegramBridge(container, cfg, client=fake.factory(TOKEN_A),
                            state_path=container.data_dir / "state.json")
    try:
        await bridge.handle_update(group_msg(1, "plain legacy group question"))
        assert len(provider.calls) == 1 and fake.sent[-1]["text"] == "legacy ok"
    finally:
        await bridge.close()


# ---------------------------------------------------------------- config store multi-bot
def test_config_store_multi_bot_migration_validation_and_token_uniqueness(tmp_path):
    (tmp_path / "telegram.json").write_text(json.dumps({
        "token": TOKEN_A, "allowed_users": [111], "allowed_chats": [], "enabled": True,
        "poll_timeout": 25, "approval_timeout": 100,
    }), encoding="utf-8")
    store = ChannelConfigStore(tmp_path)
    cfg, errors = store.load()
    assert errors == [] and cfg["token"] == TOKEN_A and cfg["bots"] == []
    default = store.get_default_bot()
    assert default["id"] == "default" and default["token"] == TOKEN_A
    assert default["allowed_users"] == [111] and default["session_prefix"] == "telegram"

    added = store.add_bot({"id": "support", "name": "Support", "token": TOKEN_B,
                           "allowed_users": [222], "allowed_chats": [-100], "bot_profile_id": "default"})
    assert added["id"] == "support" and added["token"] == TOKEN_B
    assert added["session_prefix"] == "telegram-support"
    assert added["bot_profile_id"] == "default"
    # token uniqueness across default and extras
    with pytest.raises(ChannelConfigError) as exc:
        store.add_bot({"id": "dup", "token": TOKEN_A})
    assert TOKEN_A not in str(exc.value)
    with pytest.raises(ChannelConfigError):
        store.add_bot({"id": "dup", "token": TOKEN_B})
    with pytest.raises(ChannelConfigError) as exc2:
        store.add_bot({"id": "bad", "token": "bad token with spaces"})
    assert "bad token with spaces" not in str(exc2.value)
    with pytest.raises(ChannelConfigError):
        store.add_bot({"id": "default", "token": TOKEN_C})
    with pytest.raises(ChannelConfigError):
        store.add_bot({"id": "Bad ID", "token": TOKEN_C})
    with pytest.raises(ChannelConfigError):
        store.add_bot({"id": "missing-token"})
    # empty token on update keeps the stored one; allowlists are isolated
    updated = store.update_bot("support", {"token": "", "allowed_users": [333], "name": "Support 2"})
    assert updated["token"] == TOKEN_B and updated["allowed_users"] == [333] and updated["name"] == "Support 2"
    assert store.get_default_bot()["allowed_users"] == [111]
    with pytest.raises(ChannelConfigError):
        store.update_bot("support", {"bot_profile_id": "../bad"})
    # corrupt bot entries in file are ignored with safe errors, legacy default still loads
    raw = json.loads((tmp_path / "telegram.json").read_text(encoding="utf-8"))
    raw["bots"].append({"id": "broken", "token": "bad token " + TOKEN_C})
    raw["bots"].append({"id": "legacy-ok", "name": "OK", "token": TOKEN_C})
    (tmp_path / "telegram.json").write_text(json.dumps(raw), encoding="utf-8")
    cfg2, errors2 = ChannelConfigStore(tmp_path).load()
    assert cfg2["token"] == TOKEN_A and [b["id"] for b in cfg2["bots"]] == ["support", "legacy-ok"]
    assert errors2 and TOKEN_C not in "\n".join(errors2)
    # delete extra; default remains
    assert store.delete_bot("support") is True and store.delete_bot("support") is False
    assert store.delete_bot("default") is False
    assert [b["id"] for b in store.list_extra_bots()] == ["legacy-ok"]


# ---------------------------------------------------------------- adapter multi-bot runtime
@pytest.mark.asyncio
async def test_adapter_runs_multiple_bots_with_isolated_tokens_allowlists_sessions_and_groups(container):
    fake = FakeBotApi()
    adapter = TelegramAdapter(container, data_dir=container.data_dir, client_factory=fake.factory)
    container.channels.telegram = adapter
    provider = ScriptedProvider([__import__("kai_core").types.ModelResponse(content=f"answer {i}") for i in range(8)])
    container.router._providers["fake"] = provider
    try:
        # legacy default bot
        status = await adapter.update_config({
            "token": TOKEN_A, "enabled": True, "allowed_users": [111], "allowed_chats": [-100200],
        })
        assert status["running"] is True
        # extra bot with its own allowlist and token, enabled immediately
        extra = await adapter.create_bot({
            "id": "support", "name": "Support", "token": TOKEN_B,
            "allowed_users": [222], "allowed_chats": [-100300], "enabled": True,
        })
        assert extra["id"] == "support" and extra["token_set"] is True and extra["last4"] == TOKEN_B[-4:]
        assert TOKEN_B not in json.dumps(extra) and extra["running"] is True
        assert extra["session_prefix"] == "telegram-support"
        await wait_until(lambda: adapter.bot_status("support")["bot_username"] == "extra_bot")
        await wait_until(lambda: adapter.bot_status("default")["bot_username"] == "default_bot")
        # both bots are listed; neither exposes any token
        bots = {b["id"]: b for b in adapter.list_bots()}
        assert set(bots) == {"default", "support"}
        listing_text = json.dumps(adapter.list_bots(), ensure_ascii=False)
        assert TOKEN_A not in listing_text and TOKEN_B not in listing_text
        assert bots["default"]["last4"] == TOKEN_A[-4:] and bots["support"]["last4"] == TOKEN_B[-4:]
        assert bots["default"]["is_default"] is True and bots["support"]["is_default"] is False
        # custom response per token lets us prove isolation of allowlist + token
        fake.push(TOKEN_A, msg(1, user_id=111, chat_id=555, text="for default"))
        await wait_until(lambda: any(s["text"].startswith("answer") for s in fake.sent_for(TOKEN_A)))
        # user 111 is NOT allowed on extra support bot
        fake.push(TOKEN_B, msg(2, user_id=111, chat_id=666, text="not allowed here"))
        await asyncio.sleep(0.15)
        assert all(s["chat_id"] != 666 for s in fake.sent_for(TOKEN_B))
        # user 222 is allowed on extra bot and gets its own session namespace
        fake.push(TOKEN_B, msg(3, user_id=222, chat_id=555, text="for support"))
        await wait_until(lambda: any(s["chat_id"] == 555 for s in fake.sent_for(TOKEN_B)))
        default_session = adapter._bridge.session_for(555)
        extra_session = adapter._extra_bridges["support"].session_for(555)
        assert default_session == "telegram-555"
        assert extra_session == "telegram-support-555" and extra_session != default_session
        assert (container.data_dir / "telegram_state.json").exists()
        assert (container.data_dir / "telegram_state_support.json").exists()
        default_msgs = [m.content for m in container.memory.get_messages(default_session) if m.role == "user"]
        extra_msgs = [m.content for m in container.memory.get_messages(extra_session) if m.role == "user"]
        assert default_msgs == ["for default"] and extra_msgs == ["for support"]
        # group mentions are per-bot username: @extra_bot works on support, ignored on default
        fake.push(TOKEN_B, msg(4, user_id=222, chat_id=-100300, chat_type="supergroup",
                               text="@extra_bot extra group question", message_thread_id=9))
        await wait_until(lambda: any(s.get("message_thread_id") == 9 for s in fake.sent_for(TOKEN_B)))
        assert fake.sent_for(TOKEN_B)[-1]["text"].startswith("answer")
        before_default = len(fake.sent_for(TOKEN_A))
        fake.push(TOKEN_A, msg(5, user_id=111, chat_id=-100200, chat_type="supergroup",
                               text="@extra_bot not for default bot"))
        await asyncio.sleep(0.15)
        assert len(fake.sent_for(TOKEN_A)) == before_default
        # test endpoint per bot uses saved token and reports identity without leaking token
        tested = await adapter.test_bot("support")
        assert tested["ok"] is True and tested["bot_username"] == "extra_bot" and TOKEN_B not in json.dumps(tested)
        # update extra allowlist restarts only that bot and preserves token
        updated = await adapter.update_bot("support", {"allowed_users": [222, 333], "token": ""})
        assert updated["allowed_users"] == [222, 333] and updated["token_set"] is True
        assert adapter.store.get_bot("support")["token"] == TOKEN_B
        # disabling extra removes its session sender but default stays running
        disabled = await adapter.update_bot("support", {"enabled": False})
        assert disabled["enabled"] is False and disabled["running"] is False
        assert adapter.running is True
        # delete extra clears state and list
        deleted = await adapter.delete_bot("support")
        assert deleted["deleted"] is True and "support" not in [b["id"] for b in adapter.list_bots()]
        # missing bot errors are safe
        with pytest.raises(Exception) as exc:
            await adapter.update_bot("ghost", {"name": "x"})
        assert "ghost" in str(exc.value) and TOKEN_B not in str(exc.value)
    finally:
        await adapter.stop()
    assert adapter.running is False and not adapter._extra_tasks


@pytest.mark.asyncio
async def test_adapter_extra_bot_failure_is_isolated_and_sanitized(container):
    fake = FakeBotApi()
    fake.fail_tokens[TOKEN_B] = 401
    adapter = TelegramAdapter(container, data_dir=container.data_dir, client_factory=fake.factory)
    try:
        status = await adapter.update_config({"token": TOKEN_A, "enabled": False})
        assert status["token_set"] is True
        extra = await adapter.create_bot({"id": "bad", "token": TOKEN_B, "enabled": True})
        assert extra["id"] == "bad"
        for _ in range(80):
            bot = adapter.bot_status("bad")
            if bot and not bot["running"] and bot.get("last_error"):
                break
            await asyncio.sleep(0.02)
        bot = adapter.bot_status("bad")
        assert bot["running"] is False and bot["last_error"] and TOKEN_B not in bot["last_error"]
        # default legacy config is unaffected
        assert adapter.bot_status("default")["token_set"] is True
        assert TOKEN_B not in json.dumps(adapter.list_bots(), ensure_ascii=False)
    finally:
        await adapter.stop()


def test_cli_telegram_bots_parser_and_help(capsys):
    from kai_api.cli import build_parser, main

    with pytest.raises(SystemExit) as exc:
        main(["telegram", "bots", "--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "bots" in out.lower() and "list" in out and "add" in out
    parser = build_parser()
    ns = parser.parse_args(["--data-dir", "d", "telegram", "bots", "add", "support",
                            "--name", "Support", "--token", TOKEN_B, "--allowed-user", "222",
                            "--bot-profile", "default", "--json"])
    assert ns.func.__name__ == "cmd_telegram_bots" and ns.telegram_bots_action == "add"
    assert ns.bot_id == "support" and ns.token == TOKEN_B and ns.bot_profile_id == "default"
    ns2 = parser.parse_args(["telegram", "bots", "update", "support", "--disable"])
    assert ns2.func.__name__ == "cmd_telegram_bots" and ns2.enabled is False
    ns3 = parser.parse_args(["telegram", "bots", "list", "--json"])
    assert ns3.telegram_bots_json is True
    # legacy telegram command still parses
    ns4 = parser.parse_args(["telegram", "--once", "--allow-user", "123"])
    assert ns4.func.__name__ == "cmd_telegram" and ns4.once is True
