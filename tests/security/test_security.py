"""Security-focused tests: auth, workspace jail, hard deny-list, secrets, skills fencing."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from kai_core import AgentLoop, ModelRouter, PermissionEngine, Tool, ToolContext, ToolResult
from kai_core.types import ModelResponse, ToolCall
from kai_gateway import create_app
from kai_tools import ToolRegistry, FileManagerTool, TerminalTool
from tests.conftest import ScriptedProvider


async def test_workspace_escape_variants_blocked(tmp_path):
    ws = tmp_path / "ws"; ws.mkdir()
    secret = tmp_path / "secret.txt"; secret.write_text("top-secret")
    fm = FileManagerTool()
    ctx = ToolContext(workspace=str(ws))
    attacks = ["../secret.txt", "..\\secret.txt", "../ws/../secret.txt", str(secret), "/etc/passwd", "uploads/../../secret.txt"]
    for p in attacks:
        for action in ("read", "delete", "write"):
            args = {"action": action, "path": p}
            if action == "write":
                args["content"] = "pwned"
            r = await fm.execute(args, ctx)
            assert not r.ok, (action, p)
    assert secret.read_text() == "top-secret"


async def test_hard_deny_patterns_never_run_even_with_approval(tmp_path):
    ran = []

    async def approve(req):
        ran.append(req)
        return True

    eng = PermissionEngine(workspace=str(tmp_path), approval_callback=approve)
    term = TerminalTool()
    for cmd in ["rm -rf /", "rm -rf C:\\", "FORMAT C:", "mkfs.ext4 /dev/sda", "dd if=/dev/zero of=/dev/sda", "shutdown -h now", "del /s C:\\", "diskpart", "reg delete HKLM\\Software\\X"]:
        d = await eng.check(term, {"command": cmd})
        assert not d.allowed, cmd
        assert "hard-deny" in d.reason
    assert ran == []  # never even asked the user


async def test_file_delete_is_dangerous_and_never_auto_approved(tmp_path):
    ws = tmp_path / "ws"; ws.mkdir()
    f = ws / "keep.txt"; f.write_text("keep")
    # container.update_settings filters 'dangerous' out of auto_approve; simulate engine with only write/execute
    eng = PermissionEngine(workspace=str(ws), auto_approve={"write", "execute"}, approval_callback=None)
    d = await eng.check(FileManagerTool(), {"action": "delete", "path": "keep.txt"})
    assert not d.allowed and d.level == "dangerous"
    assert f.exists()


async def test_permission_engine_audit_trail(tmp_path):
    async def reject(req):
        return False

    eng = PermissionEngine(workspace=str(tmp_path), approval_callback=reject)
    await eng.check(FileManagerTool(), {"action": "read", "path": "."})
    await eng.check(FileManagerTool(), {"action": "write", "path": "a.txt", "content": "x"})
    await eng.check(FileManagerTool(), {"action": "delete", "path": "a.txt"})
    decisions = [(a.tool, a.level, a.decision) for a in eng.audit]
    assert decisions[0] == ("file_manager", "read", "allowed")
    assert decisions[1] == ("file_manager", "write", "rejected")
    assert decisions[2] == ("file_manager", "dangerous", "rejected")


async def test_skill_cannot_widen_or_bypass_permissions(tmp_path):
    router = ModelRouter()
    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="t", name="terminal", arguments={"command": "echo hi"})]),
        ModelResponse(content="denied"),
    ])
    router.register("fake", provider)
    router.set_active("fake", "m")
    reg = ToolRegistry(); reg.register(TerminalTool())

    class NarrowSkill:
        name = "narrow"
        version = "1.0.0"
        instructions = "Only file tools please"
        tools = ["file_manager"]

    class Skills:
        def get(self, name):
            return NarrowSkill() if name == "narrow" else None

    loop = AgentLoop(router=router, tools=reg, permissions=PermissionEngine(workspace=str(tmp_path), approval_callback=None),
                     workspace=str(tmp_path), skill_provider=Skills())
    events = [ev async for ev in loop.run("s", "run terminal", skill_names=["narrow"])]
    assert not provider.calls[0]["tools"]  # terminal is hidden by the skill allowlist (no tools offered)
    tr = [e for e in events if e["type"] == "tool_result"][0]
    assert tr["ok"] is False and "not allowed" in tr["error"]


def test_gateway_token_auth(container):
    app = create_app(container, token="s3cret-token")
    with TestClient(app) as client:
        # health stays public for probes
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/system").status_code == 401
        assert client.get("/api/system", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert client.get("/api/system", headers={"Authorization": "Bearer s3cret-token"}).status_code == 200
        assert client.get("/api/system", params={"token": "s3cret-token"}).status_code == 200
        # websocket without token is closed
        try:
            with client.websocket_connect("/ws/chat") as ws:
                ws.receive_json()
            closed = False
        except Exception:
            closed = True
        assert closed
        with client.websocket_connect("/ws/chat?token=s3cret-token") as ws:
            ws.send_json({"type": "ping"})
            assert ws.receive_json()["type"] == "pong"


def test_no_api_keys_in_any_response(container):
    secret = "sk-live-very-secret-key-987654321"
    with TestClient(create_app(container)) as client:
        client.post("/api/providers", json={"id": "secret-prov", "kind": "custom", "base_url": "https://api.example.com/v1", "api_key": secret, "models": ["m"]})
        for path in ["/api/models", "/api/settings", "/api/system", "/api/providers"]:
            r = client.get(path)
            assert secret not in r.text, path
        # key file lives in the data dir, not in the repo
        providers_file = container.provider_store.path
        assert providers_file.exists()
        assert secret in providers_file.read_text(encoding="utf-8")  # stored server-side only


def test_secrets_never_reach_model_prompt_from_terminal_results(tmp_path, monkeypatch):
    """Terminal env is scrubbed, and memory redacts secrets in messages."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env-secret-123456789")
    from kai_tools.builtin.terminal import scrubbed_env
    assert "sk-env-secret-123456789" not in json.dumps(scrubbed_env())
    from kai_memory import MemoryStore
    from kai_core.types import Message
    m = MemoryStore(tmp_path / "m.db")
    m.ensure_session("s")
    m.add_message("s", Message(role="user", content="api_key=sk-abcdefghijklmnopqrstuvwx"))
    assert "sk-abcdefghijklmnopqrstuvwx" not in m.get_messages("s")[0].content
    m.close()


def test_create_app_defaults_to_localhost_no_token_but_no_cors_wildcard(container):
    app = create_app(container)
    cors = [m for m in app.user_middleware if m.cls.__name__ == "CORSMiddleware"]
    assert cors
    options = cors[0].kwargs
    assert "*" not in options["allow_origins"]
    assert "http://localhost:5173" in options["allow_origins"]
    # no token configured -> open locally
    assert app.state.token is None
