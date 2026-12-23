"""Live Ollama tests. Skipped unless KAI_TEST_OLLAMA=1 (requires a running Ollama server).

Optional env:
  KAI_TEST_MODEL      model name to chat with (default: first model reported by /api/tags)
  KAI_OLLAMA_URL      default http://127.0.0.1:11434
"""
from __future__ import annotations

import os

import pytest

from kai_core import ContextManager, ModelRouter, PermissionEngine
from kai_core.types import Message, ResponseDone, TextDelta
from kai_models import OllamaProvider

pytestmark = pytest.mark.skipif(os.environ.get("KAI_TEST_OLLAMA") != "1", reason="set KAI_TEST_OLLAMA=1 to run live Ollama tests")


async def test_ollama_live_list_and_stream():
    p = OllamaProvider(base_url=os.environ.get("KAI_OLLAMA_URL", "http://127.0.0.1:11434"))
    res = await p.test_connection()
    assert res["ok"], res
    models = await p.list_models()
    assert models, "no local models installed"
    model = os.environ.get("KAI_TEST_MODEL") or models[0].id
    text = ""
    done = None
    async for ev in p.stream([Message(role="user", content="قل كلمة: مرحبا")], model=model, max_tokens=64, temperature=0.0):
        if isinstance(ev, TextDelta):
            text += ev.text
        elif isinstance(ev, ResponseDone):
            done = ev.message
    assert done is not None
    assert done.content.strip()
    assert done.usage.total_tokens > 0


async def test_ollama_live_agent_tool_call():
    from kai_api.container import AppContainer
    import tempfile

    data = tempfile.mkdtemp()
    c = AppContainer(data, start_scheduler=False)
    p = OllamaProvider(base_url=os.environ.get("KAI_OLLAMA_URL", "http://127.0.0.1:11434"))
    models = await p.list_models()
    model = os.environ.get("KAI_TEST_MODEL") or models[0].id
    c.router.register("ollama", p)
    c.set_active_model("ollama", model)
    result = await c.chat_once("live-test", "استخدم أداة file_manager لعرض محتويات مجلد العمل، ثم أخبرني بما رأيته.", agent_mode=True)
    tool_names = [e.get("name") for e in result["events"] if e["type"] == "tool_call"]
    assert "file_manager" in tool_names, result
    assert result["content"].strip()
    c.memory.close()
    c.scheduler_store.close()
