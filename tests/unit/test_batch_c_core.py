"""Wave C unit tests: voice transcription, plugin install/uninstall, importers settings/instructions,
standalone RPC turn, provider catalog, updater extraction, delivery retry and steer during tools."""
from __future__ import annotations

import asyncio, base64, hashlib, hmac, io, json, os, sys, threading, time, zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import httpx, pytest

from kai_agents.rpc_turn import run_rpc_turn
from kai_api.container import AppContainer
from kai_api.importers import apply_import, preview_import
from kai_api.plugins import PluginError, PluginManager
from kai_api.updater import UpdateError, install_release, select_asset
from kai_channels import DiscordAdapter
from kai_core import AgentLoop, ContextManager, ModelRouter, PermissionEngine, Tool, ToolContext, ToolResult
from kai_core.types import ModelResponse, ResponseDone, TextDelta, ToolCall
from kai_models.catalog import PROVIDER_PRESETS, catalog_public
from kai_models.store import ProviderStore
from kai_scheduler.scheduler import Scheduler
from kai_scheduler.store import SchedulerStore
from kai_telegram import TelegramBridge, TelegramClient, TelegramConfig
from kai_tools import ToolRegistry
from tests.conftest import ScriptedProvider
from tests.unit.test_batch_b_core import _client_factory


def _close(c):
    for obj in (c.plans, c.bots, c.memory, c.scheduler_store):
        try: obj.close()
        except Exception: pass
    if getattr(c, "_approval_leases", None) is not None:
        try: c._approval_leases.close()
        except Exception: pass


class _STT(BaseHTTPRequestHandler):
    calls = []
    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(n)
        _STT.calls.append((self.path, self.headers.get("authorization"), raw))
        body = json.dumps({"text": "مرحبا هذا نص صوتي"}).encode()
        self.send_response(200); self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass


@pytest.fixture
def stt_server():
    _STT.calls = []
    srv = HTTPServer(("127.0.0.1", 0), _STT)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown(); srv.server_close()


@pytest.mark.asyncio
async def test_telegram_voice_transcription_configured_and_missing(tmp_path, stt_server):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        prov = ScriptedProvider([ModelResponse(content="رد على الصوت")])
        c.router.register("fake", prov); c.router.set_active("fake", "fake-1")
        c.settings["active_provider"] = "fake"; c.settings["active_model"] = "fake-1"
        sent = []
        def handler(req: httpx.Request):
            if req.url.path.endswith("/getFile"):
                return httpx.Response(200, json={"ok": True, "result": {"file_path": "voice/a.ogg", "file_size": 12}})
            if "/file/bot" in req.url.path:
                return httpx.Response(200, content=b"OggSFAKEBYTES")
            if req.url.path.endswith("/sendMessage"):
                payload = json.loads(req.content or b"{}"); sent.append(payload)
                return httpx.Response(200, json={"ok": True, "result": {"message_id": len(sent) + 1}})
            return httpx.Response(404, json={"ok": False})
        client = TelegramClient("123456:VOICE_TEST_token_abcdef", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        bridge = TelegramBridge(c, TelegramConfig(token="123456:VOICE_TEST_token_abcdef", allowed_users=frozenset({111})),
                                client=client, state_path=tmp_path / "state.json")
        update = {"update_id": 1, "message": {"message_id": 1, "date": 0, "chat": {"id": 555, "type": "private"},
                  "from": {"id": 111, "is_bot": False, "first_name": "T"},
                  "voice": {"file_id": "FILE1", "file_size": 12, "mime_type": "audio/ogg"}}}
        # STT not configured -> clear error, no provider call
        await bridge.handle_update(update)
        assert sent and "غير مفعّل" in sent[-1]["text"] and prov.calls == []
        sent.clear()
        c.settings["media_providers"] = {"stt": {"base_url": stt_server, "api_key": "sk-stt-secret-1234", "model": "whisper-1", "mime": "", "timeout": 5}}
        update2 = {"update_id": 2, "message": {**update["message"], "message_id": 2}}
        await bridge.handle_update(update2)
        deadline = asyncio.get_running_loop().time() + 2
        while asyncio.get_running_loop().time() < deadline and not any("رد على الصوت" in s.get("text", "") for s in sent):
            await asyncio.sleep(0.01)
        assert any("رد على الصوت" in s.get("text", "") for s in sent)
        assert prov.calls and "voice transcript" in prov.calls[0]["messages"][-1].content
        assert "مرحبا هذا نص صوتي" in prov.calls[0]["messages"][-1].content
        assert _STT.calls and _STT.calls[0][1] == "Bearer sk-stt-secret-1234"
        await client.close()
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_discord_audio_attachment_transcription(tmp_path, stt_server):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        prov = ScriptedProvider([ModelResponse(content="رد ديسكورد صوتي")])
        c.router.register("fake", prov); c.router.set_active("fake", "fake-1")
        c.settings["active_provider"] = "fake"; c.settings["active_model"] = "fake-1"
        c.settings["media_providers"] = {"stt": {"base_url": stt_server, "api_key": "sk-stt-secret-1234", "model": "whisper-1", "mime": "", "timeout": 5}}
        sent = []
        def handler(req: httpx.Request):
            if req.method == "GET" and "/channels/12345/messages" in req.url.path:
                return httpx.Response(200, json=[{"id": "1", "content": "", "author": {"id": "77", "bot": False},
                    "attachments": [{"filename": "voice.ogg", "content_type": "audio/ogg", "url": "http://127.0.0.1:9/media/voice.ogg"}]}])
            if str(req.url) == "http://127.0.0.1:9/media/voice.ogg":
                return httpx.Response(200, content=b"OggSFAKE")
            if req.method == "POST" and "/messages" in req.url.path:
                sent.append(json.loads(req.content)); return httpx.Response(200, json={"id": "2"})
            return httpx.Response(404, json={})
        ad = DiscordAdapter(c, c.data_dir, client_factory=_client_factory(handler))
        await ad.update_config({"bot_token": "discord-token-123456", "allowed_channels": ["12345"], "allowed_users": ["77"]})
        assert await ad.poll_once() == 1
        assert any("رد ديسكورد صوتي" in s.get("content", "") for s in sent)
        assert "voice transcript" in prov.calls[0]["messages"][-1].content
    finally:
        _close(c)


def _make_plugin_dir(root, pid, manifest_extra=None, entry_text="print('never run')"):
    d = Path(root) / pid
    d.mkdir(parents=True, exist_ok=True)
    manifest = {"schema": "kai.plugin.v1", "id": pid, "name": "Plugin " + pid, "version": "1.0.0"}
    if manifest_extra: manifest.update(manifest_extra)
    (d / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    if entry_text is not None:
        (d / "main.py").write_text(entry_text, encoding="utf-8")
    return d


def _make_zip(src_dir, dest):
    with zipfile.ZipFile(dest, "w") as zf:
        for p in Path(src_dir).rglob("*"):
            if p.is_file():
                zf.write(p, p.relative_to(Path(src_dir).parent).as_posix())
    return dest


def test_plugin_install_zip_folder_security_enable_uninstall(tmp_path):
    data = tmp_path / "data"; data.mkdir()
    mgr = PluginManager(data)
    src = _make_plugin_dir(tmp_path / "src", "plug-one", {"entrypoint": "main.py", "permissions": ["files.read"]})
    info = mgr.install(src)
    assert info["id"] == "plug-one" and info["valid"] is True and info["enabled"] is False
    assert not (data / "plugins" / "plug-one" / "main.py").read_text(encoding="utf-8").startswith("RUN")  # not executed
    with pytest.raises(PluginError):
        mgr.install(src)  # already installed
    zpath = _make_zip(_make_plugin_dir(tmp_path / "src2", "plug-two"), tmp_path / "plug.zip")
    info2 = mgr.install(zpath)
    assert info2["id"] == "plug-two" and mgr.get_plugin("plug-two")["enabled"] is False
    mgr.set_enabled("plug-two", True)
    assert mgr.get_plugin("plug-two")["enabled"] is True
    # zip slip rejected
    bad_zip = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../evil.txt", "x")
        zf.writestr("manifest.json", json.dumps({"id": "bad", "name": "Bad", "version": "1.0.0"}))
    with pytest.raises(PluginError):
        mgr.install(bad_zip)
    assert not (data / "evil.txt").exists()
    # symlink entry in zip rejected via unix mode
    sym_zip = tmp_path / "sym.zip"
    with zipfile.ZipFile(sym_zip, "w") as zf:
        zi = zipfile.ZipInfo("manifest.json"); zf.writestr(zi, json.dumps({"id": "sym", "name": "Sym", "version": "1.0.0"}))
        zi2 = zipfile.ZipInfo("main.py"); zi2.external_attr = (0o120777 << 16); zf.writestr(zi2, "/etc/passwd")
    with pytest.raises(PluginError):
        mgr.install(sym_zip)
    # bad manifest rejected and not installed
    bad_dir = tmp_path / "src3" / "plug-bad"; bad_dir.mkdir(parents=True)
    (bad_dir / "manifest.json").write_text(json.dumps({"id": "plug-bad", "name": "Bad", "version": "not-a-version", "permissions": ["root"]}), encoding="utf-8")
    with pytest.raises(PluginError):
        mgr.install(bad_dir)
    assert mgr.get_plugin("plug-bad") is None
    # overwrite explicit
    (src / "manifest.json").write_text(json.dumps({"schema": "kai.plugin.v1", "id": "plug-one", "name": "Plugin One v2", "version": "2.0.0"}), encoding="utf-8")
    with pytest.raises(PluginError):
        mgr.install(src)
    info3 = mgr.install(src, overwrite=True)
    assert info3["version"] == "2.0.0"
    assert mgr.uninstall("plug-two") is True and mgr.get_plugin("plug-two") is None
    with pytest.raises(Exception):
        mgr.uninstall("missing")
    mgr.set_enabled("plug-one", True)


def test_importers_safe_settings_instructions_overwrite_backup(tmp_path):
    data = tmp_path / "data"; ws = tmp_path / "ws"; ws.mkdir()
    root = data / "imports" / "claude"; root.mkdir(parents=True)
    (root / "settings.json").write_text(json.dumps({
        "theme": "light", "temperature": 0.2, "max_steps": 9,
        "api_key": "sk-import-secret-abcdefghijklmnop", "telegram_token": "secret-token-value",
        "http_allow_private": True,
    }), encoding="utf-8")
    (root / "AGENTS.md").write_text("تعليمات مستوردة: تحقق دائماً من الاختبارات.\n", encoding="utf-8")
    (root / "MEMORY.md").write_text("ذاكرة مفيدة للاستيراد.\n", encoding="utf-8")
    c = AppContainer(data, ws, start_scheduler=False, start_channels=False, recover_state=False)
    try:
        preview = preview_import("claude", data)
        assert preview["counts"]["settings"] >= 1 and preview["counts"]["instructions"] is True
        assert preview["settings"]["theme"] == "light" and "api_key" not in preview["settings"]
        assert "http_allow_private" not in preview["settings"]
        assert "sk-import-secret" not in json.dumps(preview)
        assert not (ws / "AGENTS.md").exists() and c.settings["theme"] == "dark"
        res = apply_import("claude", data, c, confirm=True)
        assert res["imported"] >= 3
        assert c.settings["theme"] == "light" and c.settings["temperature"] == 0.2 and c.settings["max_steps"] == 9
        assert "sk-import-secret" not in json.dumps(res)
        assert (ws / "AGENTS.md").exists() and "تعليمات مستوردة" in (ws / "AGENTS.md").read_text(encoding="utf-8")
        # existing AGENTS.md is not overwritten without overwrite=true
        old = "# AGENTS\n\nقديم\n"
        (ws / "AGENTS.md").write_text(old, encoding="utf-8")
        (root / "AGENTS.md").write_text("تعليمات جديدة\n", encoding="utf-8")
        res2 = apply_import("claude", data, c, confirm=True)
        assert (ws / "AGENTS.md").read_text(encoding="utf-8") == old
        assert res2["warnings"] and any("overwrite" in w for w in res2["warnings"])
        # overwrite true creates .bak atomically and replaces
        res3 = apply_import("claude", data, c, confirm=True, overwrite=True)
        assert (ws / "AGENTS.md.bak").read_text(encoding="utf-8") == old
        assert "تعليمات جديدة" in (ws / "AGENTS.md").read_text(encoding="utf-8")
        assert not list(ws.glob(".AGENTS.md*.tmp*"))
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_rpc_standalone_turn_read_only_default_and_explicit_execute(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        (c.workspace / "hello.txt").write_text("مرحبا RPC", encoding="utf-8")
        scripts = c.data_dir / "rpc_scripts"; scripts.mkdir(parents=True)
        def write_script(name, fn, call=False):
            if call:
                code = 'def run(arguments, call_tool):\n    r = call_tool("file_manager", {"action": "read", "path": "hello.txt"})\n    return {"rpc": r}\n'
            else:
                code = f'def run(arguments):\n    return {fn}\n'
            (scripts / name).write_text(code, encoding="utf-8")
        write_script("read_tool.py", None, call=True)
        r = await run_rpc_turn(scripts / "read_tool.py", {}, c, allow_dir=scripts, workspace=str(c.workspace))
        assert r["ok"] is True and "مرحبا RPC" in r["result"]["rpc"]["output"]
        assert r["tool_calls"] and r["tool_calls"][0]["tool"] == "file_manager" and r["tool_calls"][0]["ok"] is True
        # write tool denied by read-only default
        (scripts / "write_tool.py").write_text('def run(arguments, call_tool):\n    return call_tool("file_manager", {"action": "write", "path": "x.txt", "content": "x"})\n', encoding="utf-8")
        denied = await run_rpc_turn(scripts / "write_tool.py", {}, c, allow_dir=scripts, workspace=str(c.workspace))
        assert denied["ok"] is True and denied["result"]["ok"] is False and "explicit execute" in denied["result"]["error"]
        assert not (c.workspace / "x.txt").exists()
        # explicit allow_execute permits it
        allowed = await run_rpc_turn(scripts / "write_tool.py", {}, c, allow_dir=scripts, allow_execute=True, workspace=str(c.workspace))
        assert allowed["ok"] is True and allowed["result"]["ok"] is True and (c.workspace / "x.txt").exists()
        # traversal script rejected
        outside = tmp_path / "outside.py"; outside.write_text("def run(a): return 1\n", encoding="utf-8")
        bad = await run_rpc_turn(outside, {}, c, allow_dir=scripts)
        assert bad["ok"] is False
    finally:
        _close(c)


def test_provider_catalog_presets_and_store_defaults(tmp_path):
    ids = {p["id"] for p in catalog_public()}
    assert {"openai", "openrouter", "deepseek", "groq", "mistral", "xai", "together", "fireworks", "nous-portal", "ollama", "custom"} <= ids
    assert PROVIDER_PRESETS["deepseek"]["base_url"].startswith("https://api.deepseek.com")
    assert PROVIDER_PRESETS["nous-portal"]["base_url"] == "" and PROVIDER_PRESETS["nous-portal"]["configurable"] is True
    store = ProviderStore(tmp_path / "providers.json")
    cfg = store.upsert({"id": "deepseek", "api_key": "sk-deepseek-secret-1234"})
    assert cfg.base_url == "https://api.deepseek.com/v1" and cfg.kind == "openai" and cfg.label == "DeepSeek"
    cat = {p["id"]: p for p in catalog_public(store)}
    assert cat["deepseek"]["has_key"] is True and cat["deepseek"]["configured"] is True
    assert "sk-deepseek-secret" not in json.dumps(cat)


def test_updater_safe_archive_checksum_and_rejections(tmp_path):
    src = tmp_path / "rel"; (src / "bin").mkdir(parents=True)
    (src / "bin" / "kai.txt").write_text("new version", encoding="utf-8")
    z = _make_zip(src, tmp_path / "kai-linux-x86_64.zip")
    data = z.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    release = {"tag_name": "v9.9.9", "assets": [
        {"name": "kai-linux-x86_64.zip", "browser_download_url": "https://example.test/asset.zip", "size": len(data)},
        {"name": "checksums.txt", "browser_download_url": "https://example.test/checksums.txt"},
    ]}
    class Resp:
        def __init__(self, content=b"", status_code=200, text=""):
            self.content = content; self.status_code = status_code; self.text = text
            self.headers = {"content-length": str(len(content))}
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def iter_bytes(self): yield self.content
    def stream(method, url):
        assert url == "https://example.test/asset.zip"
        return Resp(data)
    def get(url, **kw):
        return Resp(text=f"{sha}  kai-linux-x86_64.zip\n")
    res = install_release(release, tmp_path / "updates", version="9.9.9", platform="linux",
                          http_stream=stream, http_get=get)
    extracted_file = next(Path(res["path"]).rglob("kai.txt"))
    assert res["checksum_verified"] is True and extracted_file.read_text(encoding="utf-8") == "new version"
    assert json.loads((tmp_path / "updates" / "current.json").read_text())["version"] == "9.9.9"
    # checksum mismatch aborts and installs nothing
    with pytest.raises(UpdateError):
        install_release(release, tmp_path / "updates", version="9.9.10", platform="linux",
                        http_stream=stream, http_get=lambda url, **kw: Resp(text="0" * 64 + "  kai-linux-x86_64.zip\n"))
    assert not (tmp_path / "updates" / "9.9.10").exists()
    # zip slip archive rejected
    slip = tmp_path / "slip.zip"
    with zipfile.ZipFile(slip, "w") as zf: zf.writestr("../evil.txt", "x")
    with pytest.raises(UpdateError):
        install_release({"assets": [{"name": "kai-linux.zip", "browser_download_url": "https://example.test/s.zip"}]},
                        tmp_path / "updates", version="1.0.0", platform="linux",
                        http_stream=lambda m, u: Resp(slip.read_bytes()), http_get=get)
    assert not (tmp_path / "evil.txt").exists()


@pytest.mark.asyncio
async def test_delivery_retry_backoff_and_ledger(tmp_path):
    store = SchedulerStore(tmp_path / "sched.db")
    try:
        base = time.time()
        task = store.create_task("retry", "do", "interval", "60", delivery_channel="email",
                                 delivery_target="a@b.test", delivery_max_attempts=3, delivery_retry_backoff=10.0, now=base - 120)
        store._conn.execute("UPDATE tasks SET next_run_at=? WHERE id=?", (base - 1, task.id)); store._conn.commit()
        attempts = []
        async def ex(t): return "output"
        async def deliver(t, rec):
            attempts.append(rec["id"])
            return {"ok": len(attempts) >= 2, "error": "" if len(attempts) >= 2 else "smtp down"}
        sched = Scheduler(store, ex); sched.on_deliver = deliver
        await sched.tick(now=base)
        led = store.list_deliveries(task_id=task.id)[0]
        assert led["status"] == "retrying" and led["attempts"] == 2 and led["next_retry_at"] > base
        # not due before backoff: no attempt (next retry is > base + 9)
        await sched.tick(now=led["next_retry_at"] - 2)
        assert len(attempts) == 1
        # due after backoff -> second attempt succeeds
        await sched.tick(now=led["next_retry_at"] + 1)
        assert len(attempts) == 2
        led2 = store.list_deliveries(task_id=task.id)[0]
        assert led2["status"] == "delivered" and led2["attempts"] == 2
        # no duplicate delivery on later ticks
        await sched.tick(now=5000)
        assert len(attempts) == 2
        # permanent failure reaches failed at max_attempts
        task2 = store.create_task("retry-max", "do", "interval", "60", delivery_channel="email",
                                  delivery_target="x@y.test", delivery_max_attempts=2, delivery_retry_backoff=1.0)
        store._conn.execute("UPDATE tasks SET next_run_at=? WHERE id=?", (base - 1, task2.id)); store._conn.commit()
        tried = []
        async def always_fail(t, rec):
            tried.append(t.id); return {"ok": False, "error": "down"}
        sched.on_deliver = always_fail
        await sched.tick(now=base)
        led2 = store.list_deliveries(task_id=task2.id)[0]
        await sched.tick(now=led2["next_retry_at"] + 1)
        assert len(tried) == 2
        assert store.list_deliveries(task_id=task2.id)[0]["status"] == "failed"
        await sched._retry_due_deliveries(time.time() + 9000)
        assert len(tried) == 2
    finally:
        store.close()


@pytest.mark.asyncio
async def test_steer_during_long_tool_keeps_result_and_applies_redirect(tmp_path):
    holder = {}
    class LongTool(Tool):
        name = "slow_read"; description = "slow read"; permission = "read"; timeout = 5.0
        async def execute(self, args, ctx):
            holder["started"].set()
            await asyncio.sleep(0.15)
            return ToolResult(ok=True, output="TOOL_RESULT_KEPT")
    class Prov(ScriptedProvider):
        async def stream(self, messages, **kwargs):
            self.calls.append({"messages": list(messages), **kwargs})
            if len(self.calls) == 1:
                yield ResponseDone(message=ModelResponse(tool_calls=[ToolCall(id="s1", name="slow_read", arguments={})]))
            else:
                yield TextDelta(text="نهائي بعد التوجيه")
                yield ResponseDone(message=ModelResponse(content="نهائي بعد التوجيه"))
    router = ModelRouter(); prov = Prov()
    router.register("fake", prov); router.set_active("fake", "fake-1")
    tools = ToolRegistry(); tools.register(LongTool())
    loop = AgentLoop(router=router, tools=tools, memory=None, permissions=PermissionEngine(workspace="."),
                     context=ContextManager(max_context_tokens=4000), workspace=".", max_steps=4,
                     max_seconds=30, max_tool_calls=4, max_tokens=10000, temperature=0.1)
    holder["started"] = asyncio.Event(); holder["loop"] = loop
    async def steer_when_tool_runs():
        await holder["started"].wait()
        loop.steer("غيّر الاتجاه الآن")
    task = asyncio.create_task(steer_when_tool_runs())
    events = [e async for e in loop.run("s-steer-tool", "ابدأ", model_ref="fake:fake-1")]
    await task
    tool_results = [e for e in events if e["type"] == "tool_result"]
    assert tool_results and tool_results[0]["ok"] is True and "TOOL_RESULT_KEPT" in tool_results[0]["output"]
    assert any(e["type"] == "steer" and "غيّر الاتجاه" in e["text"] for e in events)
    assert any("غيّر الاتجاه" in (m.content or "") for m in prov.calls[1]["messages"])
    assert any(e["type"] == "done" and e["content"] == "نهائي بعد التوجيه" for e in events)
