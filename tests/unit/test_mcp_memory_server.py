"""End-to-end stdio tests for the native KAI memory MCP server."""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from kai_memory import MemoryStore
from kai_tools.mcp_memory_server import MemoryRpcServer, resolve_data_dir


def _spawn(data_dir: Path, **env_extra: str) -> subprocess.Popen:
    env = os.environ.copy()
    env["KAI_DATA_DIR"] = str(data_dir)
    env["PYTHONIOENCODING"] = "utf-8"
    env.update(env_extra)
    return subprocess.Popen(
        [sys.executable, "-m", "kai_tools.mcp_memory_server"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", env=env,
    )


def _send(proc: subprocess.Popen, payload: dict) -> None:
    assert proc.stdin is not None
    proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
    proc.stdin.flush()


def _recv(proc: subprocess.Popen) -> dict:
    assert proc.stdout is not None
    line = proc.stdout.readline()
    assert line, "server closed stdout unexpectedly"
    return json.loads(line)


def _call(proc: subprocess.Popen, request_id: int, name: str, arguments: dict | None = None) -> dict:
    _send(proc, {"jsonrpc": "2.0", "id": request_id, "method": "tools/call",
                 "params": {"name": name, "arguments": arguments or {}}})
    return _recv(proc)


def _result_json(response: dict) -> dict:
    assert "error" not in response, response
    return json.loads(response["result"]["content"][0]["text"])


def test_mcp_memory_process_initialize_tools_calls_and_clean_eof(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    seed = MemoryStore(data / "kai.db")
    seed.add_memory("KAI uses SQLite for local memory", kind="fact", scope="global", reason="seed")
    seed.add_memory("project prefers pytest", kind="preference", scope="project", project_path="/p", reason="seed")
    seed.close()

    proc = _spawn(data)
    try:
        _send(proc, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        }})
        init = _recv(proc)
        assert init["jsonrpc"] == "2.0" and init["id"] == 1
        assert init["result"]["protocolVersion"] == "2024-11-05"
        assert init["result"]["serverInfo"]["name"] == "kai-memory"
        assert "tools" in init["result"]["capabilities"]

        # notification produces no response; next request id remains aligned
        _send(proc, {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        _send(proc, {"jsonrpc": "2.0", "id": 2, "method": "ping"})
        ping = _recv(proc)
        assert ping == {"jsonrpc": "2.0", "id": 2, "result": {}}

        _send(proc, {"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
        listed = _recv(proc)
        tools = {t["name"]: t for t in listed["result"]["tools"]}
        assert list(tools) == ["memory_search", "memory_add", "memory_summary", "memory_get"]
        assert tools["memory_search"]["inputSchema"]["required"] == ["query"]
        assert tools["memory_add"]["inputSchema"]["required"] == ["content"]

        # FTS search with kind/scope/limit
        res = _result_json(_call(proc, 4, "memory_search", {"query": "SQLite"}))
        assert res["count"] == 1 and res["results"][0]["content"] == "KAI uses SQLite for local memory"
        res_scope = _result_json(_call(proc, 5, "memory_search", {"query": "project", "scope": "project"}))
        assert res_scope["count"] == 1 and res_scope["results"][0]["kind"] == "preference"
        res_none = _result_json(_call(proc, 6, "memory_search", {"query": "project", "scope": "session"}))
        assert res_none["count"] == 0
        res_kind = _result_json(_call(proc, 7, "memory_search", {"query": "pytest", "kind": "fact"}))
        assert res_kind["count"] == 0
        res_limit = _result_json(_call(proc, 8, "memory_search", {"query": "project", "limit": 1}))
        assert res_limit["count"] == 1

        # add uses existing MemoryStore path and persists to the same db
        added = _result_json(_call(proc, 9, "memory_add", {
            "content": "added through MCP", "kind": "fact", "scope": "global", "source": "test-client",
        }))
        assert added["memory"]["content"] == "added through MCP"
        assert added["memory"]["reason"] == "test-client"
        mid = added["memory"]["id"]

        got = _result_json(_call(proc, 10, "memory_get", {"id": mid}))
        assert got["memory"]["id"] == mid and got["memory"]["content"] == "added through MCP"
        missing = _call(proc, 11, "memory_get", {"id": 99999})
        assert missing["result"]["isError"] is True
        assert "not found" in missing["result"]["content"][0]["text"]

        # summary matches MemoryStore.memory_summary() shape
        summary = _result_json(_call(proc, 12, "memory_summary"))
        assert summary["total_active"] == 3
        assert summary["by_scope"] == {"global": 2, "project": 1, "session": 0}
        assert summary["by_kind"] == {"fact": 2, "preference": 1}

        # close stdin -> clean EOF exit 0
        proc.stdin.close()
        rc = proc.wait(timeout=10)
        assert rc == 0
        stderr = proc.stderr.read() if proc.stderr else ""
        assert "Traceback" not in stderr
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)


def test_mcp_memory_security_errors_limits_and_no_outside_writes(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    proc = _spawn(data)
    try:
        _send(proc, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        _recv(proc)
        # bad JSON -> parse error, server survives
        assert proc.stdin is not None
        proc.stdin.write("{broken json\n"); proc.stdin.flush()
        parse_err = _recv(proc)
        assert parse_err["error"]["code"] == -32700 and parse_err["id"] is None

        # invalid request/params/method/unknown tool are safe JSON-RPC errors
        _send(proc, {"jsonrpc": "2.0", "id": 2, "method": "nope/method"})
        assert _recv(proc)["error"]["code"] == -32601
        assert _call(proc, 3, "nope_tool", {})["error"]["code"] == -32602
        assert _call(proc, 4, "memory_search", {})["error"]["code"] == -32602
        assert _call(proc, 5, "memory_search", {"query": "x", "scope": "weird"})["error"]["code"] == -32602
        assert _call(proc, 6, "memory_add", {})["error"]["code"] == -32602
        assert _call(proc, 7, "memory_add", {"content": "x" * 4001})["error"]["code"] == -32602
        assert _call(proc, 8, "memory_add", {"content": "x", "kind": "k" * 65})["error"]["code"] == -32602
        assert _call(proc, 9, "memory_get", {"id": -1})["error"]["code"] == -32602
        assert _call(proc, 10, "memory_summary", {"junk": 1})["error"]["code"] == -32602

        # secret values are refused by the existing memory guard and never echoed
        secret = "sk-abcdefghijklmnopqrstuvwxyz123456"
        secret_resp = _call(proc, 11, "memory_add", {"content": f"my key is {secret}"})
        assert secret_resp["result"]["isError"] is True
        assert secret not in json.dumps(secret_resp)
        assert "secret" in secret_resp["result"]["content"][0]["text"].lower()
        # source secret also refused
        src_resp = _call(proc, 12, "memory_add", {"content": "safe note", "source": f"Bearer {secret}"})
        assert src_resp["result"]["isError"] is True and secret not in json.dumps(src_resp)

        # oversized line > 2MB is rejected without crashing; next request still works
        big = "x" * (2 * 1024 * 1024 + 500)
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 13, "method": "ping", "params": {"pad": big}}) + "\n")
        proc.stdin.flush()
        oversize = _recv(proc)
        assert oversize["error"]["code"] == -32600
        _send(proc, {"jsonrpc": "2.0", "id": 14, "method": "ping"})
        assert _recv(proc) == {"jsonrpc": "2.0", "id": 14, "result": {}}

        # only the memory database exists in the data dir; no shell or extra files
        proc.stdin.close(); assert proc.wait(timeout=10) == 0
    finally:
        if proc.poll() is None:
            proc.kill(); proc.wait(timeout=5)
    assert [p.name for p in data.iterdir() if p.is_file() and p.name.startswith("kai.db")]
    assert not any(p.name not in {"kai.db", "kai.db-wal", "kai.db-shm"} for p in data.iterdir())


def test_mcp_memory_respects_kai_data_dir_and_server_direct_handler(tmp_path):
    data = tmp_path / "custom_data"
    # env resolution
    old = os.environ.get("KAI_DATA_DIR")
    os.environ["KAI_DATA_DIR"] = str(data)
    try:
        assert resolve_data_dir(None) == data.resolve()
    finally:
        if old is None:
            os.environ.pop("KAI_DATA_DIR", None)
        else:
            os.environ["KAI_DATA_DIR"] = old
    # direct handler with an in-memory-ish store file: notifications ignore, output bounded
    store = MemoryStore(data / "kai.db")
    try:
        store.add_memory("direct handler memory about coffee", kind="fact")
        server = MemoryRpcServer(store, max_response_bytes=120)
        # oversized response becomes a safe JSON-RPC error rather than > cap line
        oversized = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert oversized["id"] == 1
        encoded = server._encode(oversized, 1)
        assert len(encoded) <= 200 and b"response too large" in encoded
        assert server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
        ok = server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                    "params": {"name": "memory_search", "arguments": {"query": "coffee"}}})
        assert "coffee" in ok["result"]["content"][0]["text"]
        # oversized request line cap works through serve() with byte streams
        import io
        line_capped = MemoryRpcServer(store, max_line_bytes=100, max_response_bytes=4096)
        out = io.BytesIO()
        inp = io.BytesIO(b'{"jsonrpc":"2.0","id":3,"method":"ping","pad":"' + b"y" * 2000 + b'"}\n')
        assert line_capped.serve(io.BytesIO(inp.getvalue()), out) == 0
        decoded = json.loads(out.getvalue().decode().splitlines()[0])
        assert decoded["error"]["code"] == -32600 and "too large" in decoded["error"]["message"]
    finally:
        store.close()
    # raw sqlite table has the expected memory row only (no files outside db)
    con = sqlite3.connect(data / "kai.db")
    try:
        assert con.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == 1
        assert con.execute("SELECT content FROM memories").fetchone()[0] == "direct handler memory about coffee"
    finally:
        con.close()


def test_cli_mcp_memory_parser_and_help(capsys):
    from kai_api.cli import build_parser, main

    with pytest.raises(SystemExit) as exc:
        main(["mcp-memory", "--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "mcp-memory" in out.lower() and "data-dir" in out.lower()
    parser = build_parser()
    ns = parser.parse_args(["--data-dir", "d", "mcp-memory"])
    assert ns.command == "mcp-memory" and ns.func.__name__ == "cmd_mcp_memory"
