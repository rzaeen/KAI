"""Security regression tests from the KAI-Core review (gateway, tools, skills)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from kai_core import AgentLoop, ModelRouter, PermissionEngine, ToolContext
from kai_core.types import ModelResponse, ToolCall
from kai_gateway import create_app
from kai_tools import FileManagerTool, TerminalTool, ToolRegistry
from tests.conftest import ScriptedProvider


async def test_hard_deny_variants_blocked_without_prompting(tmp_path):
    asked = []

    async def approve(req):
        asked.append(req)
        return True

    eng = PermissionEngine(workspace=str(tmp_path), approval_callback=approve)
    term = TerminalTool()
    variants = [
        "rm -rf /*", "rm -fr /", "rm -r -f /", 'sudo rm -rf "/"',
        "sudo rm --no-preserve-root -rf /", "rm -rf ~", "rm -rf /Windows", "rm -rf /etc",
        "Remove-Item -Recurse -Force C:\\", "del /f /s /q C:\\*", "rd /s /q C:\\",
        "reboot", "Stop-Computer -Force",
    ]
    for cmd in variants:
        d = await eng.check(term, {"command": cmd})
        assert not d.allowed and "hard-deny" in d.reason, cmd
    assert asked == []  # hard-deny never reaches the approver

    # ordinary workspace commands are NOT hard-denied; they still require approval
    for cmd in ["rm -rf build", "rm -rf ./dist", "echo hi", "ls -la /tmp"]:
        d = await eng.check(term, {"command": cmd})
        assert d.allowed and d.requires_approval, cmd


async def test_file_manager_refuses_to_delete_or_move_workspace_root(tmp_path):
    ws = tmp_path / "ws"; ws.mkdir()
    (ws / "keep.txt").write_text("keep")
    fm = FileManagerTool()
    ctx = ToolContext(workspace=str(ws))

    async def approve(req):
        return True

    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="d1", name="file_manager", arguments={"action": "delete", "path": "."})]),
        ModelResponse(tool_calls=[ToolCall(id="m1", name="file_manager", arguments={"action": "move", "path": ".", "destination": "gone"})]),
        ModelResponse(content="ممنوع"),
    ])
    router = ModelRouter(); router.register("fake", provider); router.set_active("fake", "m")
    reg = ToolRegistry(); reg.register(fm)
    loop = AgentLoop(router=router, tools=reg,
                     permissions=PermissionEngine(workspace=str(ws), approval_callback=approve),
                     workspace=str(ws))
    events = [ev async for ev in loop.run("s", "احذف كل شيء")]
    results = [e for e in events if e["type"] == "tool_result"]
    assert all(not r["ok"] and "workspace root" in r["error"] for r in results)
    assert ws.exists() and (ws / "keep.txt").exists()


async def test_file_search_in_allowed_root_outside_workspace(tmp_path):
    a = tmp_path / "a"; a.mkdir()
    b = tmp_path / "b"; b.mkdir()
    (b / "found.txt").write_text("x")
    r = await FileManagerTool().execute(
        {"action": "search", "path": str(b), "pattern": "*.txt"},
        ToolContext(workspace=str(a), allowed_roots=[str(b)]),
    )
    assert r.ok and "found.txt" in r.output


def test_websocket_rejects_cross_origin_handshake(container):
    app = create_app(container, token=None)
    with TestClient(app) as client:
        for origin in ["https://evil.example", "http://attacker.test:8765", "null"]:
            with pytest.raises(Exception):
                with client.websocket_connect("/ws/chat", headers={"origin": origin}) as ws:
                    ws.receive_json()
            with pytest.raises(Exception):
                with client.websocket_connect("/ws/notifications", headers={"origin": origin}) as ws:
                    ws.receive_json()

        # same-machine origins and native shells are allowed
        for origin in ["http://localhost:5173", "http://127.0.0.1:8765", "tauri://localhost",
                       "http://tauri.localhost", "https://tauri.localhost"]:
            with client.websocket_connect("/ws/chat", headers={"origin": origin}) as ws:
                ws.send_json({"type": "ping"})
                assert ws.receive_json()["type"] == "pong"

        # non-browser clients (no Origin) keep working
        with client.websocket_connect("/ws/chat") as ws:
            ws.send_json({"type": "ping"})
            assert ws.receive_json()["type"] == "pong"


def test_upload_size_limit_and_dot_names(container, tmp_workspace, monkeypatch):
    import kai_gateway.app as app_mod
    app = create_app(container)
    with TestClient(app) as client:
        # ".." and "." must never resolve to the uploads parent / workspace root
        for bad in ["..", ".", "a/../../.."]:
            r = client.post("/api/upload", files={"file": (bad, b"hello", "text/plain")})
            assert r.status_code == 200, (bad, r.text)
            body = r.json()
            assert body["relative_path"].startswith("uploads/")
            assert (tmp_workspace / body["relative_path"]).resolve().parent == (tmp_workspace / "uploads").resolve()

        monkeypatch.setattr(app_mod, "MAX_UPLOAD_BYTES", 10)
        ok = client.post("/api/upload", files={"file": ("small.txt", b"1234567890", "text/plain")})
        assert ok.status_code == 200
        too_big = client.post("/api/upload", files={"file": ("big.txt", b"x" * 11, "text/plain")})
        assert too_big.status_code == 413


def test_websocket_cancel_releases_pending_approval(container, tmp_workspace):
    provider = ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="w1", name="file_manager", arguments={"action": "write", "path": "cancel.txt", "content": "no"})]),
        ModelResponse(content="never"),
    ])
    container.router.register("fake", provider)
    with TestClient(create_app(container)) as client:
        with client.websocket_connect("/ws/chat") as ws:
            ws.send_json({"type": "user_message", "text": "اكتب ملف"})
            seen = []
            tool_results = []
            approval_id = None
            sent_cancel = False
            while True:
                ev = ws.receive_json()
                seen.append(ev["type"])
                if ev["type"] == "approval_required" and not sent_cancel:
                    approval_id = ev["id"]
                    ws.send_json({"type": "cancel"})
                    sent_cancel = True
                if ev["type"] == "approval_resolved":
                    assert ev["approved"] is False and ev["id"] == approval_id
                if ev["type"] == "tool_result":
                    tool_results.append(ev)
                if ev["type"] == "done":
                    break
            assert "approval_required" in seen and "approval_resolved" in seen
            assert "cancelled" in seen and "done" in seen
            assert tool_results and tool_results[0]["ok"] is False
            assert not (tmp_workspace / "cancel.txt").exists()


def test_skill_api_refuses_excluded_sources(container):
    with TestClient(create_app(container)) as client:
        body = {"name": "bad-source", "description": "d", "instructions": "Long enough instructions text here."}
        r1 = client.post("/api/skills", json={**body, "source": "clawhub"})
        assert r1.status_code == 400 and "ClawHub" in r1.json()["detail"]
        r2 = client.post("/api/skills", json={**body, "source": "skills.sh"})
        assert r2.status_code == 400 and "skills.sh" in r2.json()["detail"]
        r3 = client.post("/api/skills", json={**body, "source": "skills-sh/owner/repo/x"})
        assert r3.status_code == 400
        r4 = client.post("/api/skills", json={**body, "source": "random-hub"})
        assert r4.status_code == 400 and "Unsupported" in r4.json()["detail"]
        ok = client.post("/api/skills", json={**body, "name": "good-source", "source": "local"})
        assert ok.status_code == 200
        assert ok.json()["skill"]["source"] == "local" and ok.json()["skill"]["source_trusted"] is True


def test_gateway_allowed_roots_setting_enforced(container, tmp_workspace, tmp_path):
    outside = tmp_path / "outside"; outside.mkdir()
    (outside / "ok.txt").write_text("allowed via settings", encoding="utf-8")
    container.router.register("fake", ScriptedProvider([
        ModelResponse(tool_calls=[ToolCall(id="c1", name="file_manager", arguments={"action": "read", "path": str(outside / "ok.txt")})]),
        ModelResponse(content="تمت القراءة"),
    ]))
    with TestClient(create_app(container)) as client:
        r = client.put("/api/settings", json={"allowed_roots": [str(outside)]})
        assert r.json()["settings"]["allowed_roots"] == [str(outside)]
        data = client.post("/api/chat", json={"text": "اقرأ"}).json()
        tr = [e for e in data["events"] if e["type"] == "tool_result"][0]
        assert tr["ok"] is True and "allowed via settings" in tr["output"]
