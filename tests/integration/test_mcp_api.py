"""Integration tests for MCP REST API, tool registration, permissions and CLI."""
from __future__ import annotations

import json
import sys

from fastapi.testclient import TestClient

from kai_api.cli import main
from kai_core.types import ModelResponse, ToolCall
from kai_gateway import create_app
from tests.conftest import ScriptedProvider
from tests.mcp_fake_server import standard_tools, write_fake_mcp_server

SECRET = "mcp-api-secret-123456789"
SECRET2 = "mcp-bad-secret-987654321"


def test_mcp_api_crud_tools_permissions_env_redaction_and_cleanup(container, tmp_path):
    script = write_fake_mcp_server(tmp_path / "srv", {
        "tools": standard_tools(), "stderr_env_key": "MCP_TOKEN",
    })
    fail_script = write_fake_mcp_server(tmp_path / "fail", {
        "tools": standard_tools(), "fail_init": True, "stderr": "bad init ",
        "stderr_env_key": "MCP_TOKEN",
    })
    with TestClient(create_app(container)) as client:
        r = client.put("/api/mcp/servers/srv", json={
            "name": "Fake Server", "command": sys.executable, "args": [str(script)],
            "env": {"MCP_TOKEN": SECRET, "PLAIN": "visible-env-value"}, "enabled": True, "timeout": 5,
        })
        assert r.status_code == 200
        server = r.json()["server"]
        assert server["id"] == "srv" and server["name"] == "Fake Server"
        assert server["connected"] is True and server["tools_count"] == 4
        assert server["tools"] == ["echo", "fail", "slow", "write"]
        assert server["env_keys"] == ["MCP_TOKEN", "PLAIN"] and "env" not in server
        assert server["last_error"] == "" and server["timeout"] == 5
        assert SECRET not in r.text and "visible-env-value" not in r.text
        raw_config = json.loads((container.data_dir / "mcp.json").read_text(encoding="utf-8"))
        assert raw_config["servers"][0]["env"]["MCP_TOKEN"] == SECRET

        listing = client.get("/api/mcp/servers")
        assert listing.status_code == 200 and listing.json()["servers"][0]["id"] == "srv"
        assert SECRET not in listing.text and "visible-env-value" not in listing.text
        tools = client.get("/api/tools").json()["tools"]
        by_name = {t["name"]: t for t in tools}
        assert "mcp__srv__echo" in by_name and "mcp__srv__write" in by_name
        assert by_name["mcp__srv__echo"]["permission"] == "read"
        assert by_name["mcp__srv__write"]["permission"] == "execute"
        assert by_name["mcp__srv__echo"]["description"].startswith("[MCP Fake Server]")
        assert by_name["mcp__srv__echo"]["parameters"]["required"] == ["text"]

        # the agent can call the registered MCP tool; env values never leak into the result
        container.router.register("fake", ScriptedProvider([
            ModelResponse(tool_calls=[ToolCall(id="m1", name="mcp__srv__echo", arguments={"text": "hi", "extra": "x"})]),
            ModelResponse(content="done"),
        ]))
        chat = client.post("/api/chat", json={"text": "call echo"})
        assert chat.status_code == 200
        results = [e for e in chat.json()["events"] if e["type"] == "tool_result"]
        assert results and results[0]["ok"] is True
        assert results[0]["output"] == "ECHO:hi\nsecond:x"
        meta = results[0]["metadata"]
        assert meta["server"] == "srv" and meta["tool"] == "echo" and meta["is_error"] is False
        assert SECRET not in chat.text and "visible-env-value" not in chat.text

        tested = client.post("/api/mcp/servers/srv/test")
        assert tested.status_code == 200
        assert tested.json() == {"ok": True, "tools": ["echo", "fail", "slow", "write"], "error": None}
        assert SECRET not in tested.text
        assert client.post("/api/mcp/servers/ghost/test").status_code == 404

        # update without env keeps old env; no secret exposed
        updated = client.put("/api/mcp/servers/srv", json={
            "name": "Renamed", "command": sys.executable, "args": [str(script)],
        })
        assert updated.status_code == 200
        us = updated.json()["server"]
        assert us["name"] == "Renamed" and us["connected"] is True
        assert us["env_keys"] == ["MCP_TOKEN", "PLAIN"]
        assert SECRET not in updated.text and "visible-env-value" not in updated.text
        assert json.loads((container.data_dir / "mcp.json").read_text(encoding="utf-8"))["servers"][0]["env"]["MCP_TOKEN"] == SECRET

        # invalid updates -> 400 and existing connection/tools stay intact
        for bad_id, bad in (
            ("Bad", {"command": "python"}),
            ("srv", {"command": ""}),
            ("srv", {"command": sys.executable, "args": "not-a-list"}),
            ("srv", {"command": sys.executable, "timeout": 0}),
            ("srv", {"command": sys.executable, "timeout": 121}),
            ("srv", {"command": sys.executable, "args": ["x"] * 51}),
            ("srv", {"command": sys.executable, "env": {"MCP_TOKEN": ["secret-list-value"]}}),
            ("srv", {"command": sys.executable, "env": {"bad key": "secret-key-value"}}),
        ):
            resp = client.put(f"/api/mcp/servers/{bad_id}", json=bad)
            assert resp.status_code == 400, (bad_id, bad)
            assert SECRET not in resp.text and "secret-list-value" not in resp.text and "secret-key-value" not in resp.text
        assert client.get("/api/mcp/servers").json()["servers"][0]["connected"] is True
        assert "mcp__srv__echo" in container.tools.names()

        # failing server: saved but disconnected, sanitized error, test returns ok=false
        bad = client.put("/api/mcp/servers/bad", json={
            "name": "Bad", "command": sys.executable, "args": [str(fail_script)],
            "env": {"MCP_TOKEN": SECRET2}, "enabled": True, "timeout": 3,
        })
        assert bad.status_code == 200
        bs = bad.json()["server"]
        assert bs["connected"] is False and bs["last_error"]
        assert SECRET2 not in bad.text and SECRET2 not in bs["last_error"]
        tested_bad = client.post("/api/mcp/servers/bad/test")
        assert tested_bad.status_code == 200 and tested_bad.json()["ok"] is False
        assert tested_bad.json()["error"] and SECRET2 not in tested_bad.text
        assert SECRET2 not in client.get("/api/mcp/servers").text
        assert not any(n.startswith("mcp__bad__") for n in container.tools.names())

        # disable -> disconnected + tools removed; enable -> reconnects
        disabled = client.put("/api/mcp/servers/srv", json={
            "command": sys.executable, "args": [str(script)], "enabled": False,
        }).json()["server"]
        assert disabled["enabled"] is False and disabled["connected"] is False and disabled["tools_count"] == 0
        assert not any(n.startswith("mcp__srv__") for n in container.tools.names())
        enabled = client.put("/api/mcp/servers/srv", json={
            "command": sys.executable, "args": [str(script)], "enabled": True,
        }).json()["server"]
        assert enabled["enabled"] is True and enabled["connected"] is True
        assert "mcp__srv__echo" in container.tools.names()

        reloaded = client.post("/api/mcp/reload")
        assert reloaded.status_code == 200 and any(s["id"] == "srv" for s in reloaded.json()["servers"])
        assert SECRET not in reloaded.text

        deleted = client.delete("/api/mcp/servers/srv")
        assert deleted.status_code == 200 and deleted.json() == {"deleted": True}
        assert not any(n.startswith("mcp__srv__") for n in container.tools.names())
        assert client.delete("/api/mcp/servers/srv").json() == {"deleted": False}
        # bad server still disconnected but delete clears it
        assert client.delete("/api/mcp/servers/bad").json() == {"deleted": True}
        assert client.get("/api/mcp/servers").json()["servers"] == []


def test_mcp_api_auth_and_server_limit(container):
    with TestClient(create_app(container, token="mcp-token")) as client:
        assert client.get("/api/mcp/servers").status_code == 401
        assert client.put("/api/mcp/servers/x", json={"command": "python"}).status_code == 401
        assert client.delete("/api/mcp/servers/x").status_code == 401
        assert client.post("/api/mcp/servers/x/test").status_code == 401
        assert client.post("/api/mcp/reload").status_code == 401
        headers = {"Authorization": "Bearer mcp-token"}
        assert client.get("/api/mcp/servers", headers=headers).status_code == 200
        for i in range(20):
            r = client.put(f"/api/mcp/servers/srv-{i}", json={
                "command": "python", "enabled": False,
            }, headers=headers)
            assert r.status_code == 200
        over = client.put("/api/mcp/servers/srv-20", json={
            "command": "python", "enabled": False,
        }, headers=headers)
        assert over.status_code in (400, 409)
        # updating existing server at the limit still works
        assert client.put("/api/mcp/servers/srv-0", json={
            "command": "python3", "enabled": False,
        }, headers=headers).status_code == 200


def test_mcp_cli_add_list_test_enable_disable_remove(tmp_path, capsys):
    script = write_fake_mcp_server(tmp_path / "cli-srv", {"tools": standard_tools()})
    data = str(tmp_path / "data")
    ws = str(tmp_path / "ws")
    base = ["--data-dir", data, "--workspace", ws]
    secret = "cli-mcp-secret-value-123"

    assert main(base + ["mcp", "add", "srv", "--command", sys.executable, "--arg", str(script),
                        "--env", f"MCP_TOKEN={secret}", "--name", "CLI Server", "--json"]) == 0
    added = json.loads(capsys.readouterr().out)["server"]
    assert added["id"] == "srv" and added["connected"] is True and added["tools_count"] == 4
    assert added["env_keys"] == ["MCP_TOKEN"] and "env" not in added
    assert secret not in json.dumps(added)
    assert json.loads((tmp_path / "data" / "mcp.json").read_text(encoding="utf-8"))["servers"][0]["env"]["MCP_TOKEN"] == secret

    assert main(base + ["mcp", "list", "--json"]) == 0
    out = capsys.readouterr().out
    servers = json.loads(out)["servers"]
    assert servers[0]["id"] == "srv" and servers[0]["connected"] is True
    assert servers[0]["tools"] == ["echo", "fail", "slow", "write"]
    assert secret not in out

    assert main(base + ["mcp", "test", "srv", "--json"]) == 0
    tested_out = capsys.readouterr().out
    tested = json.loads(tested_out)
    assert tested["ok"] is True and "echo" in tested["tools"] and tested["error"] is None
    assert secret not in tested_out

    assert main(base + ["mcp", "disable", "srv", "--json"]) == 0
    disabled = json.loads(capsys.readouterr().out)["server"]
    assert disabled["enabled"] is False and disabled["connected"] is False and disabled["tools_count"] == 0

    assert main(base + ["mcp", "list", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)["servers"][0]
    assert listed["enabled"] is False and listed["connected"] is False

    assert main(base + ["mcp", "enable", "srv", "--json"]) == 0
    enabled = json.loads(capsys.readouterr().out)["server"]
    assert enabled["enabled"] is True and enabled["connected"] is True

    assert main(base + ["mcp", "remove", "srv", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["deleted"] is True
    assert main(base + ["mcp", "list", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["servers"] == []

    # invalid CLI inputs are clear and never echo env values
    assert main(base + ["mcp", "add", "bad", "--command", "python", "--env", "BADENV"]) == 1
    err = capsys.readouterr().err
    assert "KEY=VALUE" in err and secret not in err
    assert main(base + ["mcp", "add", "Bad", "--command", "python"]) == 1
    assert "mcp:" in capsys.readouterr().err
    assert main(base + ["mcp", "test", "ghost", "--json"]) == 1
    assert "not found" in capsys.readouterr().err
    assert main(base + ["mcp", "remove", "ghost"]) == 1
    assert "not found" in capsys.readouterr().err
