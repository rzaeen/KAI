"""Batch A: model fallback/backoff, multi-key rotation and provider status."""
from __future__ import annotations

import json

import httpx
import pytest

from kai_api.container import AppContainer
from kai_tools import ToolRegistry
from kai_core import AgentLoop, ContextManager, ModelRouter, PermissionEngine
from kai_core.errors import ProviderError
from kai_core.types import ModelResponse, ResponseDone, TextDelta
from kai_models import AnthropicProvider, OpenAICompatProvider
from kai_models.store import ProviderConfig, ProviderStore
from tests.conftest import ScriptedProvider


def _close(c: AppContainer) -> None:
    for obj in (c.approval_leases, c.plans, c.bots, c.memory, c.scheduler_store):
        try:
            obj.close()
        except Exception:
            pass


def _sse(text: str) -> bytes:
    chunk = {"choices": [{"delta": {"content": text}, "finish_reason": "stop"}]}
    return ("data: " + json.dumps(chunk, ensure_ascii=False) + "\n\ndata: [DONE]\n\n").encode("utf-8")


@pytest.mark.asyncio
async def test_openai_provider_rotates_keys_on_429_and_5xx():
    seen_auth = []

    def handler(request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("authorization", "")
        seen_auth.append(auth)
        if auth == "Bearer sk-key-one-111111":
            return httpx.Response(429, json={"error": {"message": "rate limited"}})
        if auth == "Bearer sk-key-two-222222":
            return httpx.Response(503, json={"error": {"message": "busy"}})
        return httpx.Response(200, content=_sse("نجح المفتاح الثالث"),
                              headers={"content-type": "text/event-stream"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatProvider(
        "custom", "https://api.example.test/v1", "sk-key-one-111111",
        api_keys=["sk-key-two-222222", "sk-key-three-333333"], client=client,
    )
    from kai_core.types import Message
    events = [ev async for ev in provider.stream([Message(role="user", content="hi")], model="m")]
    text = "".join(e.text for e in events if isinstance(e, TextDelta))
    assert text == "نجح المفتاح الثالث"
    assert seen_auth == [
        "Bearer sk-key-one-111111", "Bearer sk-key-two-222222", "Bearer sk-key-three-333333",
    ]
    await client.aclose()


@pytest.mark.asyncio
async def test_openai_provider_all_keys_fail_without_leaking_keys():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("authorization"))
        return httpx.Response(429, json={"error": {"message": "rate limited"}})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatProvider(
        "custom", "https://api.example.test/v1", "sk-leaky-one-aaaa",
        api_keys=["sk-leaky-two-bbbb"], client=client,
    )
    with pytest.raises(ProviderError) as exc:
        [ev async for ev in provider.stream([__import__("kai_core").Message(role="user", content="hi")], model="m")]
    assert len(seen) == 2
    assert "sk-leaky" not in str(exc.value) and "sk-leaky" not in exc.value.message
    await client.aclose()


@pytest.mark.asyncio
async def test_anthropic_provider_rotates_key_on_429():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("x-api-key"))
        if len(seen) == 1:
            return httpx.Response(429, json={"error": {"message": "slow down"}})
        body = (
            "event: x\ndata: " + json.dumps({"type": "content_block_start", "index": 0,
                "content_block": {"type": "text", "text": "أهلا"}}) + "\n\n"
            "event: x\ndata: " + json.dumps({"type": "message_delta", "usage": {"output_tokens": 2}}) + "\n\n"
        )
        return httpx.Response(200, content=body.encode("utf-8"), headers={"content-type": "text/event-stream"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = AnthropicProvider(api_key="sk-ant-first-1111", api_keys=["sk-ant-second-2222"], client=client)
    from kai_core.types import Message
    events = [ev async for ev in provider.stream([Message(role="user", content="hi")], model="claude-x")]
    text = "".join(e.text for e in events if isinstance(e, TextDelta))
    assert text == "أهلا"
    assert seen == ["sk-ant-first-1111", "sk-ant-second-2222"]
    await client.aclose()


def test_provider_store_multi_keys_public_masks_and_persists(tmp_path):
    store = ProviderStore(tmp_path / "providers.json")
    cfg = store.upsert({
        "id": "multi", "kind": "custom", "label": "Multi", "base_url": "https://api.example.test/v1",
        "api_keys": ["sk-first-secret-1111", "sk-second-secret-2222"], "models": ["m1"],
    })
    assert cfg.api_key == "sk-first-secret-1111"
    pub = cfg.public()
    assert "api_key" not in pub and "api_keys" not in pub
    assert pub["has_key"] is True and pub["key_count"] == 2
    assert pub["last4"] == ["1111", "2222"]
    assert "sk-first" not in json.dumps(pub) and "sk-second" not in json.dumps(pub)
    cfg2 = store.add_key("multi", "sk-third-secret-3333")
    assert cfg2.public()["key_count"] == 3
    cfg3 = store.remove_key("multi", 1)
    assert [k[-4:] for k in cfg3.key_list()] == ["1111", "3333"]
    store2 = ProviderStore(tmp_path / "providers.json")
    assert store2.get("multi").public()["key_count"] == 2
    with pytest.raises(ValueError):
        store.set_keys("multi", "not-a-list")
    with pytest.raises(ValueError):
        store.remove_key("multi", 9)


class SlowFailProvider(ScriptedProvider):
    def __init__(self, fail_times: int, code: str = "provider_http_error", suffix: str = "primary"):
        super().__init__([ModelResponse(content=f"{suffix} ok")], name=suffix)
        self.fail_times = fail_times
        self.code = code

    async def stream(self, messages, **kwargs):
        self.calls.append({"messages": messages, **kwargs})
        if len(self.calls) <= self.fail_times:
            raise ProviderError("temporary failure", code=self.code)
        yield ResponseDone(message=ModelResponse(content=f"{self.name} ok"))


@pytest.mark.asyncio
async def test_agent_retries_429_5xx_with_backoff_and_falls_back_to_configured_model():
    router = ModelRouter()
    primary = SlowFailProvider(fail_times=1, code="provider_http_error")
    alt = ScriptedProvider([ModelResponse(content="من البديل")], name="alt")
    router.register("fake", primary)
    router.register("alt", alt)
    router.set_active("fake", "fake-1")
    loop = AgentLoop(
        router=router, tools=ToolRegistry(), memory=None,
        permissions=PermissionEngine(workspace="."), context=ContextManager(max_context_tokens=4000),
        workspace=".", max_steps=3, max_seconds=30, max_tool_calls=4, max_tokens=10000,
        temperature=0.1, max_provider_retries=1, retry_backoff=0.01,
        model_fallback=["alt:alt-model"],
    )
    events = [ev async for ev in loop.run("s-fb", "مرحبا", model_ref="fake:fake-1")]
    attempts = [e for e in events if e["type"] == "model_attempt"]
    assert attempts and attempts[0]["outcome"] == "retry"
    assert any(e["type"] == "done" and e["content"] == "primary ok" for e in events)
    assert len(primary.calls) == 2 and len(alt.calls) == 0


@pytest.mark.asyncio
async def test_agent_falls_back_when_primary_provider_fails():
    router = ModelRouter()
    primary = SlowFailProvider(fail_times=5, code="provider_rate_limited")
    alt = ScriptedProvider([ModelResponse(content="رد من النموذج البديل")], name="alt")
    router.register("fake", primary)
    router.register("alt", alt)
    router.set_active("fake", "fake-1")
    loop = AgentLoop(
        router=router, tools=ToolRegistry(), memory=None,
        permissions=PermissionEngine(workspace="."), context=ContextManager(max_context_tokens=4000),
        workspace=".", max_steps=3, max_seconds=30, max_tool_calls=4, max_tokens=10000,
        temperature=0.1, max_provider_retries=0, retry_backoff=0.01,
        model_fallback=["alt:alt-model"],
    )
    events = [ev async for ev in loop.run("s-fb2", "مرحبا", model_ref="fake:fake-1")]
    fallback = [e for e in events if e["type"] == "model_fallback"]
    assert fallback and fallback[0]["to_provider"] == "alt" and fallback[0]["to_model"] == "alt-model"
    assert any(e["type"] == "done" and e["content"] == "رد من النموذج البديل" for e in events)
    assert len(alt.calls) == 1


@pytest.mark.asyncio
async def test_agent_falls_back_when_primary_provider_is_not_registered():
    router = ModelRouter()
    alt = ScriptedProvider([ModelResponse(content="fallback after missing")], name="alt")
    # registered provider but no active model selected -> provider resolution fails
    router._providers["alt"] = alt
    router.active_provider = ""
    router.active_model = ""
    loop = AgentLoop(
        router=router, tools=ToolRegistry(), memory=None,
        permissions=PermissionEngine(workspace="."), context=ContextManager(max_context_tokens=4000),
        workspace=".", max_steps=3, max_seconds=30, max_tool_calls=4, max_tokens=10000,
        temperature=0.1, model_fallback=["alt:alt-model"],
    )
    events = [ev async for ev in loop.run("s-fb3", "مرحبا", model_ref=None)]
    assert any(e["type"] == "model_fallback" and e["to_provider"] == "alt" for e in events)
    assert any(e["type"] == "done" and e["content"] == "fallback after missing" for e in events)


def test_container_providers_status_shape_and_no_secrets(container):
    cfg = container.provider_store.upsert({
        "id": "rot", "kind": "custom", "base_url": "https://api.example.test/v1",
        "api_keys": ["sk-rot-one-aaaa", "sk-rot-two-bbbb"], "models": ["m"],
    })
    container.reload_providers()
    status = container.providers_status()
    assert set(status) == {"providers"}
    item = next(p for p in status["providers"] if p["id"] == "rot")
    assert set(item) == {"id", "configured", "key_count", "last4"}
    assert item["configured"] is True and item["key_count"] == 2 and item["last4"] == ["aaaa", "bbbb"]
    dumped = json.dumps(status)
    assert "sk-rot-one" not in dumped and "sk-rot-two" not in dumped
