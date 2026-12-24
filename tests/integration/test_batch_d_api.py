"""Wave D REST integration: receipts/retry, previews, media file serving + auth."""
from __future__ import annotations

import asyncio, json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kai_api.cli import main
from kai_core import Tool, ToolResult
from kai_core.errors import ProviderError
from kai_core.types import ModelResponse, ResponseDone, TextDelta, ToolCall
from kai_gateway import create_app
from tests.conftest import ScriptedProvider


class RawProv(ScriptedProvider):
    async def stream(self, messages, **kwargs):
        self.calls.append({"messages": list(messages), **kwargs})
        item = self.script.pop(0) if self.script else ModelResponse(content="(none)")
        if isinstance(item, BaseException):
            raise item
        for i in range(0, len(item.content or ""), 8):
            yield TextDelta(text=(item.content or "")[i:i + 8])
            await asyncio.sleep(0)
        yield ResponseDone(message=item)


def test_prompt_cache_and_browser_settings_api(container):
    with TestClient(create_app(container)) as client:
        st = client.get("/api/settings").json()["settings"]
        assert st["prompt_cache"] is True and st["browser_screenshots"] is True
        r = client.put("/api/settings", json={"prompt_cache": False, "browser_screenshots": False})
        assert r.status_code == 200
        s = r.json()["settings"]
        assert s["prompt_cache"] is False and s["browser_screenshots"] is False
        bad = client.put("/api/settings", json={"prompt_cache": "maybe"})
        assert bad.status_code in (200, 422)
        assert client.get("/api/settings").json()["settings"]["prompt_cache"] is False
        assert client.put("/api/settings", json={"prompt_cache": True}).json()["settings"]["prompt_cache"] is True


def test_receipts_retry_api_failure_success_fence_and_redaction(container):
    executed = []
    class EffectTool(Tool):
        name = "api_effect"
        description = "effect"
        permission = "write"
        async def execute(self, args, ctx):
            executed.append(args.get("token"))
            return ToolResult(ok=True, output="done")
    container.tools.register(EffectTool())
    container.settings["auto_approve"] = ["write"]
    secret = "sk-receipt-secret-abcdefghijklmnop"
    prov = RawProv([
        ModelResponse(tool_calls=[ToolCall(id="dup-api", name="api_effect", arguments={"token": secret})]),
        ProviderError(f"auth failure with {secret}", code="provider_auth_error"),
    ])
    container.router.register("fake", prov)
    container.router.set_active("fake", "fake-1")
    container.settings["active_provider"] = "fake"; container.settings["active_model"] = "fake-1"
    with TestClient(create_app(container)) as client:
        r = client.post("/api/chat", json={"session_id": "api-rec", "text": f"اعمل المهمة {secret}"})
        assert r.status_code == 200
        assert executed == [secret]
        receipts = client.get("/api/sessions/api-rec/receipts")
        assert receipts.status_code == 200
        rows = receipts.json()["receipts"]
        assert len(rows) == 1 and rows[0]["status"] == "failed" and rows[0]["attempt"] == 1
        assert secret not in receipts.text and "api_effect" in receipts.text
        assert rows[0]["effect_fence"]["dup-api"]["ok"] is True
        prov.script = [
            ModelResponse(tool_calls=[ToolCall(id="dup-api", name="api_effect", arguments={"token": secret})]),
            ModelResponse(content="نجحت إعادة المحاولة"),
        ]
        retry = client.post("/api/sessions/api-rec/retry", json={})
        assert retry.status_code == 200
        data = retry.json()
        assert data["content"] == "نجحت إعادة المحاولة" and data["attempt"] == 2
        assert executed == [secret]  # fenced: no duplicate side effect
        rows2 = client.get("/api/sessions/api-rec/receipts").json()["receipts"]
        assert len(rows2) == 2
        by_attempt = {x["attempt"]: x for x in rows2}
        assert by_attempt[1]["status"] == "failed" and by_attempt[2]["status"] == "succeeded"
        assert by_attempt[1]["submission_id"] == by_attempt[2]["submission_id"]
        # session detail includes receipts and previews keys
        detail = client.get("/api/sessions/api-rec").json()
        assert "receipts" in detail and "previews" in detail
        assert secret not in json.dumps(detail["receipts"]) and secret not in json.dumps(detail["previews"])
        # missing session / no prior prompt errors
        assert client.get("/api/sessions/no-such/receipts").status_code == 404
        assert client.post("/api/sessions/no-such/retry", json={}).status_code == 404
        container.memory.ensure_session("empty-rec")
        assert client.post("/api/sessions/empty-rec/retry", json={}).status_code == 400
    # CLI retry missing session fails safely
    rc = main(["--data-dir", str(container.data_dir), "--workspace", str(container.workspace),
               "retry", "--session", "no-such", "--json"])
    assert rc == 1


def test_previews_and_media_files_endpoints_auth_ordering_and_safety(container):
    container.memory.ensure_session("s-preview")
    media = container.data_dir / "media"; media.mkdir(parents=True, exist_ok=True)
    png = b"\x89PNG\r\n\x1a\n" + b"PREVIEWDATA"
    (media / "browser-1.png").write_bytes(png)
    (media / "browser-2.png").write_bytes(png + b"2")
    (media / "bad.exe").write_bytes(b"MZ")
    container.memory.add_session_preview("s-preview", "browser-1.png",
                                         url="https://user:pass@example.test/a?token=secret1#frag", title="First")
    container.memory.add_session_preview("s-preview", "browser-2.png",
                                         url="https://example.test/b?api_key=secret2", title="Second")
    with TestClient(create_app(container, token="gate-secret")) as client:
        # auth required
        assert client.get("/api/sessions/s-preview/previews").status_code == 401
        assert client.get("/api/media/files/browser-1.png").status_code == 401
        h = {"Authorization": "Bearer gate-secret"}
        r = client.get("/api/sessions/s-preview/previews", headers=h)
        assert r.status_code == 200
        previews = r.json()["previews"]
        assert [p["title"] for p in previews] == ["Second", "First"]  # newest first
        assert all(set(p) == {"id", "url", "title", "kind", "created_at", "filename"} for p in previews)
        assert all(p["kind"] == "screenshot" for p in previews)
        assert [p["filename"] for p in previews] == ["browser-2.png", "browser-1.png"]
        assert all(".." not in p["filename"] and "/" not in p["filename"] and "\\" not in p["filename"] for p in previews)
        assert all("token=" not in p["url"] and "api_key" not in p["url"] and "user:pass" not in p["url"] for p in previews)
        assert all(str(container.data_dir) not in json.dumps(p) for p in previews)
        # UI can load the image through the authenticated media file endpoint using filename
        linked = client.get(f"/api/media/files/{previews[0]['filename']}", headers=h)
        assert linked.status_code == 200 and linked.content == png + b"2"
        # media file served with bytes + content-type + nosniff
        img = client.get("/api/media/files/browser-1.png", headers=h)
        assert img.status_code == 200 and img.content == png and img.headers["content-type"].startswith("image/png")
        assert img.headers.get("x-content-type-options") == "nosniff"
        # traversal / invalid extension / missing rejected
        for bad in ("../kai.db", "..%2Fsecret.png", "sub/browser-1.png", "bad.exe", "nope.png"):
            rr = client.get(f"/api/media/files/{bad}", headers=h)
            assert rr.status_code in (400, 404), (bad, rr.status_code)
        # computer-style preview (empty url) allowed
        container.memory.add_session_preview("s-preview", "screen-1.png", url="", title="desktop")
        previews2 = client.get("/api/sessions/s-preview/previews", headers=h).json()["previews"]
        assert previews2[0]["title"] == "desktop" and previews2[0]["url"] == ""
        assert previews2[0]["filename"] == "screen-1.png"
        assert client.get("/api/sessions/nope/previews", headers=h).status_code == 404
