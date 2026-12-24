"""Anthropic Messages API provider (streaming + tool use)."""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Any, AsyncIterator

import httpx

from kai_core.errors import ProviderError
from kai_core.types import Message, ModelInfo, ModelResponse, ResponseDone, StreamEvent, TextDelta, ToolCall, Usage

ANTHROPIC_VERSION = "2023-06-01"


class AnthropicProvider:
    supports_cache_plan = True

    def __init__(self, name: str = "anthropic", base_url: str = "https://api.anthropic.com",
                 api_key: str = "", timeout: float = 300.0, client: httpx.AsyncClient | None = None,
                 api_keys: list[str] | None = None) -> None:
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
        self._client = client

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
        return {
            "content-type": "application/json",
            "anthropic-version": ANTHROPIC_VERSION,
            "x-api-key": self.api_key,
        }

    def _check_key(self) -> None:
        if not self.api_key:
            raise ProviderError(f"API key is not configured for '{self.name}'", code="provider_no_key")

    def _to_anthropic(self, messages: list[Message]) -> tuple[str, list[dict[str, Any]]]:
        system_parts: list[str] = []
        converted: list[dict[str, Any]] = []
        pending_tool_results: list[dict[str, Any]] = []

        def flush_tool_results() -> None:
            if pending_tool_results:
                converted.append({"role": "user", "content": list(pending_tool_results)})
                pending_tool_results.clear()

        for m in messages:
            if m.role == "system":
                if m.content:
                    system_parts.append(m.content)
                continue
            if m.role == "tool":
                pending_tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": m.tool_call_id or "",
                    "content": m.content or "",
                })
                continue
            flush_tool_results()
            if m.role == "assistant":
                blocks: list[dict[str, Any]] = []
                if m.content:
                    blocks.append({"type": "text", "text": m.content})
                for tc in m.tool_calls:
                    blocks.append({"type": "tool_use", "id": tc.id, "name": tc.name, "input": tc.arguments})
                if not blocks:
                    blocks.append({"type": "text", "text": ""})
                converted.append({"role": "assistant", "content": blocks})
            else:
                converted.append({"role": "user", "content": m.content or ""})
        flush_tool_results()
        while converted and converted[0]["role"] != "user":
            converted.pop(0)
        if not converted:
            converted = [{"role": "user", "content": "…"}]
        return "\n\n".join(system_parts), converted

    async def stream(
        self, messages: list[Message], *, model: str, tools: list[dict[str, Any]] | None = None,
        system: str | None = None, temperature: float = 0.7, max_tokens: int = 2048,
        cancel_event: Any | None = None, cache_plan: dict[str, Any] | None = None,
    ) -> AsyncIterator[StreamEvent]:
        self._check_key()
        system_text, converted = self._to_anthropic(messages)
        if system and system_text and system not in system_text:
            system_text = system_text + "\n\n" + system
        elif system and not system_text:
            system_text = system
        payload: dict[str, Any] = {
            "model": model, "messages": converted, "max_tokens": max_tokens,
            "temperature": temperature, "stream": True,
        }
        cache_on = bool(cache_plan and cache_plan.get("enabled") and cache_plan.get("anthropic_cache"))
        if system_text:
            if cache_on:
                payload["system"] = [{"type": "text", "text": system_text,
                                      "cache_control": {"type": "ephemeral"}}]
            else:
                payload["system"] = system_text
        if tools:
            tool_payload = [
                {"name": t["function"]["name"], "description": t["function"].get("description", ""),
                 "input_schema": t["function"].get("parameters") or {"type": "object", "properties": {}}}
                for t in tools
            ]
            if cache_on and tool_payload:
                tool_payload[-1] = {**tool_payload[-1], "cache_control": {"type": "ephemeral"}}
            payload["tools"] = tool_payload
        timeout_val = None if self.timeout is None else httpx.Timeout(self.timeout, connect=10.0)
        client = self._client if self._client is not None else httpx.AsyncClient(timeout=timeout_val)
        content = ""
        usage = Usage()
        tool_calls: list[ToolCall] = []
        current: dict[int, dict[str, Any]] = {}
        tried_keys = 1
        rotations = 0
        try:
            while True:
                content = ""
                usage = Usage()
                tool_calls = []
                current = {}
                async with client.stream("POST", f"{self.base_url}/v1/messages", json=payload,
                                         headers=self._headers()) as resp:
                    status = resp.status_code
                    if status >= 400:
                        body = (await resp.aread()).decode("utf-8", "replace")
                        if (status in (401, 403, 429) or status >= 500) and tried_keys < len(self.api_keys) and self._rotate_key():
                            tried_keys += 1
                            rotations += 1
                            await asyncio.sleep(min(0.5, 0.05 * rotations))
                            continue
                        code = "provider_auth_error" if status in (401, 403) else "provider_http_error"
                        raise ProviderError(f"Anthropic error {status}: {self._safe_body(body)}", code=code)
                    async for raw in resp.aiter_lines():
                        if cancel_event is not None and cancel_event.is_set():
                            break
                        line = raw.strip()
                        if not line.startswith("data:"):
                            continue
                        try:
                            data = json.loads(line[5:].strip())
                        except Exception:
                            continue
                        etype = data.get("type")
                        if etype == "error":
                            err = data.get("error") or {}
                            raise ProviderError(f"Anthropic error: {err.get('message') or 'unknown'}", code="provider_error")
                        if etype == "message_start":
                            u = (data.get("message") or {}).get("usage") or {}
                            usage.prompt_tokens = int(u.get("input_tokens") or 0)
                        elif etype == "content_block_start":
                            idx = int(data.get("index", 0))
                            cb = data.get("content_block") or {}
                            if cb.get("type") == "tool_use":
                                current[idx] = {"id": cb.get("id") or f"call_{uuid.uuid4().hex[:10]}",
                                                "name": cb.get("name") or "", "json": ""}
                            elif cb.get("type") == "text" and cb.get("text"):
                                content += cb["text"]
                                yield TextDelta(text=cb["text"])
                        elif etype == "content_block_delta":
                            idx = int(data.get("index", 0))
                            delta = data.get("delta") or {}
                            if delta.get("type") == "text_delta" and delta.get("text"):
                                content += delta["text"]
                                yield TextDelta(text=delta["text"])
                            elif delta.get("type") == "input_json_delta":
                                if idx in current:
                                    current[idx]["json"] += delta.get("partial_json") or ""
                        elif etype == "content_block_stop":
                            idx = int(data.get("index", 0))
                            slot = current.pop(idx, None)
                            if slot and slot["name"]:
                                try:
                                    args = json.loads(slot["json"] or "{}")
                                except Exception:
                                    args = {"_raw": slot["json"]}
                                if not isinstance(args, dict):
                                    args = {"value": args}
                                tool_calls.append(ToolCall(id=slot["id"], name=slot["name"], arguments=args))
                        elif etype == "message_delta":
                            u = data.get("usage") or {}
                            if u.get("output_tokens") is not None:
                                usage.completion_tokens = int(u["output_tokens"])
                break
        except httpx.ConnectError as e:
            raise ProviderError(f"cannot reach Anthropic at {self.base_url}", code="provider_unreachable") from e
        except httpx.TimeoutException as e:
            raise ProviderError("Anthropic request timed out", code="provider_timeout") from e
        except httpx.HTTPError as e:
            raise ProviderError(f"Anthropic network error: {type(e).__name__}", code="provider_network_error") from e
        finally:
            if self._client is None:
                await client.aclose()
        usage.total_tokens = usage.prompt_tokens + usage.completion_tokens
        yield ResponseDone(message=ModelResponse(content=content, tool_calls=tool_calls, usage=usage,
                                                 finish_reason="tool_calls" if tool_calls else "stop"))

    async def list_models(self) -> list[ModelInfo]:
        self._check_key()
        client = self._client if self._client is not None else httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=8.0))
        tried = 1
        rotations = 0
        try:
            while True:
                resp = await client.get(f"{self.base_url}/v1/models", headers=self._headers())
                if resp.status_code >= 400:
                    status = resp.status_code
                    if (status in (401, 403, 429) or status >= 500) and tried < len(self.api_keys) and self._rotate_key():
                        tried += 1
                        rotations += 1
                        await asyncio.sleep(min(0.5, 0.05 * rotations))
                        continue
                    code = "provider_auth_error" if status in (401, 403) else "provider_http_error"
                    raise ProviderError(f"Anthropic error {status}", code=code)
                data = resp.json()
                return [ModelInfo(provider=self.name, id=str(m["id"]), label=str(m.get("display_name") or m["id"]), local=False)
                        for m in data.get("data") or [] if m.get("id")]
        except httpx.HTTPError as e:
            raise ProviderError(f"Anthropic network error: {type(e).__name__}", code="provider_network_error") from e
        finally:
            if self._client is None:
                await client.aclose()

    async def test_connection(self) -> dict[str, Any]:
        started = time.monotonic()
        try:
            models = await self.list_models()
            return {"ok": True, "message": f"Connected to Anthropic. {len(models)} model(s) available.",
                    "latency_ms": int((time.monotonic() - started) * 1000)}
        except Exception as e:
            return {"ok": False, "message": getattr(e, "message", str(e)), "latency_ms": None}
