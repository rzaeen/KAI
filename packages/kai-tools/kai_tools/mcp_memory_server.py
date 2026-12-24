"""Native stdio MCP server for KAI's long-term memory.

Run with ``python -m kai_tools.mcp_memory_server``. The server follows the current
KAI data directory from ``KAI_DATA_DIR`` (or ``--data-dir``) and opens only
``<data_dir>/kai.db`` through the existing ``MemoryStore``: it never writes files
outside that SQLite database and has no shell or network access.

Protocol: JSON-RPC 2.0, one object per line on stdin/stdout, protocol version
2024-11-05. Every line and response is bounded to 2 MB. Errors are safe generic
messages and never echo stored content, credentials or local paths.
"""
from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, BinaryIO, TextIO

logger = logging.getLogger("kai_tools.mcp_memory_server")

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "kai-memory"
SERVER_VERSION = "0.1.0"
MAX_LINE_BYTES = 2 * 1024 * 1024
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_CONTENT_CHARS = 4000
MAX_QUERY_CHARS = 2000
MAX_SOURCE_CHARS = 200
MAX_KIND_CHARS = 64
MAX_LIMIT = 50
DEFAULT_LIMIT = 5

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "memory_search",
        "description": "Search KAI approved long-term memories using full-text search.",
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Words to search for"},
                "limit": {"type": "integer", "minimum": 1, "maximum": MAX_LIMIT, "default": DEFAULT_LIMIT},
                "kind": {"type": "string", "description": "Optional memory kind filter"},
                "scope": {"type": "string", "enum": ["global", "project", "session"],
                          "description": "Optional memory scope filter"},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "memory_add",
        "description": "Add an approved memory to KAI's long-term memory store.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "content": {"type": "string", "minLength": 1, "maxLength": MAX_CONTENT_CHARS},
                "kind": {"type": "string", "default": "fact", "maxLength": MAX_KIND_CHARS},
                "scope": {"type": "string", "enum": ["global", "project", "session"], "default": "global"},
                "source": {"type": "string", "maxLength": MAX_SOURCE_CHARS, "default": "mcp"},
            },
            "required": ["content"],
            "additionalProperties": False,
        },
    },
    {
        "name": "memory_summary",
        "description": "Read-only aggregate statistics about KAI memories and reviews.",
        "annotations": {"readOnlyHint": True},
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "memory_get",
        "description": "Fetch one approved memory by its numeric id.",
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer", "minimum": 1}},
            "required": ["id"],
            "additionalProperties": False,
        },
    },
]


class JsonRpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = int(code)
        self.message = message


class RpcResultError(Exception):
    """Tool-level error returned as an MCP result with isError=true."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def resolve_data_dir(explicit: str | None = None) -> Path:
    if explicit and str(explicit).strip():
        return Path(str(explicit)).expanduser().resolve()
    env = os.environ.get("KAI_DATA_DIR", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "KAI"
    return Path.home() / ".kai"


def _error_response(request_id: Any, code: int, message: str) -> dict[str, Any]:
    safe_id = request_id if isinstance(request_id, (int, str)) and not isinstance(request_id, bool) else None
    return {"jsonrpc": "2.0", "id": safe_id, "error": {"code": int(code), "message": str(message)}}


def _text_result(payload: Any, *, is_error: bool = False) -> dict[str, Any]:
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    result: dict[str, Any] = {"content": [{"type": "text", "text": text}]}
    if is_error:
        result["isError"] = True
    return result


class MemoryRpcServer:
    """Line-oriented JSON-RPC handler backed by :class:`MemoryStore`."""

    def __init__(self, store: Any, *, max_line_bytes: int = MAX_LINE_BYTES,
                 max_response_bytes: int = MAX_RESPONSE_BYTES) -> None:
        self.store = store
        self.max_line_bytes = int(max_line_bytes)
        self.max_response_bytes = int(max_response_bytes)

    # -- request handling ---------------------------------------------------
    def handle_message(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict):
            return _error_response(None, -32600, "invalid request")
        has_id = "id" in message and message.get("id") is not None
        request_id = message.get("id")
        if not isinstance(request_id, (int, str)) and request_id is not None:
            return _error_response(None, -32600, "invalid request id")
        method = message.get("method")
        if not isinstance(method, str) or not method.strip():
            return _error_response(request_id, -32600, "invalid request")
        if method == "notifications/initialized" or method.startswith("notifications/"):
            return None
        if not has_id:
            return None
        params = message.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            return _error_response(request_id, -32602, "invalid params")
        try:
            if method == "initialize":
                return self._ok(request_id, {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                })
            if method == "ping":
                return self._ok(request_id, {})
            if method == "tools/list":
                return self._ok(request_id, {"tools": TOOL_DEFINITIONS})
            if method == "tools/call":
                return self._ok(request_id, self._call_tool(params))
            return _error_response(request_id, -32601, "method not found")
        except JsonRpcError as exc:
            return _error_response(request_id, exc.code, exc.message)
        except RpcResultError as exc:
            return self._ok(request_id, _text_result(exc.message, is_error=True))
        except Exception as exc:  # never expose raw exception text or input values
            logger.error("memory mcp internal error (%s)", type(exc).__name__)
            return self._ok(request_id, _text_result("internal error", is_error=True))

    @staticmethod
    def _ok(request_id: Any, result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def _call_tool(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(name, str) or not name:
            raise JsonRpcError(-32602, "tool name is required")
        if not isinstance(arguments, dict):
            raise JsonRpcError(-32602, "arguments must be an object")
        if name == "memory_search":
            return self._tool_search(arguments)
        if name == "memory_add":
            return self._tool_add(arguments)
        if name == "memory_summary":
            return self._tool_summary(arguments)
        if name == "memory_get":
            return self._tool_get(arguments)
        raise JsonRpcError(-32602, "unknown tool")

    @staticmethod
    def _require_string(args: dict[str, Any], key: str, *, max_length: int) -> str:
        value = args.get(key)
        if not isinstance(value, str) or not value.strip():
            raise JsonRpcError(-32602, f"{key} must be a non-empty string")
        if len(value) > max_length:
            raise JsonRpcError(-32602, f"{key} is too long (max {max_length} characters)")
        return value

    @staticmethod
    def _optional_string(args: dict[str, Any], key: str, *, max_length: int) -> str | None:
        value = args.get(key)
        if value is None:
            return None
        if not isinstance(value, str):
            raise JsonRpcError(-32602, f"{key} must be a string")
        text = value.strip()
        if len(text) > max_length:
            raise JsonRpcError(-32602, f"{key} is too long (max {max_length} characters)")
        return text or None

    def _tool_search(self, args: dict[str, Any]) -> dict[str, Any]:
        from kai_memory import MemoryValidationError, normalize_memory_scope

        query = self._require_string(args, "query", max_length=MAX_QUERY_CHARS).strip()
        kind = self._optional_string(args, "kind", max_length=MAX_KIND_CHARS)
        scope = self._optional_string(args, "scope", max_length=32)
        raw_limit = args.get("limit", DEFAULT_LIMIT)
        if isinstance(raw_limit, bool) or not isinstance(raw_limit, int):
            raise JsonRpcError(-32602, "limit must be an integer")
        limit = max(1, min(MAX_LIMIT, int(raw_limit)))
        try:
            scope_value = normalize_memory_scope(scope) if scope else None
        except (MemoryValidationError, ValueError):
            raise JsonRpcError(-32602, "scope must be one of: global, project, session") from None
        results = self.store.search_memories(query, limit=limit, kind=kind, scope=scope_value)
        return _text_result({"results": results, "count": len(results)})

    def _tool_add(self, args: dict[str, Any]) -> dict[str, Any]:
        from kai_memory import MemoryValidationError, normalize_memory_scope

        content = args.get("content")
        if not isinstance(content, str) or not content.strip():
            raise JsonRpcError(-32602, "content must be a non-empty string")
        if len(content) > MAX_CONTENT_CHARS:
            raise JsonRpcError(-32602, f"content is too long (max {MAX_CONTENT_CHARS} characters)")
        kind_raw = args.get("kind", "fact")
        if kind_raw is None:
            kind_raw = "fact"
        if not isinstance(kind_raw, str) or not kind_raw.strip():
            raise JsonRpcError(-32602, "kind must be a non-empty string")
        kind = kind_raw.strip()
        if len(kind) > MAX_KIND_CHARS:
            raise JsonRpcError(-32602, f"kind is too long (max {MAX_KIND_CHARS} characters)")
        scope_raw = args.get("scope", "global")
        if scope_raw is None or str(scope_raw).strip() == "":
            scope_raw = "global"
        try:
            scope = normalize_memory_scope(scope_raw)
        except (MemoryValidationError, ValueError):
            raise JsonRpcError(-32602, "scope must be one of: global, project, session") from None
        source_raw = args.get("source", "mcp")
        if source_raw is None or (isinstance(source_raw, str) and not source_raw.strip()):
            source = "mcp"
        elif not isinstance(source_raw, str):
            raise JsonRpcError(-32602, "source must be a string")
        else:
            source = source_raw.strip()
        if len(source) > MAX_SOURCE_CHARS:
            raise JsonRpcError(-32602, f"source is too long (max {MAX_SOURCE_CHARS} characters)")
        try:
            memory_id = self.store.add_memory(content, kind=kind, scope=scope, reason=source)
        except MemoryValidationError as exc:
            raise RpcResultError(str(exc.message or "invalid memory")) from None
        except ValueError:
            raise RpcResultError("invalid memory") from None
        memory = self.store.get_memory(memory_id)
        return _text_result({"memory": memory, "id": memory_id})

    def _tool_summary(self, args: dict[str, Any]) -> dict[str, Any]:
        if args:
            # tolerate empty object only (schema declares no properties)
            allowed_empty = all(value is None for value in args.values())
            if not allowed_empty:
                raise JsonRpcError(-32602, "unexpected arguments")
        return _text_result(self.store.memory_summary())

    def _tool_get(self, args: dict[str, Any]) -> dict[str, Any]:
        memory_id = args.get("id")
        if isinstance(memory_id, bool) or not isinstance(memory_id, int) or memory_id <= 0:
            raise JsonRpcError(-32602, "id must be a positive integer")
        memory = self.store.get_memory(int(memory_id))
        if memory is None:
            raise RpcResultError("memory not found")
        return _text_result({"memory": memory})

    # -- transport loop -----------------------------------------------------
    def _encode(self, response: dict[str, Any], request_id: Any = None) -> bytes:
        try:
            encoded = json.dumps(response, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
        except Exception:
            encoded = b""
        if not encoded or len(encoded) > self.max_response_bytes:
            fallback = _error_response(request_id, -32000, "response too large")
            encoded = json.dumps(fallback, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
        return encoded

    def serve(self, stdin: BinaryIO | TextIO | None = None, stdout: BinaryIO | TextIO | None = None) -> int:
        in_stream = stdin if stdin is not None else sys.stdin.buffer
        out_stream = stdout if stdout is not None else sys.stdout.buffer
        if not hasattr(in_stream, "readline"):
            raise TypeError("stdin must be readable")
        while True:
            try:
                line = in_stream.readline(self.max_line_bytes + 1)
            except (OSError, ValueError):
                break
            if not line:
                break
            if isinstance(line, str):
                raw = line.encode("utf-8")
            else:
                raw = line
            if len(raw) > self.max_line_bytes:
                # Discard the remainder of this oversized line without buffering it.
                if not raw.endswith(b"\n"):
                    while True:
                        try:
                            rest = in_stream.readline(self.max_line_bytes)
                        except (OSError, ValueError):
                            rest = b""
                        if not rest or (isinstance(rest, bytes) and rest.endswith(b"\n")) or (
                            isinstance(rest, str) and rest.endswith("\n")
                        ):
                            break
                response = _error_response(None, -32600, "request too large")
                self._write(out_stream, self._encode(response))
                continue
            text = raw.decode("utf-8", errors="replace").strip()
            if not text:
                continue
            try:
                message = json.loads(text)
            except (json.JSONDecodeError, ValueError):
                self._write(out_stream, self._encode(_error_response(None, -32700, "parse error")))
                continue
            response = self.handle_message(message)
            if response is None:
                continue
            req_id = message.get("id") if isinstance(message, dict) else None
            if not self._write(out_stream, self._encode(response, req_id)):
                break
        return 0

    @staticmethod
    def _write(out_stream: Any, data: bytes) -> bool:
        try:
            try:
                out_stream.write(data)
            except TypeError:
                out_stream.write(data.decode("utf-8"))
            try:
                out_stream.flush()
            except Exception:
                pass
            return True
        except (BrokenPipeError, OSError, ValueError):
            return False


def run_memory_server(*, data_dir: str | Path | None = None, max_line_bytes: int = MAX_LINE_BYTES) -> int:
    from kai_memory import MemoryStore

    base = resolve_data_dir(str(data_dir) if data_dir else None)
    base.mkdir(parents=True, exist_ok=True)
    store = MemoryStore(base / "kai.db")
    try:
        server = MemoryRpcServer(store, max_line_bytes=max_line_bytes)
        return server.serve()
    finally:
        try:
            store.close()
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="python -m kai_tools.mcp_memory_server",
                                     description="KAI memory MCP server (stdio, JSON-RPC 2.0)")
    parser.add_argument("--data-dir", default=None,
                        help="KAI data directory (default: KAI_DATA_DIR, %%APPDATA%%\\KAI or ~/.kai)")
    args = parser.parse_args(argv)
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    try:
        return run_memory_server(data_dir=args.data_dir)
    except Exception as exc:
        print(f"kai memory MCP server failed to start ({type(exc).__name__})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "PROTOCOL_VERSION", "TOOL_DEFINITIONS", "MemoryRpcServer", "JsonRpcError", "RpcResultError",
    "resolve_data_dir", "run_memory_server", "main", "MAX_LINE_BYTES", "MAX_RESPONSE_BYTES",
    "MAX_CONTENT_CHARS", "MAX_LIMIT",
]
