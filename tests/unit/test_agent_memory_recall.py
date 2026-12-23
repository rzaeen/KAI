"""AgentLoop memory recall wiring, scope isolation and memory_recall_tokens setting."""
from __future__ import annotations

import json

import pytest

from kai_core import AgentLoop, ModelRouter, PermissionEngine
from kai_core.types import Message, ModelResponse
from kai_memory import MemoryStore
from kai_tools import create_default_registry
from tests.conftest import ScriptedProvider


class RecordingMemory:
    """Minimal alternate memory backend exposing build_recall_pack."""

    def __init__(self, items=None):
        self.items = items or [{"id": 1, "content": "MEMORY_PACK_ITEM", "kind": "fact", "scope": "global", "tags": "", "score": 1.0}]
        self.calls = []
        self.messages = []

    def ensure_session(self, session_id, title="New chat", source="chat"):
        pass

    def get_messages(self, session_id, limit=None):
        return []

    def set_title_if_empty(self, session_id, title):
        pass

    def add_message(self, session_id, message):
        self.messages.append(message)
        return 1

    def build_recall_pack(self, query, **kwargs):
        self.calls.append({"query": query, **kwargs})
        return {"items": list(self.items), "used_tokens": 5, "budget": kwargs.get("token_budget", 600), "discarded": []}


class LegacyMemory:
    """Alternate backend without build_recall_pack (legacy search_memories fallback)."""

    def __init__(self):
        self.search_calls = []

    def ensure_session(self, session_id, title="New chat", source="chat"):
        pass

    def get_messages(self, session_id, limit=None):
        return []

    def set_title_if_empty(self, session_id, title):
        pass

    def add_message(self, session_id, message):
        return 1

    def search_memories(self, query, limit=5):
        self.search_calls.append((query, limit))
        return [{"content": "LEGACY_MEMORY_ITEM"}]


def make_loop(provider, memory, **kw):
    workspace = kw.pop("workspace", ".")
    router = ModelRouter()
    router.register("fake", provider)
    router.set_active("fake", "fake-1")
    return AgentLoop(
        router=router,
        tools=create_default_registry(),
        memory=memory,
        permissions=PermissionEngine(workspace=workspace),
        workspace=workspace,
        **kw,
    )


@pytest.mark.asyncio
async def test_agent_loop_calls_build_recall_pack_with_context_and_budget(tmp_path):
    memory = RecordingMemory()
    provider = ScriptedProvider([ModelResponse(content="ok")])
    loop = make_loop(provider, memory, workspace=str(tmp_path), memory_recall_tokens=1500)
    events = [ev async for ev in loop.run("sess-recall", "write a python function")]
    assert events[-1]["type"] == "done"
    assert memory.calls
    call = memory.calls[0]
    assert call["query"] == "write a python function"
    assert call["token_budget"] == 1500
    assert call["session_id"] == "sess-recall"
    assert call["workspace"] == str(tmp_path)
    assert call["task_class"] == "code"
    system = provider.calls[0]["system"]
    assert "MEMORY_PACK_ITEM" in system
    assert "unused" not in system


@pytest.mark.asyncio
async def test_agent_loop_clamps_recall_tokens_and_passes_setting_override(tmp_path):
    for value, expected in ((1, 100), (99999, 4000), ("bad", 600), (600, 600)):
        memory = RecordingMemory()
        provider = ScriptedProvider([ModelResponse(content="ok")])
        loop = make_loop(provider, memory, workspace=str(tmp_path), memory_recall_tokens=value)
        assert loop.memory_recall_tokens == expected
        await collect(loop, "s", "hello")
        assert memory.calls[0]["token_budget"] == expected


async def collect(loop, session_id, text, **kw):
    return [ev async for ev in loop.run(session_id, text, **kw)]


@pytest.mark.asyncio
async def test_legacy_memory_backend_fallback_still_works(tmp_path):
    memory = LegacyMemory()
    provider = ScriptedProvider([ModelResponse(content="ok")])
    loop = make_loop(provider, memory, workspace=str(tmp_path), memory_recall_tokens=600, memory_top_k=3)
    events = await collect(loop, "s", "hello")
    assert events[-1]["type"] == "done"
    assert memory.search_calls == [("hello", 3)]
    assert "LEGACY_MEMORY_ITEM" in provider.calls[0]["system"]


@pytest.mark.asyncio
async def test_real_memory_scope_isolation_and_budget_in_agent_loop(tmp_path):
    mem = MemoryStore(tmp_path / "mem.db")
    try:
        spec = "المستخدم يفضل marker_scope_alpha في العمل"
        mem.add_memory(spec, kind="preference", scope="session", session_id="s-alpha")
        mem.add_memory("معلومة marker_scope_alpha للمشروع", kind="fact", scope="project",
                       project_path=str(tmp_path))
        mem.add_memory("معلومة marker_scope_alpha عامة", kind="fact", scope="global")
        long_text = "طويل marker_scope_alpha " + ("بيانات " * 120)
        mem.add_memory(long_text, kind="fact", scope="global")

        provider = ScriptedProvider([ModelResponse(content="ok")])
        loop = make_loop(provider, mem, workspace=str(tmp_path), memory_recall_tokens=150)
        await collect(loop, "s-alpha", "marker_scope_alpha")
        system_alpha = provider.calls[0]["system"]
        assert "marker_scope_alpha في العمل" in system_alpha
        assert "marker_scope_alpha للمشروع" in system_alpha
        assert "marker_scope_alpha عامة" in system_alpha
        assert "طويل marker_scope_alpha" not in system_alpha  # over token budget

        provider2 = ScriptedProvider([ModelResponse(content="ok")])
        loop2 = make_loop(provider2, mem, workspace=str(tmp_path), memory_recall_tokens=150)
        await collect(loop2, "s-beta", "marker_scope_alpha")
        system_beta = provider2.calls[0]["system"]
        assert "marker_scope_alpha في العمل" not in system_beta  # session isolation
        assert "marker_scope_alpha للمشروع" in system_beta
        assert "marker_scope_alpha عامة" in system_beta
    finally:
        mem.close()


def test_memory_recall_tokens_setting_clamp_persist_and_ignore_invalid(tmp_path):
    from kai_api.container import AppContainer, DEFAULT_SETTINGS, EDITABLE_SETTINGS

    assert DEFAULT_SETTINGS["memory_recall_tokens"] == 600
    assert "memory_recall_tokens" in EDITABLE_SETTINGS
    data = tmp_path / "data"
    ws = tmp_path / "ws"
    c = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        assert c.settings["memory_recall_tokens"] == 600
        assert c.update_settings({"memory_recall_tokens": 800})["memory_recall_tokens"] == 800
        disk = json.loads((data / "settings.json").read_text(encoding="utf-8"))
        assert disk["memory_recall_tokens"] == 800
        assert c.update_settings({"memory_recall_tokens": 50})["memory_recall_tokens"] == 100
        assert c.update_settings({"memory_recall_tokens": 9999})["memory_recall_tokens"] == 4000
        assert c.update_settings({"memory_recall_tokens": 700})["memory_recall_tokens"] == 700
        for bad in ("abc", None, True, [1], {"x": 1}):
            assert c.update_settings({"memory_recall_tokens": bad})["memory_recall_tokens"] == 700
        loop = c.make_loop()
        assert loop.memory_recall_tokens == 700
        loop2 = c.make_loop(memory_recall_tokens=250)
        assert loop2.memory_recall_tokens == 250
    finally:
        c.bots.close()
        c.memory.close()
        c.scheduler_store.close()

    c2 = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        assert c2.settings["memory_recall_tokens"] == 700
    finally:
        c2.bots.close()
        c2.memory.close()
        c2.scheduler_store.close()

    # invalid persisted value falls back safely to the default
    (data / "settings.json").write_text(json.dumps({"memory_recall_tokens": "not-an-int"}), encoding="utf-8")
    c3 = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        assert c3.settings["memory_recall_tokens"] == 600
    finally:
        c3.bots.close()
        c3.memory.close()
        c3.scheduler_store.close()
