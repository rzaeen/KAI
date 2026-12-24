"""Small local fake Streamable-HTTP MCP server used by tests (not a pytest module)."""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class FakeMcpHttpServer:
    def __init__(
        self,
        tools: list[dict[str, Any]] | None = None,
        *,
        sse: bool = False,
        session_id: str = "fake-http-session",
        init_delay: float = 0.0,
        list_delay: float = 0.0,
        call_delay: float = 0.0,
        timeout_delay: float = 0.0,
        huge: bool = False,
        fail_init: bool = False,
        error_status: int = 0,
        rpc_error_tool: str = "",
        require_session: bool = True,
    ) -> None:
        self.tools = list(tools or [])
        self.sse = sse
        self.session_id = session_id
        self.init_delay = init_delay
        self.list_delay = list_delay
        self.call_delay = call_delay
        self.timeout_delay = timeout_delay
        self.huge = huge
        self.fail_init = fail_init
        self.error_status = error_status
        self.rpc_error_tool = rpc_error_tool
        self.require_session = require_session
        self.requests: list[dict[str, Any]] = []
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.host = "127.0.0.1"
        self.port = 0

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/mcp"

    def __enter__(self) -> "FakeMcpHttpServer":
        self.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.stop()

    def start(self) -> "FakeMcpHttpServer":
        parent = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_bytes(self, status: int, content_type: str, body: bytes,
                            extra_headers: dict[str, str] | None = None) -> None:
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(body)))
                    for key, value in (extra_headers or {}).items():
                        self.send_header(key, value)
                    self.end_headers()
                    if body:
                        self.wfile.write(body)
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

            def _send_rpc(self, obj: dict[str, Any], *, session: bool = True) -> None:
                headers = {"Mcp-Session-Id": parent.session_id} if session else {}
                if parent.sse:
                    body = ("event: message\n" + "data: " + json.dumps(obj, ensure_ascii=False) + "\n\n").encode("utf-8")
                    self._send_bytes(200, "text/event-stream", body, headers)
                else:
                    body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                    self._send_bytes(200, "application/json", body, headers)

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length > 0 else b""
                try:
                    msg = json.loads(raw.decode("utf-8"))
                except Exception:
                    self._send_bytes(400, "application/json", b'{"error":"bad json"}')
                    return
                headers = {str(k).lower(): str(v) for k, v in self.headers.items()}
                parent.requests.append({
                    "method": msg.get("method"),
                    "id": msg.get("id"),
                    "params": msg.get("params"),
                    "headers": headers,
                    "body": msg,
                })
                method = msg.get("method")
                mid = msg.get("id")
                if parent.error_status:
                    self._send_bytes(parent.error_status, "application/json",
                                     b'{"error":"server error secret ' + str(headers.get("authorization", "")).encode() + b'"}')
                    return
                if method == "initialize":
                    if parent.init_delay:
                        time.sleep(parent.init_delay)
                    if parent.fail_init:
                        secret = str(headers.get("authorization", ""))
                        self._send_bytes(500, "application/json",
                                         json.dumps({"error": f"init failed {secret}"}).encode("utf-8"))
                        return
                    self._send_rpc({"jsonrpc": "2.0", "id": mid, "result": {
                        "protocolVersion": "2024-11-05", "capabilities": {},
                        "serverInfo": {"name": "fake-http", "version": "0.1.0"},
                    }})
                    return
                if parent.require_session and headers.get("mcp-session-id") != parent.session_id:
                    self._send_bytes(400, "application/json", b'{"error":"missing MCP session"}')
                    return
                if method == "notifications/initialized":
                    self._send_bytes(202, "application/json", b"", {"Mcp-Session-Id": parent.session_id})
                    return
                if method == "tools/list":
                    if parent.list_delay:
                        time.sleep(parent.list_delay)
                    if parent.huge:
                        pad = "x" * (2 * 1024 * 1024 + 200)
                        body = json.dumps({"jsonrpc": "2.0", "id": mid, "result": {"tools": parent.tools},
                                           "pad": pad}).encode("utf-8")
                        self._send_bytes(200, "application/json", body, {"Mcp-Session-Id": parent.session_id})
                        return
                    self._send_rpc({"jsonrpc": "2.0", "id": mid, "result": {"tools": parent.tools}})
                    return
                if method == "tools/call":
                    if parent.timeout_delay:
                        time.sleep(parent.timeout_delay)
                    params = msg.get("params") or {}
                    name = params.get("name")
                    args = params.get("arguments") or {}
                    if parent.call_delay:
                        time.sleep(parent.call_delay)
                    secret = str(headers.get("authorization", ""))
                    if parent.rpc_error_tool and name == parent.rpc_error_tool:
                        self._send_rpc({"jsonrpc": "2.0", "id": mid,
                                        "error": {"code": -32000, "message": f"rpc failed {secret}"}})
                        return
                    if name == "fail":
                        self._send_rpc({"jsonrpc": "2.0", "id": mid, "result": {
                            "isError": True,
                            "content": [{"type": "text", "text": f"tool failed {secret}"}],
                        }})
                        return
                    if name == "echo":
                        self._send_rpc({"jsonrpc": "2.0", "id": mid, "result": {
                            "content": [
                                {"type": "text", "text": "ECHO:" + str(args.get("text", ""))},
                                {"type": "image", "data": "ignored"},
                                {"type": "text", "text": "second:" + str(args.get("extra", ""))},
                            ],
                        }})
                        return
                    self._send_rpc({"jsonrpc": "2.0", "id": mid, "result": {
                        "content": [{"type": "text", "text": "RESULT:" + str(name)}],
                    }})
                    return
                self._send_rpc({"jsonrpc": "2.0", "id": mid,
                                "error": {"code": -32601, "message": "Method not found"}})

        self._server = ThreadingHTTPServer((self.host, 0), Handler)
        self.port = int(self._server.server_address[1])
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
