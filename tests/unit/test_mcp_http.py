"""Unit tests for MCP HTTP (Streamable HTTP JSON/SSE) transport, config and secrets."""
from __future__ import annotations

import json
import time

import pytest

from kai_core import ToolContext
from kai_tools import create_default_registry
from kai_tools.mcp import (
    McpClient,
    McpConfigError,
    McpConfigStore,
    McpError,
    McpManager,
    McpProtocolError,
    McpRpcError,
    McpTimeoutError,
)
from tests.mcp_fake_http_server import FakeMcpHttpServer
from tests.mcp_fake_server import standard_tools

SECRET = "http-header-secret-987654321"
AUTH = f"Bearer {SECRET}"


def test_http_config_validation_public_redaction_and_reload(tmp_path):
    store = McpConfigStore(tmp_path)
    cfg = store.upsert("web", {
        "url": "http://127.0.0.1:8765/mcp", "headers": {"Authorization": AUTH, "X-Client": "kai"},
        "enabled": False, "timeout": 7,
    })
    assert cfg["transport"] == "http" and cfg["url"] == "http://127.0.0.1:8765/mcp"
    assert cfg["headers"] == {"Authorization": AUTH, "X-Client": "kai"}
    assert cfg["command"] is None and cfg["env"] == {}
    public = store.public("web")
    assert public["transport"] == "http" and public["url"] == "http://127.0.0.1:8765/mcp"
    assert public["header_keys"] == ["Authorization", "X-Client"]
    assert public["env_keys"] == [] and public["command"] is None
    assert "headers" not in public and "env" not in public
    assert SECRET not in json.dumps(public, ensure_ascii=False)

    # persisted config keeps secret values for use, reload normalises transport
    raw = json.loads((tmp_path / "mcp.json").read_text(encoding="utf-8"))
    assert raw["servers"][0]["transport"] == "http" and raw["servers"][0]["headers"]["Authorization"] == AUTH
    store2 = McpConfigStore(tmp_path)
    loaded = store2.get("web")
    assert loaded["transport"] == "http" and loaded["headers"]["Authorization"] == AUTH
    assert store2.public("web")["header_keys"] == ["Authorization", "X-Client"]

    # legacy stdio entries without transport still load and save as stdio
    store2.upsert("local", {"command": "python", "args": ["srv.py"], "env": {"MCP_TOKEN": "stdio-secret-1"}})
    assert store2.public("local")["transport"] == "stdio"
    assert store2.public("local")["url"] is None and store2.public("local")["header_keys"] == []
    assert store2.public("local")["env_keys"] == ["MCP_TOKEN"]

    # invalid shapes / both / neither / bad URLs / bad headers -> clear error, no secret echoed
    for bad in (
        {}, {"command": ""}, {"url": ""},
        {"command": "python", "url": "http://127.0.0.1:1/mcp"},
        {"command": "python", "url": "http://127.0.0.1:1/mcp", "transport": "http"},
        {"transport": "stdio", "url": "http://127.0.0.1:1/mcp"},
        {"transport": "http", "command": "python"},
        {"transport": "websocket", "url": "http://127.0.0.1:1/mcp"},
        {"url": "ftp://example.com/mcp"},
        {"url": "not-a-url"},
        {"url": "http://user:password-secret@127.0.0.1:1/mcp"},
        {"url": "http://127.0.0.1:1/mcp", "headers": {"Bad Key": "secret-value-xyz"}},
        {"url": "http://127.0.0.1:1/mcp", "headers": {"Authorization": ["secret-value-xyz"]}},
        {"url": "http://127.0.0.1:1/mcp", "headers": {"Authorization": "bad\nsecret-value-xyz"}},
        {"url": "http://127.0.0.1:1/mcp", "headers": "Authorization=secret-value-xyz"},
        {"command": "python", "headers": {"Authorization": "secret-value-xyz"}},
        {"url": "http://127.0.0.1:1/mcp", "env": {"K": "secret-value-xyz"}},
    ):
        with pytest.raises(McpConfigError) as exc:
            store2.upsert("bad", bad)
        assert "secret-value-xyz" not in str(exc.value)
        assert "password-secret" not in str(exc.value)
    assert store2.get("bad") is None

    # update existing http without headers keeps them; switching transports clears irrelevant fields
    updated = store2.upsert("web", {"name": "Web"})
    assert updated["headers"]["Authorization"] == AUTH and updated["name"] == "Web"
    switched = store2.upsert("web", {"command": "python", "args": ["x.py"]})
    assert switched["transport"] == "stdio" and switched["command"] == "python"
    assert switched["headers"] == {} and switched["url"] is None
    back = store2.upsert("web", {"url": "http://127.0.0.1:9/mcp", "headers": {"X-Token": AUTH}})
    assert back["transport"] == "http" and back["command"] is None and back["headers"] == {"X-Token": AUTH}


def test_http_config_file_with_invalid_entries_never_leaks_headers(tmp_path):
    (tmp_path / "mcp.json").write_text(json.dumps({"servers": [
        {"id": "ok", "url": "http://127.0.0.1:9/mcp"},
        {"id": "bad", "url": "ftp://example.com/mcp", "headers": {"Authorization": SECRET}},
        {"id": "both", "command": "python", "url": "http://127.0.0.1:9/mcp"},
    ]}), encoding="utf-8")
    store = McpConfigStore(tmp_path)
    assert [s["id"] for s in store.all()] == ["ok"]
    assert store.public("ok")["transport"] == "http"
    assert "invalid server entry" in store.load_error
    assert SECRET not in store.load_error


@pytest.mark.asyncio
async def test_http_client_json_handshake_tools_call_and_clean_close():
    with FakeMcpHttpServer(tools=standard_tools()) as server:
        client = McpClient({
            "id": "web", "url": server.url,
            "headers": {"Authorization": AUTH, "X-Trace": "trace-123"},
            "timeout": 5,
        })
        try:
            init = await client.connect(connect_timeout=3)
            assert init["protocolVersion"] == "2024-11-05" and client.connected and client.alive
            assert client.transport == "http" and client.headers["Authorization"] == AUTH
            tools = await client.list_tools()
            assert [t["name"] for t in tools] == ["echo", "write", "fail", "slow"]
            result = await client.call_tool("echo", {"text": "hi", "extra": "x"})
            assert result["content"][0]["text"] == "ECHO:hi"
            methods = [r["method"] for r in server.requests]
            assert methods == ["initialize", "notifications/initialized", "tools/list", "tools/call"]
            assert [r["id"] for r in server.requests if r["id"] is not None] == [1, 2, 3]
            for req in server.requests:
                headers = req["headers"]
                assert "application/json" in headers["accept"]
                assert "text/event-stream" in headers["accept"]
                assert headers["content-type"].startswith("application/json")
                assert headers["authorization"] == AUTH and headers["x-trace"] == "trace-123"
            for req in server.requests[1:]:
                assert req["headers"]["mcp-session-id"] == server.session_id
            assert client.returncode is None and client.pid is None
        finally:
            await client.close()
        assert not client.connected and not client.alive
        assert client._http is None


@pytest.mark.asyncio
async def test_http_client_sse_responses_and_session():
    with FakeMcpHttpServer(tools=standard_tools(), sse=True, session_id="sse-session-7") as server:
        client = McpClient({"id": "sse", "url": server.url, "headers": {"Authorization": AUTH}, "timeout": 5})
        try:
            init = await client.connect(connect_timeout=3)
            assert init["protocolVersion"] == "2024-11-05" and client.connected
            tools = await client.list_tools()
            assert [t["name"] for t in tools] == ["echo", "write", "fail", "slow"]
            res = await client.call_tool("echo", {"text": "sse", "extra": "ok"})
            assert res["content"][0]["text"] == "ECHO:sse"
            for req in server.requests[1:]:
                assert req["headers"]["mcp-session-id"] == "sse-session-7"
        finally:
            await client.close()
    assert not client.connected


@pytest.mark.asyncio
async def test_http_client_timeout_size_error_and_secret_redaction():
    with FakeMcpHttpServer(tools=standard_tools(), timeout_delay=3) as server:
        client = McpClient({"id": "slow", "url": server.url, "headers": {"Authorization": AUTH}, "timeout": 1})
        try:
            await client.connect(connect_timeout=3)
            start = time.monotonic()
            with pytest.raises(McpTimeoutError) as exc:
                await client.call_tool("slow", {})
            elapsed = time.monotonic() - start
            assert "timed out" in str(exc.value).lower()
            assert 0.7 <= elapsed < 2.8
            assert SECRET not in client.last_error and "timed out" in client.last_error.lower()
        finally:
            await client.close()

    with FakeMcpHttpServer(tools=standard_tools(), huge=True) as server:
        client = McpClient({"id": "huge", "url": server.url, "timeout": 5})
        try:
            await client.connect(connect_timeout=3)
            with pytest.raises(McpProtocolError) as exc2:
                await client.list_tools()
            assert "2 MB" in str(exc2.value) or "exceed" in str(exc2.value).lower()
            assert client.last_error
        finally:
            await client.close()

    with FakeMcpHttpServer(tools=standard_tools(), rpc_error_tool="fail") as server:
        client = McpClient({"id": "rpc", "url": server.url, "headers": {"Authorization": AUTH}, "timeout": 5})
        try:
            await client.connect(connect_timeout=3)
            with pytest.raises(McpRpcError) as exc3:
                await client.call_tool("fail", {})
            assert SECRET not in str(exc3.value) and "[REDACTED]" in str(exc3.value)
            assert SECRET not in client.last_error
            failed = await client.call_tool("return-ok", {})
            assert failed["content"][0]["text"] == "RESULT:return-ok"
        finally:
            await client.close()

    with FakeMcpHttpServer(tools=standard_tools(), error_status=500) as server:
        client = McpClient({"id": "err", "url": server.url, "headers": {"Authorization": AUTH}, "timeout": 5})
        with pytest.raises(McpError) as exc4:
            await client.connect(connect_timeout=3)
        assert "MCP HTTP error 500" in str(exc4.value)
        assert SECRET not in str(exc4.value) and SECRET not in client.last_error
        await client.close()

    with FakeMcpHttpServer(tools=standard_tools(), fail_init=True) as server:
        client = McpClient({"id": "bad", "url": server.url, "headers": {"Authorization": AUTH}, "timeout": 5})
        with pytest.raises(McpError) as exc5:
            await client.connect(connect_timeout=3)
        assert SECRET not in str(exc5.value) and SECRET not in client.last_error
        await client.close()


@pytest.mark.asyncio
async def test_manager_http_registers_tools_redacts_headers_and_preserves_config(tmp_path):
    reg = create_default_registry(str(tmp_path))
    with FakeMcpHttpServer(tools=standard_tools()) as server:
        manager = McpManager(tmp_path, str(tmp_path), reg)
        try:
            status = await manager.save_server("web", {
                "name": "Web MCP", "url": server.url,
                "headers": {"Authorization": AUTH, "X-Test": "header-value-123"},
                "timeout": 5,
            })
            assert status["connected"] is True and status["transport"] == "http"
            assert status["url"] == server.url and status["command"] is None
            assert status["header_keys"] == ["Authorization", "X-Test"]
            assert status["env_keys"] == [] and status["tools_count"] == 4
            assert "headers" not in status and SECRET not in json.dumps(status)
            assert "header-value-123" not in json.dumps(status)
            assert status["tools"] == ["echo", "fail", "slow", "write"]
            assert reg.get("mcp__web__echo").permission == "read"
            assert reg.get("mcp__web__write").permission == "execute"
            ctx = ToolContext(workspace=str(tmp_path))
            res = await reg.get("mcp__web__echo").execute({"text": "hi", "extra": "x"}, ctx)
            assert res.ok is True and res.output == "ECHO:hi\nsecond:x"
            failed = await reg.get("mcp__web__fail").execute({}, ctx)
            assert failed.ok is False and SECRET not in failed.error and "header-value-123" not in failed.error

            # update name only keeps url/headers; invalid update keeps connection alive
            updated = await manager.save_server("web", {"name": "Renamed"})
            assert updated["name"] == "Renamed" and updated["connected"] is True
            assert updated["header_keys"] == ["Authorization", "X-Test"]
            assert manager.store.get("web")["headers"]["Authorization"] == AUTH
            with pytest.raises(McpConfigError):
                await manager.save_server("web", {"headers": {"Bad Key": "secret-value-xyz"}})
            assert manager.status("web")["connected"] is True
            assert "mcp__web__echo" in reg.names()
            tested = await manager.test_server("web")
            assert tested["ok"] is True and tested["tools"] == ["echo", "fail", "slow", "write"]
            assert SECRET not in json.dumps(tested)

            disabled = await manager.set_enabled("web", False)
            assert disabled["connected"] is False and disabled["tools_count"] == 0
            assert not [n for n in reg.names() if n.startswith("mcp__web__")]
            enabled = await manager.set_enabled("web", True)
            assert enabled["connected"] is True and "mcp__web__echo" in reg.names()
            assert await manager.delete_server("web") is True
            assert manager.list_servers() == []
        finally:
            await manager.close()


@pytest.mark.asyncio
async def test_manager_http_failure_does_not_block_stdio_or_others(tmp_path):
    from tests.mcp_fake_server import write_fake_mcp_server

    script = write_fake_mcp_server(tmp_path / "stdio", {"tools": standard_tools()})
    with FakeMcpHttpServer(tools=standard_tools()) as good:
        (tmp_path / "mcp.json").write_text(json.dumps({"servers": [
            {"id": "badhttp", "url": "http://127.0.0.1:1/mcp", "headers": {"Authorization": AUTH},
             "enabled": True, "timeout": 3},
            {"id": "goodhttp", "url": good.url, "headers": {"Authorization": AUTH},
             "enabled": True, "timeout": 5},
            {"id": "stdio", "command": "python", "args": [str(script)], "enabled": True, "timeout": 5},
        ]}), encoding="utf-8")
        reg = create_default_registry(str(tmp_path))
        manager = McpManager(tmp_path, str(tmp_path), reg, connect_timeout=1.0)
        try:
            servers = await manager.start_all()
            by_id = {s["id"]: s for s in servers}
            assert by_id["badhttp"]["connected"] is False and by_id["badhttp"]["last_error"]
            assert SECRET not in by_id["badhttp"]["last_error"]
            assert by_id["goodhttp"]["connected"] is True and by_id["goodhttp"]["transport"] == "http"
            assert by_id["stdio"]["connected"] is True and by_id["stdio"]["transport"] == "stdio"
            assert "mcp__goodhttp__echo" in reg.names() and "mcp__stdio__echo" in reg.names()
        finally:
            await manager.close()
