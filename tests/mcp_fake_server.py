"""Small fake MCP stdio server generator used by MCP tests (not a pytest module)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


_SCRIPT_TEMPLATE = r'''
import json, os, sys, time

SPEC = json.loads(__SPEC_JSON__)
LOG = SPEC.get("log")
PID_FILE = SPEC.get("pid_file")

def log_request(msg):
    if not LOG:
        return
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(msg, ensure_ascii=False) + "\n")
    except Exception:
        pass

def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()

if PID_FILE:
    try:
        with open(PID_FILE, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass

stderr_text = SPEC.get("stderr", "")
if SPEC.get("stderr_env_key"):
    stderr_text += str(os.environ.get(SPEC["stderr_env_key"], ""))
if stderr_text:
    sys.stderr.write(stderr_text)
    sys.stderr.flush()

if SPEC.get("exit_immediately"):
    sys.exit(SPEC.get("exit_code", 1))

tools = SPEC.get("tools", [])

for line in sys.stdin:
    try:
        msg = json.loads(line)
    except Exception:
        continue
    if not isinstance(msg, dict):
        continue
    log_request(msg)
    method = msg.get("method")
    mid = msg.get("id")
    if method == "initialize":
        delay = float(SPEC.get("init_delay", 0) or 0)
        if delay:
            time.sleep(delay)
        if SPEC.get("fail_init"):
            sys.stderr.write("init failed")
            sys.stderr.flush()
            sys.exit(2)
        send({"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "serverInfo": {"name": "fake-mcp", "version": "0.1.0"},
        }})
    elif method == "notifications/initialized":
        continue
    elif method == "tools/list":
        delay = float(SPEC.get("list_delay", 0) or 0)
        if delay:
            time.sleep(delay)
        if SPEC.get("huge_line"):
            pad = "x" * (2 * 1024 * 1024 + 200)
            sys.stdout.write('{"jsonrpc":"2.0","id":' + json.dumps(mid) + ',"result":{"tools":[]},"pad":"' + pad + '"}\n')
            sys.stdout.flush()
            continue
        send({"jsonrpc": "2.0", "id": mid, "result": {"tools": tools}})
    elif method == "tools/call":
        params = msg.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        delay = float(SPEC.get("call_delay", 0) or 0)
        if delay:
            time.sleep(delay)
        if SPEC.get("rpc_error_tool") == name:
            detail = "rpc failed"
            if SPEC.get("stderr_env_key"):
                detail += " " + str(os.environ.get(SPEC["stderr_env_key"], ""))
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32000, "message": detail}})
            continue
        if name == "fail" or SPEC.get("error_tool") == name:
            text = "tool failed"
            if SPEC.get("stderr_env_key"):
                text += " " + str(os.environ.get(SPEC["stderr_env_key"], ""))
            send({"jsonrpc": "2.0", "id": mid, "result": {
                "isError": True,
                "content": [{"type": "text", "text": text}],
            }})
            continue
        if name == "echo" or SPEC.get("echo_tool") == name:
            send({"jsonrpc": "2.0", "id": mid, "result": {
                "content": [
                    {"type": "text", "text": "ECHO:" + str(args.get("text", ""))},
                    {"type": "image", "data": "ignored"},
                    {"type": "text", "text": "second:" + str(args.get("extra", ""))},
                ],
            }})
            continue
        if name == "slow" or SPEC.get("slow_tool") == name:
            time.sleep(float(SPEC.get("slow_seconds", 5)))
            send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": "slow done"}]}})
            continue
        send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": "RESULT:" + str(name)}]}})
    elif method == "ping":
        if mid is not None:
            send({"jsonrpc": "2.0", "id": mid, "result": {}})
    else:
        if mid is not None:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "Method not found"}})
'''


def write_fake_mcp_server(folder: str | Path, spec: dict[str, Any] | None = None,
                          filename: str = "fake_mcp.py") -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / filename
    spec_json = json.dumps(spec or {}, ensure_ascii=False)
    path.write_text(_SCRIPT_TEMPLATE.replace("__SPEC_JSON__", repr(spec_json)), encoding="utf-8")
    return path


def standard_tools() -> list[dict[str, Any]]:
    return [
        {
            "name": "echo", "description": "Echo text back",
            "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            "annotations": {"readOnlyHint": True},
        },
        {
            "name": "write", "description": "Write something",
            "inputSchema": {"type": "object", "properties": {"value": {"type": "string"}}},
        },
        {
            "name": "fail", "description": "Always fails",
        },
        {
            "name": "slow", "description": "Sleeps",
            "annotations": {"readOnlyHint": False},
        },
    ]
