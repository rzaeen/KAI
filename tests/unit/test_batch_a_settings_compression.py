"""Batch A: compression settings, checkpoints, LLM compression and trim fallback."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from kai_api.container import (
    DEFAULT_SETTINGS, EDITABLE_SETTINGS, AppContainer,
)
from kai_core import AgentLoop, ContextManager, Message, PermissionEngine, Tool, ToolContext, ToolResult
from kai_core.compression import plan_compression, history_tokens, CompressionError
from kai_core.errors import ProviderError
from kai_core.types import ModelResponse, ResponseDone, TextDelta
from tests.conftest import ScriptedProvider


def _close(c: AppContainer) -> None:
    for obj in (c.approval_leases, c.plans, c.bots, c.memory, c.scheduler_store):
        try:
            obj.close()
        except Exception:
            pass


def test_compression_defaults_validation_persistence_and_mask(tmp_path):
    data = tmp_path / "data"
    ws = tmp_path / "ws"
    ws.mkdir()
    c = AppContainer(data, ws, start_scheduler=False, start_channels=False, recover_state=False)
    try:
        assert DEFAULT_SETTINGS["context_compression"] is True
        assert DEFAULT_SETTINGS["context_compression_ratio"] == 0.5
        assert DEFAULT_SETTINGS["context_keep_recent"] == 6
        assert c.settings["context_compression"] is True
        assert c.settings["context_compression_ratio"] == 0.5
        assert c.settings["context_keep_recent"] == 6
        assert c.settings["context_compression"] and c.settings["context_compression_ratio"] == 0.5
        for key in ("context_compression", "context_compression_ratio", "context_keep_recent",
                    "model_fallback", "subagent_profiles", "subagent_auto_resume",
                    "learning_loop_enabled", "memory_nudges", "memory_nudge_interval",
                    "session_summaries", "user_profile_provider", "terminal_backend"):
            assert key in EDITABLE_SETTINGS
            assert key in DEFAULT_SETTINGS
        # defaults for data-creating learning features are safe/off
        assert c.settings["learning_loop_enabled"] is False
        assert c.settings["memory_nudges"] is False
        assert c.settings["session_summaries"] is False
        assert c.settings["model_fallback"] == []
        assert c.settings["terminal_backend"] == "local"
        assert c.settings["user_profile_provider"]["enabled"] is False
        updated = c.update_settings({
            "context_compression": False,
            "context_compression_ratio": 0.75,
            "context_keep_recent": 8,
            "model_fallback": ["fake:fake-2", "alt:m1"],
            "subagent_profiles": {"researcher": {"provider": "fake", "model": "fake-2", "max_steps": 4}},
            "user_profile_provider": {
                "enabled": True, "base_url": "https://profiles.example.test/", "api_key": "secret-profile-key-1234",
                "user_id": "u1", "timeout": 4,
            },
            "terminal_backend": "docker",
            "learning_loop_enabled": True,
            "memory_nudges": True,
            "memory_nudge_interval": 3600,
            "session_summaries": True,
        })
        assert updated["context_compression"] is False
        assert updated["context_compression_ratio"] == 0.75
        assert updated["context_keep_recent"] == 8
        assert updated["model_fallback"] == ["fake:fake-2", "alt:m1"]
        assert updated["subagent_profiles"]["researcher"]["max_steps"] == 4
        assert updated["user_profile_provider"]["base_url"] == "https://profiles.example.test"
        assert updated["terminal_backend"] == "docker"
        public = c.public_settings()
        assert public["user_profile_provider"]["api_key"] == "[REDACTED]"
        assert "secret-profile-key-1234" not in json.dumps(public)
        # invalid values are ignored and never 500
        after_bad = c.update_settings({
            "context_compression": "maybe", "context_compression_ratio": 0.1,
            "context_keep_recent": 50, "model_fallback": ["not-a-ref"] + [f"p:{i}" for i in range(6)],
            "subagent_profiles": {"bad name!": {"model": "x"}},
            "user_profile_provider": {"enabled": True, "base_url": "ftp://bad"},
            "terminal_backend": "carrier-pigeon", "memory_nudge_interval": 1,
        })
        assert after_bad["context_compression"] is False
        assert after_bad["context_compression_ratio"] == 0.75
        assert after_bad["context_keep_recent"] == 8
        assert after_bad["model_fallback"] == ["fake:fake-2", "alt:m1"]
        assert after_bad["subagent_profiles"]["researcher"]["max_steps"] == 4
        assert after_bad["terminal_backend"] == "docker"
        assert after_bad["memory_nudge_interval"] == 3600
        disk = json.loads((data / "settings.json").read_text(encoding="utf-8"))
        assert disk["context_compression_ratio"] == 0.75
    finally:
        _close(c)
    c2 = AppContainer(data, ws, start_scheduler=False, start_channels=False, recover_state=False)
    try:
        assert c2.settings["context_compression"] is False
        assert c2.settings["context_compression_ratio"] == 0.75
        assert c2.settings["context_keep_recent"] == 8
        assert c2.settings["model_fallback"] == ["fake:fake-2", "alt:m1"]
        assert c2.settings["learning_loop_enabled"] is True
        assert c2.settings["terminal_backend"] == "docker"
    finally:
        _close(c2)


def test_invalid_persisted_compression_settings_fall_back_safely(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    ws = tmp_path / "ws"
    ws.mkdir()
    (data / "settings.json").write_text(json.dumps({
        "context_compression": "maybe",
        "context_compression_ratio": 5,
        "context_keep_recent": 100,
        "model_fallback": "not-a-list",
        "subagent_profiles": ["bad"],
        "user_profile_provider": {"enabled": "perhaps"},
        "terminal_backend": "nope",
    }), encoding="utf-8")
    c = AppContainer(data, ws, start_scheduler=False, start_channels=False, recover_state=False)
    try:
        assert c.settings["context_compression"] is True
        assert c.settings["context_compression_ratio"] == 0.5
        assert c.settings["context_keep_recent"] == 6
        assert c.settings["model_fallback"] == []
        assert c.settings["subagent_profiles"] == {}
        assert c.settings["user_profile_provider"]["enabled"] is False
        assert c.settings["terminal_backend"] == "local"
    finally:
        _close(c)


def test_plan_compression_keeps_recent_at_user_turn():
    msgs = [Message(role="user" if i % 2 == 0 else "assistant", content=f"m{i}") for i in range(8)]
    older, recent = plan_compression(msgs, keep_recent=4)
    assert len(recent) >= 4 and recent[0].role == "user"
    assert older + recent == msgs
    short = [Message(role="assistant", content="a"), Message(role="user", content="u")]
    o2, r2 = plan_compression(short, keep_recent=2)
    assert o2 == [] and r2 == short


@pytest.mark.asyncio
async def test_agent_compression_summarizes_and_saves_checkpoint(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        provider = ScriptedProvider([
            ModelResponse(content="ملخص المحادثة السابقة: قرار مهم"),
            ModelResponse(content="الإجابة النهائية"),
        ])
        c.router.register("fake", provider)
        c.router.set_active("fake", "fake-1")
        c.settings.update({"context_compression": True, "context_compression_ratio": 0.3,
                           "context_keep_recent": 2, "max_context_tokens": 400})
        c.memory.ensure_session("sess-c")
        long = "تفصيل طويل " * 80
        for role in ("user", "assistant", "user", "assistant"):
            c.memory.add_message("sess-c", Message(role=role, content=long))
        loop = c.make_loop()
        events = []
        async for ev in loop.run("sess-c", "سؤال جديد", model_ref="fake:fake-1"):
            events.append(ev)
        comp = [e for e in events if e["type"] == "context_compressed"]
        assert comp and comp[0]["status"] == "compressed" and comp[0]["source"] == "llm"
        assert comp[0]["summary_chars"] > 0 and comp[0]["checkpoint_id"]
        assert any(e["type"] == "done" and e["content"] == "الإجابة النهائية" for e in events)
        # summary call first, then main call whose system prompt includes summary
        assert len(provider.calls) == 2
        assert "ملخص المحادثة السابقة" in (provider.calls[1]["system"] or "")
        cp = c.memory.latest_context_checkpoint("sess-c")
        assert cp is not None and "ملخص المحادثة السابقة" in cp["summary"] and cp["status"] == "compressed"
        assert c.memory.list_context_checkpoints("sess-c")
    finally:
        _close(c)


class FailingSummaryProvider(ScriptedProvider):
    async def stream(self, messages, **kwargs):
        self.calls.append({"messages": messages, **kwargs})
        if len(self.calls) == 1:
            raise ProviderError("summary unavailable", code="provider_http_error")
            yield TextDelta(text="")  # pragma: no cover
        yield TextDelta(text="تم بعد الفشل")
        yield ResponseDone(message=ModelResponse(content="تم بعد الفشل"))


@pytest.mark.asyncio
async def test_compression_failure_falls_back_to_trim_without_checkpoint(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        provider = FailingSummaryProvider()
        c.router.register("fake", provider)
        c.router.set_active("fake", "fake-1")
        c.settings.update({"context_compression": True, "context_keep_recent": 2, "max_context_tokens": 400})
        c.memory.ensure_session("sess-fail")
        for role in ("user", "assistant", "user", "assistant"):
            c.memory.add_message("sess-fail", Message(role=role, content="تفصيل " * 120))
        loop = c.make_loop()
        loop.max_provider_retries = 0
        events = [ev async for ev in loop.run("sess-fail", "جديد", model_ref="fake:fake-1")]
        failed = [e for e in events if e["type"] == "context_compressed"]
        assert failed and failed[0]["status"] == "failed"
        assert any(e["type"] == "done" and e["content"] == "تم بعد الفشل" for e in events)
        assert c.memory.latest_context_checkpoint("sess-fail") is None
    finally:
        _close(c)
