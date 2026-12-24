"""Python RPC tool scripts: isolated runner, JSON-RPC 2.0 stdio server, CLI.

A tool script is a regular Python file defining ``run(arguments: dict)`` and
optionally ``TOOL_SPEC = {"name": ..., "description": ..., "parameters": {...}}``.
Scripts run in a child Python process with a timeout, filtered environment
(never KAI/provider secrets) and bounded stdin/stdout sizes.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

RPC_SCHEMA = "kai.rpc.v1"
MAX_SCRIPT_BYTES = 256 * 1024
MAX_STDIN_BYTES = 512 * 1024
MAX_OUTPUT_BYTES = 1024 * 1024
DEFAULT_TIMEOUT = 10.0
MAX_TIMEOUT = 60.0
MAX_SCRIPTS = 100

_WRAPPER = r'''
import json, runpy, sys, inspect, traceback
path = sys.argv[1]
method = sys.argv[2]
raw = sys.stdin.read(524288)
try:
    args = json.loads(raw) if raw.strip() else {}
except Exception:
    args = {}
try:
    ns = runpy.run_path(path, run_name="kai_rpc_tool")
    spec = ns.get("TOOL_SPEC") if isinstance(ns.get("TOOL_SPEC"), dict) else {}
    if method == "describe":
        fn = ns.get("run") or ns.get("main")
        name = str(spec.get("name") or __import__("pathlib").Path(path).stem)
        desc = str(spec.get("description") or (inspect.getdoc(fn) if fn else "") or "")
        params = spec.get("parameters") if isinstance(spec.get("parameters"), dict) else {"type": "object", "properties": {}}
        print(json.dumps({"ok": True, "spec": {"name": name[:80], "description": desc[:500], "parameters": params}}, ensure_ascii=False))
    else:
        fn = ns.get("run")
        if not callable(fn):
            print(json.dumps({"ok": False, "error": "tool script has no callable run(arguments)"}, ensure_ascii=False))
            sys.exit(0)
        result = fn(args if isinstance(args, dict) else {})
        print(json.dumps({"ok": True, "result": result}, ensure_ascii=False, default=str))
except Exception as exc:
    print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:300]}"}, ensure_ascii=False))
'''


class RpcError(ValueError):
    def __init__(self, message: str, code: int = -32000) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _safe_script_path(script: str | Path, allow_dir: str | Path | None = None) -> Path:
    path = Path(script)
    if path.is_symlink():
        raise RpcError("tool script must not be a symlink", -32602)
    try:
        resolved = path.resolve(strict=True)
    except Exception:
        raise RpcError("tool script not found", -32602) from None
    if not resolved.is_file():
        raise RpcError("tool script not found", -32602)
    if resolved.suffix.lower() != ".py":
        raise RpcError("tool script must be a .py file", -32602)
    if resolved.stat().st_size > MAX_SCRIPT_BYTES:
        raise RpcError("tool script is too large", -32602)
    if allow_dir is not None:
        root = Path(allow_dir).resolve()
        try:
            resolved.relative_to(root)
        except Exception:
            raise RpcError("tool script escapes the scripts directory", -32602) from None
    return resolved


def _child_env() -> dict[str, str]:
    allowed = ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "OS", "TEMP", "TMP",
               "LANG", "LC_ALL", "HOME", "USERPROFILE", "PYTHONIOENCODING")
    env = {k: v for k, v in os.environ.items() if k in allowed}
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def run_script_rpc(script: str | Path, method: str, arguments: dict[str, Any] | None = None, *,
                   timeout: float = DEFAULT_TIMEOUT, allow_dir: str | Path | None = None) -> dict[str, Any]:
    resolved = _safe_script_path(script, allow_dir)
    if method not in ("describe", "call"):
        raise RpcError("unsupported script RPC method", -32601)
    t = max(0.1, min(MAX_TIMEOUT, float(timeout)))
    payload = json.dumps(arguments if isinstance(arguments, dict) else {}, ensure_ascii=False)
    if len(payload.encode("utf-8")) > MAX_STDIN_BYTES:
        raise RpcError("RPC arguments are too large", -32602)
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-c", _WRAPPER, str(resolved), method],
            input=payload, capture_output=True, text=True, timeout=t, env=_child_env(),
            cwd=str(resolved.parent), encoding="utf-8", errors="replace",
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "tool script timed out"}
    except OSError as exc:
        return {"ok": False, "error": f"cannot start tool script ({type(exc).__name__})"}
    out = (proc.stdout or "").strip()
    if len(out.encode("utf-8", errors="replace")) > MAX_OUTPUT_BYTES:
        return {"ok": False, "error": "tool script output is too large"}
    if not out:
        return {"ok": False, "error": "tool script returned no output"}
    # The wrapper prints one JSON line; tolerate extra lines only if last line is valid JSON.
    last = out.splitlines()[-1]
    try:
        data = json.loads(last)
    except (json.JSONDecodeError, ValueError):
        return {"ok": False, "error": "tool script returned invalid JSON"}
    if not isinstance(data, dict):
        return {"ok": False, "error": "tool script returned invalid response"}
    return data


class RpcToolRegistry:
    """Discovers Python RPC tool scripts inside one directory."""

    def __init__(self, scripts_dir: str | Path, *, timeout: float = DEFAULT_TIMEOUT) -> None:
        self.scripts_dir = Path(scripts_dir).resolve()
        self.timeout = timeout
        self._cache: dict[str, dict[str, Any]] = {}

    def _paths(self) -> list[Path]:
        if not self.scripts_dir.is_dir() or self.scripts_dir.is_symlink():
            return []
        out = []
        for child in sorted(self.scripts_dir.iterdir(), key=lambda p: p.name):
            if child.is_symlink() or not child.is_file() or child.suffix.lower() != ".py":
                continue
            if child.name.startswith(".") or child.name.startswith("_"):
                continue
            out.append(child)
            if len(out) >= MAX_SCRIPTS:
                break
        return out

    def list_tools(self) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        seen: set[str] = set()
        self._cache = {}
        for path in self._paths():
            res = run_script_rpc(path, "describe", timeout=self.timeout, allow_dir=self.scripts_dir)
            if not res.get("ok") or not isinstance(res.get("spec"), dict):
                continue
            spec = res["spec"]
            name = str(spec.get("name") or path.stem).strip()[:80]
            if not name or name in seen:
                continue
            seen.add(name)
            tool = {
                "name": name,
                "description": str(spec.get("description") or "")[:500],
                "parameters": spec.get("parameters") if isinstance(spec.get("parameters"), dict) else {"type": "object", "properties": {}},
                "script": path.name,
            }
            tools.append(tool)
            self._cache[name] = {"path": str(path), "spec": tool}
        return tools

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self._cache:
            self.list_tools()
        entry = self._cache.get(str(name))
        if entry is None:
            return {"ok": False, "error": "unknown RPC tool"}
        return run_script_rpc(entry["path"], "call", arguments or {}, timeout=self.timeout,
                              allow_dir=self.scripts_dir)


def dispatch_request(registry: RpcToolRegistry, request: Any) -> dict[str, Any] | None:
    """JSON-RPC 2.0 line request dispatcher. Notifications return None."""
    if not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), str):
        rid = request.get("id") if isinstance(request, dict) else None
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32600, "message": "Invalid Request"}}
    rid = request.get("id")
    is_notification = "id" not in request
    method = str(request.get("method"))
    params = request.get("params") if isinstance(request.get("params"), dict) else {}

    def ok(result: Any) -> dict[str, Any] | None:
        if is_notification:
            return None
        return {"jsonrpc": "2.0", "id": rid, "result": result}

    def err(code: int, message: str) -> dict[str, Any] | None:
        if is_notification:
            return None
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}

    if method == "ping":
        return ok({"pong": True, "schema": RPC_SCHEMA})
    if method == "tools/list":
        return ok({"tools": registry.list_tools()})
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments")
        if not isinstance(name, str) or not name:
            return err(-32602, "name is required")
        if args is not None and not isinstance(args, dict):
            return err(-32602, "arguments must be an object")
        result = registry.call_tool(name, args or {})
        if not result.get("ok"):
            return err(-32000, str(result.get("error") or "tool failed")[:300])
        return ok({"content": result.get("result")})
    return err(-32601, "Method not found")


def serve_stdio(registry: RpcToolRegistry, *, stdin: Any = None, stdout: Any = None,
                max_lines: int = 1000) -> int:
    inp = stdin if stdin is not None else sys.stdin
    out = stdout if stdout is not None else sys.stdout
    handled = 0
    for line in inp:
        if handled >= max_lines:
            break
        raw = str(line).strip()
        if not raw:
            continue
        if len(raw.encode("utf-8", errors="replace")) > MAX_STDIN_BYTES:
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
        else:
            try:
                request = json.loads(raw)
            except (json.JSONDecodeError, ValueError):
                response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            else:
                response = dispatch_request(registry, request)
        if response is not None:
            out.write(json.dumps(response, ensure_ascii=False) + "\n")
            out.flush()
        handled += 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m kai_agents.rpc",
                                     description="KAI Python RPC tool script runner")
    sub = parser.add_subparsers(dest="cmd")
    p_desc = sub.add_parser("describe")
    p_desc.add_argument("script")
    p_desc.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    p_call = sub.add_parser("call")
    p_call.add_argument("script")
    p_call.add_argument("arguments", nargs="?", default="{}")
    p_call.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    p_list = sub.add_parser("list")
    p_list.add_argument("directory")
    p_list.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    p_serve = sub.add_parser("serve")
    p_serve.add_argument("directory")
    p_serve.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    p_req = sub.add_parser("request")
    p_req.add_argument("directory")
    p_req.add_argument("request")
    args = parser.parse_args(argv)
    if args.cmd == "describe":
        try:
            res = run_script_rpc(args.script, "describe", timeout=args.timeout)
        except RpcError as exc:
            res = {"ok": False, "error": exc.message}
    elif args.cmd == "call":
        try:
            payload = json.loads(args.arguments)
            if not isinstance(payload, dict):
                raise ValueError("arguments must be an object")
        except Exception:
            print(json.dumps({"ok": False, "error": "arguments must be a JSON object"}, ensure_ascii=False))
            return 2
        try:
            res = run_script_rpc(args.script, "call", payload, timeout=args.timeout)
        except RpcError as exc:
            res = {"ok": False, "error": exc.message}
    elif args.cmd == "list":
        reg = RpcToolRegistry(args.directory, timeout=args.timeout)
        res = {"ok": True, "tools": reg.list_tools()}
    elif args.cmd == "request":
        reg = RpcToolRegistry(args.directory, timeout=args.timeout)
        try:
            req = json.loads(args.request)
        except Exception:
            print(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}))
            return 2
        res = dispatch_request(reg, req)
        if res is None:
            return 0
    elif args.cmd == "serve":
        reg = RpcToolRegistry(args.directory, timeout=args.timeout)
        return serve_stdio(reg)
    else:
        parser.print_help()
        return 2
    print(json.dumps(res, ensure_ascii=False))
    return 0 if not (isinstance(res, dict) and res.get("ok") is False) and not (isinstance(res, dict) and "error" in res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
