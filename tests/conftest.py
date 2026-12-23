"""Shared pytest fixtures for KAI tests."""
from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator

import pytest

from kai_core.types import Message, ModelInfo, ModelResponse, ResponseDone, StreamEvent, TextDelta, ToolCall, Usage


class ScriptedProvider:
    """A deterministic fake model provider.

    script: list of ModelResponse | callable(messages, tools) -> ModelResponse
    """

    def __init__(self, script: list[Any] | None = None, name: str = "fake") -> None:
        self.name = name
        self.script = list(script or [])
        self.calls: list[dict[str, Any]] = []

    async def stream(self, messages: list[Message], *, model: str, tools: list[dict[str, Any]] | None = None,
                     system: str | None = None, temperature: float = 0.7, max_tokens: int = 2048,
                     cancel_event: Any | None = None) -> AsyncIterator[StreamEvent]:
        self.calls.append({"messages": messages, "model": model, "tools": tools, "system": system})
        if not self.script:
            resp = ModelResponse(content="(no script)")
        else:
            item = self.script.pop(0)
            resp = item(messages, tools) if callable(item) else item
        # stream text in small chunks like a real provider
        text = resp.content or ""
        for i in range(0, len(text), 4):
            yield TextDelta(text=text[i:i + 4])
            await asyncio.sleep(0)
        yield ResponseDone(message=resp)

    async def list_models(self) -> list[ModelInfo]:
        return [ModelInfo(provider=self.name, id="fake-1", label="fake-1", local=True)]

    async def test_connection(self) -> dict[str, Any]:
        return {"ok": True, "message": "fake provider ready", "latency_ms": 1}


@pytest.fixture
def scripted_provider() -> ScriptedProvider:
    return ScriptedProvider()


@pytest.fixture
def tmp_workspace(tmp_path):
    ws = tmp_path / "workspace"
    ws.mkdir()
    return ws


@pytest.fixture
def container(tmp_path, tmp_workspace):
    from kai_api.container import AppContainer

    c = AppContainer(data_dir=tmp_path / "data", workspace=tmp_workspace, start_scheduler=False)
    c.router.register("fake", ScriptedProvider())
    c.router.set_active("fake", "fake-1")
    c.settings["active_provider"] = "fake"
    c.settings["active_model"] = "fake-1"
    yield c
    try:
        import asyncio as _asyncio
        if getattr(c, "mcp", None) is not None:
            try:
                _asyncio.run(c.mcp.close())
            except Exception:
                pass
        if getattr(c, "goal_runner", None) is not None:
            try:
                _asyncio.run(c.goal_runner.stop_all())
            except Exception:
                pass
        if getattr(c, "plan_runner", None) is not None:
            try:
                _asyncio.run(c.plan_runner.stop_all())
            except Exception:
                pass
        if getattr(c, "plans", None) is not None:
            c.plans.close()
        if getattr(c, "bots", None) is not None:
            c.bots.close()
        c.memory.close()
        c.scheduler_store.close()
    except Exception:
        pass
