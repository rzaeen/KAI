"""Provider tests using httpx.MockTransport: no network required."""
from __future__ import annotations

import json

import httpx
import pytest

from kai_core.errors import ProviderError
from kai_core.types import Message, ResponseDone, TextDelta, ToolCall
from kai_models import AnthropicProvider, OllamaProvider, OpenAICompatProvider, ProviderStore


def collect_stream(provider, messages, **kw):
    async def run():
        events = []
        async for ev in provider.stream(messages, **kw):
            events.append(ev)
        return events
    return run()


async def test_ollama_stream_text_tools_and_usage():
    lines = [
        {"message": {"role": "assistant", "content": "مرح"}},
        {"message": {"role": "assistant", "content": "با"}},
        {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "file_manager", "arguments": {"action": "list", "path": "."}}}]}},
        {"done": True, "prompt_eval_count": 12, "eval_count": 8},
    ]
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        body = "\n".join(json.dumps(x) for x in lines) + "\n"
        return httpx.Response(200, content=body.encode("utf-8"))

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    p = OllamaProvider(client=client)
    events = await collect_stream(p, [Message(role="system", content="s"), Message(role="user", content="hi")],
                                  model="qwen2.5:3b", tools=[{"type": "function", "function": {"name": "file_manager"}}])
    text = "".join(e.text for e in events if isinstance(e, TextDelta))
    done = [e for e in events if isinstance(e, ResponseDone)][0].message
    assert text == "مرحبا"
    assert done.content == "مرحبا"
    assert done.tool_calls[0].name == "file_manager" and done.tool_calls[0].arguments == {"action": "list", "path": "."}
    assert done.usage.total_tokens == 20
    assert seen["url"].endswith("/api/chat") and seen["body"]["stream"] is True
    assert seen["body"]["tools"]
    await client.aclose()


async def test_ollama_list_models_and_errors():
    def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen2.5:3b", "size": 2_000_000_000, "details": {"family": "qwen2"}}]})
        return httpx.Response(500, json={"error": "boom"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    p = OllamaProvider(client=client)
    models = await p.list_models()
    assert models[0].id == "qwen2.5:3b" and models[0].local and "GB" in models[0].size
    res = await p.test_connection()
    assert res["ok"] is True
    await client.aclose()

    def fail(request):
        raise httpx.ConnectError("connection refused", request=request)

    client2 = httpx.AsyncClient(transport=httpx.MockTransport(fail))
    p2 = OllamaProvider(base_url="http://127.0.0.1:9", client=client2)
    with pytest.raises(ProviderError) as exc:
        await p2.list_models()
    assert exc.value.code == "provider_unreachable"
    res2 = await p2.test_connection()
    assert res2["ok"] is False and "Ollama" in res2["message"]
    await client2.aclose()


async def test_openai_compatible_stream_tool_calls_and_usage():
    chunks = [
        {"choices": [{"delta": {"role": "assistant", "content": "Hel"}}]},
        {"choices": [{"delta": {"content": "lo"}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1", "type": "function", "function": {"name": "file_manager", "arguments": "{\"action\": "}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "\"list\", \"path\": \".\"}"}}]}}]},
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
        {"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 4, "total_tokens": 13}},
    ]
    body = "".join("data: " + json.dumps(c) + "\n\n" for c in chunks) + "data: [DONE]\n\n"
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        seen["url"] = str(request.url)
        return httpx.Response(200, content=body.encode("utf-8"), headers={"content-type": "text/event-stream"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    p = OpenAICompatProvider("openai", "https://api.openai.com/v1", "sk-test", client=client)
    events = await collect_stream(p, [Message(role="user", content="hi")], model="gpt-x", system="sys")
    text = "".join(e.text for e in events if isinstance(e, TextDelta))
    msg = [e for e in events if isinstance(e, ResponseDone)][0].message
    assert text == "Hello" and msg.content == "Hello"
    assert msg.tool_calls == [ToolCall(id="call_1", name="file_manager", arguments={"action": "list", "path": "."})]
    assert msg.usage.total_tokens == 13
    assert seen["auth"] == "Bearer sk-test"
    assert seen["url"] == "https://api.openai.com/v1/chat/completions"
    assert seen["body"]["messages"][0]["role"] == "system"
    await client.aclose()


async def test_openai_compatible_requires_key_and_lists_models():
    p = OpenAICompatProvider("openai", "https://api.openai.com/v1", "")
    with pytest.raises(ProviderError) as exc:
        await p.list_models()
    assert exc.value.code == "provider_no_key"

    def handler(request):
        assert request.url.path == "/v1/models"
        return httpx.Response(200, json={"data": [{"id": "model-b"}, {"id": "model-a", "name": "Model A"}]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    p2 = OpenAICompatProvider("custom", "https://example.test/v1", "k", default_models=["fallback"], client=client)
    models = await p2.list_models()
    assert [m.id for m in models] == ["model-a", "model-b"]
    res = await p2.test_connection()
    assert res["ok"] is True and res["latency_ms"] is not None
    await client.aclose()


async def test_anthropic_stream_text_and_tool_use():
    events = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 11}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "مرحبا"}},
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": "toolu_1", "name": "system_info"}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": "{\"a\": "}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": "1}"}},
        {"type": "content_block_stop", "index": 1},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 7}},
        {"type": "message_stop"},
    ]
    body = "".join("event: x\ndata: " + json.dumps(e) + "\n\n" for e in events)
    seen = {}

    def handler(request):
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, content=body.encode("utf-8"), headers={"content-type": "text/event-stream"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    p = AnthropicProvider(api_key="sk-ant-test", client=client)
    msgs = [
        Message(role="user", content="hi"),
        Message(role="assistant", content="", tool_calls=[ToolCall(id="t0", name="system_info", arguments={})]),
        Message(role="tool", tool_call_id="t0", name="system_info", content="{}"),
    ]
    events_out = await collect_stream(p, msgs, model="claude-x", tools=[{"type": "function", "function": {"name": "system_info", "description": "d", "parameters": {"type": "object"}}}], system="be nice")
    text = "".join(e.text for e in events_out if isinstance(e, TextDelta))
    msg = [e for e in events_out if isinstance(e, ResponseDone)][0].message
    assert text == "مرحبا"
    assert msg.tool_calls == [ToolCall(id="toolu_1", name="system_info", arguments={"a": 1})]
    assert msg.usage.prompt_tokens == 11 and msg.usage.completion_tokens == 7
    assert seen["headers"]["x-api-key"] == "sk-ant-test"
    assert seen["body"]["system"] == "be nice"
    assert seen["body"]["tools"][0]["input_schema"] == {"type": "object"}
    # tool result was grouped into a user message
    assert seen["body"]["messages"][-1]["role"] == "user"
    assert seen["body"]["messages"][-1]["content"][0]["type"] == "tool_result"
    await client.aclose()

    p2 = AnthropicProvider(api_key="")
    with pytest.raises(ProviderError) as exc:
        await p2.list_models()
    assert exc.value.code == "provider_no_key"


def test_provider_store_masks_and_persists_keys(tmp_path):
    path = tmp_path / "providers.json"
    store = ProviderStore(path)
    ids = {c.id for c in store.all()}
    assert {"ollama", "openai", "openrouter", "anthropic"} <= ids
    store.upsert({"id": "my-endpoint", "kind": "custom", "label": "My Endpoint", "base_url": "https://api.example.com/v1/", "api_key": "sk-super-secret-value-1234", "models": ["m1", "m2"]})
    pub = {p["id"]: p for p in store.export_public()}["my-endpoint"]
    assert "api_key" not in pub and pub["has_key"] is True
    assert "sk-super-secret-value-1234" not in json.dumps(store.export_public())
    assert pub["base_url"] == "https://api.example.com/v1"
    # reload from disk
    store2 = ProviderStore(path)
    cfg = store2.get("my-endpoint")
    assert cfg.api_key == "sk-super-secret-value-1234" and cfg.models == ["m1", "m2"]
    # updating without a key keeps the existing key
    store2.upsert({"id": "my-endpoint", "label": "Renamed", "base_url": "https://api.example.com/v1"})
    assert store2.get("my-endpoint").api_key == "sk-super-secret-value-1234"
    assert store2.get("my-endpoint").label == "Renamed"
    # builtin providers cannot be deleted
    assert store2.delete("openai") is False
    assert store2.delete("my-endpoint") is True
    with pytest.raises(ValueError):
        store2.upsert({"id": "bad id!"})
