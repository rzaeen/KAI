"""Batch B REST integration: channels, media config, settings, NL schedule, TUI steer."""
from __future__ import annotations

import base64, hashlib, hmac, json, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx, pytest
from fastapi.testclient import TestClient

from kai_api.container import AppContainer
from kai_api.tui_core import TuiController
from kai_channels import DiscordAdapter
from kai_core.types import ModelResponse, TextDelta
from kai_gateway import create_app
from tests.conftest import ScriptedProvider
from tests.unit.test_batch_b_core import _client_factory


def test_channels_rest_contract_masks_secrets_and_lists(container):
    def handler(req: httpx.Request):
        if req.url.path.endswith("/users/@me"):
            return httpx.Response(200, json={"id": "42", "username": "kai_bot"})
        if req.method == "POST" and req.url.path.endswith("/messages"):
            return httpx.Response(200, json={"id": "m1"})
        return httpx.Response(404, json={"message": "nope"})
    container.channels.set_http_client_factory(_client_factory(handler))
    with TestClient(create_app(container)) as client:
        r = client.put("/api/channels/discord", json={
            "bot_token": "discord-api-secret-9876", "allowed_channels": ["123456789012345678"], "enabled": False,
        })
        assert r.status_code == 200
        ch = r.json()["channel"]
        assert ch["id"] == "discord" and ch["configured"] is True and ch["secrets"]["bot_token"]["last4"] == "9876"
        assert "discord-api-secret" not in r.text
        got = client.get("/api/channels/discord")
        assert got.status_code == 200 and "discord-api-secret" not in got.text
        listing = client.get("/api/channels").json()["channels"]
        assert any(c["id"] == "discord" and "secrets" in c for c in listing)
        test = client.post("/api/channels/discord/test", json={}).json()
        assert test["ok"] is True and test["id"] == "discord" and test["details"]["bot_username"] == "kai_bot"
        sent = client.post("/api/channels/discord/send", json={"to": "123456789012345678", "text": "hello"})
        assert sent.status_code == 200 and sent.json()["ok"] is True
        # invalid config rejected without overwriting secret
        bad = client.put("/api/channels/discord", json={"allowed_channels": ["bad id!"]})
        assert bad.status_code == 400
        assert client.put("/api/channels/discord", json={"bot_token": 123}).status_code == 400
        assert "discord-api-secret" not in client.get("/api/channels/discord").text
        # existing connections alias still lists all channels
        conns = client.get("/api/connections").json()["connections"]
        ids = [c["id"] for c in conns]
        assert {"telegram", "discord", "slack", "whatsapp", "signal", "email", "homeassistant"} <= set(ids)
        d = client.delete("/api/channels/discord")
        assert d.status_code == 200 and d.json()["deleted"] is True and d.json()["channel"]["configured"] is False
        assert client.put("/api/channels/nope", json={}).status_code == 404
        assert client.put("/api/channels/sms", json={}).status_code == 400  # unavailable placeholder


def test_channel_webhooks_slack_whatsapp_homeassistant(container):
    with TestClient(create_app(container)) as client:
        # Slack: url verification requires valid signature
        s = client.put("/api/channels/slack", json={
            "bot_token": "xoxb-api-secret-1234", "signing_secret": "slack-sign-secret-12",
            "allowed_channels": ["C1"], "enabled": False,
        })
        assert s.status_code == 200 and "slack-sign-secret" not in s.text
        body = json.dumps({"type": "url_verification", "challenge": "abc"}).encode()
        ts = str(int(time.time()))
        sig = "v0=" + hmac.new(b"slack-sign-secret-12", f"v0:{ts}:".encode() + body, hashlib.sha256).hexdigest()
        r = client.post("/api/channels/slack/webhook", content=body,
                        headers={"X-Slack-Request-Timestamp": ts, "X-Slack-Signature": sig,
                                 "Content-Type": "application/json"})
        assert r.status_code == 200 and r.json()["challenge"] == "abc"
        bad = client.post("/api/channels/slack/webhook", content=body,
                          headers={"X-Slack-Request-Timestamp": ts, "X-Slack-Signature": "v0=bad"})
        assert bad.status_code == 401
        # WhatsApp verify + bad signature
        w = client.put("/api/channels/whatsapp", json={
            "access_token": "wa-api-secret-1234", "verify_token": "wa-verify-12",
            "app_secret": "wa-app-secret-12", "phone_number_id": "123456", "allowed_numbers": ["+15551234567"],
        })
        assert w.status_code == 200 and "wa-api-secret" not in w.text
        v = client.get("/api/channels/whatsapp/webhook", params={"hub.mode": "subscribe",
                                                                 "hub.verify_token": "wa-verify-12",
                                                                 "hub.challenge": "ch123"})
        assert v.status_code == 200 and v.text == "ch123"
        assert client.get("/api/channels/whatsapp/webhook", params={"hub.mode": "subscribe",
                                                                    "hub.verify_token": "bad", "hub.challenge": "x"}).status_code == 403
        wb = json.dumps({"entry": []}).encode()
        assert client.post("/api/channels/whatsapp/webhook", content=wb,
                           headers={"X-Hub-Signature-256": "sha256=bad"}).status_code == 401
        # Home Assistant webhook secret
        h = client.put("/api/channels/homeassistant", json={
            "base_url": "http://127.0.0.1:9", "token": "ha-api-secret-1234",
            "webhook_secret": "ha-webhook-12", "allowed_entities": ["sensor.kai"],
        })
        assert h.status_code == 200 and "ha-api-secret" not in h.text
        assert client.post("/api/channels/homeassistant/webhook", json={"message": "x", "sender": "sensor.kai"}).status_code == 401
        okh = client.post("/api/channels/homeassistant/webhook?secret=ha-webhook-12",
                          json={"message": "x", "sender": "unknown"})
        assert okh.status_code == 200 and okh.json()["ignored"] is True


def test_media_api_config_masking_and_clear_errors(container):
    with TestClient(create_app(container)) as client:
        cfg = client.get("/api/media/config").json()["media"]
        assert cfg["image"]["configured"] is False and cfg["image"]["api_key_set"] is False
        miss = client.post("/api/media/image", json={"prompt": "cat"}).json()
        assert miss["ok"] is False and "missing base_url" in miss["error"]
        r = client.put("/api/media/config", json={"media": {
            "image": {"base_url": "https://media.example.test", "api_key": "sk-media-api-secret-1234",
                      "model": "img-1", "mime": "image/png", "size": "256x256"},
        }})
        assert r.status_code == 200
        m = r.json()["media"]["image"]
        assert m["configured"] is True and m["api_key_set"] is True and m["api_key_last4"] == "1234"
        assert "sk-media-api-secret" not in r.text and "sk-media-api-secret" not in client.get("/api/media/config").text
        assert client.put("/api/media/config", json={"image": {"base_url": "ftp://bad"}}).status_code == 400
        # values survive in settings (still masked over API)
        assert container.settings["media_providers"]["image"]["api_key"] == "sk-media-api-secret-1234"
        assert "api_key" not in client.get("/api/settings").json()["settings"]["media_providers"]["image"] or \
            client.get("/api/settings").json()["settings"]["media_providers"]["image"]["api_key"] == "[REDACTED]"
        files = client.get("/api/media/files").json()["files"]
        assert isinstance(files, list)


def test_settings_batch_b_validation_and_scheduler_nl_api(container):
    with TestClient(create_app(container)) as client:
        st = client.get("/api/settings").json()["settings"]
        assert st["computer_use"]["enabled"] is False
        assert st["cloud_browser"]["enabled"] is False
        assert st["terminal_backend"] == "local"
        r = client.put("/api/settings", json={
            "computer_use": {"enabled": True, "max_width": 800, "max_height": 600, "max_actions": 2, "max_seconds": 10,
                             "blocked_keys": ["alt+f4"], "blocked_regions": [[0, 0, 10, 10]], "blocked_text": []},
            "cloud_browser": {"enabled": True, "provider": "browserless", "base_url": "https://browser.example.test",
                              "api_key": "cloud-browser-secret-1234"},
            "terminal_backend": "docker",
            "terminal_backends": {"docker": {"image": "python:3.12-slim", "network": "none", "memory": "256m", "cpus": "1.0"},
                                  "ssh": {"host": "example.test", "port": 22, "user": "kai", "remote_dir": "/work"},
                                  "commands": {"modal": ["modal", "run", "--", "{command}"]}},
        })
        assert r.status_code == 200
        s = r.json()["settings"]
        assert s["computer_use"]["enabled"] is True and s["computer_use"]["max_width"] == 800
        assert s["terminal_backend"] == "docker" and s["terminal_backends"]["docker"]["network"] == "none"
        assert s["cloud_browser"]["api_key"] == "[REDACTED]" and "cloud-browser-secret" not in r.text
        bad = client.put("/api/settings", json={"terminal_backends": {"docker": {"network": "host"}}})
        assert bad.status_code == 200 and bad.json()["settings"]["terminal_backends"]["docker"]["network"] == "none"
        assert client.put("/api/settings", json={"computer_use": {"enabled": "yes"}}).json()["settings"]["computer_use"]["enabled"] is True
        # back to local and clear computer use for later tests
        client.put("/api/settings", json={"terminal_backend": "local", "computer_use": {"enabled": False}})

        # natural language schedule: preview does not create task; confirm creates exactly one
        payload = {"name": "تقرير", "prompt": "أرسل ملخصاً", "schedule_type": "interval", "schedule_expr": "300",
                   "explanation": "كل خمس دقائق", "delivery_channel": "discord", "delivery_target": "123456789012345678"}
        container.router.register("fake", ScriptedProvider([ModelResponse(content=json.dumps(payload)),
                                                            ModelResponse(content="bad")]))
        container.router.set_active("fake", "fake-1")
        container.settings["active_provider"] = "fake"; container.settings["active_model"] = "fake-1"
        before = len(client.get("/api/tasks").json()["tasks"])
        prev = client.post("/api/schedule/preview", json={"text": "كل خمس دقائق أرسل ملخصاً"}).json()
        assert prev["ok"] is True and prev["preview_id"] and prev["task"]["schedule_expr"] == "300"
        assert len(client.get("/api/tasks").json()["tasks"]) == before
        conf = client.post("/api/schedule/confirm", json={"preview_id": prev["preview_id"]})
        assert conf.status_code == 200
        task = conf.json()["task"]
        assert task["delivery_channel"] == "discord" and task["delivery_target"] == "123456789012345678"
        assert len(client.get("/api/tasks").json()["tasks"]) == before + 1
        assert client.post("/api/schedule/confirm", json={"preview_id": prev["preview_id"]}).status_code == 400
        assert client.post("/api/schedule/preview", json={"text": "x"}).status_code == 400
        deliveries = client.get(f"/api/tasks/{task['id']}/deliveries")
        assert deliveries.status_code == 200 and deliveries.json()["deliveries"] == []


@pytest.mark.asyncio
async def test_tui_steer_injects_into_active_run(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        class Slow(ScriptedProvider):
            async def stream(self, messages, **kwargs):
                self.calls.append({"messages": list(messages), **kwargs})
                if len(self.calls) == 1:
                    await asyncio.sleep(0.15)
                    yield TextDelta(text="جزئي")
                    yield __import__("kai_core").types.ResponseDone(message=ModelResponse(content="جزئي"))
                else:
                    await asyncio.sleep(0.02)
                    yield TextDelta(text="نهائي")
                    yield __import__("kai_core").types.ResponseDone(message=ModelResponse(content="نهائي"))
        import asyncio
        prov = Slow()
        c.router.register("fake", prov); c.router.set_active("fake", "fake-1")
        c.settings["active_provider"] = "fake"; c.settings["active_model"] = "fake-1"
        controller = TuiController(c, session_id="tui-steer-sess")
        task = asyncio.create_task(controller.run_message("ابدأ"))
        deadline = asyncio.get_running_loop().time() + 2.0
        while asyncio.get_running_loop().time() < deadline and not controller.running:
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.03)
        msg = await controller.handle_command("/steer ركز على الاختبارات")
        assert "حقن" in msg
        await asyncio.wait_for(task, timeout=3)
        assert any("ركز على الاختبارات" in (m.content or "") for call in prov.calls[1:] for m in call["messages"])
    finally:
        for obj in (c.plans, c.bots, c.memory, c.scheduler_store):
            try: obj.close()
            except Exception: pass
