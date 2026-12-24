"""Batch A: learning loop proposals, nudges, LLM summaries/cross-session recall, user profile provider."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from kai_api.container import AppContainer
from kai_tools import ToolRegistry
from kai_core import AgentLoop, ContextManager, ModelRouter, PermissionEngine, Tool
from kai_core.types import ModelResponse, ToolCall
from kai_core.user_profile import UserProfileClient
from tests.conftest import ScriptedProvider


def _close(c: AppContainer) -> None:
    for obj in (c.approval_leases, c.plans, c.bots, c.memory, c.scheduler_store):
        try:
            obj.close()
        except Exception:
            pass


class SimpleReadTool(Tool):
    name = "lookup"
    description = "lookup"
    permission = "read"
    parameters = {"type": "object", "properties": {"q": {"type": "string"}}}

    async def execute(self, args, ctx):
        from kai_core import ToolResult
        return ToolResult(ok=True, output="found")


def _loop(router, *, memory=None, **kwargs):
    defaults = dict(
        router=router, tools=ToolRegistry(), memory=memory,
        permissions=PermissionEngine(workspace="."), context=ContextManager(max_context_tokens=4000),
        workspace=".", max_steps=4, max_seconds=30, max_tool_calls=6, max_tokens=10000,
        temperature=0.1,
    )
    defaults.update(kwargs)
    return AgentLoop(**defaults)


@pytest.mark.asyncio
async def test_learning_loop_only_creates_pending_review_proposals(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        c.tools.register(SimpleReadTool())
        provider = ScriptedProvider([
            ModelResponse(tool_calls=[ToolCall(id="l1", name="lookup", arguments={"q": "x"})]),
            ModelResponse(content="تم الحل بنجاح"),
        ])
        c.router.register("fake", provider)
        c.router.set_active("fake", "fake-1")
        c.update_settings({"learning_loop_enabled": True})
        loop = c.make_loop()
        events = [ev async for ev in loop.run("s-learn", "ابحث عن الحل", model_ref="fake:fake-1")]
        proposals = [e for e in events if e["type"] == "learning_proposal"]
        assert {p["kind"] for p in proposals} >= {"memory", "skill_draft"}
        # nothing is auto-activated: memory stays a deferred review and skill is a pending draft
        reviews = c.memory.list_reviews(decision="deferred")
        assert any("lesson" in (r.get("kind") or "") or "learning-loop" in (r.get("tags") or "") for r in reviews)
        assert c.memory.list_memories() == []
        drafts = c.memory.list_skill_drafts("pending")
        assert drafts and all(d["status"] == "pending" for d in drafts)
        new_drafts = [d for d in drafts if d["name"].startswith("learned-")]
        assert new_drafts and c.skills.get(new_drafts[0]["name"]) is None
        # explicit review decision moves the draft without auto-installing it
        decided = c.memory.decide_skill_draft(new_drafts[0]["id"], "refused")
        assert decided["status"] == "refused"
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_memory_nudge_is_persisted_and_interval_respected(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        provider = ScriptedProvider([ModelResponse(content="رد 1"), ModelResponse(content="رد 2")])
        c.router.register("fake", provider)
        c.router.set_active("fake", "fake-1")
        c.update_settings({"memory_nudges": True, "memory_nudge_interval": 3600})
        loop = c.make_loop()
        events1 = [ev async for ev in loop.run("s-nudge-1", "مرحبا", model_ref="fake:fake-1")]
        nudges1 = [e for e in events1 if e["type"] == "memory_nudge"]
        assert nudges1 and nudges1[0]["due"] is True and nudges1[0]["interval_seconds"] == 3600
        saved = c.memory.get_learning_state("last_memory_nudge_at", "")
        assert saved
        events2 = [ev async for ev in loop.run("s-nudge-2", "مرحبا مجددا", model_ref="fake:fake-1")]
        assert not [e for e in events2 if e["type"] == "memory_nudge"]
    finally:
        _close(c)


@pytest.mark.asyncio
async def test_session_summary_created_and_recalled_across_sessions(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        provider = ScriptedProvider([
            ModelResponse(content="إجابة نهائية عن المشروع"),
            ModelResponse(content="ملخص فريد عن مشروع نبتون السماوي"),
        ])
        c.router.register("fake", provider)
        c.router.set_active("fake", "fake-1")
        c.update_settings({"session_summaries": True})
        loop = c.make_loop()
        events = [ev async for ev in loop.run("s-sum-src", "حدّثني عن المشروع", model_ref="fake:fake-1")]
        created = [e for e in events if e["type"] == "session_summary"]
        assert created and created[0]["status"] == "created" and created[0]["id"]
        summaries = c.memory.list_summaries("s-sum-src")
        assert summaries and "نبتون" in summaries[0]["content"]
        assert c.memory.search_summaries("نبتون")
        # cross-session recall includes the summary for another session
        pack = c.memory.build_recall_pack("نبتون", session_id="s-other", record_usage=False)
        items = pack.get("items") or []
        assert any(i.get("kind") == "summary" and i.get("session_id") == "s-sum-src" for i in items)
        # same-session recall excludes its own summary
        pack_same = c.memory.build_recall_pack("نبتون", session_id="s-sum-src", record_usage=False)
        assert not any(i.get("kind") == "summary" for i in (pack_same.get("items") or []))
        # explicit non-global scope does not inject summaries
        c.memory.add_memory("نبتون ذكرى عالمية", kind="fact", scope="global")
        scoped = c.memory.build_recall_pack("نبتون", scope="project", session_id="s-other", record_usage=False)
        assert not any(i.get("kind") == "summary" for i in (scoped.get("items") or []))
    finally:
        _close(c)


class _ProfileHandler(BaseHTTPRequestHandler):
    seen = []

    def do_GET(self):
        _ProfileHandler.seen.append((self.path, self.headers.get("authorization")))
        body = json.dumps({"profile": "المستخدم يحب القهوة السوداء ويعمل على KAI"}).encode("utf-8")
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.mark.asyncio
async def test_optional_user_profile_provider_disabled_by_default_and_when_enabled():
    default = UserProfileClient()
    assert default.enabled is False
    res = default.fetch_profile()
    assert res["ok"] is False and "disabled" in res["error"] and res["profile"] == ""
    bad = UserProfileClient({"enabled": True, "base_url": "http://127.0.0.1:9", "timeout": 1.0})
    bad_res = bad.fetch_profile()
    assert bad_res["ok"] is False and "unavailable" in bad_res["error"]

    server = HTTPServer(("127.0.0.1", 0), _ProfileHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    _ProfileHandler.seen = []
    try:
        cfg = {
            "enabled": True, "base_url": f"http://127.0.0.1:{server.server_port}",
            "api_key": "sk-profile-secret-123456", "user_id": "u-1", "timeout": 3.0,
        }
        router = ModelRouter()
        provider = ScriptedProvider([ModelResponse(content="رد مع الملف الشخصي")])
        router.register("fake", provider)
        router.set_active("fake", "fake-1")
        loop = _loop(router, user_profile_provider=cfg)
        events = [ev async for ev in loop.run("s-prof", "مرحبا", model_ref="fake:fake-1")]
        assert any(e["type"] == "user_profile" and e["ok"] is True for e in events)
        assert "القهوة السوداء" in (provider.calls[0]["system"] or "")
        assert _ProfileHandler.seen and _ProfileHandler.seen[0][0].startswith("/v1/profile?user_id=u-1")
        assert _ProfileHandler.seen[0][1] == "Bearer sk-profile-secret-123456"
        dumped = json.dumps(events)
        assert "sk-profile-secret" not in dumped
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.asyncio
async def test_skill_self_improvement_proposal_does_not_modify_active_skill(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        c.tools.register(SimpleReadTool())
        created = c.skills.create(
            "self-improve-probe", "مهارة اختبار للتحسين الذاتي",
            "اتبع هذه الخطوات الموثقة جيداً ثم تحقق من النتيجة قبل الإنهاء.",
            overwrite=True,
        )
        before_path = Path(created.path) / "SKILL.md"
        before = before_path.read_text(encoding="utf-8")
        provider = ScriptedProvider([
            ModelResponse(tool_calls=[ToolCall(id="imp1", name="lookup", arguments={"q": "x"})]),
            ModelResponse(content="تمت المهمة باستخدام المهارة"),
        ])
        c.router.register("fake", provider)
        c.router.set_active("fake", "fake-1")
        c.update_settings({"learning_loop_enabled": True})
        loop = c.make_loop()
        events = [ev async for ev in loop.run(
            "s-improve", "نفّذ المهارة", model_ref="fake:fake-1", skill_names=["self-improve-probe"],
        )]
        assert any(e["type"] == "learning_proposal" and e.get("kind") == "skill_improvement"
                   and e.get("skill") == "self-improve-probe" for e in events)
        drafts = [d for d in c.memory.list_skill_drafts("pending")
                  if d["kind"] == "improvement" and d["base_skill"] == "self-improve-probe"]
        assert drafts and drafts[0]["status"] == "pending"
        # proposal never modifies the active skill on disk until explicit review
        assert before_path.read_text(encoding="utf-8") == before
    finally:
        _close(c)
