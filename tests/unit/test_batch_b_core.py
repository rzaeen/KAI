"""Batch B unit tests: channels, media, computer use, terminal backends, scheduler, steer, RPC tool."""
from __future__ import annotations

import asyncio, base64, json, os, sys, time
from pathlib import Path
from types import SimpleNamespace

import httpx, pytest

from kai_api.container import AppContainer
from kai_channels import (ChannelConfigError, ChannelManager, DiscordAdapter, EmailAdapter,
                          HomeAssistantAdapter, SecureConfigStore, SignalAdapter, SlackAdapter, WhatsAppAdapter)
from kai_core import AgentLoop, ContextManager, ModelRouter, PermissionEngine, Tool, ToolContext, ToolResult
from kai_tools import ToolRegistry
from kai_core.types import ModelResponse, ResponseDone, TextDelta, ToolCall, Usage
from kai_scheduler.nl_schedule import parse_natural_schedule
from kai_scheduler.scheduler import Scheduler
from kai_scheduler.store import SchedulerStore
from kai_scheduler.webhooks import generate_webhook_token, hash_webhook_token
from kai_tools import ComputerUseTool, RpcTool, TerminalTool, TextToSpeechTool, TranscribeAudioTool, GenerateImageTool, create_default_registry
from kai_tools.builtin.terminal import TerminalTool as _TT  # noqa: F401
from kai_tools.computer_use import ComputerBackendError, WindowsBackend
from kai_tools import terminal_backends
from tests.conftest import ScriptedProvider


def _close(c):
    for obj in (c.plans, c.bots, c.memory, c.scheduler_store):
        try: obj.close()
        except Exception: pass
    if getattr(c, "_approval_leases", None) is not None:
        try: c._approval_leases.close()
        except Exception: pass


def _client_factory(handler):
    def factory(timeout=15):
        return httpx.AsyncClient(transport=httpx.MockTransport(handler), timeout=timeout)
    return factory


def test_secure_channel_config_masks_secrets_and_encrypts(tmp_path, monkeypatch):
    store = SecureConfigStore(tmp_path, "discord", DiscordAdapter.defaults,
                              secret_fields=DiscordAdapter.secret_fields,
                              field_specs=DiscordAdapter.field_specs)
    cfg, errors = store.update({"bot_token": "discord-secret-token-1234", "allowed_channels": ["123456789012345678"], "enabled": False})
    assert errors == [] and cfg["bot_token"] == "discord-secret-token-1234"
    pub = store.public(cfg)
    assert "bot_token" not in pub and pub["secrets"]["bot_token"] == {"set": True, "last4": "1234"}
    assert "discord-secret" not in json.dumps(pub)
    # empty secret keeps previous
    cfg, _ = store.update({"bot_token": ""})
    assert cfg["bot_token"] == "discord-secret-token-1234"
    for bad in ({"bot_token": 123}, {"allowed_channels": ["not-an-id"]}, {"rate_limit": 0}, {"enabled": "yes"}, {"api_base": "ftp://x"}):
        with pytest.raises(ChannelConfigError):
            store.update(bad)
    assert store.path.exists()
    # optional encryption at rest with KAI_CHANNEL_KEY
    monkeypatch.setenv("KAI_CHANNEL_KEY", "unit-test-channel-key")
    store.update({"bot_token": "encrypted-secret-token-9999"})
    raw = store.path.read_bytes()
    assert b"encrypted-secret" not in raw and b"_enc" in raw
    cfg2, errs2 = store.load()
    assert errs2 == [] and cfg2["bot_token"] == "encrypted-secret-token-9999"
    monkeypatch.delenv("KAI_CHANNEL_KEY")
    cfg3, errs3 = SecureConfigStore(tmp_path, "discord", DiscordAdapter.defaults, secret_fields=DiscordAdapter.secret_fields,
                                    field_specs=DiscordAdapter.field_specs).load()
    assert errs3 and cfg3["bot_token"] == ""


@pytest.mark.asyncio
async def test_discord_adapter_test_send_poll_and_safety(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        prov = ScriptedProvider([ModelResponse(content="رد ديسكورد")])
        c.router.register("fake", prov); c.router.set_active("fake", "fake-1")
        c.settings["active_provider"] = "fake"; c.settings["active_model"] = "fake-1"
        requests = []
        def handler(req: httpx.Request):
            requests.append((req.method, str(req.url), req.headers.get("authorization"), req.content))
            if req.url.path.endswith("/users/@me"):
                return httpx.Response(200, json={"id": "42", "username": "kai_bot"})
            if req.method == "POST" and "/messages" in req.url.path:
                if req.headers.get("authorization") != "Bot discord-secret-token-1234":
                    return httpx.Response(401, json={"message": "bad auth"})
                return httpx.Response(200, json={"id": "555"})
            if req.method == "GET" and "/channels/123456789012345678/messages" in str(req.url):
                return httpx.Response(200, json=[
                    {"id": "10", "content": "مرحبا", "author": {"id": "777", "bot": False, "username": "u"}},
                ])
            return httpx.Response(404, json={"message": "not found"})
        ad = DiscordAdapter(c, c.data_dir, client_factory=_client_factory(handler))
        await ad.update_config({"bot_token": "discord-secret-token-1234",
                                "allowed_channels": ["123456789012345678"], "allowed_users": ["777"],
                                "enabled": False, "poll_interval": 30})
        st = ad.status()
        assert st["configured"] is True and st["secrets"]["bot_token"]["last4"] == "1234"
        assert "discord-secret" not in json.dumps(st)
        res = await ad.test()
        assert res["ok"] is True and res["details"]["bot_username"] == "kai_bot"
        sent = await ad.send("123456789012345678", "hello")
        assert sent["ok"] is True and sent["message_id"] == "555"
        # webhook/incoming poll routes to KAI and replies once
        await ad.update_config({"enabled": True})
        n = await ad.poll_once()
        assert n == 1
        assert any("رد ديسكورد" in json.loads(r[3] or b"{}").get("content", "") for r in requests if r[0] == "POST")
        await ad.poll_once()
        assert len([r for r in requests if r[0] == "POST"]) == 2  # send + reply, no duplicate
        # unauthorized user ignored and pending recorded (no provider call)
        ad._state["last_ids"] = {}
        ad._seen.clear()
        ad._allowed_sender = lambda cfg, u, ch: False  # force unauthorized path
        await ad.poll_once()
        assert ad.status()["pending_requests"]
        await ad.stop()
        # failed test hides token
        bad = DiscordAdapter(c, c.data_dir, client_factory=_client_factory(lambda req: httpx.Response(401, json={"message": "bad discord-secret-token-1234"})))
        await bad.update_config({"bot_token": "discord-secret-token-1234"})
        tr = await bad.test()
        assert tr["ok"] is False and "discord-secret" not in json.dumps(tr)
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_slack_whatsapp_homeassistant_adapters(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        prov = ScriptedProvider([ModelResponse(content="رد 1"), ModelResponse(content="رد 2"), ModelResponse(content="رد 3")])
        c.router.register("fake", prov); c.router.set_active("fake", "fake-1")
        c.settings["active_provider"] = "fake"; c.settings["active_model"] = "fake-1"
        sent = []
        def handler(req: httpx.Request):
            if req.url.path.endswith("/auth.test"):
                return httpx.Response(200, json={"ok": True, "user": "kai", "team": "T", "user_id": "U1"})
            if req.url.path.endswith("/chat.postMessage"):
                sent.append(json.loads(req.content)); return httpx.Response(200, json={"ok": True, "ts": "1.2"})
            if req.method == "GET" and req.url.path.endswith("/123456"):
                return httpx.Response(200, json={"id": "123456", "display_phone_number": "+1555"})
            if "/api/" in req.url.path and req.method == "GET" and req.url.path.endswith("/api/"):
                return httpx.Response(200, json={"message": "API running."})
            if "/api/services/" in req.url.path:
                sent.append(json.loads(req.content)); return httpx.Response(200, json=[])
            if req.url.path.endswith("/messages"):
                return httpx.Response(200, json={"messages": [{"id": "m1"}]})
            return httpx.Response(404, json={})
        fac = _client_factory(handler)
        slack = SlackAdapter(c, c.data_dir, client_factory=fac)
        await slack.update_config({"bot_token": "xoxb-secret-123456", "signing_secret": "signing-secret-1234",
                                   "allowed_channels": ["C1"], "enabled": True})
        assert (await slack.test())["ok"] is True
        assert (await slack.send("C1", "hi"))["ok"] is True and sent[-1]["channel"] == "C1"
        body = json.dumps({"type": "event_callback", "event": {"type": "message", "text": "مرحبا", "channel": "C1", "user": "U9", "ts": "123.4"}}).encode()
        ts = str(int(time.time()))
        import hashlib, hmac
        sig = "v0=" + hmac.new(b"signing-secret-1234", f"v0:{ts}:".encode() + body, hashlib.sha256).hexdigest()
        assert (await slack.handle_webhook({"X-Slack-Request-Timestamp": ts, "X-Slack-Signature": sig}, body))["replied"] is True
        with pytest.raises(Exception):
            await slack.handle_webhook({"X-Slack-Request-Timestamp": ts, "X-Slack-Signature": "v0=bad"}, body)
        chal = json.dumps({"type": "url_verification", "challenge": "abc"}).encode()
        sig2 = "v0=" + hmac.new(b"signing-secret-1234", f"v0:{ts}:".encode() + chal, hashlib.sha256).hexdigest()
        assert (await slack.handle_webhook({"X-Slack-Request-Timestamp": ts, "X-Slack-Signature": sig2}, chal))["challenge"] == "abc"
        # status hides both secrets
        assert "signing-secret-1234" not in json.dumps(slack.status()) and "xoxb" not in json.dumps(slack.status())

        wa = WhatsAppAdapter(c, c.data_dir, client_factory=fac)
        await wa.update_config({"access_token": "wa-secret-token-1234", "verify_token": "verify-secret-1",
                                "app_secret": "app-secret-1234", "phone_number_id": "123456", "allowed_numbers": ["+15551234567"], "enabled": True})
        ok, challenge = wa.verify_webhook_query({"hub.mode": "subscribe", "hub.verify_token": "verify-secret-1", "hub.challenge": "ch"})
        assert ok and challenge == "ch"
        assert wa.verify_webhook_query({"hub.mode": "subscribe", "hub.verify_token": "bad", "hub.challenge": "ch"})[0] is False
        assert (await wa.test())["ok"] is True
        assert (await wa.send("+15551234567", "hi"))["ok"] is True
        payload = {"entry": [{"changes": [{"value": {"messages": [{"id": "w1", "from": "+15551234567", "type": "text", "text": {"body": "مرحبا"}}]}}]}]}
        wbody = json.dumps(payload).encode()
        import hmac, hashlib
        wsig = "sha256=" + hmac.new(b"app-secret-1234", wbody, hashlib.sha256).hexdigest()
        resp = await wa.handle_webhook({"X-Hub-Signature-256": wsig}, wbody)
        assert resp["handled"] == 1
        with pytest.raises(Exception):
            await wa.handle_webhook({"X-Hub-Signature-256": "sha256=bad"}, wbody)
        assert "wa-secret-token" not in json.dumps(wa.status())

        ha = HomeAssistantAdapter(c, c.data_dir, client_factory=fac)
        await ha.update_config({"base_url": "http://127.0.0.1:9", "token": "ha-secret-token-1234",
                                "webhook_secret": "webhook-secret-12", "allowed_entities": ["sensor.kai"], "enabled": True})
        assert (await ha.test())["ok"] is True
        assert (await ha.send("*", "hello"))["ok"] is True
        wh = await ha.handle_webhook({"message": "مرحبا", "sender": "sensor.kai"}, secret="webhook-secret-12")
        assert wh["reply"] == "رد 3"
        with pytest.raises(Exception):
            await ha.handle_webhook({"message": "x", "sender": "sensor.kai"}, secret="wrong")
        assert "ha-secret-token" not in json.dumps(ha.status())
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_signal_email_adapter_logic_and_validation(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        prov = ScriptedProvider([ModelResponse(content="رد إشارة"), ModelResponse(content="رد بريد")])
        c.router.register("fake", prov); c.router.set_active("fake", "fake-1")
        c.settings["active_provider"] = "fake"; c.settings["active_model"] = "fake-1"
        sig = SignalAdapter(c, c.data_dir)
        await sig.update_config({"signal_cli_path": "signal-cli", "account_number": "+15550001111", "allowed_numbers": ["+15550002222"], "enabled": True})
        calls = []
        async def fake_rpc(method, params=None, cfg=None):
            calls.append((method, params or {}))
            if method == "version": return "signal-cli 0.13"
            if method == "send": return {"timestamp": 1}
            if method == "receive": return [{"envelope": {"source": "+15550002222", "timestamp": 9, "dataMessage": {"message": "مرحبا"}}}]
            return None
        sig._rpc = fake_rpc
        assert (await sig.test())["ok"] is True
        assert (await sig.send("+15550002222", "hi"))["ok"] is True
        assert await sig.poll_once() == 1 and any(m == "send" for m, _ in calls)
        assert "15550001111" not in json.dumps(sig.status())
        with pytest.raises(ChannelConfigError):
            await sig.send("--bad", "x")
        with pytest.raises(ChannelConfigError):
            await sig.update_config({"signal_cli_path": "bad\npath"})

        em = EmailAdapter(c, c.data_dir)
        await em.update_config({"smtp_host": "smtp.example.test", "smtp_port": 587, "smtp_username": "u@example.test",
                                "smtp_password": "smtp-secret-1234", "from_address": "u@example.test",
                                "imap_host": "imap.example.test", "imap_username": "u@example.test",
                                "imap_password": "imap-secret-1234", "allowed_senders": ["friend@example.test"], "enabled": True})
        sent_msgs = []
        class FakeSMTP:
            def ehlo(self): pass
            def starttls(self, context=None): pass
            def login(self, u, p): assert p == "smtp-secret-1234"
            def send_message(self, m): sent_msgs.append(m)
            def noop(self): pass
            def quit(self): pass
        em._smtp_connect = lambda cfg: FakeSMTP()
        class FakeIMAP:
            def select(self, *a, **k): return "OK", [b"1"]
            def logout(self): pass
        em._imap_connect = lambda cfg: FakeIMAP()
        assert (await em.test())["ok"] is True
        res = await em.send("friend@example.test", "مرحبا")
        assert res["ok"] is True and sent_msgs and "smtp-secret" not in json.dumps(em.status())
        em._fetch_sync = lambda cfg: [{"sender": "friend@example.test", "subject": "hi", "body": "مرحبا", "key": "<m1>"}]
        assert await em.poll_once() == 1
        with pytest.raises(ChannelConfigError):
            await em.send("not-an-email", "x")
        # no-IMAP-host test still SMTP; missing config error
        empty = EmailAdapter(c, tmp_path / "empty")
        assert (await empty.test())["ok"] is False
    finally:
        _close(c)


def test_media_tools_success_errors_and_limits(tmp_path, monkeypatch):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import threading
    seen = {}
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            ln = int(self.headers.get("content-length") or 0)
            raw = self.rfile.read(ln)
            seen[self.path] = (self.headers.get("authorization"), raw)
            if self.path.endswith("/images/generations"):
                body = json.dumps({"data": [{"b64_json": base64.b64encode(b"PNGDATA").decode()}]}).encode()
                self.send_response(200); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(body))); self.end_headers(); self.wfile.write(body)
            elif self.path.endswith("/audio/speech"):
                self.send_response(200); self.send_header("content-type", "audio/mpeg"); self.send_header("content-length", "5"); self.end_headers(); self.wfile.write(b"MP3AA")
            elif self.path.endswith("/audio/transcriptions"):
                body = json.dumps({"text": "مرحبا صوت"}).encode()
                self.send_response(200); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(body))); self.end_headers(); self.wfile.write(body)
            else:
                self.send_response(404); self.end_headers()
        def log_message(self, *a): pass
    srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{srv.server_port}"
        settings = {"media_providers": {"image": {"base_url": base, "api_key": "sk-media-secret-1234", "model": "img-1", "mime": "image/png", "size": "64x64", "timeout": 5},
                                        "tts": {"base_url": base, "api_key": "sk-media-secret-1234", "model": "tts-1", "mime": "audio/mpeg", "voice": "alloy", "timeout": 5},
                                        "stt": {"base_url": base, "api_key": "sk-media-secret-1234", "model": "whisper-1", "mime": "", "timeout": 5}}}
        get = lambda: settings
        ws = tmp_path / "ws"; ws.mkdir(); (ws / "note.mp3").write_bytes(b"ID3FAKE")
        ctx = ToolContext(workspace=str(ws))
        async def run():
            img = await GenerateImageTool(get, tmp_path).execute({"prompt": "cat"}, ctx)
            assert img.ok and Path(img.metadata["path"]).is_file() and img.metadata["relative_path"].startswith("media/")
            assert "image" not in img.metadata and "sk-media-secret" not in json.dumps(img.metadata)
            tts = await TextToSpeechTool(get, tmp_path).execute({"text": "hello"}, ctx)
            assert tts.ok and Path(tts.metadata["path"]).read_bytes() == b"MP3AA"
            stt = await TranscribeAudioTool(get, tmp_path).execute({"path": "note.mp3"}, ctx)
            assert stt.ok and stt.output == "مرحبا صوت"
            outside = tmp_path / "outside.mp3"; outside.write_bytes(b"x")
            badp = await TranscribeAudioTool(get, tmp_path).execute({"path": str(outside)}, ctx)
            assert not badp.ok and "outside" in badp.error
            bad = await GenerateImageTool(lambda: {"media_providers": {"image": {"base_url": "", "api_key": ""}}}, tmp_path).execute({"prompt": "x"}, ctx)
            assert not bad.ok and "missing base_url" in bad.error
            badkey = await GenerateImageTool(lambda: {"media_providers": {"image": {"base_url": base, "api_key": ""}}}, tmp_path).execute({"prompt": "x"}, ctx)
            assert not badkey.ok and "missing api_key" in badkey.error
        asyncio.run(run())
        assert seen["/images/generations"][0] == "Bearer sk-media-secret-1234"
    finally:
        srv.shutdown(); srv.server_close()


@pytest.mark.asyncio
async def test_computer_use_limits_blocklists_and_backend(tmp_path):
    class Fake:
        def __init__(self): self.calls = []
        def screenshot(self): self.calls.append(("shot",)); return b"PNG", 100, 80
        def click(self, x, y, b): self.calls.append(("click", x, y, b))
        def type_text(self, t): self.calls.append(("type", t))
        def key(self, k): self.calls.append(("key", k))
    fake = Fake()
    cfg = {"computer_use": {"enabled": False}}
    tool = ComputerUseTool(lambda: cfg, tmp_path, backend=fake)
    assert tool.permission == "dangerous"
    r = await tool.execute({"action": "screenshot"}, ToolContext(workspace=str(tmp_path)))
    assert not r.ok and "disabled" in r.error
    cfg["computer_use"] = {"enabled": True, "max_width": 200, "max_height": 150, "max_actions": 2, "max_seconds": 5,
                           "blocked_keys": ["alt+f4"], "blocked_regions": [[10, 10, 20, 20]], "blocked_text": ["secret"], "save_screenshots": True}
    ok = await tool.execute({"actions": [{"action": "screenshot"}, {"action": "click", "x": 5, "y": 5}]}, ToolContext(workspace=str(tmp_path)))
    assert ok.ok and Path(ok.metadata["actions"][0]["path"]).is_file()
    too_many = await tool.execute({"actions": [{"action": "click", "x": 1, "y": 1}] * 3}, ToolContext(workspace=str(tmp_path)))
    assert not too_many.ok and "max_actions" in too_many.error
    blocked = await tool.execute({"action": "click", "x": 15, "y": 15}, ToolContext(workspace=str(tmp_path)))
    assert not blocked.ok and "blocked region" in blocked.error
    key = await tool.execute({"action": "key", "key": "alt+f4"}, ToolContext(workspace=str(tmp_path)))
    assert not key.ok and "blocked" in key.error
    oob = await tool.execute({"action": "click", "x": 500, "y": 5}, ToolContext(workspace=str(tmp_path)))
    assert not oob.ok
    # missing desktop backend clear error
    bad = ComputerUseTool(lambda: cfg, tmp_path, backend=None)
    bad._backend_obj = lambda cfg: (_ for _ in ()).throw(ComputerBackendError("desktop screenshot unavailable"))
    res = await bad.execute({"action": "screenshot"}, ToolContext(workspace=str(tmp_path)))
    assert not res.ok and "unavailable" in res.error


@pytest.mark.asyncio
async def test_terminal_backends_local_docker_ssh_commands_and_validation(tmp_path, monkeypatch):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        calls = []
        async def fake_run_process(cmd, **kw):
            calls.append((cmd, kw))
            return ToolResult(ok=True, output="ok", metadata={"returncode": 0})
        monkeypatch.setattr(terminal_backends, "run_process", fake_run_process)
        settings = {"terminal_backend": "docker", "terminal_backends": {"docker": {"image": "python:3.12-slim", "network": "none", "memory": "256m", "cpus": "1.0"}}}
        tool = TerminalTool(lambda: settings)
        ctx = ToolContext(workspace=str(c.workspace))
        r = await tool.execute({"command": "echo hi"}, ctx)
        assert r.ok and calls[-1][1]["shell"] is False
        argv = calls[-1][0]
        assert argv[0] == "docker" and "--network" in argv and argv[argv.index("--network") + 1] == "none"
        assert "python:3.12-slim" in argv and argv[-3:] == ["sh", "-lc", "echo hi"]
        # unsafe docker config rejected
        settings["terminal_backends"]["docker"]["network"] = "host"
        bad = await tool.execute({"command": "echo hi"}, ctx)
        assert not bad.ok and "network" in bad.error
        settings["terminal_backends"]["docker"]["network"] = "none"
        settings["terminal_backend"] = "ssh"
        settings["terminal_backends"]["ssh"] = {"host": "example.test", "user": "kai", "port": 22}
        r2 = await tool.execute({"command": "echo hi"}, ctx)
        assert r2.ok and calls[-1][0][0] == "ssh" and "StrictHostKeyChecking=yes" in calls[-1][0]
        settings["terminal_backends"]["ssh"]["host"] = "-oProxyCommand=evil"
        assert not (await tool.execute({"command": "echo hi"}, ctx)).ok
        settings["terminal_backend"] = "modal"
        settings["terminal_backends"]["commands"] = {"modal": ["modal", "run", "--", "{command}"]}
        r3 = await tool.execute({"command": "echo hi"}, ctx)
        assert r3.ok and calls[-1][0] == ["modal", "run", "--", "echo hi"]
        settings["terminal_backends"]["commands"] = {}
        miss = await tool.execute({"command": "echo hi"}, ctx)
        assert not miss.ok and "not configured" in miss.error
        # settings validation accepts/rejects
        c.update_settings({"terminal_backend": "docker", "terminal_backends": settings["terminal_backends"]})
        assert c.settings["terminal_backend"] == "docker"
        c.update_settings({"terminal_backend": "magic"}); assert c.settings["terminal_backend"] == "docker"
        c.update_settings({"terminal_backend": "local"})
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_scheduler_delivery_ledger_missed_policy_and_natural_language(tmp_path):
    store = SchedulerStore(tmp_path / "sched.db")
    try:
        task = store.create_task("deliver", "do it", "interval", "60", delivery_channel="discord",
                                 delivery_target="123456789012345678", missed_policy="skip", missed_grace_seconds=60)
        assert task.to_dict()["delivery_channel"] == "discord"
        rid = store.add_run(task.id, 1, 2, "success", "out")
        d1 = store.claim_delivery(rid, task.id, "discord", "123456789012345678")
        assert d1 is not None and store.claim_delivery(rid, task.id, "discord", "123456789012345678") is None
        store.finish_delivery(d1, True)
        led = store.list_deliveries(task_id=task.id)
        assert led[0]["status"] == "delivered"
        # missed policy skip: overdue task is recorded as missed, executor not called
        missed_task = store.create_task("miss", "do", "interval", "60", missed_policy="skip", missed_grace_seconds=10, now=1000)
        store._conn.execute("UPDATE tasks SET next_run_at=1000 WHERE id=?", (missed_task.id,)); store._conn.commit()
        executed = []; delivered = []
        async def ex(t): executed.append(t.id); return "ok"
        async def dl(t, rec): delivered.append(rec["id"]); return {"ok": True}
        sched = Scheduler(store, ex); sched.on_deliver = dl
        await sched.tick(now=2000)
        assert executed == []
        runs = store.list_runs(missed_task.id)
        assert runs and runs[0]["status"] == "missed"
        # normal due task runs and delivery ledger claims once
        due = store.create_task("due", "do", "interval", "60", delivery_channel="email", delivery_target="a@b.test", now=1000)
        store._conn.execute("UPDATE tasks SET next_run_at=1000 WHERE id=?", (due.id,)); store._conn.commit()
        await sched.tick(now=1001)
        assert due.id in executed and len(delivered) == 1
        assert store.list_deliveries(task_id=due.id)[0]["status"] == "delivered"
        # natural language preview validation via fake model
        router = ModelRouter()
        payload = {"name": "تقرير", "prompt": "أرسل التقرير", "schedule_type": "interval", "schedule_expr": "120", "explanation": "كل دقيقتين"}
        prov = ScriptedProvider([ModelResponse(content=json.dumps(payload)), ModelResponse(content="not json")])
        router.register("fake", prov); router.set_active("fake", "fake-1")
        parsed = await parse_natural_schedule("كل دقيقتين", router=router, now=1000)
        assert parsed["ok"] is True and parsed["task"]["schedule_expr"] == "120" and parsed["next_run_at"] > 1000
        bad = await parse_natural_schedule("x", router=router)
        assert bad["ok"] is False
    finally:
        store.close()


@pytest.mark.asyncio
async def test_agent_loop_mid_turn_steer_consumed_between_steps(tmp_path):
    router = ModelRouter()
    holder = {}
    class SteerProvider(ScriptedProvider):
        async def stream(self, messages, **kwargs):
            self.calls.append({"messages": list(messages), **kwargs})
            if len(self.calls) == 1:
                yield TextDelta(text="جزئي")
                holder["loop"].steer("ركّز على الاختبارات")
                yield ResponseDone(message=ModelResponse(content="جزئي"))
            else:
                yield TextDelta(text="نهائي مع التوجيه")
                yield ResponseDone(message=ModelResponse(content="نهائي مع التوجيه"))
    prov = SteerProvider()
    router.register("fake", prov); router.set_active("fake", "fake-1")
    loop = AgentLoop(router=router, tools=ToolRegistry(), memory=None, permissions=PermissionEngine(workspace="."),
                     context=ContextManager(max_context_tokens=4000), workspace=".", max_steps=4, max_seconds=30,
                     max_tool_calls=4, max_tokens=10000, temperature=0.1)
    holder["loop"] = loop
    events = [e async for e in loop.run("s-steer", "ابدأ", model_ref="fake:fake-1")]
    steers = [e for e in events if e["type"] == "steer"]
    assert steers and steers[0]["text"] == "ركّز على الاختبارات"
    assert any(e["type"] == "done" and e["content"] == "نهائي مع التوجيه" for e in events)
    assert any("ركّز على الاختبارات" in (m.content or "") for m in prov.calls[1]["messages"])


@pytest.mark.asyncio
async def test_rpc_tool_runs_scripts_and_rejects_traversal(tmp_path):
    scripts = tmp_path / "rpc_scripts"; scripts.mkdir()
    (scripts / "echo.py").write_text('TOOL_SPEC = {"name":"echo"}\ndef run(args):\n    return {"echo": args.get("x")}\n', encoding="utf-8")
    tool = RpcTool(lambda: {}, tmp_path)
    ctx = ToolContext(workspace=str(tmp_path))
    ok = await tool.execute({"script": "echo.py", "arguments": {"x": "مرحبا"}}, ctx)
    assert ok.ok and json.loads(ok.output) == {"echo": "مرحبا"}
    bad = await tool.execute({"script": "../evil.py"}, ctx)
    assert not bad.ok
    missing = await tool.execute({"script": "missing.py"}, ctx)
    assert not missing.ok and "not found" in missing.error
    reg = create_default_registry(settings_getter=lambda: {}, data_dir=tmp_path)
    assert {"generate_image", "text_to_speech", "transcribe_audio", "computer_use", "rpc_tool"} <= set(reg.names())
