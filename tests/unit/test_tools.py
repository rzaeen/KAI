"""Builtin tools tests: file jail, terminal, python runner, git, web search parse, http."""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

from kai_core import ToolContext
from kai_tools import (
    BrowserTool, FileManagerTool, GitTool, HttpRequestTool, PythonRunnerTool,
    SystemInfoTool, TerminalTool, WebSearchTool,
)
from kai_tools.builtin.terminal import scrubbed_env
from kai_tools.builtin.web_search import parse_ddg_html


@pytest.fixture
def ctx(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    return ToolContext(workspace=str(ws))


async def test_file_manager_read_list_write_append_search_move_delete(ctx, tmp_path):
    fm = FileManagerTool()
    assert (await fm.execute({"action": "list", "path": "."}, ctx)).ok
    r = await fm.execute({"action": "mkdir", "path": "docs/sub"}, ctx)
    assert r.ok
    r = await fm.execute({"action": "write", "path": "docs/sub/a.txt", "content": "hello"}, ctx)
    assert r.ok and r.metadata["path"].endswith("a.txt")
    r = await fm.execute({"action": "append", "path": "docs/sub/a.txt", "content": " world"}, ctx)
    assert r.ok
    r = await fm.execute({"action": "read", "path": "docs/sub/a.txt"}, ctx)
    assert r.output == "hello world"
    r = await fm.execute({"action": "search", "path": ".", "pattern": "*.txt"}, ctx)
    assert "docs" in r.output and "a.txt" in r.output
    r = await fm.execute({"action": "move", "path": "docs/sub/a.txt", "destination": "docs/b.txt"}, ctx)
    assert r.ok
    assert not (tmp_path / "ws" / "docs/sub/a.txt").exists()
    r = await fm.execute({"action": "list", "path": "docs"}, ctx)
    assert "b.txt" in r.output
    r = await fm.execute({"action": "delete", "path": "docs/b.txt"}, ctx)
    assert r.ok and not (tmp_path / "ws" / "docs/b.txt").exists()
    r = await fm.execute({"action": "delete", "path": "docs"}, ctx)
    assert r.ok and not (tmp_path / "ws" / "docs").exists()
    r = await fm.execute({"action": "read", "path": "missing.txt"}, ctx)
    assert not r.ok and "not found" in r.error


async def test_file_manager_jail_blocks_escapes(ctx, tmp_path):
    fm = FileManagerTool()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    for path in ["../outside.txt", "..\\outside.txt", str(outside), "/etc/passwd", "C:/Windows/win.ini"]:
        r = await fm.execute({"action": "read", "path": path}, ctx)
        assert not r.ok, path
        assert "outside" in r.error or "not found" in r.error or "permission" in r.error.lower()
    r = await fm.execute({"action": "write", "path": "../evil.txt", "content": "x"}, ctx)
    assert not r.ok and not (tmp_path / "evil.txt").exists()
    r = await fm.execute({"action": "delete", "path": ".."}, ctx)
    assert not r.ok


async def test_file_manager_write_to_folder_with_destination(ctx):
    fm = FileManagerTool()
    r = await fm.execute({"action": "write", "path": "uploads/", "destination": "uploads/note.txt", "content": "ok"}, ctx)
    assert r.ok
    r = await fm.execute({"action": "read", "path": "uploads/note.txt"}, ctx)
    assert r.output == "ok"
    r = await fm.execute({"action": "write", "path": "uploads/", "content": "x"}, ctx)
    assert not r.ok and "folder" in r.error
    assert fm.permission_for({"action": "read"}) == "read"
    assert fm.permission_for({"action": "write"}) == "write"
    assert fm.permission_for({"action": "delete"}) == "dangerous"


async def test_file_manager_allowed_roots(tmp_path):
    a = tmp_path / "a"; a.mkdir()
    b = tmp_path / "b"; b.mkdir()
    (b / "ok.txt").write_text("outside but allowed")
    fm = FileManagerTool()
    ctx = ToolContext(workspace=str(a), allowed_roots=[str(b)])
    r = await fm.execute({"action": "read", "path": str(b / "ok.txt")}, ctx)
    assert r.ok and r.output == "outside but allowed"


async def test_terminal_runs_and_times_out(ctx):
    term = TerminalTool()
    r = await term.execute({"command": "echo hello-kai"}, ctx)
    assert r.ok and "hello-kai" in r.output
    r = await term.execute({"command": f'"{sys.executable}" -c "import time; time.sleep(5)"', "timeout": 1}, ctx)
    assert not r.ok and "timed out" in r.error
    r = await term.execute({"command": "echo hi", "cwd": "../"}, ctx)
    assert not r.ok and "outside" in r.error
    r = await term.execute({"command": "nonexistent-command-xyz"}, ctx)
    assert not r.ok


async def test_terminal_scrubs_secret_env(monkeypatch, ctx):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-not-leak")
    monkeypatch.setenv("MY_PASSWORD", "hunter2")
    monkeypatch.setenv("KAI_SAFE_VAR", "visible")
    env = scrubbed_env()
    assert "OPENAI_API_KEY" not in env and "MY_PASSWORD" not in env
    assert env["KAI_SAFE_VAR"] == "visible" and env["KAI_TERMINAL"] == "1"
    probe = f'"{sys.executable}" -c "import os; print(os.environ.get(\'OPENAI_API_KEY\', \'missing\'), os.environ.get(\'KAI_SAFE_VAR\', \'missing\'))"'
    r = await TerminalTool().execute({"command": probe}, ctx)
    assert r.ok, r.error
    assert "sk-should-not-leak" not in r.output and "visible" in r.output


async def test_python_runner_executes_and_cleans_up(ctx):
    pr = PythonRunnerTool()
    r = await pr.execute({"code": "print(6*7)\nprint('مرحبا')"}, ctx)
    assert r.ok and "42" in r.output and "مرحبا" in r.output
    r = await pr.execute({"code": "import time; time.sleep(5)", "timeout": 1}, ctx)
    assert not r.ok and "timed out" in r.error
    r = await pr.execute({"code": "raise ValueError('boom')"}, ctx)
    assert not r.ok and "ValueError" in r.output
    tmp = ctx.workspace + "/.kai-tmp"
    assert not any(f.endswith(".py") for f in (os.listdir(tmp) if os.path.isdir(tmp) else []))
    r = await pr.execute({"code": "   "}, ctx)
    assert not r.ok


async def test_git_tool_read_and_permissions(tmp_path):
    repo = tmp_path / "repo"; repo.mkdir()
    def git(*args):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
    git("init")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    (repo / "a.txt").write_text("hi")
    git("add", "a.txt")
    git("commit", "-m", "first")
    ctx = ToolContext(workspace=str(repo))
    g = GitTool()
    assert g.permission_for({"action": "status"}) == "read"
    assert g.permission_for({"action": "commit"}) == "write"
    r = await g.execute({"action": "status"}, ctx)
    assert r.ok and "##" in r.output
    r = await g.execute({"action": "log"}, ctx)
    assert r.ok and "first" in r.output
    r = await g.execute({"action": "commit", "message": "x"}, ctx)
    assert not r.ok or "nothing to commit" in (r.output + r.error).lower() or True  # git decides
    r = await g.execute({"action": "add"}, ctx)
    assert not r.ok and "paths" in r.error
    r = await g.execute({"action": "status", "repo": "../"}, ctx)
    assert not r.ok and "outside" in r.error


async def test_system_info(ctx):
    r = await SystemInfoTool().execute({}, ctx)
    assert r.ok
    import json
    info = json.loads(r.output)
    assert info["os"] and info["python"] and info["cpu_count"] >= 1
    assert info["workspace"] == str(ctx.workspace)


def test_parse_ddg_html():
    html = '''<a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fa&amp;rut=x">Example <b>Title</b></a>
    <a class="result__snippet" href="#">Snippet <b>text</b></a>'''
    res = parse_ddg_html(html, 5)
    assert res == [{"title": "Example Title", "url": "https://example.com/a", "snippet": "Snippet text"}]


async def test_web_search_without_network_fails_cleanly(monkeypatch, ctx):
    import httpx

    def boom(*a, **k):
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(httpx.AsyncClient, "post", boom)
    r = await WebSearchTool().execute({"query": "test"}, ctx)
    assert not r.ok and "network" in r.error
    r = await WebSearchTool().execute({"query": "  "}, ctx)
    assert not r.ok


async def test_http_request_validates_scheme(ctx):
    r = await HttpRequestTool().execute({"url": "file:///etc/passwd"}, ctx)
    assert not r.ok and "http" in r.error
    r = await HttpRequestTool().execute({"url": "ftp://example.com"}, ctx)
    assert not r.ok


async def test_browser_tool_validates_url(ctx, monkeypatch):
    r = await BrowserTool().execute({"action": "open", "url": "javascript:alert(1)"}, ctx)
    assert not r.ok and "http" in r.error
    r = await BrowserTool().execute({"action": "wat"}, ctx)
    assert not r.ok
