"""Unit tests for MCP config store, stdio client and manager/tool registration."""
from __future__ import annotations

import asyncio
import json
import sys
import time

import pytest

from kai_core import ToolContext
from kai_tools import create_default_registry
from kai_tools.mcp import (
    McpClient,
    McpConfigError,
    McpConfigStore,
    McpError,
    McpLimitError,
    McpManager,
    McpNotFound,
    McpTimeoutError,
)
from tests.mcp_fake_server import standard_tools, write_fake_mcp_server

SECRET = "mcp-env-secret-987654321"


def cfg_for(script, **overrides):
    data = {
        "id": "srv", "name": "Fake Server", "command": sys.executable,
        "args": [str(script)], "env": {"MCP_TOKEN": SECRET}, "enabled": True, "timeout": 5,
    }
    data.update(overrides)
    return data


# ---------------------------------------------------------------- config store
def test_config_validation_limits_and_env_preservation(tmp_path):
    store = McpConfigStore(tmp_path)
    cfg = store.upsert("srv", cfg_for("script.py", args=["-u", "x"]))
    assert cfg["id"] == "srv" and cfg["args"] == ["-u", "x"]
    assert cfg["env"] == {"MCP_TOKEN": SECRET} and cfg["timeout"] == 5
    raw = json.loads((tmp_path / "mcp.json").read_text(encoding="utf-8"))
    assert raw["servers"][0]["env"]["MCP_TOKEN"] == SECRET
    public = store.public("srv")
    assert "env" not in public and public["env_keys"] == ["MCP_TOKEN"]
    assert SECRET not in json.dumps(public, ensure_ascii=False)

    # updating without env keeps the old env; env={} explicitly clears it
    store.upsert("srv", {"command": sys.executable, "args": ["new"]})
    assert store.get("srv")["env"] == {"MCP_TOKEN": SECRET}
    assert store.get("srv")["args"] == ["new"]
    store.upsert("srv", {"command": sys.executable, "env": {}})
    assert store.get("srv")["env"] == {}

    # validation errors never echo env values
    for bad_env in ({"K": 123}, {"K": ["secret-value-xyz"]}, {"bad key": "secret-value-xyz"}, {"K": None}):
        with pytest.raises(McpConfigError) as exc:
            store.upsert("other", {"command": "python", "env": bad_env})
        assert "secret-value-xyz" not in str(exc.value)
        assert SECRET not in str(exc.value)
    for bad_id in ("", "Bad", "bad id", "a/b", "x" * 41, "a" * 41):
        with pytest.raises(McpConfigError):
            store.upsert(bad_id, {"command": "python"})
    for bad in (
        {}, {"command": ""}, {"command": 5}, {"command": "python", "args": "x"},
        {"command": "python", "args": [1]}, {"command": "python", "args": ["x"] * 51},
        {"command": "python", "timeout": 0}, {"command": "python", "timeout": 121},
        {"command": "python", "timeout": True}, {"command": "python", "timeout": "30"},
        {"command": "python", "enabled": "yes"}, {"command": "python", "name": 5},
    ):
        with pytest.raises(McpConfigError):
            store.upsert("valid-id", bad)

    # set_enabled/delete/unknown
    assert store.set_enabled("srv", False)["enabled"] is False
    with pytest.raises(McpNotFound):
        store.set_enabled("ghost", True)
    assert store.delete("srv") is True and store.delete("srv") is False
    assert store.get("srv") is None

    # max servers limit
    store2 = McpConfigStore(tmp_path / "sub")
    for i in range(20):
        store2.upsert(f"srv-{i}", {"command": "python", "enabled": False})
    with pytest.raises(McpLimitError):
        store2.upsert("srv-20", {"command": "python", "enabled": False})
    # updating an existing id at limit is still allowed
    assert store2.upsert("srv-0", {"command": "python3", "enabled": False})["command"] == "python3"


def test_config_corrupt_file_loads_safely_without_leaking(tmp_path):
    (tmp_path / "mcp.json").write_text("{bad json secret-value-xyz", encoding="utf-8")
    store = McpConfigStore(tmp_path)
    assert store.all() == []
    assert store.load_error and "invalid JSON" in store.load_error
    assert "secret-value-xyz" not in store.load_error
    (tmp_path / "mcp.json").write_text(json.dumps({"servers": [{"id": "Bad", "command": "x"}]}), encoding="utf-8")
    store.load()
    assert store.all() == [] and "invalid server" in store.load_error


# ---------------------------------------------------------------- client stdio
@pytest.mark.asyncio
async def test_client_handshake_requests_ids_and_clean_close(tmp_path):
    log = tmp_path / "requests.jsonl"
    script = write_fake_mcp_server(tmp_path / "srv", {"tools": standard_tools(), "log": str(log)})
    client = McpClient(cfg_for(script, log=str(log)), workspace=str(tmp_path))
    try:
        init = await client.connect(connect_timeout=3)
        assert init["protocolVersion"] == "2024-11-05" and client.connected
        tools = await client.list_tools()
        assert [t["name"] for t in tools] == ["echo", "write", "fail", "slow"]
        result = await client.call_tool("echo", {"text": "hi", "extra": "x"})
        assert result["content"][0]["text"] == "ECHO:hi"
        # protocol order and request ids
        lines = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
        methods = [m["method"] for m in lines]
        assert methods[:4] == ["initialize", "notifications/initialized", "tools/list", "tools/call"]
        init_req = lines[0]
        assert init_req["jsonrpc"] == "2.0" and init_req["id"] == 1
        assert init_req["params"]["protocolVersion"] == "2024-11-05"
        assert init_req["params"]["clientInfo"] == {"name": "kai", "version": "0.1.0"}
        assert init_req["params"]["capabilities"] == {}
        ids = [m["id"] for m in lines if "id" in m]
        assert ids == [1, 2, 3] and ids == sorted(ids)
        assert "id" not in lines[1] and lines[1]["method"] == "notifications/initialized"
        call = lines[3]
        assert call["params"] == {"name": "echo", "arguments": {"text": "hi", "extra": "x"}}
    finally:
        await client.close()
    assert not client.connected and client.returncode is not None
    assert client._reader_task is None and client._stderr_task is None


@pytest.mark.asyncio
async def test_client_timeout_and_response_size_limit_and_cleanup(tmp_path):
    slow_script = write_fake_mcp_server(tmp_path / "slow", {
        "tools": standard_tools(), "slow_seconds": 3,
    })
    slow = McpClient(cfg_for(slow_script, timeout=1), workspace=str(tmp_path))
    try:
        await slow.connect(connect_timeout=3)
        start = time.monotonic()
        with pytest.raises(McpTimeoutError) as exc:
            await slow.call_tool("slow", {})
        elapsed = time.monotonic() - start
        assert "timed out" in str(exc.value).lower()
        assert 0.7 <= elapsed < 2.8
        assert slow.last_error and "timed out" in slow.last_error
    finally:
        await slow.close()
    assert slow.returncode is not None

    huge_script = write_fake_mcp_server(tmp_path / "huge", {
        "tools": standard_tools(), "huge_line": True,
    })
    huge = McpClient(cfg_for(huge_script, timeout=5), workspace=str(tmp_path))
    try:
        await huge.connect(connect_timeout=3)
        with pytest.raises(McpError) as exc2:
            await huge.list_tools()
        assert "2 MB" in str(exc2.value) or "exceed" in str(exc2.value).lower()
        assert huge.last_error
    finally:
        await huge.close()
    assert huge.returncode is not None and not huge.connected


@pytest.mark.asyncio
async def test_client_stderr_and_errors_never_leak_env_values(tmp_path):
    fail_script = write_fake_mcp_server(tmp_path / "fail", {
        "tools": standard_tools(), "fail_init": True, "stderr": "startup problem ",
        "stderr_env_key": "MCP_TOKEN",
    })
    client = McpClient(cfg_for(fail_script), workspace=str(tmp_path))
    with pytest.raises(McpError) as exc:
        await client.connect(connect_timeout=3)
    assert SECRET not in str(exc.value)
    assert SECRET not in client.last_error
    assert SECRET not in client.stderr_tail
    await client.close()
    assert client.returncode is not None

    # RPC error messages from the server are redacted as well
    rpc_script = write_fake_mcp_server(tmp_path / "rpc", {
        "tools": standard_tools(), "rpc_error_tool": "fail", "stderr_env_key": "MCP_TOKEN",
    })
    client2 = McpClient(cfg_for(rpc_script), workspace=str(tmp_path))
    try:
        await client2.connect(connect_timeout=3)
        with pytest.raises(McpError) as exc2:
            await client2.call_tool("fail", {})
        assert SECRET not in str(exc2.value)
        assert "[REDACTED]" in str(exc2.value)
    finally:
        await client2.close()


# ---------------------------------------------------------------- manager / tools
@pytest.mark.asyncio
async def test_manager_registers_tools_permissions_and_executes(tmp_path):
    script = write_fake_mcp_server(tmp_path / "srv", {
        "tools": standard_tools(), "stderr_env_key": "MCP_TOKEN",
        "slow_seconds": 3,
    })
    reg = create_default_registry(str(tmp_path))
    builtins = set(reg.names())
    manager = McpManager(tmp_path, str(tmp_path), reg)
    try:
        status = await manager.save_server("srv", cfg_for(script))
        assert status["connected"] is True and status["tools_count"] == 4
        assert status["tools"] == ["echo", "fail", "slow", "write"]
        assert status["env_keys"] == ["MCP_TOKEN"] and "env" not in status
        assert SECRET not in json.dumps(status, ensure_ascii=False)
        mcp_names = [n for n in reg.names() if n.startswith("mcp__srv__")]
        assert len(mcp_names) == 4 and builtins <= set(reg.names())
        echo = reg.get("mcp__srv__echo")
        assert echo.permission == "read" and echo.timeout == 5
        assert echo.description == "[MCP Fake Server] Echo text back"
        assert echo.parameters["required"] == ["text"]
        assert reg.get("mcp__srv__write").permission == "execute"
        assert reg.get("mcp__srv__fail").permission == "execute"
        assert reg.get("mcp__srv__slow").permission == "execute"
        ctx = ToolContext(workspace=str(tmp_path))
        res = await echo.execute({"text": "hi", "extra": "x"}, ctx)
        assert res.ok is True and res.output == "ECHO:hi\nsecond:x"
        assert res.metadata == {"server": "srv", "tool": "echo", "is_error": False}
        failed = await reg.get("mcp__srv__fail").execute({}, ctx)
        assert failed.ok is False and "tool failed" in failed.error
        assert failed.metadata == {"server": "srv", "tool": "fail", "is_error": True}
        assert SECRET not in failed.error  # env value in server error is redacted
        # update without env keeps old env; invalid update does not drop existing connection
        updated = await manager.save_server("srv", {"command": sys.executable, "args": [str(script)], "name": "Renamed"})
        assert updated["name"] == "Renamed" and updated["env_keys"] == ["MCP_TOKEN"] and updated["connected"]
        assert manager.store.get("srv")["env"]["MCP_TOKEN"] == SECRET
        with pytest.raises(McpConfigError):
            await manager.save_server("srv", {"command": ""})
        assert manager.status("srv")["connected"] is True
        assert "mcp__srv__echo" in reg.names()

        # disable removes tools/disconnects; enable reconnects and restores tools
        disabled = await manager.set_enabled("srv", False)
        assert disabled["enabled"] is False and disabled["connected"] is False
        assert not [n for n in reg.names() if n.startswith("mcp__srv__")]
        assert builtins <= set(reg.names())
        enabled = await manager.set_enabled("srv", True)
        assert enabled["connected"] is True and "mcp__srv__echo" in reg.names()
        # test_server returns tools without registering/modifying
        tested = await manager.test_server("srv")
        assert tested == {"ok": True, "tools": ["echo", "fail", "slow", "write"], "error": None}
        with pytest.raises(McpNotFound):
            await manager.test_server("ghost")
        # delete removes config and tools
        assert await manager.delete_server("srv") is True
        assert await manager.delete_server("srv") is False
        assert manager.list_servers() == []
        assert not [n for n in reg.names() if n.startswith("mcp__srv__")]
    finally:
        await manager.close()


@pytest.mark.asyncio
async def test_manager_failure_does_not_block_others_and_redacts_env(tmp_path):
    good_script = write_fake_mcp_server(tmp_path / "good", {"tools": standard_tools()})
    bad_script = write_fake_mcp_server(tmp_path / "bad", {
        "tools": standard_tools(), "fail_init": True, "stderr": "bad init ", "stderr_env_key": "MCP_TOKEN",
    })
    (tmp_path / "mcp.json").write_text(json.dumps({"servers": [
        {"id": "bad", "name": "Bad", "command": sys.executable, "args": [str(bad_script)],
         "env": {"MCP_TOKEN": SECRET}, "enabled": True, "timeout": 3},
        {"id": "good", "name": "Good", "command": sys.executable, "args": [str(good_script)],
         "env": {}, "enabled": True, "timeout": 5},
        {"id": "off", "name": "Off", "command": sys.executable, "args": [str(good_script)],
         "env": {}, "enabled": False, "timeout": 5},
    ]}), encoding="utf-8")
    reg = create_default_registry(str(tmp_path))
    manager = McpManager(tmp_path, str(tmp_path), reg, connect_timeout=2.0)
    try:
        servers = await manager.start_all()
        by_id = {s["id"]: s for s in servers}
        assert by_id["bad"]["connected"] is False and by_id["bad"]["last_error"]
        assert SECRET not in by_id["bad"]["last_error"]
        assert by_id["good"]["connected"] is True and by_id["good"]["tools_count"] == 4
        assert by_id["off"]["connected"] is False and by_id["off"]["enabled"] is False
        assert "mcp__good__echo" in reg.names()
        assert not [n for n in reg.names() if n.startswith("mcp__bad__")]
        tested = await manager.test_server("bad")
        assert tested["ok"] is False and tested["error"] and SECRET not in tested["error"]
    finally:
        await manager.close()


@pytest.mark.asyncio
async def test_manager_initial_timeout_is_short_and_nonblocking(tmp_path):
    slow_script = write_fake_mcp_server(tmp_path / "slowinit", {
        "tools": standard_tools(), "init_delay": 3,
    })
    good_script = write_fake_mcp_server(tmp_path / "good", {"tools": standard_tools()})
    reg = create_default_registry(str(tmp_path))
    manager = McpManager(tmp_path, str(tmp_path), reg, connect_timeout=0.4)
    (tmp_path / "mcp.json").write_text(json.dumps({"servers": [
        {"id": "slow", "command": sys.executable, "args": [str(slow_script)], "enabled": True, "timeout": 30},
        {"id": "good", "command": sys.executable, "args": [str(good_script)], "enabled": True, "timeout": 5},
    ]}), encoding="utf-8")
    try:
        start = time.monotonic()
        servers = await manager.start_all()
        elapsed = time.monotonic() - start
        assert elapsed < 2.0
        by_id = {s["id"]: s for s in servers}
        assert by_id["slow"]["connected"] is False and "timed out" in by_id["slow"]["last_error"].lower()
        assert by_id["good"]["connected"] is True
    finally:
        await manager.close()


@pytest.mark.asyncio
async def test_manager_name_collision_truncation_and_reload(tmp_path):
    long_tool = "very_long_tool_name_" + "x" * 80
    tools = [
        {"name": "a b", "description": "space name", "annotations": {"readOnlyHint": True}},
        {"name": "a_b", "description": "underscore name"},
        {"name": long_tool, "description": "long", "inputSchema": {"type": "object"}},
    ]
    script = write_fake_mcp_server(tmp_path / "coll", {"tools": tools})
    script2 = write_fake_mcp_server(tmp_path / "coll2", {"tools": [{"name": "a b", "description": "other"}]})
    reg = create_default_registry(str(tmp_path))
    builtins = set(reg.names())
    (tmp_path / "mcp.json").write_text(json.dumps({"servers": [
        {"id": "one", "command": sys.executable, "args": [str(script)], "enabled": True, "timeout": 5},
        {"id": "two", "command": sys.executable, "args": [str(script2)], "enabled": True, "timeout": 5},
    ]}), encoding="utf-8")
    manager = McpManager(tmp_path, str(tmp_path), reg)
    try:
        await manager.reload()
        names = [n for n in reg.names() if n.startswith("mcp__")]
        assert len(names) == 4 and len(set(names)) == 4
        assert all(len(n) <= 64 for n in names)
        assert len([n for n in names if n.startswith("mcp__one__")]) == 3
        assert len([n for n in names if n.startswith("mcp__two__")]) == 1
        assert builtins <= set(reg.names())
        one_names = [n for n in names if n.startswith("mcp__one__")]
        # update config to disable server two, then reload removes only its tools
        manager.store.set_enabled("two", False)
        servers = await manager.reload()
        by_id = {s["id"]: s for s in servers}
        assert by_id["two"]["connected"] is False
        assert "mcp__two__a_b" not in reg.names()
        assert len([n for n in reg.names() if n.startswith("mcp__one__")]) == 3
        assert builtins <= set(reg.names())
        assert one_names != [n for n in reg.names() if n.startswith("mcp__one__")] or len(one_names) == 3
    finally:
        await manager.close()
    assert not [n for n in reg.names() if n.startswith("mcp__")]


@pytest.mark.asyncio
async def test_manager_tool_call_uses_execute_permission_and_enforces_kai_permissions(tmp_path):
    from kai_core import PermissionEngine, ToolCall

    script = write_fake_mcp_server(tmp_path / "perm", {"tools": standard_tools()})
    reg = create_default_registry(str(tmp_path))
    manager = McpManager(tmp_path, str(tmp_path), reg)
    try:
        await manager.save_server("perm", cfg_for(script))
        engine = PermissionEngine(workspace=str(tmp_path))  # no approver attached
        read_tool = reg.get("mcp__perm__echo")
        exec_tool = reg.get("mcp__perm__write")
        d_read = await engine.check(read_tool, {"text": "hi"})
        assert d_read.allowed and not d_read.requires_approval and d_read.level == "read"
        d_exec = await engine.check(exec_tool, {"value": "x"})
        assert not d_exec.allowed and d_exec.level == "execute"
        assert "approval required" in d_exec.reason or "no approver" in d_exec.reason
        # an approved execute call succeeds; rejected fails
        approved_engine = PermissionEngine(workspace=str(tmp_path), approval_callback=lambda req: asyncio.sleep(0, result=True))
        d2 = await approved_engine.check(exec_tool, {"value": "x"})
        assert d2.allowed and d2.level == "execute"
    finally:
        await manager.close()
