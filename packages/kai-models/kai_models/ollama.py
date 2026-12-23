"""Ollama provider: local model discovery and streaming chat with tool calling."""
from __future__ import annotations

import json
import time
import uuid
from typing import Any, AsyncIterator

import httpx

from kai_core.errors import ProviderError
from kai_core.types import Message, ModelInfo, ModelResponse, ResponseDone, StreamEvent, TextDelta, ToolCall, Usage


def _fmt_size(n: int | None) -> str:
    if not n:
        return ""
    gb = n / 1e9
    return f"{gb:.1f} GB" if gb >= 1 else f"{n / 1e6:.0f} MB"


class OllamaProvider:
    def __init__(self, name: str = "ollama", base_url: str = "http://127.0.0.1:11434",
                 api_key: str = "", timeout: float = 300.0, client: httpx.AsyncClient | None = None,
                 num_ctx: int | None = None) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._client = client
        # Ollama defaults num_ctx to a small window and silently truncates longer
        # prompts; send an explicit window when the user configured one.
        self.num_ctx = int(num_ctx) if num_ctx else None

    def _http(self) -> httpx.AsyncClient:
        if self._client is not None:
            return self._client
        return httpx.AsyncClient(timeout=httpx.Timeout(self.timeout, connect=5.0))

    def _to_ollama_messages(self, messages: list[Message]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in messages:
            item: dict[str, Any] = {"role": m.role, "content": m.content or ""}
            if m.role == "assistant" and m.tool_calls:
                item["tool_calls"] = [
                    {"function": {"name": tc.name, "arguments": tc.arguments}} for tc in m.tool_calls
                ]
            if m.role == "tool" and m.name:
                item["tool_name"] = m.name
            out.append(item)
        return out

    async def stream(
        self, messages: list[Message], *, model: str, tools: list[dict[str, Any]] | None = None,
        system: str | None = None, temperature: float = 0.7, max_tokens: int = 2048,
        cancel_event: Any | None = None,
    ) -> AsyncIterator[StreamEvent]:
        msgs = self._to_ollama_messages(messages)
        payload: dict[str, Any] = {
            "model": model,
            "messages": msgs,
            "stream": True,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        if self.num_ctx and self.num_ctx > 0:
            payload["options"]["num_ctx"] = self.num_ctx
        if tools:
            payload["tools"] = tools
        content = ""
        tool_calls: list[ToolCall] = []
        usage = Usage()
        timeout_val = None if self.timeout is None else httpx.Timeout(self.timeout, connect=5.0)
        client = self._client if self._client is not None else httpx.AsyncClient(timeout=timeout_val)
        try:
            async with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as resp:
                if resp.status_code >= 400:
                    body = (await resp.aread()).decode("utf-8", "replace")
                    raise ProviderError(f"Ollama error {resp.status_code}: {body[:300]}", code="provider_http_error")
                async for line in resp.aiter_lines():
                    if cancel_event is not None and cancel_event.is_set():
                        break
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except Exception:
                        continue
                    if data.get("error"):
                        raise ProviderError(f"Ollama error: {data['error']}", code="provider_error")
                    msg = data.get("message") or {}
                    text = msg.get("content") or ""
                    if text:
                        content += text
                        yield TextDelta(text=text)
                    for tc in msg.get("tool_calls") or []:
                        fn = tc.get("function") or {}
                        args = fn.get("arguments")
                        if isinstance(args, str):
                            try:
                                args = json.loads(args or "{}")
                            except Exception:
                                args = {}
                        if not isinstance(args, dict):
                            args = {}
                        tool_calls.append(ToolCall(
                            id=str(tc.get("id") or f"call_{uuid.uuid4().hex[:10]}"),
                            name=str(fn.get("name") or ""),
                            arguments=args,
                        ))
                    if data.get("done"):
                        prompt_n = int(data.get("prompt_eval_count") or 0)
                        eval_n = int(data.get("eval_count") or 0)
                        usage = Usage(prompt_n, eval_n, prompt_n + eval_n)
        except httpx.ConnectError as e:
            raise ProviderError(
                f"cannot reach Ollama at {self.base_url}. Is Ollama running? ({e})",
                code="provider_unreachable",
            ) from e
        except httpx.TimeoutException as e:
            raise ProviderError(f"Ollama timed out: {e}", code="provider_timeout") from e
        except httpx.HTTPError as e:
            raise ProviderError(f"Ollama network error: {type(e).__name__}", code="provider_network_error") from e
        finally:
            if self._client is None:
                await client.aclose()
        yield ResponseDone(message=ModelResponse(content=content, tool_calls=tool_calls, usage=usage, finish_reason="tool_calls" if tool_calls else "stop"))

    async def list_models(self) -> list[ModelInfo]:
        client = self._http()
        try:
            resp = await client.get(f"{self.base_url}/api/tags", timeout=5.0)
            if resp.status_code >= 400:
                raise ProviderError(f"Ollama error {resp.status_code}", code="provider_http_error")
            data = resp.json()
            out = []
            for m in data.get("models") or []:
                details = m.get("details") or {}
                out.append(ModelInfo(
                    provider=self.name, id=str(m.get("name") or m.get("model")), label=str(m.get("name")),
                    size=_fmt_size(m.get("size")), family=str(details.get("family") or ""), local=True,
                ))
            return sorted(out, key=lambda x: x.id)
        except httpx.ConnectError as e:
            raise ProviderError(f"cannot reach Ollama at {self.base_url}", code="provider_unreachable") from e
        except httpx.TimeoutException as e:
            raise ProviderError("Ollama connection timed out", code="provider_timeout") from e
        except httpx.HTTPError as e:
            raise ProviderError(f"Ollama network error: {type(e).__name__}", code="provider_network_error") from e
        finally:
            if self._client is None:
                await client.aclose()

    async def test_connection(self) -> dict[str, Any]:
        started = time.monotonic()
        try:
            models = await self.list_models()
            latency = int((time.monotonic() - started) * 1000)
            return {"ok": True, "message": f"Connected. {len(models)} local model(s) available.", "latency_ms": latency}
        except Exception as e:
            return {"ok": False, "message": getattr(e, "message", str(e)), "latency_ms": None}
