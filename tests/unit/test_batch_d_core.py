"""Wave D unit tests: prompt cache planning, turn receipts/retry fence, browser/computer previews."""
from __future__ import annotations

import asyncio, json
from pathlib import Path

import httpx, pytest

from kai_api.container import AppContainer
from kai_core import AgentLoop, ContextManager, ModelRouter, PermissionEngine, Tool, ToolContext, ToolResult
from kai_core.errors import ProviderError
from kai_core.prompt_cache import build_cache_plan, compute_prefix_fingerprint
from kai_core.types import Message, ModelResponse, ResponseDone, TextDelta, ToolCall
from kai_memory import MemoryStore
from kai_models import AnthropicProvider, OpenAICompatProvider
from kai_tools import BrowserTool, ComputerUseTool, ToolRegistry, create_default_registry
from tests.conftest import ScriptedProvider


def test_prompt_cache_fingerprint_stable_and_plan_fields():
    tools = [{"type": "function", "function": {"name": "echo", "description": "d", "parameters": {"type": "object"}}}]
    m1 = [Message(role="user", content="old"), Message(role="assistant", content="ans"), Message(role="user", content="new one")]
    m2 = [Message(role="user", content="old"), Message(role="assistant", content="ans"), Message(role="user", content="different latest")]
    a = compute_prefix_fingerprint("system", tools, m1)
    b = compute_prefix_fingerprint("system", tools, m2)
    assert a["fingerprint"] == b["fingerprint"] and a["stable_messages"] == 2
    c = compute_prefix_fingerprint("other system", tools, m1)
    assert c["fingerprint"] != a["fingerprint"]
    plan = build_cache_plan(system="system", tools=tools, messages=m1, enabled=True, provider="p", model="m",
                            supports_anthropic_cache=True, supports_openai_key=True)
    assert plan["enabled"] is True and plan["anthropic_cache"] is True and plan["cache_key_applied"] is True
    assert plan["cache_key"].startswith("kai-") and len(plan["cache_key"]) <= 40
    off = build_cache_plan(system="system", tools=tools, messages=m1, enabled=False, provider="p", model="m",
                           supports_anthropic_cache=True, supports_openai_key=True)
    assert off["anthropic_cache"] is False and off["cache_key"] is None and off["enabled"] is False
    plain = build_cache_plan(system="system", tools=tools, messages=m1, enabled=True, provider="p", model="m")
    assert plain["supported"] is False and plain["cache_key"] is None and plain["anthropic_cache"] is False


def _sse(text: str = "ok") -> bytes:
    chunk = {"choices": [{"delta": {"content": text}, "finish_reason": "stop"}]}
    return ("data: " + json.dumps(chunk) + "\n\ndata: [DONE]\n\n").encode("utf-8")


@pytest.mark.asyncio
async def test_openai_cache_key_opt_in_and_unchanged_default():
    seen = []
    def handler(req: httpx.Request):
        seen.append(json.loads(req.content))
        return httpx.Response(200, content=_sse(), headers={"content-type": "text/event-stream"})
    plan = build_cache_plan(system="sys", tools=[], messages=[Message(role="user", content="hi")], enabled=True,
                            provider="custom", model="m", supports_anthropic_cache=False, supports_openai_key=True)
    plan_off = {**plan, "cache_key": None, "cache_key_applied": False}
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    p_default = OpenAICompatProvider("custom", "https://api.example.test/v1", "sk-secret-123456", client=client)
    [ev async for ev in p_default.stream([Message(role="user", content="hi")], model="m", system="sys", cache_plan=plan)]
    assert "prompt_cache_key" not in seen[-1]  # default/non-supporting endpoint unchanged
    p_enabled = OpenAICompatProvider("custom", "https://api.example.test/v1", "sk-secret-123456", client=client,
                                     prompt_cache_key_enabled=True)
    [ev async for ev in p_enabled.stream([Message(role="user", content="hi")], model="m", system="sys", cache_plan=plan)]
    assert seen[-1]["prompt_cache_key"] == plan["cache_key"]
    # endpoint rejects field once -> retry without it and succeed
    calls = []
    def rejecting(req: httpx.Request):
        body = json.loads(req.content); calls.append(body)
        if "prompt_cache_key" in body:
            return httpx.Response(400, json={"error": {"message": "Unknown parameter: prompt_cache_key"}})
        return httpx.Response(200, content=_sse(), headers={"content-type": "text/event-stream"})
    client2 = httpx.AsyncClient(transport=httpx.MockTransport(rejecting))
    p_rej = OpenAICompatProvider("custom", "https://api.example.test/v1", "sk-secret-123456", client=client2,
                                 prompt_cache_key_enabled=True)
    [ev async for ev in p_rej.stream([Message(role="user", content="hi")], model="m", system="sys", cache_plan=plan)]
    assert len(calls) == 2 and "prompt_cache_key" in calls[0] and "prompt_cache_key" not in calls[1]
    await client.aclose(); await client2.aclose()


@pytest.mark.asyncio
async def test_anthropic_cache_control_blocks_and_untouched_without_plan():
    seen = []
    body = "".join("event: x\ndata: " + json.dumps(e) + "\n\n" for e in [
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": "ok"}},
        {"type": "message_delta", "usage": {"output_tokens": 1}},
    ])
    def handler(req: httpx.Request):
        seen.append(json.loads(req.content))
        return httpx.Response(200, content=body.encode(), headers={"content-type": "text/event-stream"})
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    p = AnthropicProvider(api_key="sk-ant-secret-123456", client=client)
    tools = [{"type": "function", "function": {"name": "a", "description": "a", "parameters": {"type": "object"}}},
             {"type": "function", "function": {"name": "b", "description": "b", "parameters": {"type": "object"}}}]
    msgs = [Message(role="user", content="hi")]
    [ev async for ev in p.stream(msgs, model="claude-x", system="be nice", tools=tools)]
    assert seen[-1]["system"] == "be nice" and "cache_control" not in json.dumps(seen[-1])
    plan = build_cache_plan(system="be nice", tools=tools, messages=msgs, enabled=True, provider="anthropic",
                            model="claude-x", supports_anthropic_cache=True)
    [ev async for ev in p.stream(msgs, model="claude-x", system="be nice", tools=tools, cache_plan=plan)]
    assert isinstance(seen[-1]["system"], list)
    assert seen[-1]["system"][-1]["cache_control"] == {"type": "ephemeral"}
    assert seen[-1]["tools"][-1]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in seen[-1]["tools"][0]
    off = {**plan, "enabled": False, "anthropic_cache": False}
    [ev async for ev in p.stream(msgs, model="claude-x", system="be nice", tools=tools, cache_plan=off)]
    assert seen[-1]["system"] == "be nice" and "cache_control" not in json.dumps(seen[-1])
    await client.aclose()


@pytest.mark.asyncio
async def test_agent_loop_emits_cache_plan_without_secrets_and_passes_to_supporting_provider():
    class CacheProvider(ScriptedProvider):
        def __init__(self):
            super().__init__([ModelResponse(content="ok")])
            self.plans = []
        async def stream(self, messages, *, model, tools=None, system=None, temperature=0.7,
                         max_tokens=2048, cancel_event=None, cache_plan=None):
            self.plans.append(cache_plan)
            async for ev in super().stream(messages, model=model, tools=tools, system=system,
                                           temperature=temperature, max_tokens=max_tokens, cancel_event=cancel_event):
                yield ev
    router = ModelRouter(); prov = CacheProvider(); router.register("fake", prov); router.set_active("fake", "fake-1")
    loop = AgentLoop(router=router, tools=ToolRegistry(), memory=None, permissions=PermissionEngine(workspace="."),
                     context=ContextManager(max_context_tokens=4000), workspace=".", max_steps=2, max_seconds=20,
                     max_tool_calls=2, max_tokens=5000, temperature=0.1, prompt_cache=True)
    events = [e async for e in loop.run("s-cache", "مرحبا", model_ref="fake:fake-1")]
    plans = [e for e in events if e["type"] == "cache_plan"]
    assert plans and plans[0]["enabled"] is True and plans[0]["fingerprint"]
    assert prov.plans and prov.plans[0]["fingerprint"] == plans[0]["fingerprint"]
    assert "sk-" not in json.dumps(plans)
    loop_off = AgentLoop(router=router, tools=ToolRegistry(), memory=None, permissions=PermissionEngine(workspace="."),
                         context=ContextManager(max_context_tokens=4000), workspace=".", max_steps=2, max_seconds=20,
                         max_tool_calls=2, max_tokens=5000, temperature=0.1, prompt_cache=False)
    events2 = [e async for e in loop_off.run("s-cache2", "مرحبا", model_ref="fake:fake-1")]
    assert [e for e in events2 if e["type"] == "cache_plan"][0]["enabled"] is False
    # non-supporting ScriptedProvider still receives requests without cache_plan kwarg
    sp = ScriptedProvider([ModelResponse(content="ok2")]); router.register("fake", sp)
    events3 = [e async for e in loop.run("s-cache3", "hi", model_ref="fake:fake-1")]
    assert any(e["type"] == "done" for e in events3) and sp.calls


class RawProvider(ScriptedProvider):
    async def stream(self, messages, **kwargs):
        self.calls.append({"messages": list(messages), **kwargs})
        item = self.script.pop(0) if self.script else ModelResponse(content="(none)")
        if isinstance(item, BaseException):
            raise item
        for i in range(0, len(item.content or ""), 8):
            yield TextDelta(text=(item.content or "")[i:i + 8])
            await asyncio.sleep(0)
        yield ResponseDone(message=item)


@pytest.mark.asyncio
async def test_turn_receipts_failure_retry_and_effect_fence_no_duplicate(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        executed = []
        class EffectTool(Tool):
            name = "side_effect"
            description = "effect"
            permission = "write"
            async def execute(self, args, ctx):
                executed.append(args.get("v"))
                return ToolResult(ok=True, output="wrote:" + str(args.get("v")))
        c.tools.register(EffectTool())
        c.settings["auto_approve"] = ["write"]
        # force permissions to allow write by building loop with auto_approve
        fail_script = [
            ModelResponse(tool_calls=[ToolCall(id="dup1", name="side_effect", arguments={"v": "x"})]),
            ProviderError("secret sk-abcdefghijklmnopqrstuvwx auth failure", code="provider_auth_error"),
        ]
        prov = RawProvider(fail_script)
        c.router.register("fake", prov); c.router.set_active("fake", "fake-1")
        c.settings["active_provider"] = "fake"; c.settings["active_model"] = "fake-1"
        loop = c.make_loop()
        events = [e async for e in loop.run("s-receipt", "اعمل المهمة", model_ref="fake:fake-1")]
        assert executed == ["x"]
        assert any(e["type"] == "error" for e in events)
        receipts = c.memory.list_turn_receipts("s-receipt")
        assert len(receipts) == 1 and receipts[0]["status"] == "failed" and receipts[0]["attempt"] == 1
        assert receipts[0]["effect_fence"]["dup1"]["ok"] is True
        assert any(t["name"] == "side_effect" and t["call_id"] == "dup1" for t in receipts[0]["tools"])
        assert "sk-abcdefghijklmnopqrstuvwx" not in json.dumps(receipts)
        # Retry: provider re-emits the same call id then final; fence returns cached result, no duplicate side effect
        prov.script = [
            ModelResponse(tool_calls=[ToolCall(id="dup1", name="side_effect", arguments={"v": "x"})]),
            ModelResponse(content="تم بعد إعادة المحاولة"),
        ]
        loop2 = c.make_loop()
        events2 = [e async for e in loop2.run("s-receipt", "اعمل المهمة", model_ref="fake:fake-1", retry=True)]
        assert executed == ["x"]  # not executed twice
        tr = [e for e in events2 if e["type"] == "tool_result"][0]
        assert tr["ok"] is True and tr["metadata"].get("fenced") is True
        assert any(e["type"] == "done" and e["content"] == "تم بعد إعادة المحاولة" for e in events2)
        receipts2 = c.memory.list_turn_receipts("s-receipt")
        assert len(receipts2) == 2
        by_attempt = {r["attempt"]: r for r in receipts2}
        assert by_attempt[1]["status"] == "failed" and by_attempt[2]["status"] == "succeeded"
        assert by_attempt[1]["submission_id"] == by_attempt[2]["submission_id"]
        # user prompt not duplicated in memory on retry
        user_msgs = [m for m in c.memory.get_messages("s-receipt") if m.role == "user"]
        assert len(user_msgs) == 1
    finally:
        for obj in (c.plans, c.bots, c.memory, c.scheduler_store):
            try: obj.close()
            except Exception: pass
        if getattr(c, "_approval_leases", None) is not None:
            try: c._approval_leases.close()
            except Exception: pass


@pytest.mark.asyncio
async def test_browser_tool_screenshots_register_preview_and_sanitize_url(tmp_path, monkeypatch):
    import kai_tools.builtin.browser as browser_mod
    class FakeSession:
        def open(self, url):
            return {"title": "Example", "url": "https://user:pass@example.test/page?token=secret#frag", "text": "hi"}
        def click(self, selector):
            return f"clicked {selector}"
        def screenshot(self):
            return b"\x89PNG\r\n\x1a\n" + b"DATA" * 10
        def current(self):
            return "https://example.test/after?api_key=leak", "After"
        def text(self): return "text"
        def fill(self, s, t): return "filled"
        def close(self): pass
    monkeypatch.setattr(browser_mod, "_session", FakeSession())
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        c.update_settings({"browser_screenshots": True})
        c.memory.ensure_session("s-prev")
        tool = c.tools.get("browser")
        ctx = ToolContext(workspace=str(c.workspace), session_id="s-prev", memory=c.memory)
        r = await tool.execute({"action": "open", "url": "https://example.test/page?token=secret"}, ctx)
        assert r.ok and r.metadata.get("preview") and Path(r.metadata["preview"]["path"]).is_file()
        assert r.metadata["preview"]["relative_path"].startswith("media/browser-")
        r2 = await tool.execute({"action": "click", "selector": "#go"}, ctx)
        assert r2.ok and r2.metadata.get("preview")
        previews = c.memory.list_session_previews("s-prev")
        assert len(previews) == 2 and previews[0]["title"] == "After"
        assert "token=" not in previews[0]["url"] and "api_key" not in previews[0]["url"]
        assert previews[0]["kind"] == "screenshot"
        # computer use screenshot preview registration
        class FakeCU:
            def screenshot(self): return b"\x89PNG\r\n\x1a\n" + b"CUDATA", 20, 10
        cu = ComputerUseTool(lambda: {"computer_use": {"enabled": True, "max_width": 100, "max_height": 100,
                                                      "max_actions": 2, "max_seconds": 5, "blocked_keys": [],
                                                      "blocked_regions": [], "blocked_text": [], "save_screenshots": True}},
                             c.data_dir, backend=FakeCU())
        rc = await cu.execute({"action": "screenshot"}, ctx)
        assert rc.ok and rc.metadata["actions"][0].get("preview_id")
        previews2 = c.memory.list_session_previews("s-prev")
        assert len(previews2) == 3 and previews2[0]["title"] == "desktop screenshot"
        # screenshot disabled -> no new preview
        c.update_settings({"browser_screenshots": False})
        r3 = await tool.execute({"action": "screenshot"}, ctx)
        assert not r3.ok and "disabled" in r3.error
        assert len(c.memory.list_session_previews("s-prev")) == 3
        # cap enforcement + filename/url sanitization in store
        store = MemoryStore(tmp_path / "cap.db")
        try:
            store.ensure_session("cap")
            for i in range(5):
                store.add_session_preview("cap", f"browser-{i}.png", url=f"https://u:p@example.test/p?token=x{i}#f", title=f"t{i}", limit=3)
            rows = store.list_session_previews("cap")
            assert len(rows) == 3 and [r["title"] for r in rows] == ["t4", "t3", "t2"]
            assert all("token" not in r["url"] and "u:p@" not in r["url"] for r in rows)
            with pytest.raises(Exception):
                store.add_session_preview("cap", "../evil.png")
        finally:
            store.close()
        reg = create_default_registry(settings_getter=lambda: {"browser_screenshots": True}, data_dir=c.data_dir)
        assert "browser" in reg.names()
    finally:
        for obj in (c.plans, c.bots, c.memory, c.scheduler_store):
            try: obj.close()
            except Exception: pass
        if getattr(c, "_approval_leases", None) is not None:
            try: c._approval_leases.close()
            except Exception: pass
