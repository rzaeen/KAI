"""AgentLoop routing: chains, fallbacks, explicit/bot overrides and events."""
from __future__ import annotations

import pytest

from kai_core import AgentLoop, ModelRouter, PermissionEngine
from kai_core.types import ModelResponse
from kai_tools import create_default_registry
from tests.conftest import ScriptedProvider


def make_loop(provider, *, routing_enabled=False, routing_chains=None, active_model="fake-1", **kw):
    router = ModelRouter()
    router.register("fake", provider)
    router.set_active("fake", active_model)
    return AgentLoop(
        router=router,
        tools=create_default_registry(),
        permissions=PermissionEngine(workspace="."),
        workspace=".",
        routing_enabled=routing_enabled,
        routing_chains=routing_chains,
        **kw,
    )


@pytest.mark.asyncio
async def test_routing_selects_chain_model_and_emits_route_changed_once(tmp_path):
    provider = ScriptedProvider([ModelResponse(content="مرحبا")])
    loop = make_loop(provider, routing_enabled=True, routing_chains={"code": ["fake:fake-2"]})
    events = [ev async for ev in loop.run("s1", "write a python function")]
    route_events = [ev for ev in events if ev["type"] == "route_changed"]
    assert len(route_events) == 1
    ev = route_events[0]
    assert ev == {
        "type": "route_changed",
        "task_class": "code",
        "provider": "fake",
        "model": "fake-2",
        "reason": ev["reason"],
        "previous_model": "fake-1",
    }
    assert ev["reason"] and "code" in ev["reason"]
    assert provider.calls[0]["model"] == "fake-2"
    done = events[-1]
    assert done["type"] == "done" and done["task_class"] == "code"
    assert events.index(route_events[0]) < events.index(done)
    assert events[0]["type"] == "start"


@pytest.mark.asyncio
async def test_routing_empty_chain_stays_on_current_model_without_event():
    provider = ScriptedProvider([ModelResponse(content="ok")])
    loop = make_loop(provider, routing_enabled=True, routing_chains={"code": []})
    events = [ev async for ev in loop.run("s", "write a python function")]
    assert not [ev for ev in events if ev["type"] == "route_changed"]
    assert provider.calls[0]["model"] == "fake-1"
    assert events[-1]["task_class"] == "code"


@pytest.mark.asyncio
async def test_routing_unavailable_provider_or_model_stays_current_or_next_available():
    provider = ScriptedProvider([ModelResponse(content="ok")])
    loop = make_loop(provider, routing_enabled=True, routing_chains={"code": ["ghost:model"]})
    events = [ev async for ev in loop.run("s", "write a python function")]
    assert not [ev for ev in events if ev["type"] == "route_changed"]
    assert provider.calls[0]["model"] == "fake-1"

    # first entry unavailable (provider missing), second available is chosen
    provider2 = ScriptedProvider([ModelResponse(content="ok")])
    loop2 = make_loop(provider2, routing_enabled=True, routing_chains={"code": ["ghost:model", "fake:fake-2"]})
    events2 = [ev async for ev in loop2.run("s", "write a python function")]
    assert len([ev for ev in events2 if ev["type"] == "route_changed"]) == 1
    assert provider2.calls[0]["model"] == "fake-2"


@pytest.mark.asyncio
async def test_routing_same_current_model_does_not_emit_event():
    provider = ScriptedProvider([ModelResponse(content="ok")])
    loop = make_loop(provider, routing_enabled=True, routing_chains={"code": ["fake:fake-1"]})
    events = [ev async for ev in loop.run("s", "write a python function")]
    assert not [ev for ev in events if ev["type"] == "route_changed"]
    assert provider.calls[0]["model"] == "fake-1"
    assert events[-1]["task_class"] == "code"


@pytest.mark.asyncio
async def test_routing_disabled_keeps_current_model():
    provider = ScriptedProvider([ModelResponse(content="ok")])
    loop = make_loop(provider, routing_enabled=False, routing_chains={"code": ["fake:fake-2"]})
    events = [ev async for ev in loop.run("s", "write a python function")]
    assert not [ev for ev in events if ev["type"] == "route_changed"]
    assert provider.calls[0]["model"] == "fake-1"
    assert events[-1]["task_class"] == "code"


@pytest.mark.asyncio
async def test_explicit_model_override_wins_over_routing():
    provider = ScriptedProvider([ModelResponse(content="ok")])
    loop = make_loop(provider, routing_enabled=True, routing_chains={"code": ["fake:fake-2"]})
    events = [ev async for ev in loop.run("s", "write a python function", model_ref="fake:fake-3")]
    assert not [ev for ev in events if ev["type"] == "route_changed"]
    assert provider.calls[0]["model"] == "fake-3"
    assert events[-1]["task_class"] == "code"

    # a bare explicit model uses the active provider and also bypasses routing
    provider2 = ScriptedProvider([ModelResponse(content="ok")])
    loop2 = make_loop(provider2, routing_enabled=True, routing_chains={"code": ["fake:fake-2"]})
    events2 = [ev async for ev in loop2.run("s", "write code", model_ref="custom-bare-model")]
    assert not [ev for ev in events2 if ev["type"] == "route_changed"]
    assert provider2.calls[0]["model"] == "custom-bare-model"


@pytest.mark.asyncio
async def test_route_changed_emitted_once_for_multi_step_tool_loop():
    from kai_core.types import ToolCall

    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="l1", name="file_manager", arguments={"action": "list", "path": "."})]),
        ModelResponse(tool_calls=[ToolCall(id="l2", name="file_manager", arguments={"action": "list", "path": "."})]),
        ModelResponse(content="done"),
    ])
    loop = make_loop(provider, routing_enabled=True, routing_chains={"tools-heavy": ["fake:tool-model"]})
    events = [ev async for ev in loop.run("s", "read the file and run the command")]
    assert len([ev for ev in events if ev["type"] == "route_changed"]) == 1
    assert provider.calls[0]["model"] == "tool-model"
    assert all(c["model"] == "tool-model" for c in provider.calls)
    assert events[-1]["task_class"] == "tools-heavy"


@pytest.mark.asyncio
async def test_container_make_loop_and_bot_model_priority(container):
    alt = ScriptedProvider([ModelResponse(content="من مزود البوت")])
    container.router.register("alt", alt)
    fake = ScriptedProvider([ModelResponse(content="من التوجيه")])
    container.router.register("fake", fake)
    container.router.set_active("fake", "fake-1")
    container.update_settings({
        "routing_enabled": True,
        "routing_chains": {"code": ["fake:fake-2"]},
    })

    # default bot has no specific model -> routing applies
    loop = container.make_loop()
    assert loop.routing_enabled is True
    assert loop.routing_chains["code"] == ["fake:fake-2"]
    events = [ev async for ev in container.run_chat("s-default", "write a python function")]
    assert [ev for ev in events if ev["type"] == "route_changed"]
    assert fake.calls[0]["model"] == "fake-2"
    assert events[-1]["task_class"] == "code"

    # a bot with its own model keeps that model even when routing is enabled
    bot = container.bots.create_bot({
        "slug": "model-bot", "name": "بوت نموذج", "provider": "alt", "model": "alt-1",
    })
    events_bot = [ev async for ev in container.run_chat("s-bot", "write a python function", bot_id=bot.id)]
    assert not [ev for ev in events_bot if ev["type"] == "route_changed"]
    assert alt.calls and alt.calls[0]["model"] == "alt-1"
    # explicit request model on default bot bypasses routing too
    fake.calls.clear()
    events_explicit = [
        ev async for ev in container.run_chat("s-explicit", "write a python function", model="fake:fake-9")
    ]
    assert not [ev for ev in events_explicit if ev["type"] == "route_changed"]
    assert fake.calls[-1]["model"] == "fake-9"


def test_container_make_loop_override_arguments(container):
    container.update_settings({
        "routing_enabled": False,
        "routing_chains": {"code": ["fake:from-settings"]},
    })
    loop = container.make_loop(routing_enabled=True, routing_chains={"code": ["fake:override-model"]})
    assert loop.routing_enabled is True
    assert loop.routing_chains["code"] == ["fake:override-model"]
    loop2 = container.make_loop()
    assert loop2.routing_enabled is False
    assert loop2.routing_chains["code"] == ["fake:from-settings"]
    # invalid direct override falls back safely to empty chains
    loop3 = container.make_loop(routing_enabled=True, routing_chains={"code": ["bad entry"]})
    assert loop3.routing_chains == {"chat": [], "research": [], "code": [], "tools-heavy": [], "summarize": []}
