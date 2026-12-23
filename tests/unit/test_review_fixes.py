"""Regression + hardening tests added by the KAI-Core review.

Covers: context fallback (no orphan tool messages), run budgets, permission
cancellation, provider retry vs local-error classification, allowed roots,
wall-clock enforcement, subagent isolation, scheduler at-most-once, memory
redaction/migration, provider options, skill source policy and YAML safety.
"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
import time

import pytest

from kai_core import (
    AgentLoop, ContextManager, LocalProcessingError, Message, ModelRouter, PermissionEngine,
    Tool, ToolContext, ToolResult, classify_exception, is_local_exception, is_retryable_provider_error,
)
from kai_core.context import estimate_tokens
from kai_core.errors import ProviderError, SkillError
from kai_core.types import ModelResponse, ResponseDone, TextDelta, ToolCall, Usage
from kai_memory import MemoryStore
from kai_skills import SkillsRegistry, source_refusal_notice, validate_install_source
from kai_skills.paths import builtin_skills_dir
from kai_tools import FileManagerTool, TerminalTool, ToolRegistry
from tests.conftest import ScriptedProvider


def make_loop(provider, tools=None, *, workspace, approval_callback=None, **kw):
    router = ModelRouter()
    router.register("fake", provider)
    router.set_active("fake", "fake-1")
    reg = tools if tools is not None else ToolRegistry()
    if tools is None:
        reg.register(FileManagerTool())
    return AgentLoop(
        router=router, tools=reg,
        permissions=PermissionEngine(workspace=workspace, approval_callback=approval_callback),
        context=ContextManager(), workspace=workspace, **kw,
    )


async def collect(loop, sid, text, **kw):
    return [ev async for ev in loop.run(sid, text, **kw)]


# ---------------------------------------------------------------- context / budget
def test_context_fit_never_returns_orphan_tool_message():
    cm = ContextManager(max_context_tokens=2500, reserve_output=2048)
    system = "s" * 3000  # forces the budget floor (200 tokens)
    msgs = [
        Message(role="user", content="اقرأ الملف"),
        Message(role="assistant", content="", tool_calls=[ToolCall(id="c1", name="echo", arguments={"blob": "x" * 5000})]),
        Message(role="tool", tool_call_id="c1", name="echo", content="ok"),
    ]
    fitted = cm.fit(msgs, system=system)
    assert len(fitted) == 1
    assert fitted[0].role == "user" and "اقرأ" in fitted[0].content


def test_context_fit_keeps_earlier_turns_when_budget_allows():
    cm = ContextManager(max_context_tokens=1000, reserve_output=200)
    msgs = [
        Message(role="user", content="الأولى"),
        Message(role="assistant", content="رد 1"),
        Message(role="user", content="تكملة"),
    ]
    fitted = cm.fit(msgs, system="s" * 300)
    assert [(m.role, m.content) for m in fitted] == [
        ("user", "الأولى"), ("assistant", "رد 1"), ("user", "تكملة"),
    ]


def test_context_fit_advances_mid_turn_boundary_to_next_user():
    cm = ContextManager(max_context_tokens=600, reserve_output=200)
    msgs = [
        Message(role="user", content="قديم " * 200),
        Message(role="assistant", content="رد قديم"),
        Message(role="user", content="جديد"),
    ]
    fitted = cm.fit(msgs, system="s" * 300)
    assert [(m.role, m.content) for m in fitted] == [("user", "جديد")]


def test_budget_remaining_seconds():
    from kai_core import RunBudget

    b = RunBudget(max_seconds=10)
    now = time.monotonic()
    b.start(now - 4)
    assert 5.5 < b.remaining_seconds(now) <= 6.0
    b.start(now - 50)
    assert b.remaining_seconds(now) == 0.0


# ---------------------------------------------------------------- permissions
async def test_cancel_interrupts_pending_approval(tmp_path):
    write_tool = type(
        "W", (Tool,), {
            "name": "w", "description": "w", "permission": "write",
            "execute": staticmethod(lambda args, ctx: asyncio.sleep(0)),
        },
    )()

    async def never(req):
        await asyncio.Event().wait()
        return True

    eng = PermissionEngine(workspace=str(tmp_path), approval_callback=never)
    cancel = asyncio.Event()
    started = time.monotonic()
    task = asyncio.ensure_future(eng.check(write_tool, {}, call_id="c1", cancel_event=cancel))
    await asyncio.sleep(0.05)
    cancel.set()
    decision = await asyncio.wait_for(task, timeout=1.0)
    assert not decision.allowed and "cancel" in decision.reason.lower()
    assert time.monotonic() - started < 1.0
    assert eng.audit[-1].decision == "rejected"


async def test_filesystem_missing_root_escape_after_cancel(tmp_path):
    ws = tmp_path / "ws"; ws.mkdir()
    cancel = asyncio.Event(); cancel.set()
    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="w1", name="file_manager", arguments={"action": "write", "path": "x.txt", "content": "no"})]),
        ModelResponse(content="should not be called"),
    ])
    loop = make_loop(provider, workspace=str(ws))
    events = await collect(loop, "s", "اكتب", cancel_event=cancel)
    assert any(e["type"] == "cancelled" for e in events)
    assert not (ws / "x.txt").exists()
    assert provider.calls == []


# ---------------------------------------------------------------- error policy + retries
def test_error_classification():
    local_exc = None
    try:
        estimate_tokens(object())  # type: ignore[arg-type]  # raises inside kai_core.context
    except Exception as exc:  # noqa: BLE001
        local_exc = exc
    assert local_exc is not None
    assert is_local_exception(local_exc) and classify_exception(local_exc) == "local"
    assert classify_exception(LocalProcessingError("bad turn")) == "local"
    retryable = ProviderError("boom", code="provider_http_error")
    assert is_retryable_provider_error(retryable)
    assert classify_exception(retryable) == "provider_retryable"
    auth = ProviderError("bad key", code="provider_auth_error")
    assert not is_retryable_provider_error(auth) and classify_exception(auth) == "provider"


async def test_provider_transient_error_is_retried_then_succeeds(tmp_path):
    class Flaky:
        name = "fake"

        def __init__(self):
            self.calls = 0

        async def stream(self, messages, **kw):
            self.calls += 1
            if self.calls < 3:
                raise ProviderError("temporary 502", code="provider_http_error")
            yield TextDelta(text="تم")
            yield ResponseDone(message=ModelResponse(content="تم بعد إعادة المحاولة"))

        async def list_models(self):
            return []

    prov = Flaky()
    router = ModelRouter(); router.register("fake", prov); router.set_active("fake", "m")
    loop = AgentLoop(router=router, tools=ToolRegistry(),
                     permissions=PermissionEngine(workspace=str(tmp_path)),
                     workspace=str(tmp_path), retry_backoff=0.01)
    events = await collect(loop, "s", "hi")
    assert prov.calls == 3
    assert not any(e["type"] == "error" for e in events)
    assert events[-1]["content"] == "تم بعد إعادة المحاولة"


async def test_provider_auth_error_not_retried(tmp_path):
    class BadKey:
        name = "fake"

        def __init__(self):
            self.calls = 0

        async def stream(self, messages, **kw):
            self.calls += 1
            raise ProviderError("invalid api key", code="provider_auth_error")
            yield  # pragma: no cover

        async def list_models(self):
            return []

    prov = BadKey()
    router = ModelRouter(); router.register("fake", prov); router.set_active("fake", "m")
    loop = AgentLoop(router=router, tools=ToolRegistry(),
                     permissions=PermissionEngine(workspace=str(tmp_path)),
                     workspace=str(tmp_path), retry_backoff=0.01)
    events = await collect(loop, "s", "hi")
    assert prov.calls == 1
    err = [e for e in events if e["type"] == "error"][0]
    assert err["code"] == "provider_auth_error"
    assert events[-1]["type"] == "done"


async def test_local_processing_error_not_retried_as_provider_error(tmp_path, monkeypatch):
    import kai_core.agent as agent_mod

    def boom(system, history):
        raise LocalProcessingError("malformed local history")

    monkeypatch.setattr(agent_mod, "messages_for_model", boom)
    provider = ScriptedProvider([ModelResponse(content="never")])
    loop = make_loop(provider, workspace=str(tmp_path), retry_backoff=0.01)
    events = await collect(loop, "s", "hi")
    assert provider.calls == []
    err = [e for e in events if e["type"] == "error"][0]
    assert err["code"] == "local_error"
    assert events[-1]["type"] == "done"


async def test_tool_exception_never_crashes_the_run(tmp_path):
    class ExplodingPermissionEngine(PermissionEngine):
        async def check(self, tool, args, **kw):
            raise RuntimeError("permission backend down")

    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="c1", name="file_manager", arguments={"action": "list", "path": "."})]),
        ModelResponse(content="تابعت بعد الفشل"),
    ])
    reg = ToolRegistry(); reg.register(FileManagerTool())
    router = ModelRouter(); router.register("fake", provider); router.set_active("fake", "m")
    loop = AgentLoop(router=router, tools=reg,
                     permissions=ExplodingPermissionEngine(workspace=str(tmp_path)),
                     workspace=str(tmp_path))
    events = await collect(loop, "s", "list")
    tr = [e for e in events if e["type"] == "tool_result"][0]
    assert tr["ok"] is False and tr["metadata"]["denied"] is True
    assert events[-1]["content"] == "تابعت بعد الفشل"


# ---------------------------------------------------------------- budgets / wall clock
async def test_wall_clock_budget_interrupts_slow_model_stream(tmp_path):
    class Slow:
        name = "fake"

        async def stream(self, messages, **kw):
            await asyncio.sleep(5)
            yield ResponseDone(message=ModelResponse(content="late"))

        async def list_models(self):
            return []

    router = ModelRouter(); router.register("fake", Slow()); router.set_active("fake", "m")
    loop = AgentLoop(router=router, tools=ToolRegistry(),
                     permissions=PermissionEngine(workspace=str(tmp_path)),
                     workspace=str(tmp_path), max_seconds=0.2)
    started = time.monotonic()
    events = await asyncio.wait_for(collect(loop, "s", "hi"), timeout=2.0)
    assert time.monotonic() - started < 1.5
    err = [e for e in events if e["type"] == "error"][0]
    assert err["code"] == "budget_exceeded" and "time limit" in err["message"]
    assert events[-1]["type"] == "done"


async def test_cancel_during_approval_stops_run(tmp_path):
    ws = tmp_path / "ws"; ws.mkdir()

    async def never(req):
        await asyncio.Event().wait()
        return True

    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="w1", name="file_manager", arguments={"action": "write", "path": "x.txt", "content": "no"})]),
        ModelResponse(content="never"),
    ])
    loop = make_loop(provider, workspace=str(ws), approval_callback=never)
    cancel = asyncio.Event()

    async def consume():
        return [ev async for ev in loop.run("s", "اكتب", cancel_event=cancel)]

    task = asyncio.ensure_future(consume())
    await asyncio.sleep(0.08)
    cancel.set()
    events = await asyncio.wait_for(task, timeout=2.0)
    assert any(e["type"] == "cancelled" for e in events)
    tr = [e for e in events if e["type"] == "tool_result"][0]
    assert tr["ok"] is False
    assert not (ws / "x.txt").exists()
    assert not (ws / "x.txt").exists()


# ---------------------------------------------------------------- allowed roots
async def test_allowed_roots_setting_reaches_tools(tmp_path):
    ws_a = tmp_path / "a"; ws_a.mkdir()
    ws_b = tmp_path / "b"; ws_b.mkdir()
    (ws_b / "note.txt").write_text("from allowed root", encoding="utf-8")
    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="c1", name="file_manager", arguments={"action": "read", "path": str(ws_b / "note.txt")})]),
        ModelResponse(content="قرأته"),
    ])
    loop = make_loop(provider, workspace=str(ws_a), allowed_roots=[str(ws_b)])
    events = await collect(loop, "s", "اقرأ")
    tr = [e for e in events if e["type"] == "tool_result"][0]
    assert tr["ok"] is True and "from allowed root" in tr["output"]
    # and a path outside both roots is still blocked
    provider2 = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="c2", name="file_manager", arguments={"action": "read", "path": str(tmp_path / "secret.txt")})]),
        ModelResponse(content="ممنوع"),
    ])
    (tmp_path / "secret.txt").write_text("nope")
    loop2 = make_loop(provider2, workspace=str(ws_a), allowed_roots=[str(ws_b)])
    events2 = await collect(loop2, "s", "اقرأ")
    tr2 = [e for e in events2 if e["type"] == "tool_result"][0]
    assert tr2["ok"] is False


# ---------------------------------------------------------------- terminal cancel / priority
async def test_terminal_cancel_kills_process(tmp_path):
    tool = TerminalTool()
    cancel = asyncio.Event()
    ctx = ToolContext(workspace=str(tmp_path), cancel_event=cancel)
    cmd = f'"{sys.executable}" -c "import time; time.sleep(5)"'
    task = asyncio.ensure_future(tool.execute({"command": cmd, "timeout": 30}, ctx))
    await asyncio.sleep(0.25)
    started = time.monotonic()
    cancel.set()
    result = await asyncio.wait_for(task, timeout=4.0)
    assert not result.ok and "cancelled" in result.error
    assert time.monotonic() - started < 3.0


def test_child_priority_helpers(monkeypatch):
    from kai_tools.builtin import terminal as term

    monkeypatch.delenv("KAI_CHILD_PRIORITY", raising=False)
    flags = term._win_creationflags()
    assert flags & term.CREATE_NO_WINDOW and flags & term.BELOW_NORMAL_PRIORITY_CLASS
    monkeypatch.setenv("KAI_CHILD_PRIORITY", "normal")
    assert term._win_creationflags() & term.BELOW_NORMAL_PRIORITY_CLASS == 0
    monkeypatch.delenv("KAI_CHILD_PRIORITY", raising=False)

    assert term.starts_server_command("kai serve --port 8765")
    assert term.starts_server_command("cd backend && kai.exe serve")
    assert term.starts_server_command("python -m kai_api --port 8765")
    assert not term.starts_server_command("echo 'kai serve docs'")
    assert not term.starts_server_command("pytest -q")

    monkeypatch.setattr(term.sys, "platform", "linux")
    monkeypatch.setattr(term.shutil, "which", lambda name: "/usr/bin/nice" if name == "nice" else None)
    assert term.agent_job_prefix("echo hi") == ["/usr/bin/nice", "-n", "10"]
    assert term.agent_job_prefix("kai serve --port 8765") == []
    assert term.agent_job_prefix("cd x && kai serve") == []
    assert term.agent_job_prefix(program="definitely-missing-program-xyz") == []
    monkeypatch.setenv("KAI_CHILD_PRIORITY", "normal")
    assert term.agent_job_prefix("echo hi") == []


# ---------------------------------------------------------------- scheduler at-most-once
async def test_scheduler_claims_before_executing_and_never_double_runs(tmp_path):
    from kai_scheduler import Scheduler, SchedulerStore

    store = SchedulerStore(tmp_path / "s.db")
    started = asyncio.Event()
    release = asyncio.Event()
    seen_state = {}

    async def executor(task):
        seen_state["status"] = store.get_task(task.id).status
        seen_state["next_run_at"] = store.get_task(task.id).next_run_at
        started.set()
        await release.wait()
        return "ok"

    sched = Scheduler(store, executor, tick_interval=10)
    t = store.create_task("job", "do", "interval", "60")
    store._conn.execute("UPDATE tasks SET next_run_at=? WHERE id=?", (time.time() - 1, t.id)); store._conn.commit()

    first = asyncio.ensure_future(sched.tick())
    await asyncio.wait_for(started.wait(), timeout=1.0)
    assert seen_state == {"status": "running", "next_run_at": None}
    # a concurrent tick (or another ticker process) must not run it again
    assert await sched.tick() == 0
    with pytest.raises(RuntimeError):
        await sched.run_now(t.id)
    release.set()
    assert await first == 1
    final = store.get_task(t.id)
    assert final.status == "active" and final.next_run_at > time.time() and final.run_count == 1
    store.close()


async def test_scheduler_recovers_interrupted_runs_without_rerunning(tmp_path):
    from kai_scheduler import Scheduler, SchedulerStore

    store = SchedulerStore(tmp_path / "s.db")
    ran = []

    async def executor(task):
        ran.append(task.id)
        return "ok"

    once = store.create_task("once-job", "x", "once", str(time.time() + 50))
    rec = store.create_task("rec-job", "y", "interval", "60")
    store._conn.execute("UPDATE tasks SET status='running', next_run_at=NULL WHERE id IN (?,?)", (once.id, rec.id))
    store._conn.commit()
    sched = Scheduler(store, executor, tick_interval=10)
    sched.start()
    await asyncio.sleep(0)
    await sched.stop()
    assert ran == []  # interrupted work is never re-executed
    once_row = store.get_task(once.id)
    assert once_row.status == "failed" and once_row.next_run_at is None
    rec_row = store.get_task(rec.id)
    assert rec_row.status == "active" and rec_row.next_run_at and rec_row.next_run_at > time.time()
    interrupted = [r for r in store.list_runs() if r["status"] == "interrupted"]
    assert len(interrupted) == 2
    assert await sched.run_now(99999) is None
    store.close()


# ---------------------------------------------------------------- memory
def test_memory_redacts_secrets_in_tool_call_arguments(tmp_path):
    m = MemoryStore(tmp_path / "m.db")
    m.ensure_session("s")
    m.add_message("s", Message(role="assistant", content="", tool_calls=[ToolCall(
        id="c1", name="http_request",
        arguments={"url": "https://api.example.com", "headers": {"Authorization": "Bearer abcdefghijklmnopqrstuvwxyz123456"},
                   "api_key": "short-key", "body": "sk-abcdefghijklmnopqrstuvwx"},
    )]))
    stored = m.get_messages("s")[0].tool_calls[0].arguments
    assert stored["url"] == "https://api.example.com"
    assert stored["headers"]["Authorization"] == "[REDACTED]"
    assert stored["api_key"] == "[REDACTED]"
    assert "sk-abcdefghijklmnop" not in json.dumps(stored)
    m.close()
    blob = open(tmp_path / "m.db", "rb").read()
    assert b"Bearer abcdefghijklmnop" not in blob
    assert b"sk-abcdefghijklmnop" not in blob


def test_memory_hides_subagent_sessions_and_migrates_old_schema(tmp_path):
    # old database without sessions.source
    old = tmp_path / "old.db"
    con = sqlite3.connect(old)
    con.executescript("""
        CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT 'New chat',
                               created_at REAL NOT NULL, updated_at REAL NOT NULL);
        INSERT INTO sessions(id, title, created_at, updated_at) VALUES ('legacy', 'قديمة', 1, 1);
    """)
    con.commit(); con.close()
    m = MemoryStore(old)
    assert m.get_session("legacy")["source"] == "chat"
    assert [s["id"] for s in m.list_sessions()] == ["legacy"]
    m.ensure_session("child", source="subagent")
    m.add_message("child", Message(role="user", content="childonlytoken"))
    assert [s["id"] for s in m.list_sessions()] == ["legacy"]
    assert [s["id"] for s in m.list_sessions(include_subagents=True)] == ["child", "legacy"]
    assert m.search_messages("childonlytoken") == []
    assert m.search_messages("childonlytoken", include_subagents=True)
    m.close()


def test_memory_like_escape_empty_update_and_jwt(tmp_path):
    m = MemoryStore(tmp_path / "m.db")
    m.ensure_session("s")
    m.add_message("s", Message(role="user", content="dockerX pipeline"))
    assert m.search_messages("docker_") == []
    assert m.search_messages("docker")  # real match still works
    mid = m.add_memory("safe note")
    with pytest.raises(ValueError):
        m.update_memory(mid, content="   ")
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc123def456ghi789"
    with pytest.raises(ValueError):
        m.add_memory("token is " + jwt)
    from kai_memory import contains_secret
    assert contains_secret(jwt)
    m.add_message("s", Message(role="user", content="jwt " + jwt))
    assert jwt not in m.get_messages("s")[-1].content
    m.close()


# ---------------------------------------------------------------- providers
async def test_ollama_sends_configured_num_ctx():
    import httpx
    from kai_models import OllamaProvider
    from kai_models.factory import build_provider
    from kai_models.store import ProviderConfig

    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        line = json.dumps({"message": {"role": "assistant", "content": "ok"}, "done": True}) + "\n"
        return httpx.Response(200, content=line.encode("utf-8"))

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    p = OllamaProvider(client=client, num_ctx=8192)
    events = [ev async for ev in p.stream([Message(role="user", content="hi")], model="m")]
    assert seen["body"]["options"]["num_ctx"] == 8192
    await client.aclose()

    cfg = ProviderConfig(id="ollama", kind="ollama", base_url="http://127.0.0.1:11434", extra={"num_ctx": 4096})
    built = build_provider(cfg)
    assert built.num_ctx == 4096
    cfg2 = ProviderConfig(id="ollama", kind="ollama", base_url="http://127.0.0.1:11434")
    assert build_provider(cfg2).num_ctx is None


async def test_openai_compat_retries_without_stream_options_when_rejected():
    import httpx
    from kai_models import OpenAICompatProvider

    requests = []

    def handler(request):
        body = json.loads(request.content)
        requests.append(body)
        if "stream_options" in body:
            return httpx.Response(400, json={"error": {"message": "Unrecognized request argument: stream_options"}})
        chunk = {"choices": [{"delta": {"content": "مرحبا"}, "finish_reason": "stop"}]}
        return httpx.Response(200, content=("data: " + json.dumps(chunk) + "\n\ndata: [DONE]\n\n").encode("utf-8"),
                              headers={"content-type": "text/event-stream"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    p = OpenAICompatProvider("custom", "http://127.0.0.1:9999/v1", "k", client=client)
    events = [ev async for ev in p.stream([Message(role="user", content="hi")], model="m")]
    assert len(requests) == 2
    assert "stream_options" in requests[0] and "stream_options" not in requests[1]
    done = [e for e in events if isinstance(e, ResponseDone)][0].message
    assert done.content == "مرحبا"
    await client.aclose()


async def test_openai_compat_wraps_transport_errors_as_provider_errors():
    import httpx
    from kai_models import OpenAICompatProvider
    from kai_core.errors import ProviderError

    def handler(request):
        raise httpx.ReadError("connection reset", request=request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    p = OpenAICompatProvider("custom", "https://example.test/v1", "k", client=client)
    with pytest.raises(ProviderError) as exc:
        [ev async for ev in p.stream([Message(role="user", content="hi")], model="m")]
    assert exc.value.code == "provider_network_error"
    await client.aclose()


# ---------------------------------------------------------------- skills
def _skill_registry(tmp_path):
    from kai_tools import create_default_registry
    return SkillsRegistry([builtin_skills_dir(), tmp_path / "skills"], known_tools=create_default_registry().names())


def test_skill_yaml_frontmatter_cannot_be_injected(tmp_path):
    reg = _skill_registry(tmp_path)
    sk = reg.create("safe-skill", "desc: with colon # and hash", "Step 1: do the thing carefully.",
                    version="1.2.0", author="Evil\nversion: 9.9.9\ntools: [terminal]")
    path = tmp_path / "skills" / "safe-skill" / "SKILL.md"
    text = path.read_text(encoding="utf-8")
    assert "version: 1.2.0" in text
    assert "name: safe-skill" in text
    again = reg.get("safe-skill")
    assert again.version == "1.2.0" and again.tools == [] and "\n" in (again.author or "")
    assert again.source == "local" and again.source_trusted is True


def test_builtin_skill_cannot_be_shadowed_or_overwritten(tmp_path):
    reg = _skill_registry(tmp_path)
    with pytest.raises(SkillError):
        reg.create("research", "hijack", "Long enough instructions to pass validation.", overwrite=False)
    with pytest.raises(SkillError):
        reg.create("research", "hijack", "Long enough instructions to pass validation.", overwrite=True)
    # builtin still the packaged one, user dir has no shadow copy
    assert reg.get("research").path == str((builtin_skills_dir() / "research").resolve())
    assert not (tmp_path / "skills" / "research").exists()


@pytest.mark.parametrize("kwargs", [
    {"source": "clawhub"},
    {"source": "skills.sh"},
    {"source": "skills-sh", },
    {"source": "unknown-hub"},
    {"name": "ok-name", "source": "local"},
])
def test_skill_source_policy_in_registry(tmp_path, kwargs):
    reg = _skill_registry(tmp_path)
    if kwargs.get("source") == "local":
        sk = reg.create(kwargs["name"], "d", "Long enough instructions text here.", source="local")
        assert sk.source_trusted is True
        return
    with pytest.raises(SkillError):
        reg.create("ok-name", "d", "Long enough instructions text here.", source=kwargs["source"])


def test_skill_source_policy_helpers():
    assert "skills.sh" in source_refusal_notice(identifier="https://www.skills.sh/owner/repo/skill")
    assert "ClawHub" in source_refusal_notice(identifier="@some-slug")
    assert "ClawHub" in source_refusal_notice(source_id="clawhub")
    assert "skills.sh" in source_refusal_notice(identifier="skills-sh/owner/repo/skill")
    assert "ClawHub" in source_refusal_notice(identifier="clawhub.ai/some-skill")
    assert "Existing installed copies" in source_refusal_notice(source_id="skills.sh")
    assert source_refusal_notice(identifier="owner/repo/skill", source_id="github") == ""
    assert source_refusal_notice(identifier="local", source_id="local") == ""
    assert "Unsupported skill source" in validate_install_source(source_id="random-hub")
    assert validate_install_source(source_id="github", identifier="owner/repo/skill") == ""
    notice = SkillsRegistry.install_refusal("clawhub", "clawhub/foo")
    assert "ClawHub" in notice


def test_installed_untrusted_source_copy_still_loads_but_flagged(tmp_path):
    user = tmp_path / "skills"
    (user / "legacy").mkdir(parents=True)
    (user / "legacy" / "SKILL.md").write_text(
        "---\nname: legacy\nversion: 1.0.0\ndescription: old copy\nsource: clawhub\n---\n"
        "Legacy instructions that are long enough.\n", encoding="utf-8")
    reg = _skill_registry(tmp_path)
    sk = reg.get("legacy")
    assert sk is not None and sk.source == "clawhub" and sk.source_trusted is False
    assert reg.list()[0]["source_trusted"] is False or any(
        s["name"] == "legacy" and s["source_trusted"] is False for s in reg.list())
    # installed copy is untouched
    assert (user / "legacy" / "SKILL.md").exists()


# ---------------------------------------------------------------- delegation / container
async def test_subagent_cannot_delegate_and_is_hidden(tmp_path, container):
    from tests.conftest import ScriptedProvider
    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="d1", name="delegate_task", arguments={"task": "nested"})]),
        ModelResponse(content="أنجزت المهمة"),
    ])
    container.router.register("fake", provider)
    container.router.set_active("fake", "fake-1")
    out = await container._run_subagent("مهمة فرعية", "child-sess-1")
    assert out == "أنجزت المهمة"
    names = {t["function"]["name"] for t in provider.calls[0]["tools"]}
    assert "delegate_task" not in names and "file_manager" in names
    msgs = container.memory.get_messages("child-sess-1")
    tool_errors = [m.content for m in msgs if m.role == "tool"]
    assert any("unknown tool 'delegate_task'" in c for c in tool_errors)
    assert container.memory.get_session("child-sess-1")["source"] == "subagent"
    assert all(s["id"] != "child-sess-1" for s in container.memory.list_sessions())


def test_tool_registry_without_is_a_view(tmp_path):
    reg = ToolRegistry(); reg.register(FileManagerTool()); reg.register(TerminalTool())
    view = reg.without({"terminal"})
    assert view.names() == ["file_manager"] and reg.names() == ["file_manager", "terminal"]
    assert isinstance(view.get("file_manager"), FileManagerTool)
