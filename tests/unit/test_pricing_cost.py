"""Unit tests for priced cost telemetry, settings validation and done fields."""
from __future__ import annotations

import json

import pytest

from kai_api.container import DEFAULT_SETTINGS, EDITABLE_SETTINGS, AppContainer
from kai_core import AgentLoop, ModelRouter, PermissionEngine, estimate_cost, validate_model_prices
from kai_core.types import ModelResponse, Usage
from kai_tools import ToolRegistry
from tests.conftest import ScriptedProvider


def close_container(c: AppContainer) -> None:
    for fn in ("bots", "memory", "scheduler_store"):
        try:
            obj = getattr(c, fn, None)
            if obj is not None:
                obj.close()
        except Exception:
            pass


def test_estimate_cost_priority_and_calculation():
    prices = {
        "openai:gpt-x": {"input": 10.0, "output": 20.0},
        "gpt-x": {"input": 1.0, "output": 2.0},
        "free-model": {"input": 0, "output": 0},
    }
    # provider:model wins over bare model
    assert estimate_cost(prices, "openai", "gpt-x", 1_000_000, 500_000) == {
        "amount_usd": 20.0, "known": True,
    }
    # bare model fallback, including another provider
    assert estimate_cost(prices, "other", "gpt-x", 1000, 100) == {
        "amount_usd": 0.0012, "known": True,
    }
    # zero-priced known model reports a known zero, missing/zero usage is unknown
    assert estimate_cost(prices, "x", "free-model", 100, 0) == {"amount_usd": 0.0, "known": True}
    assert estimate_cost(prices, "x", "free-model", 0, 0) == {"amount_usd": None, "known": False}
    assert estimate_cost(prices, "x", "free-model") == {"amount_usd": None, "known": False}
    # missing price or invalid prices/tokens never invent a zero
    assert estimate_cost(prices, "other", "unknown", 100, 200) == {"amount_usd": None, "known": False}
    assert estimate_cost({}, "openai", "gpt-x", 100, 200) == {"amount_usd": None, "known": False}
    assert estimate_cost({"bad": {"input": -1, "output": 2}}, "a", "bad", 1, 1) == {
        "amount_usd": None, "known": False,
    }
    assert estimate_cost(prices, "openai", "gpt-x", None, 10) == {"amount_usd": None, "known": False}
    assert estimate_cost(prices, "openai", "gpt-x", -1, 10) == {"amount_usd": None, "known": False}


def test_validate_model_prices_strict_and_safe():
    valid = validate_model_prices({
        "openai:gpt-x": {"input": 3, "output": 15.5, "extra": "ignored"},
        " local-model ": {"input": 0, "output": 0},
    })
    assert valid == {
        "openai:gpt-x": {"input": 3.0, "output": 15.5},
        "local-model": {"input": 0.0, "output": 0.0},
    }
    assert validate_model_prices({}) == {}
    for bad in (
        None, [], "prices",
        {"": {"input": 1, "output": 2}},
        {1: {"input": 1, "output": 2}},
        {"x" * 201: {"input": 1, "output": 2}},
        {"bad\nkey": {"input": 1, "output": 2}},
        {"m": None}, {"m": 3}, {"m": {"input": 1}},
        {"m": {"input": -0.1, "output": 2}},
        {"m": {"input": 1, "output": True}},
        {"m": {"input": float("nan"), "output": 2}},
        {"m": {"input": 1, "output": float("inf")}},
        {"m": {"input": "1", "output": 2}},
    ):
        assert validate_model_prices(bad) is None, bad


def test_model_price_settings_persist_and_ignore_invalid(tmp_path):
    assert "model_prices" in DEFAULT_SETTINGS and "model_prices" in EDITABLE_SETTINGS
    assert DEFAULT_SETTINGS["model_prices"] == {}
    data = tmp_path / "data"; ws = tmp_path / "ws"
    c = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        assert c.settings["model_prices"] == {}
        prices = {"fake:fake-1": {"input": 2.0, "output": 4.0}}
        updated = c.update_settings({"model_prices": prices})
        assert updated["model_prices"] == prices
        saved = json.loads((data / "settings.json").read_text(encoding="utf-8"))
        assert saved["model_prices"] == prices

        # invalid patches are ignored and preserve the current value
        for bad in (
            {"fake:fake-1": {"input": -5, "output": 1}},
            {"fake:fake-1": {"input": 1}},
            {"": {"input": 1, "output": 1}},
            "not-a-dict", [1, 2],
        ):
            after = c.update_settings({"model_prices": bad})
            assert after["model_prices"] == prices
            assert json.loads((data / "settings.json").read_text(encoding="utf-8"))["model_prices"] == prices

        assert c.update_settings({"model_prices": {}})["model_prices"] == {}
        c.update_settings({"model_prices": prices})
    finally:
        close_container(c)

    # persisted valid prices load; invalid persisted value falls back safely
    c2 = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        assert c2.settings["model_prices"] == prices
    finally:
        close_container(c2)
    (data / "settings.json").write_text(json.dumps({"model_prices": {"bad": {"input": -1, "output": 2}}}), encoding="utf-8")
    c3 = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        assert c3.settings["model_prices"] == {}
    finally:
        close_container(c3)


def make_loop(provider, *, memory=None, model_prices=None):
    router = ModelRouter(); router.register("fake", provider); router.set_active("fake", "fake-1")
    return AgentLoop(
        router=router, tools=ToolRegistry(), memory=memory,
        permissions=PermissionEngine(workspace="."), workspace=".",
        model_prices=model_prices,
    )


@pytest.mark.asyncio
async def test_done_and_usage_events_include_cost_fields():
    provider = ScriptedProvider([ModelResponse(content="hi", usage=Usage(1000, 500, 1500))])
    loop = make_loop(provider, model_prices={
        "fake:fake-1": {"input": 10.0, "output": 20.0},
        "fake-1": {"input": 1.0, "output": 2.0},
    })
    events = [ev async for ev in loop.run("s-cost", "hello")]
    usage_events = [ev for ev in events if ev["type"] == "usage"]
    assert len(usage_events) == 1
    assert usage_events[0]["usage"] == {"prompt_tokens": 1000, "completion_tokens": 500, "total_tokens": 1500}
    assert usage_events[0]["cost_usd"] == pytest.approx(0.02)
    assert usage_events[0]["cost_known"] is True
    done = events[-1]
    assert done["usage"] == {"prompt_tokens": 1000, "completion_tokens": 500, "total_tokens": 1500}
    assert done["cost_usd"] == pytest.approx(0.02)
    assert done["cost_known"] is True
    # existing fields remain intact
    for key in ("content", "session_id", "usage", "steps", "run_id", "active_skills",
                "bot_id", "task_class", "evidence_status", "evidence"):
        assert key in done


@pytest.mark.asyncio
async def test_unknown_price_and_early_error_done_have_null_cost_fields():
    provider = ScriptedProvider([ModelResponse(content="hi", usage=Usage(100, 50, 150))])
    loop = make_loop(provider, model_prices={})
    events = [ev async for ev in loop.run("s-unknown", "hello")]
    done = events[-1]
    assert done["cost_usd"] is None and done["cost_known"] is False
    assert events[[e["type"] for e in events].index("usage")]["cost_known"] is False

    # early provider resolution error still emits cost fields on done
    router = ModelRouter()
    router.register("fake", ScriptedProvider([ModelResponse(content="x")]))
    bad_loop = AgentLoop(
        router=router, tools=ToolRegistry(), memory=None,
        permissions=PermissionEngine(workspace="."), workspace=".",
        model_prices={"fake-1": {"input": 1, "output": 1}},
    )
    router.active_model = ""  # no active model -> ProviderNotFound before any call
    early = [ev async for ev in bad_loop.run("s-early", "hello")]
    assert early[0]["type"] == "start"
    done_early = early[-1]
    assert done_early["type"] == "done"
    assert done_early["cost_usd"] is None and done_early["cost_known"] is False
    err = [ev for ev in early if ev["type"] == "error"]
    assert err and err[0]["code"] == "no_active_model"
