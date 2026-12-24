"""OpenAI-compatible provider: OpenAI, OpenRouter and any custom /v1 endpoint."""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Any, AsyncIterator

import httpx

from kai_core.errors import ProviderError
from kai_core.types import Message, ModelInfo, ModelResponse, ResponseDone, StreamEvent, TextDelta, ToolCall, Usage


class OpenAICompatProvider:
    supports_prompt_cache_key = True

    def __init__(self, name: str, base_url: str, api_key: str = "", *, timeout: float = 300.0,
                 default_models: list[str] | None = None, require_key: bool = True,
                 extra_headers: dict[str, str] | None = None, client: httpx.AsyncClient | None = None,
                 send_stream_options: bool = True, api_keys: list[str] | None = None,
                 prompt_cache_key_enabled: bool = False) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        keys: list[str] = []
        for k in ([api_key] + list(api_keys or [])):
            if isinstance(k, str) and k.strip() and k.strip() not in keys:
                keys.append(k.strip())
        self.api_keys = keys
        self._key_index = 0
        self.api_key = keys[0] if keys else api_key
        self.timeout = timeout
        self.default_models = default_models or []
        self.require_key = require_key
        self.extra_headers = extra_headers or {}
        self._client = client
        self.send_stream_options = send_stream_options
        self.prompt_cache_key_enabled = bool(prompt_cache_key_enabled)

    def _rotate_key(self) -> bool:
        if len(self.api_keys) <= 1:
            return False
        self._key_index = (self._key_index + 1) % len(self.api_keys)
        self.api_key = self.api_keys[self._key_index]
        return True

    def _safe_body(self, body: str) -> str:
        text = str(body or "")
        for key in self.api_keys:
            if key:
                text = text.replace(key, "[REDACTED]")
        return text[:300]

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json", **self.extra_headers}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def _check_key(self) -> None:
        if self.require_key and not self.api_key:
            raise ProviderError(f"API key is not configured for '{self.name}'", code="provider_no_key")

    def _to_openai_messages(self, messages: list[Message], system: str | None) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if system and not any(m.role == "system" for m in messages):
            out.append({"role": "system", "content": system})
        for m in messages:
            if m.role == "tool":
                out.append({"role": "tool", "tool_call_id": m.tool_call_id or "", "content": m.content or ""})
            elif m.role == "assistant" and m.tool_calls:
                out.append({
                    "role": "assistant",
                    "content": m.content or None,
                    "tool_calls": [
                        {"id": tc.id, "type": "function",
                         "function": {"name": tc.name, "arguments": json.dumps(tc.arguments, ensure_ascii=False)}}
                        for tc in m.tool_calls
                    ],
                })
            else:
                out.append({"role": m.role, "content": m.content or ""})
        return out

    async def stream(
        self, messages: list[Message], *, model: str, tools: list[dict[str, Any]] | None = None,
        system: str | None = None, temperature: float = 0.7, max_tokens: int = 2048,
        cancel_event: Any | None = None, cache_plan: dict[str, Any] | None = None,
    ) -> AsyncIterator[StreamEvent]:
        self._check_key()
        payload: dict[str, Any] = {
            "model": model,
            "messages": self._to_openai_messages(messages, system),
            "stream": True,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
        if self.send_stream_options:
            payload["stream_options"] = {"include_usage": True}
        if (self.prompt_cache_key_enabled and cache_plan and cache_plan.get("enabled")
                and cache_plan.get("cache_key")):
            payload["prompt_cache_key"] = str(cache_plan["cache_key"])
        content = ""
        calls: dict[int, dict[str, Any]] = {}
        usage = Usage()
        finish_reason = "stop"
        timeout_val = None if self.timeout is None else httpx.Timeout(self.timeout, connect=10.0)
        client = self._client if self._client is not None else httpx.AsyncClient(timeout=timeout_val)
        tried_keys = 1
        rotations = 0
        try:
            attempt = 0
            while True:
                async with client.stream("POST", f"{self.base_url}/chat/completions", json=payload,
                                         headers=self._headers()) as resp:
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode("utf-8", "replace")
                        status = resp.status_code
                        if (status in (401, 403, 429) or status >= 500) and tried_keys < len(self.api_keys) and self._rotate_key():
                            tried_keys += 1
                            rotations += 1
                            content = ""
                            calls = {}
                            usage = Usage()
                            finish_reason = "stop"
                            await asyncio.sleep(min(0.5, 0.05 * rotations))
                            continue
                        # Many OpenAI-compatible servers reject unknown top-level fields
                        # such as stream_options; retry once without it before failing.
                        if attempt == 0 and "stream_options" in payload and "stream_options" in body.lower():
                            payload.pop("stream_options", None)
                            attempt += 1
                            continue
                        if attempt == 0 and "prompt_cache_key" in payload and "prompt_cache_key" in body.lower():
                            payload.pop("prompt_cache_key", None)
                            attempt += 1
                            continue
                        code = "provider_auth_error" if status in (401, 403) else "provider_http_error"
                        raise ProviderError(f"provider '{self.name}' error {status}: {self._safe_body(body)}", code=code)
                    async for raw in resp.aiter_lines():
                        if cancel_event is not None and cancel_event.is_set():
                            break
                        line = raw.strip()
                        if not line or line.startswith(":") or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            data = json.loads(data_str)
                        except Exception:
                            continue
                        if data.get("error"):
                            err = data["error"]
                            raise ProviderError(f"{self.name}: {err.get('message') if isinstance(err, dict) else err}", code="provider_error")
                        if data.get("usage"):
                            u = data["usage"]
                            usage = Usage(int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0), int(u.get("total_tokens") or 0))
                        choices = data.get("choices") or []
                        if not choices:
                            continue
                        choice = choices[0]
                        delta = choice.get("delta") or {}
                        text = delta.get("content")
                        if isinstance(text, list):  # some providers send content parts
                            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
                        if text:
                            content += text
                            yield TextDelta(text=text)
                        for tcd in delta.get("tool_calls") or []:
                            idx = int(tcd.get("index", 0))
                            slot = calls.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                            if tcd.get("id"):
                                slot["id"] = tcd["id"]
                            fn = tcd.get("function") or {}
                            if fn.get("name"):
                                slot["name"] += fn["name"]
                            if fn.get("arguments"):
                                slot["arguments"] += fn["arguments"]
                        if choice.get("finish_reason"):
                            finish_reason = str(choice["finish_reason"])
                break
        except httpx.ConnectError as e:
            raise ProviderError(f"cannot reach provider '{self.name}' at {self.base_url}", code="provider_unreachable") from e
        except httpx.TimeoutException as e:
            raise ProviderError(f"provider '{self.name}' timed out", code="provider_timeout") from e
        except httpx.HTTPError as e:
            raise ProviderError(f"provider '{self.name}' network error: {type(e).__name__}", code="provider_network_error") from e
        finally:
            if self._client is None:
                await client.aclose()

        tool_calls: list[ToolCall] = []
        for idx in sorted(calls):
            slot = calls[idx]
            if not slot["name"]:
                continue
            try:
                args = json.loads(slot["arguments"] or "{}")
            except Exception:
                args = {"_raw": slot["arguments"]}
            if not isinstance(args, dict):
                args = {"value": args}
            tool_calls.append(ToolCall(id=slot["id"] or f"call_{uuid.uuid4().hex[:10]}", name=slot["name"], arguments=args))
        yield ResponseDone(message=ModelResponse(content=content, tool_calls=tool_calls, usage=usage, finish_reason=finish_reason))

    async def list_models(self) -> list[ModelInfo]:
        self._check_key()
        client = self._client if self._client is not None else httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=8.0))
        tried = 1
        rotations = 0
        try:
            while True:
                resp = await client.get(f"{self.base_url}/models", headers=self._headers())
                if resp.status_code >= 400:
                    status = resp.status_code
                    if (status in (401, 403, 429) or status >= 500) and tried < len(self.api_keys) and self._rotate_key():
                        tried += 1
                        rotations += 1
                        await asyncio.sleep(min(0.5, 0.05 * rotations))
                        continue
                    if self.default_models:
                        return [ModelInfo(provider=self.name, id=m, local=False) for m in self.default_models]
                    code = "provider_auth_error" if status in (401, 403) else "provider_http_error"
                    raise ProviderError(f"provider '{self.name}' error {status}", code=code)
                data = resp.json()
                items = data.get("data") if isinstance(data, dict) else data
                out = []
                for it in items or []:
                    if isinstance(it, dict) and it.get("id"):
                        out.append(ModelInfo(provider=self.name, id=str(it["id"]), label=str(it.get("name") or it["id"]), local=False))
                if not out and self.default_models:
                    out = [ModelInfo(provider=self.name, id=m, local=False) for m in self.default_models]
                return sorted(out, key=lambda x: x.id)
        except httpx.ConnectError as e:
            raise ProviderError(f"cannot reach provider '{self.name}' at {self.base_url}", code="provider_unreachable") from e
        except httpx.TimeoutException as e:
            raise ProviderError(f"provider '{self.name}' timed out", code="provider_timeout") from e
        except httpx.HTTPError as e:
            raise ProviderError(f"provider '{self.name}' network error: {type(e).__name__}", code="provider_network_error") from e
        finally:
            if self._client is None:
                await client.aclose()

    async def test_connection(self) -> dict[str, Any]:
        started = time.monotonic()
        try:
            models = await self.list_models()
            return {"ok": True, "message": f"Connected to {self.name}. {len(models)} model(s) available.",
                    "latency_ms": int((time.monotonic() - started) * 1000)}
        except Exception as e:
            return {"ok": False, "message": getattr(e, "message", str(e)), "latency_ms": None}
