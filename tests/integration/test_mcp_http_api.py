"""Integration tests for MCP HTTP transport through REST API and CLI."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from kai_api.cli import main
from kai_core.types import ModelResponse, ToolCall
from kai_gateway import create_app
from tests.conftest import ScriptedProvider
from tests.mcp_fake_http_server import FakeMcpHttpServer
from tests.mcp_fake_server import standard_tools

SECRET = "mcp-http-api-secret-123456789"
AUTH = f"Bearer {SECRET}"


def test_mcp_http_rest_api_crud_tools_redaction_and_validation(container):
    with FakeMcpHttpServer(tools=standard_tools()) as server, TestClient(create_app(container)) as client:
        r = client.put("/api/mcp/servers/web", json={
            "name": "Web Tools", "url": server.url,
            "headers": {"Authorization": AUTH, "X-Client": "visible-header-value"},
            "enabled": True, "timeout": 5,
        })
        assert r.status_code == 200
        srv = r.json()["server"]
        assert srv["id"] == "web" and srv["name"] == "Web Tools"
        assert srv["transport"] == "http" and srv["url"] == server.url
        assert srv["header_keys"] == ["Authorization", "X-Client"]
        assert srv["env_keys"] == [] and srv["command"] is None
        assert "headers" not in srv and "env" not in srv
        assert srv["connected"] is True and srv["tools_count"] == 4
        assert srv["tools"] == ["echo", "fail", "slow", "write"] and srv["last_error"] == ""
        assert SECRET not in r.text and "visible-header-value" not in r.text
        raw_config = json.loads((container.data_dir / "mcp.json").read_text(encoding="utf-8"))
        assert raw_config["servers"][0]["transport"] == "http"
        assert raw_config["servers"][0]["headers"]["Authorization"] == AUTH
        assert raw_config["servers"][0]["url"] == server.url

        listing = client.get("/api/mcp/servers")
        assert listing.status_code == 200
        public = listing.json()["servers"][0]
        assert public["transport"] == "http" and public["url"] == server.url
        assert public["header_keys"] == ["Authorization", "X-Client"]
        assert SECRET not in listing.text and "visible-header-value" not in listing.text

        # registered MCP tools use the HTTP client and preserve permissions/redaction
        by_name = {t["name"]: t for t in client.get("/api/tools").json()["tools"]}
        assert by_name["mcp__web__echo"]["permission"] == "read"
        assert by_name["mcp__web__write"]["permission"] == "execute"
        container.router._providers["fake"] = ScriptedProvider([
            ModelResponse(tool_calls=[
                ToolCall(id="h1", name="mcp__web__echo", arguments={"text": "hi", "extra": "x"}),
                ToolCall(id="h2", name="mcp__web__fail", arguments={}),
            ]),
            ModelResponse(content="done"),
        ])
        chat = client.post("/api/chat", json={"text": "call http mcp tools"})
        assert chat.status_code == 200
        results = [e for e in chat.json()["events"] if e["type"] == "tool_result"]
        assert len(results) == 2
        assert results[0]["ok"] is True and results[0]["output"] == "ECHO:hi\nsecond:x"
        assert results[1]["ok"] is False and SECRET not in results[1]["error"]
        assert "visible-header-value" not in results[1]["error"]
        assert SECRET not in chat.text and "visible-header-value" not in chat.text

        tested = client.post("/api/mcp/servers/web/test")
        assert tested.status_code == 200
        assert tested.json() == {"ok": True, "tools": ["echo", "fail", "slow", "write"], "error": None}
        assert SECRET not in tested.text
        assert client.post("/api/mcp/servers/ghost/test").status_code == 404

        # update name only keeps url/headers and connection
        renamed = client.put("/api/mcp/servers/web", json={"name": "Renamed"})
        assert renamed.status_code == 200
        us = renamed.json()["server"]
        assert us["name"] == "Renamed" and us["connected"] is True
        assert us["header_keys"] == ["Authorization", "X-Client"] and us["url"] == server.url
        assert SECRET not in renamed.text and "visible-header-value" not in renamed.text

        # invalid payloads -> 400, no secret echo, live connection intact
        for bad in (
            {"command": "python", "url": server.url},
            {"name": "neither"},
            {"transport": "stdio", "url": server.url},
            {"transport": "http", "command": "python"},
            {"url": "ftp://example.com/mcp"},
            {"url": server.url, "headers": {"Bad Key": "secret-header-value-xyz"}},
            {"url": server.url, "headers": {"Authorization": ["secret-header-value-xyz"]}},
            {"url": server.url, "headers": {"Authorization": "line1\nsecret-header-value-xyz"}},
            {"url": server.url, "env": {"K": "secret-header-value-xyz"}},
        ):
            resp = client.put("/api/mcp/servers/bad", json=bad)
            assert resp.status_code == 400, bad
            assert SECRET not in resp.text and "secret-header-value-xyz" not in resp.text
        assert client.get("/api/mcp/servers").json()["servers"][0]["connected"] is True

        # failing HTTP server is saved disconnected with sanitized error
        with FakeMcpHttpServer(tools=standard_tools(), error_status=500) as failing:
            bad_srv = client.put("/api/mcp/servers/bad-http", json={
                "url": failing.url, "headers": {"Authorization": AUTH}, "timeout": 3,
            })
        assert bad_srv.status_code == 200
        bs = bad_srv.json()["server"]
        assert bs["transport"] == "http" and bs["connected"] is False and bs["last_error"]
        assert SECRET not in bad_srv.text and SECRET not in bs["last_error"]
        assert client.post("/api/mcp/servers/bad-http/test").json()["ok"] is False

        # disable removes tools, enable reconnects, reload/delete work
        disabled = client.put("/api/mcp/servers/web", json={"enabled": False}).json()["server"]
        assert disabled["connected"] is False and disabled["tools_count"] == 0
        assert not any(n.startswith("mcp__web__") for n in container.tools.names())
        enabled = client.put("/api/mcp/servers/web", json={"enabled": True}).json()["server"]
        assert enabled["connected"] is True and "mcp__web__echo" in container.tools.names()
        reloaded = client.post("/api/mcp/reload")
        assert reloaded.status_code == 200
        assert any(s["id"] == "web" and s["transport"] == "http" for s in reloaded.json()["servers"])
        assert SECRET not in reloaded.text
        assert client.delete("/api/mcp/servers/web").json() == {"deleted": True}
        assert client.delete("/api/mcp/servers/bad-http").json() == {"deleted": True}


def test_mcp_cli_http_add_list_test_header_redaction(tmp_path, capsys):
    with FakeMcpHttpServer(tools=standard_tools()) as server:
        data = str(tmp_path / "data")
        ws = str(tmp_path / "ws")
        base = ["--data-dir", data, "--workspace", ws]
        assert main(base + [
            "mcp", "add", "web", "--url", server.url,
            "--header", f"Authorization={AUTH}",
            "--header", "X-Client=cli-header-value",
            "--name", "CLI HTTP", "--json",
        ]) == 0
        out = capsys.readouterr().out
        added = json.loads(out)["server"]
        assert added["id"] == "web" and added["transport"] == "http"
        assert added["url"] == server.url and added["connected"] is True
        assert added["header_keys"] == ["Authorization", "X-Client"]
        assert "headers" not in added and SECRET not in out and "cli-header-value" not in out
        raw = json.loads((tmp_path / "data" / "mcp.json").read_text(encoding="utf-8"))
        assert raw["servers"][0]["headers"]["Authorization"] == AUTH

        assert main(base + ["mcp", "list", "--json"]) == 0
        listed_out = capsys.readouterr().out
        listed = json.loads(listed_out)["servers"][0]
        assert listed["transport"] == "http"
        assert listed["tools"] == ["echo", "fail", "slow", "write"]
        assert SECRET not in listed_out and "cli-header-value" not in listed_out

        assert main(base + ["mcp", "test", "web", "--json"]) == 0
        tested_out = capsys.readouterr().out
        assert json.loads(tested_out)["ok"] is True
        assert SECRET not in tested_out

        # invalid URL/header values are rejected without printing the secret
        assert main(base + ["mcp", "add", "bad", "--url", "ftp://example.com/mcp",
                            "--header", "Authorization=cli-secret-value-xyz"]) == 1
        err = capsys.readouterr().err
        assert "mcp:" in err and "cli-secret-value-xyz" not in err
        assert main(base + ["mcp", "add", "bad2", "--url", server.url, "--header", "BADHEADER"]) == 1
        err2 = capsys.readouterr().err
        assert "KEY=VALUE" in err2 and SECRET not in err2
        assert main(base + ["mcp", "add", "bad3", "--url", server.url, "--header", "Authorization="]) == 0
        capsys.readouterr()
        assert main(base + ["mcp", "remove", "bad3", "--json"]) == 0
        capsys.readouterr()
        assert main(base + ["mcp", "add", "bad4", "--command", "python", "--url", server.url]) == 1
        capsys.readouterr()
        assert main(base + ["mcp", "remove", "web", "--json"]) == 0
        capsys.readouterr()
        assert main(base + ["mcp", "list", "--json"]) == 0
        remaining = json.loads(capsys.readouterr().out)["servers"]
        assert [s["id"] for s in remaining] == []
