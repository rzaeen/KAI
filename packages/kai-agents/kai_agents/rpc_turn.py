"""Zero-context standalone RPC turn: run a Python script that calls KAI tools over JSON-RPC.

The script runs in an isolated subprocess with a filtered environment and no
conversation context loaded. Read-only tools are allowed by default; write,
execute and dangerous tools require explicit ``allow_execute=True`` (and optional
approval callback). No model call and no chat memory access happen here.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Callable

from .rpc import RpcError, _child_env, _safe_script_path

MAX_LINE_BYTES = 1024 * 1024
DEFAULT_TIMEOUT = 30.0

_WRAPPER = r'''
import json, runpy, sys, inspect
path = sys.argv[1]
raw = sys.stdin.readline()
try:
    args = json.loads(raw) if raw.strip() else {}
except Exception:
    args = {}
_next_id = 0
def call_tool(name, arguments=None):
    global _next_id
    _next_id += 1
    print(json.dumps({"jsonrpc": "2.0", "id": _next_id, "method": "tools/call",
                      "params": {"name": name, "arguments": arguments or {}}}, ensure_ascii=False), flush=True)
    line = sys.stdin.readline()
    if not line:
        raise RuntimeError("RPC host closed connection")
    try:
        resp = json.loads(line)
    except Exception:
        raise RuntimeError("invalid RPC response")
    if "error" in resp:
        return {"ok": False, "error": str((resp.get("error") or {}).get("message") or "RPC error")}
    return resp.get("result") if isinstance(resp.get("result"), dict) else {"ok": False, "error": "invalid RPC result"}
try:
    ns = runpy.run_path(path, run_name="kai_rpc_turn")
    fn = ns.get("run")
    if not callable(fn):
        raise RuntimeError("tool script has no callable run(arguments)")
    try:
        params = list(inspect.signature(fn).parameters)
    except Exception:
        params = []
    if len(params) >= 2:
        result = fn(args if isinstance(args, dict) else {}, call_tool)
    else:
        result = fn(args if isinstance(args, dict) else {})
    print(json.dumps({"jsonrpc": "2.0", "id": 0, "method": "result",
                      "params": {"ok": True, "result": result}}, ensure_ascii=False, default=str), flush=True)
except Exception as exc:
    print(json.dumps({"jsonrpc": "2.0", "id": 0, "method": "result",
                      "params": {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:300]}"}},
                     ensure_ascii=False), flush=True)
'''


async def _execute_tool_call(container: Any, params: dict[str, Any], *, allow_execute: bool,
                             allowed_tools: list[str] | None,
                             approval_callback: Callable[[Any], Any] | None,
                             workspace: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    from kai_core.tools import ToolContext
    name = params.get("name") if isinstance(params, dict) else None
    args = params.get("arguments") if isinstance(params, dict) else None
    if not isinstance(name, str) or not name.strip():
        return {"ok": False, "error": "tool name is required"}, {"tool": "", "ok": False}
    if args is not None and not isinstance(args, dict):
        return {"ok": False, "error": "tool arguments must be a JSON object"}, {"tool": name, "ok": False}
    name = name.strip()
    if allowed_tools is not None and name not in allowed_tools:
        return {"ok": False, "error": f"tool '{name}' is not allowed for this RPC turn"}, {"tool": name, "ok": False, "denied": True}
    try:
        tool = container.tools.get(name)
    except Exception:
        return {"ok": False, "error": f"unknown tool '{name}'"}, {"tool": name, "ok": False}
    permission = str(getattr(tool, "permission", "dangerous") or "dangerous")
    level = permission
    if callable(getattr(tool, "permission_for", None)):
        try:
            level = str(tool.permission_for(args or {}) or permission)
        except Exception:
            level = permission
    if level not in ("read", "write", "execute", "dangerous"):
        level = "dangerous"
    if level != "read":
        if not allow_execute:
            return ({"ok": False, "error": f"tool '{name}' requires explicit execute permission (read-only RPC default)"},
                    {"tool": name, "ok": False, "denied": True, "level": level})
        if approval_callback is not None:
            try:
                from kai_core.permissions import ApprovalRequest
                approved = await approval_callback(ApprovalRequest(
                    id=f"rpc-{int(time.time() * 1000)}", tool=name, arguments=args or {},
                    level=level, summary=f"RPC tool call: {name}", session_id="rpc-turn",
                ))
                approved = bool(approved)
            except Exception:
                approved = False
            if not approved:
                return ({"ok": False, "error": "RPC tool call was not approved"},
                        {"tool": name, "ok": False, "denied": True, "level": level})
    settings = getattr(container, "settings", {}) or {}
    ctx = ToolContext(
        workspace=str(workspace or getattr(container, "workspace", ".")),
        session_id="rpc-turn",
        allowed_roots=[str(r) for r in (settings.get("allowed_roots") or [])],
    )
    timeout = max(1.0, min(float(getattr(tool, "timeout", 30.0) or 30.0), 60.0))
    try:
        result = await asyncio.wait_for(tool.execute(args or {}, ctx), timeout=timeout)
        if not hasattr(result, "ok"):
            from kai_core.types import ToolResult
            result = ToolResult(ok=True, output=str(result))
    except asyncio.TimeoutError:
        return {"ok": False, "error": f"tool '{name}' timed out"}, {"tool": name, "ok": False, "timeout": True}
    except Exception as exc:
        return {"ok": False, "error": f"tool '{name}' failed ({type(exc).__name__})"}, {"tool": name, "ok": False}
    payload = {"ok": bool(result.ok), "output": str(getattr(result, "output", "") or "")[:20000],
               "error": str(getattr(result, "error", "") or "") or None,
               "metadata": dict(getattr(result, "metadata", {}) or {})}
    return payload, {"tool": name, "ok": bool(result.ok), "level": level}


async def run_rpc_turn(script: str | Path, arguments: dict[str, Any] | None, container: Any, *,
                       allow_execute: bool = False, allowed_tools: list[str] | None = None,
                       approval_callback: Callable[[Any], Any] | None = None,
                       timeout: float = DEFAULT_TIMEOUT, allow_dir: str | Path | None = None,
                       workspace: str | None = None) -> dict[str, Any]:
    try:
        resolved = _safe_script_path(script, allow_dir)
    except RpcError as exc:
        return {"ok": False, "error": exc.message, "tool_calls": []}
    if arguments is not None and not isinstance(arguments, dict):
        return {"ok": False, "error": "arguments must be a JSON object", "tool_calls": []}
    timeout_val = max(1.0, min(float(timeout or DEFAULT_TIMEOUT), 120.0))
    env = _child_env()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-I", "-c", _WRAPPER, str(resolved),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, env=env, cwd=str(resolved.parent),
        )
    except OSError as exc:
        return {"ok": False, "error": f"cannot start RPC turn ({type(exc).__name__})", "tool_calls": []}
    assert proc.stdin is not None and proc.stdout is not None
    tool_calls: list[dict[str, Any]] = []
    final: dict[str, Any] | None = None
    deadline = asyncio.get_running_loop().time() + timeout_val
    try:
        proc.stdin.write((json.dumps(arguments or {}, ensure_ascii=False) + "\n").encode("utf-8"))
        await proc.stdin.drain()
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise asyncio.TimeoutError()
            try:
                raw_line = await asyncio.wait_for(proc.stdout.readline(), timeout=remaining)
            except asyncio.TimeoutError:
                raise
            if not raw_line:
                break
            if len(raw_line) > MAX_LINE_BYTES:
                final = {"ok": False, "error": "RPC script output is too large"}
                break
            line = raw_line.decode("utf-8", "replace").strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except Exception:
                continue
            if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
                continue
            method = msg.get("method")
            if method == "tools/call":
                rid = msg.get("id")
                result, audit = await _execute_tool_call(
                    container, msg.get("params") or {}, allow_execute=allow_execute,
                    allowed_tools=allowed_tools, approval_callback=approval_callback, workspace=workspace,
                )
                tool_calls.append(audit)
                response = {"jsonrpc": "2.0", "id": rid, "result": result}
                try:
                    proc.stdin.write((json.dumps(response, ensure_ascii=False) + "\n").encode("utf-8"))
                    await proc.stdin.drain()
                except Exception:
                    break
            elif method == "result":
                params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
                final = params
                break
        if final is None:
            final = {"ok": False, "error": "RPC script exited without a result"}
    except asyncio.TimeoutError:
        final = {"ok": False, "error": f"RPC turn timed out after {timeout_val:.0f}s", "timeout": True}
    finally:
        try:
            if proc.returncode is None:
                proc.kill()
        except Exception:
            pass
        try:
            await asyncio.wait_for(proc.wait(), timeout=3.0)
        except Exception:
            pass
    result = {"ok": bool(final.get("ok")), "result": final.get("result") if final.get("ok") else None,
              "error": None if final.get("ok") else str(final.get("error") or "RPC turn failed"),
              "tool_calls": tool_calls, "script": resolved.name}
    if final.get("timeout"):
        result["timeout"] = True
    return result


__all__ = ["run_rpc_turn", "DEFAULT_TIMEOUT"]
