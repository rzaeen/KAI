"""MCP client over stdio or Streamable HTTP, config store and tool manager for KAI.

Servers are configured in ``<data_dir>/mcp.json`` with either a local stdio
``command`` or an HTTP(S) ``url`` (optional ``headers`` and ``transport``
``stdio``/``http``/``auto``). Environment and header values are secrets: they
are used only for the child process/request and are never returned by the
public/API/CLI status nor included in errors or logs (all diagnostics are
redacted against those values). HTTP transport posts JSON-RPC 2.0 to the URL
and accepts a direct JSON or text/event-stream (SSE ``data:`` lines) response,
carrying the ``Mcp-Session-Id`` header when the server assigns one.

The client speaks JSON-RPC 2.0: ``initialize`` (protocol version 2024-11-05,
clientInfo kai/0.1.0), ``notifications/initialized``, ``tools/list`` and
``tools/call``. Tools are registered as ``mcp__<server_id>__<tool>`` with read
permission only when the server annotation ``readOnlyHint`` is exactly true;
everything else requires the normal KAI execute approval.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import math
import os
import re
import time
from urllib.parse import urlsplit
from contextlib import suppress
from pathlib import Path
from typing import Any, Callable

import httpx

from kai_core.tools import Tool, ToolContext
from kai_core.types import ToolResult

PROTOCOL_VERSION = "2024-11-05"
CLIENT_NAME = "kai"
CLIENT_VERSION = "0.1.0"
MAX_SERVERS = 20
SERVER_ID_RE = re.compile(r"^[a-z0-9._-]{1,40}$")
ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]+$")
TRANSPORTS = ("stdio", "http")
DEFAULT_TIMEOUT = 30
MIN_TIMEOUT = 1
MAX_TIMEOUT = 120
MAX_ARGS = 50
MAX_TOOL_NAME = 64
MAX_RESPONSE_LINE_BYTES = 2 * 1024 * 1024
MAX_STDERR_TAIL = 4000
MAX_HEADERS = 64
MAX_HEADER_KEY = 128
MAX_HEADER_VALUE = 4096
MAX_URL_LENGTH = 2048
MAX_HTTP_RESPONSE_BYTES = MAX_RESPONSE_LINE_BYTES
DEFAULT_CONNECT_TIMEOUT = 6.0
EMPTY_SCHEMA = {"type": "object", "properties": {}}
MCP_CONFIG_FILENAME = "mcp.json"
_MISSING = object()


class McpError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class McpConfigError(McpError, ValueError):
    pass


class McpLimitError(McpConfigError):
    pass


class McpNotFound(McpError, KeyError):
    def __str__(self) -> str:
        return self.message


class McpTimeoutError(McpError):
    pass


class McpProtocolError(McpError):
    pass


class McpRpcError(McpError):
    pass


def _sanitize_with_secrets(text: Any, secrets: list[str]) -> str:
    value = str(text or "")
    for secret in sorted({s for s in secrets if isinstance(s, str) and len(s) >= 3}, key=len, reverse=True):
        value = value.replace(secret, "[REDACTED]")
    return value


def _env_secrets(env: dict[str, Any]) -> list[str]:
    return [str(v) for v in (env or {}).values() if isinstance(v, str) and len(v) >= 3]


def _header_secrets(headers: dict[str, Any]) -> list[str]:
    return [str(v) for v in (headers or {}).values() if isinstance(v, str) and len(v) >= 3]


def _cfg_secrets(cfg: dict[str, Any]) -> list[str]:
    return _env_secrets(cfg.get("env") or {}) + _header_secrets(cfg.get("headers") or {})


# ---------------------------------------------------------------- config store
def _validate_server_id(server_id: Any) -> str:
    if not isinstance(server_id, str) or not SERVER_ID_RE.fullmatch(server_id):
        raise McpConfigError("server id must be 1-40 chars using lowercase letters, digits, dot, underscore or hyphen")
    return server_id


def _validate_command(command: Any) -> str:
    if not isinstance(command, str) or not command.strip():
        raise McpConfigError("command must be a non-empty string")
    value = command.strip()
    if len(value) > 1000 or "\x00" in value:
        raise McpConfigError("command is invalid")
    return value


def _validate_args(args: Any) -> list[str]:
    if args is None:
        return []
    if isinstance(args, str) or not isinstance(args, (list, tuple)):
        raise McpConfigError("args must be a list of strings")
    if len(args) > MAX_ARGS:
        raise McpConfigError(f"args has too many entries (max {MAX_ARGS})")
    out: list[str] = []
    for item in args:
        if not isinstance(item, str):
            raise McpConfigError("args entries must be strings")
        if "\x00" in item or len(item) > 4000:
            raise McpConfigError("args contains an invalid entry")
        out.append(item)
    return out


def _validate_env(env: Any) -> dict[str, str]:
    if env is None:
        return {}
    if not isinstance(env, dict):
        raise McpConfigError("env must be an object of string values")
    if len(env) > 64:
        raise McpConfigError("env has too many entries (max 64)")
    out: dict[str, str] = {}
    for key, value in env.items():
        if (not isinstance(key, str) or not key or len(key) > 128 or "=" in key or "\x00" in key
                or any(ch.isspace() or ord(ch) < 32 for ch in key)):
            raise McpConfigError("env contains an invalid key")
        if not isinstance(value, str) or "\x00" in value or len(value) > 4096:
            # Never echo env values in validation errors.
            raise McpConfigError(f"env value for key '{key}' must be a string")
        out[key] = value
    return out


def _validate_transport(transport: Any) -> str:
    if transport is None or transport == "":
        return "auto"
    if not isinstance(transport, str):
        raise McpConfigError("transport must be stdio, http or auto")
    value = transport.strip().lower()
    if value not in ("auto", "stdio", "http"):
        raise McpConfigError("transport must be stdio, http or auto")
    return value


def _validate_url(url: Any) -> str:
    if not isinstance(url, str) or not url.strip():
        raise McpConfigError("url must be a non-empty http(s) URL")
    value = url.strip()
    if len(value) > MAX_URL_LENGTH or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise McpConfigError("url is invalid")
    try:
        parsed = urlsplit(value)
    except Exception:
        raise McpConfigError("url is invalid") from None
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise McpConfigError("url must be an http(s) URL")
    if parsed.username or parsed.password:
        raise McpConfigError("url must not contain credentials; use headers")
    try:
        _ = parsed.port
    except ValueError:
        raise McpConfigError("url has an invalid port") from None
    return value


def _validate_headers(headers: Any) -> dict[str, str]:
    if headers is None:
        return {}
    if not isinstance(headers, dict):
        raise McpConfigError("headers must be an object of string values")
    if len(headers) > MAX_HEADERS:
        raise McpConfigError(f"headers has too many entries (max {MAX_HEADERS})")
    out: dict[str, str] = {}
    for key, value in headers.items():
        if (not isinstance(key, str) or not key or len(key) > MAX_HEADER_KEY
                or not HEADER_NAME_RE.fullmatch(key)):
            raise McpConfigError("headers contains an invalid key")
        if (not isinstance(value, str) or len(value) > MAX_HEADER_VALUE
                or any(ch in value for ch in ("\r", "\n", "\x00"))):
            # Never echo header values in validation errors.
            raise McpConfigError(f"headers value for key '{key}' must be a single-line string")
        out[key] = value
    return out


def _validate_timeout(timeout: Any) -> int | float:
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise McpConfigError("timeout must be a number between 1 and 120 seconds")
    if not (MIN_TIMEOUT <= float(timeout) <= MAX_TIMEOUT):
        raise McpConfigError("timeout must be between 1 and 120 seconds")
    return int(timeout) if isinstance(timeout, int) else float(timeout)


def _validate_name(name: Any, fallback: str) -> str:
    if name is None or name == "":
        return fallback
    if not isinstance(name, str) or len(name.strip()) > 120 or "\x00" in name:
        raise McpConfigError("name must be a string up to 120 characters")
    return name.strip() or fallback


def _client_is_alive(client: Any) -> bool:
    if client is None:
        return False
    alive = getattr(client, "alive", None)
    if alive is not None:
        return bool(alive)
    if not bool(getattr(client, "connected", False)):
        return False
    proc = getattr(client, "_proc", None)
    if proc is not None:
        return getattr(proc, "returncode", None) is None
    return getattr(client, "returncode", None) is None


def _public_server(cfg: dict[str, Any]) -> dict[str, Any]:
    transport = cfg.get("transport") or ("http" if cfg.get("url") else "stdio")
    env = cfg.get("env") if isinstance(cfg.get("env"), dict) else {}
    headers = cfg.get("headers") if isinstance(cfg.get("headers"), dict) else {}
    return {
        "id": cfg["id"],
        "name": cfg.get("name") or cfg["id"],
        "transport": transport,
        "command": cfg.get("command") if transport == "stdio" else None,
        "args": list(cfg.get("args") or []) if transport == "stdio" else [],
        "url": cfg.get("url") if transport == "http" else None,
        "enabled": bool(cfg.get("enabled", True)),
        "timeout": cfg.get("timeout", DEFAULT_TIMEOUT),
        "env_keys": sorted(str(k) for k in env.keys()) if transport == "stdio" else [],
        "header_keys": sorted(str(k) for k in headers.keys()) if transport == "http" else [],
    }


class McpConfigStore:
    def __init__(self, path_or_dir: str | Path) -> None:
        p = Path(path_or_dir).expanduser()
        self.path = p if p.suffix.lower() == ".json" else p / MCP_CONFIG_FILENAME
        self._servers: dict[str, dict[str, Any]] = {}
        self.load_error = ""
        self.load()

    def load(self) -> list[dict[str, Any]]:
        self._servers = {}
        self.load_error = ""
        if not self.path.exists():
            return []
        if self.path.is_symlink() or not self.path.is_file():
            self.load_error = "mcp.json is not a regular file; using empty configuration"
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            self.load_error = "mcp.json is invalid JSON; using empty configuration"
            return []
        if not isinstance(raw, dict) or not isinstance(raw.get("servers", []), list):
            self.load_error = "mcp.json has an invalid shape; using empty configuration"
            return []
        for index, item in enumerate(raw.get("servers", [])[:MAX_SERVERS]):
            try:
                if not isinstance(item, dict):
                    raise McpConfigError("server entry must be an object")
                sid = _validate_server_id(item.get("id"))
                if not isinstance(item.get("enabled", True), bool):
                    raise McpConfigError("enabled must be a boolean")
                transport_req = _validate_transport(item.get("transport"))
                raw_command = item.get("command")
                raw_url = item.get("url")
                has_command = raw_command not in (None, "")
                has_url = raw_url not in (None, "")
                if has_command and has_url:
                    raise McpConfigError("provide either command or url, not both")
                if transport_req == "auto":
                    if has_command:
                        transport_req = "stdio"
                    elif has_url:
                        transport_req = "http"
                    else:
                        raise McpConfigError("command or url is required")
                if transport_req == "stdio":
                    if has_url:
                        raise McpConfigError("stdio transport does not accept url")
                    if not has_command:
                        raise McpConfigError("command is required for stdio")
                    if item.get("headers") not in (None, {}):
                        raise McpConfigError("headers are only supported for http transport")
                    command = _validate_command(raw_command)
                    args = _validate_args(item.get("args", []))
                    env = _validate_env(item.get("env", {}))
                    url = None
                    headers: dict[str, str] = {}
                else:
                    if has_command:
                        raise McpConfigError("http transport does not accept command")
                    if not has_url:
                        raise McpConfigError("url is required for http")
                    if item.get("env") not in (None, {}):
                        raise McpConfigError("env is only supported for stdio transport")
                    if item.get("args") not in (None, []):
                        raise McpConfigError("args are only supported for stdio transport")
                    command = None
                    args = []
                    env = {}
                    url = _validate_url(raw_url)
                    headers = _validate_headers(item.get("headers", {}))
                cfg = {
                    "id": sid,
                    "name": _validate_name(item.get("name"), sid),
                    "transport": transport_req,
                    "command": command,
                    "args": args,
                    "env": env,
                    "url": url,
                    "headers": headers,
                    "enabled": bool(item.get("enabled", True)),
                    "timeout": _validate_timeout(item.get("timeout", DEFAULT_TIMEOUT)),
                }
                self._servers[sid] = cfg
            except McpConfigError:
                # Do not include raw config content/errors (could contain env values).
                self.load_error = "mcp.json contains an invalid server entry; skipped"
        return self.all()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        servers = []
        for c in self._servers.values():
            item: dict[str, Any] = {
                "id": c["id"], "name": c["name"], "transport": c["transport"],
                "enabled": bool(c["enabled"]), "timeout": c["timeout"],
            }
            if c["transport"] == "http":
                item["url"] = c["url"]
                item["headers"] = dict(c.get("headers") or {})
            else:
                item["command"] = c["command"]
                item["args"] = list(c.get("args") or [])
                item["env"] = dict(c.get("env") or {})
            servers.append(item)
        payload = {"servers": servers}
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        with suppress(Exception):
            os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def all(self) -> list[dict[str, Any]]:
        return [copy.deepcopy(self._servers[k]) for k in sorted(self._servers)]

    def get(self, server_id: str) -> dict[str, Any] | None:
        cfg = self._servers.get(server_id)
        return copy.deepcopy(cfg) if cfg is not None else None

    def public(self, server_id: str) -> dict[str, Any] | None:
        cfg = self.get(server_id)
        return _public_server(cfg) if cfg is not None else None

    def upsert(self, server_id: Any, data: dict[str, Any] | None = None, **fields: Any) -> dict[str, Any]:
        sid = _validate_server_id(server_id)
        patch = dict(data or {})
        patch.update({k: v for k, v in fields.items() if v is not None or k in ("env", "headers")})
        existing = self._servers.get(sid)
        if existing is None and len(self._servers) >= MAX_SERVERS:
            raise McpLimitError(f"maximum of {MAX_SERVERS} MCP servers reached")

        def supplied(key: str) -> Any:
            return patch.get(key) if key in patch else None

        p_command = supplied("command")
        p_url = supplied("url")
        if p_command is not None and p_url is not None:
            raise McpConfigError("provide either command (stdio) or url (http), not both")
        if "transport" in patch and patch.get("transport") not in (None, ""):
            transport = _validate_transport(patch.get("transport"))
            if transport == "auto":
                if p_command is not None:
                    transport = "stdio"
                elif p_url is not None:
                    transport = "http"
                elif existing is not None:
                    transport = existing["transport"]
                else:
                    raise McpConfigError("command or url is required")
        else:
            if existing is None:
                if p_command is not None:
                    transport = "stdio"
                elif p_url is not None:
                    transport = "http"
                else:
                    raise McpConfigError("command or url is required")
            elif p_url is not None and p_command is None and existing["transport"] == "stdio":
                transport = "http"
            elif p_command is not None and p_url is None and existing["transport"] == "http":
                transport = "stdio"
            else:
                transport = existing["transport"]

        if "name" in patch:
            name = _validate_name(patch.get("name"), sid)
        else:
            name = existing["name"] if existing else sid
        enabled = bool(existing["enabled"]) if existing else True
        if "enabled" in patch and patch.get("enabled") is not None:
            if not isinstance(patch.get("enabled"), bool):
                raise McpConfigError("enabled must be a boolean")
            enabled = patch.get("enabled")
        if "timeout" in patch and patch.get("timeout") is not None:
            timeout = _validate_timeout(patch.get("timeout"))
        else:
            timeout = existing["timeout"] if existing else DEFAULT_TIMEOUT

        if transport == "stdio":
            if p_url is not None:
                raise McpConfigError("stdio transport does not accept url")
            if "headers" in patch and patch.get("headers") not in (None, {}):
                raise McpConfigError("headers are only supported for http transport")
            if "command" in patch:
                command_raw = patch.get("command")
            elif existing is not None and existing["transport"] == "stdio":
                command_raw = existing.get("command")
            else:
                command_raw = None
            command = _validate_command(command_raw)
            if "args" in patch and patch.get("args") is not None:
                args = _validate_args(patch.get("args"))
            else:
                args = list(existing["args"]) if existing is not None and existing["transport"] == "stdio" else []
            if "env" in patch and patch.get("env") is not None:
                env = _validate_env(patch.get("env"))
            else:
                env = dict(existing["env"]) if existing is not None and existing["transport"] == "stdio" else {}
            url = None
            headers: dict[str, str] = {}
        else:
            if p_command is not None:
                raise McpConfigError("http transport does not accept command")
            if "env" in patch and patch.get("env") not in (None, {}):
                raise McpConfigError("env is only supported for stdio transport")
            if "args" in patch and patch.get("args") not in (None, []):
                raise McpConfigError("args are only supported for stdio transport")
            if "url" in patch:
                url_raw = patch.get("url")
            elif existing is not None and existing["transport"] == "http":
                url_raw = existing.get("url")
            else:
                url_raw = None
            url = _validate_url(url_raw)
            if "headers" in patch and patch.get("headers") is not None:
                headers = _validate_headers(patch.get("headers"))
            else:
                headers = dict(existing["headers"]) if existing is not None and existing["transport"] == "http" else {}
            command = None
            args = []
            env = {}

        cfg = {
            "id": sid, "name": name, "transport": transport,
            "command": command, "args": args, "env": env,
            "url": url, "headers": headers,
            "enabled": enabled, "timeout": timeout,
        }
        self._servers[sid] = cfg
        self._save()
        return copy.deepcopy(cfg)

    def delete(self, server_id: str) -> bool:
        if server_id in self._servers:
            self._servers.pop(server_id, None)
            self._save()
            return True
        return False

    def set_enabled(self, server_id: str, enabled: bool) -> dict[str, Any]:
        cfg = self._servers.get(server_id)
        if cfg is None:
            raise McpNotFound(f"MCP server '{server_id}' not found")
        if not isinstance(enabled, bool):
            raise McpConfigError("enabled must be a boolean")
        cfg["enabled"] = enabled
        self._save()
        return copy.deepcopy(cfg)


# ---------------------------------------------------------------- stdio client
class McpClient:
    def __init__(self, config: dict[str, Any] | None = None, workspace: str = ".", *,
                 server_id: str | None = None, command: str | None = None,
                 args: list[str] | None = None, env: dict[str, str] | None = None,
                 timeout: int | float | None = None, cwd: str | None = None,
                 url: str | None = None, headers: dict[str, str] | None = None,
                 transport: str | None = None) -> None:
        cfg = dict(config or {})
        self.server_id = str(server_id or cfg.get("id") or "")
        raw_transport = transport if transport is not None else cfg.get("transport", "auto")
        requested = _validate_transport(raw_transport)
        raw_command = command if command is not None else cfg.get("command")
        raw_url = url if url is not None else cfg.get("url")
        has_command = isinstance(raw_command, str) and bool(raw_command.strip())
        has_url = isinstance(raw_url, str) and bool(raw_url.strip())
        if has_command and has_url:
            raise McpConfigError("provide either command (stdio) or url (http), not both")
        if requested == "auto":
            if has_command:
                requested = "stdio"
            elif has_url:
                requested = "http"
            else:
                raise McpConfigError("command or url is required")
        self.transport = requested
        if requested == "stdio":
            if has_url:
                raise McpConfigError("stdio transport does not accept url")
            if not has_command:
                raise McpConfigError("command is required")
            self.command = str(raw_command).strip()
            raw_args = args if args is not None else cfg.get("args", [])
            self.args = list(raw_args or [])
            raw_env = env if env is not None else cfg.get("env", {})
            self.env = {str(k): str(v) for k, v in dict(raw_env or {}).items()}
            self.url = ""
            self.headers: dict[str, str] = {}
        else:
            if has_command:
                raise McpConfigError("http transport does not accept command")
            if not has_url:
                raise McpConfigError("url is required")
            self.command = ""
            self.args = []
            self.env = {}
            self.url = _validate_url(raw_url)
            raw_headers = headers if headers is not None else cfg.get("headers", {})
            self.headers = _validate_headers(raw_headers or {})
        raw_timeout = timeout if timeout is not None else cfg.get("timeout", DEFAULT_TIMEOUT)
        try:
            self.timeout = max(MIN_TIMEOUT, min(MAX_TIMEOUT, float(raw_timeout)))
        except (TypeError, ValueError):
            self.timeout = float(DEFAULT_TIMEOUT)
        self.workspace = str(cwd or workspace or ".")
        self._secrets = _env_secrets(self.env) + _header_secrets(self.headers)
        self._proc: asyncio.subprocess.Process | None = None
        self._reader_task: asyncio.Task | None = None
        self._stderr_task: asyncio.Task | None = None
        self._pending: dict[int, asyncio.Future[Any]] = {}
        self._http: httpx.AsyncClient | None = None
        self._session_id = ""
        self._next_id = 1
        self._write_lock: asyncio.Lock | None = None
        self._stderr_raw = ""
        self._closed = False
        self._closing = False
        self.connected = False
        self.last_error = ""
        self._last_returncode: int | None = None

    # -- redaction / diagnostics
    def sanitize(self, text: Any) -> str:
        return _sanitize_with_secrets(text, self._secrets)

    @property
    def stderr_tail(self) -> str:
        return self.sanitize(self._stderr_raw[-MAX_STDERR_TAIL:])

    @property
    def returncode(self) -> int | None:
        if self.transport == "http":
            return None
        return self._proc.returncode if self._proc is not None else self._last_returncode

    @property
    def pid(self) -> int | None:
        if self.transport == "http" or self._proc is None:
            return None
        return self._proc.pid

    @property
    def alive(self) -> bool:
        if not self.connected:
            return False
        if self.transport == "http":
            return self._http is not None and not self._http.is_closed
        return self._proc is not None and self._proc.returncode is None

    def _error_message(self, exc: BaseException) -> str:
        if isinstance(exc, McpError):
            text = exc.message
        elif isinstance(exc, asyncio.TimeoutError):
            text = "MCP request timed out"
        else:
            text = f"{type(exc).__name__}: {exc}"
        return self.sanitize(text)

    # -- tasks
    async def _read_stderr(self) -> None:
        proc = self._proc
        if proc is None or proc.stderr is None:
            return
        try:
            while True:
                chunk = await proc.stderr.read(2048)
                if not chunk:
                    break
                self._stderr_raw += chunk.decode("utf-8", errors="replace")
                if len(self._stderr_raw) > MAX_STDERR_TAIL * 2:
                    self._stderr_raw = self._stderr_raw[-MAX_STDERR_TAIL:]
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

    def _fail_all_pending(self, message: str) -> None:
        safe = self.sanitize(message)
        pending = list(self._pending.values())
        self._pending.clear()
        for fut in pending:
            if not fut.done():
                fut.set_exception(McpError(safe))

    async def _read_stdout(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        try:
            while True:
                try:
                    line = await proc.stdout.readline()
                except (ValueError, asyncio.LimitOverrunError):
                    raise McpProtocolError("MCP response line exceeds 2 MB limit") from None
                if not line:
                    break
                if len(line.rstrip(b"\r\n")) > MAX_RESPONSE_LINE_BYTES:
                    raise McpProtocolError("MCP response line exceeds 2 MB limit")
                text = line.decode("utf-8", errors="replace").strip()
                if not text:
                    continue
                try:
                    data = json.loads(text)
                except Exception:
                    raise McpProtocolError("MCP server returned invalid JSON") from None
                if not isinstance(data, dict):
                    raise McpProtocolError("MCP server returned a non-object response")
                msg_id = data.get("id")
                if msg_id is None:
                    continue  # server notification
                fut = self._pending.pop(int(msg_id), None) if isinstance(msg_id, int) else self._pending.pop(msg_id, None)
                if fut is None or fut.done():
                    continue
                if "error" in data and data.get("error") is not None:
                    err = data.get("error")
                    if isinstance(err, dict):
                        code = err.get("code")
                        msg = self.sanitize(err.get("message") or "MCP error")
                        fut.set_exception(McpRpcError(f"MCP error {code}: {msg}" if code is not None else msg))
                    else:
                        fut.set_exception(McpRpcError(self.sanitize(err)))
                else:
                    fut.set_result(data.get("result"))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            msg = self._error_message(exc)
            tail = self.stderr_tail
            if tail and "stderr" not in msg.lower():
                msg = f"{msg}: {tail}"
            self.last_error = self.sanitize(msg)
            self.connected = False
            self._fail_all_pending(self.last_error)
        finally:
            self.connected = False
            if not self._closing and self._pending:
                tail = self.stderr_tail
                msg = f"MCP server '{self.server_id}' closed connection"
                if tail:
                    msg += f": {tail}"
                self.last_error = self.sanitize(msg)
                self._fail_all_pending(self.last_error)

    # -- wire helpers
    async def _write_json(self, payload: dict[str, Any], timeout: float | None = None) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None or proc.returncode is not None:
            raise McpError(f"MCP server '{self.server_id}' is not connected")
        if self._write_lock is None:
            self._write_lock = asyncio.Lock()
        raw = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        try:
            async with self._write_lock:
                proc.stdin.write(raw)
                await asyncio.wait_for(proc.stdin.drain(), timeout=timeout if timeout is not None else self.timeout)
        except (BrokenPipeError, ConnectionResetError):
            raise McpError(self.sanitize(f"MCP server '{self.server_id}' closed stdin")) from None
        except asyncio.TimeoutError:
            raise McpTimeoutError(self.sanitize(f"MCP write timed out after {float(timeout or self.timeout):g}s")) from None

    async def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        if self.transport == "http":
            await self._http_notify(payload)
            return
        await self._write_json(payload)

    async def request(self, method: str, params: dict[str, Any] | None = None, *,
                      timeout: float | None = None) -> Any:
        if self.transport == "http":
            return await self._http_request(method, params, timeout=timeout)
        if self._proc is None or self._proc.returncode is not None:
            raise McpError(f"MCP server '{self.server_id}' is not connected")
        request_id = self._next_id
        self._next_id += 1
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[Any] = loop.create_future()
        self._pending[request_id] = fut
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            payload["params"] = params
        wait_timeout = float(timeout if timeout is not None else self.timeout)
        try:
            await self._write_json(payload, timeout=wait_timeout)
            try:
                return await asyncio.wait_for(asyncio.shield(fut), timeout=max(0.001, wait_timeout))
            except asyncio.TimeoutError:
                self._pending.pop(request_id, None)
                if not fut.done():
                    fut.cancel()
                err = McpTimeoutError(
                    self.sanitize(f"MCP request '{method}' timed out after {wait_timeout:g}s")
                )
                self.last_error = err.message
                raise err from None
        except asyncio.CancelledError:
            self._pending.pop(request_id, None)
            if not fut.done():
                fut.cancel()
            raise
        except McpError:
            self._pending.pop(request_id, None)
            raise
        finally:
            self._pending.pop(request_id, None)

    # -- HTTP (Streamable HTTP) transport helpers
    def _http_request_headers(self) -> dict[str, str]:
        headers = dict(self.headers)
        for key in list(headers):
            if key.lower() in ("content-type", "accept", "mcp-session-id"):
                headers.pop(key)
        headers["Content-Type"] = "application/json"
        headers["Accept"] = "application/json, text/event-stream"
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        return headers

    async def _http_post_raw(self, payload: dict[str, Any], timeout: float | None = None) -> tuple[int, str, bytes]:
        client = self._http
        if client is None or client.is_closed:
            raise McpError(self.sanitize(f"MCP server '{self.server_id}' is not connected"))
        wait_timeout = max(0.001, float(timeout if timeout is not None else self.timeout))
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers = self._http_request_headers()

        async def _send() -> tuple[int, str, bytes]:
            chunks: list[bytes] = []
            total = 0
            async with client.stream(
                "POST", self.url, content=raw, headers=headers,
                timeout=httpx.Timeout(wait_timeout), follow_redirects=False,
            ) as response:
                session = response.headers.get("mcp-session-id")
                if session:
                    self._session_id = session.strip()
                status = int(response.status_code)
                ctype = str(response.headers.get("content-type") or "").lower()
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > MAX_HTTP_RESPONSE_BYTES:
                        raise McpProtocolError("MCP HTTP response exceeds 2 MB limit")
                    chunks.append(chunk)
                return status, ctype, b"".join(chunks)

        try:
            return await asyncio.wait_for(_send(), timeout=wait_timeout)
        except asyncio.TimeoutError:
            raise McpTimeoutError(
                self.sanitize(f"MCP HTTP request timed out after {wait_timeout:g}s")
            ) from None
        except httpx.TimeoutException:
            raise McpTimeoutError(
                self.sanitize(f"MCP HTTP request timed out after {wait_timeout:g}s")
            ) from None
        except McpError:
            raise
        except httpx.RequestError as exc:
            raise McpError(self.sanitize(
                f"MCP HTTP request failed ({type(exc).__name__}): {exc}"
            )) from None
        except asyncio.CancelledError:
            raise

    def _http_status_error(self, status: int, body: bytes) -> McpError:
        text = body.decode("utf-8", errors="replace")[:2000]
        safe = self.sanitize(text)
        message = f"MCP HTTP error {status}"
        if safe:
            message += f": {safe}"
        return McpError(self.sanitize(message))

    def _resolve_rpc_payload(self, data: Any, request_id: Any) -> Any:
        missing = _MISSING

        def pick(item: Any) -> Any:
            if not isinstance(item, dict):
                return missing
            if item.get("id") != request_id:
                return missing
            if "error" in item and item.get("error") is not None:
                err = item.get("error")
                if isinstance(err, dict):
                    code = err.get("code")
                    msg = self.sanitize(err.get("message") or "MCP error")
                    raise McpRpcError(f"MCP error {code}: {msg}" if code is not None else msg)
                raise McpRpcError(self.sanitize(err))
            return item.get("result")

        if isinstance(data, list):
            for entry in data:
                found = pick(entry)
                if found is not missing:
                    return found
            return missing
        return pick(data)

    def _decode_http_rpc_body(self, body: bytes, ctype: str, request_id: Any) -> Any:
        text = body.decode("utf-8", errors="replace")
        stripped = text.lstrip()
        is_sse = "text/event-stream" in ctype or stripped.startswith(("data:", "event:", ":"))
        if not is_sse:
            if not stripped:
                raise McpProtocolError("MCP HTTP response is empty")
            try:
                data = json.loads(stripped)
            except Exception:
                raise McpProtocolError("MCP server returned invalid JSON") from None
            value = self._resolve_rpc_payload(data, request_id)
            if value is _MISSING:
                raise McpProtocolError("MCP HTTP response did not match the request id")
            return value

        data_lines: list[str] = []
        payloads: list[str] = []

        def flush() -> None:
            if data_lines:
                payloads.append("\n".join(data_lines))
                data_lines.clear()

        for line in text.splitlines():
            if line == "":
                flush()
                continue
            if line.startswith(":"):
                continue
            field, _, value = line.partition(":")
            if value.startswith(" "):
                value = value[1:]
            if field == "data":
                data_lines.append(value)
            elif field in ("event", "id", "retry"):
                continue
            else:
                # Tolerate non-SSE noise only if it is whitespace; otherwise protocol error.
                if line.strip():
                    raise McpProtocolError("invalid SSE response from MCP server")
        flush()
        for payload in payloads:
            if not payload.strip() or payload.strip() == "[DONE]":
                continue
            try:
                data = json.loads(payload)
            except Exception:
                raise McpProtocolError("MCP server returned invalid JSON in SSE event") from None
            value = self._resolve_rpc_payload(data, request_id)
            if value is not _MISSING:
                return value
        raise McpProtocolError("MCP SSE response did not include a matching JSON-RPC response")

    async def _http_notify(self, payload: dict[str, Any]) -> None:
        status, _ctype, body = await self._http_post_raw(payload, None)
        if status not in (200, 202, 204):
            error = self._http_status_error(status, body)
            self.last_error = error.message
            raise error

    async def _http_request(self, method: str, params: dict[str, Any] | None = None, *,
                            timeout: float | None = None) -> Any:
        client = self._http
        if client is None or client.is_closed:
            raise McpError(self.sanitize(f"MCP server '{self.server_id}' is not connected"))
        request_id = self._next_id
        self._next_id += 1
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            payload["params"] = params
        wait_timeout = float(timeout if timeout is not None else self.timeout)
        try:
            status, ctype, body = await self._http_post_raw(payload, wait_timeout)
            if status < 200 or status >= 300:
                raise self._http_status_error(status, body)
            if status == 204:
                raise McpProtocolError("MCP HTTP response has no content")
            return self._decode_http_rpc_body(body, ctype, request_id)
        except McpTimeoutError as exc:
            err = McpTimeoutError(self.sanitize(f"MCP request '{method}' timed out after {wait_timeout:g}s"))
            self.last_error = err.message
            raise err from None
        except McpError as exc:
            self.last_error = self.sanitize(exc.message)
            raise
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            err = McpProtocolError(self.sanitize(f"MCP HTTP request failed ({type(exc).__name__})"))
            self.last_error = err.message
            raise err from None

    # -- lifecycle
    async def _connect_http(self, *, connect_timeout: float = DEFAULT_CONNECT_TIMEOUT) -> dict[str, Any]:
        if self.connected and self._http is not None and not self._http.is_closed:
            return {}
        if self._http is not None:
            await self.close(silent=True)
        self._closed = False
        self._closing = False
        self.last_error = ""
        self._next_id = 1
        self._session_id = ""
        try:
            self._http = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout),
                follow_redirects=False,
                trust_env=False,
            )
            init_timeout = max(0.1, min(float(connect_timeout), float(self.timeout)))
            result = await self.request("initialize", {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": CLIENT_NAME, "version": CLIENT_VERSION},
            }, timeout=init_timeout)
            if not isinstance(result, dict):
                raise McpProtocolError("invalid initialize response from MCP server")
            await self.notify("notifications/initialized")
            self.connected = True
            self.last_error = ""
            return result
        except Exception as exc:
            err = self._error_message(exc)
            self.last_error = self.sanitize(err)
            await self.close(silent=True)
            raise McpError(self.last_error) from None

    async def connect(self, *, connect_timeout: float = DEFAULT_CONNECT_TIMEOUT) -> dict[str, Any]:
        if self.transport == "http":
            return await self._connect_http(connect_timeout=connect_timeout)
        if self.connected and self._proc is not None and self._proc.returncode is None:
            return {}
        if self._proc is not None and self._proc.returncode is None:
            await self.close()
        self._closed = False
        self._closing = False
        self.last_error = ""
        self._last_returncode = None
        self._next_id = 1
        self._pending = {}
        self._write_lock = None
        self._stderr_raw = ""
        env = os.environ.copy()
        env.update(self.env)
        try:
            self._proc = await asyncio.create_subprocess_exec(
                self.command, *self.args,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self.workspace,
                env=env,
                limit=MAX_RESPONSE_LINE_BYTES + 4096,
            )
        except Exception as exc:
            err = self.sanitize(f"failed to start MCP server '{self.server_id}': {type(exc).__name__}: {exc}")
            self.last_error = err
            raise McpError(err) from None
        self._reader_task = asyncio.create_task(self._read_stdout())
        self._stderr_task = asyncio.create_task(self._read_stderr())
        init_timeout = max(0.1, min(float(connect_timeout), float(self.timeout)))
        try:
            result = await self.request("initialize", {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": CLIENT_NAME, "version": CLIENT_VERSION},
            }, timeout=init_timeout)
            if not isinstance(result, dict):
                raise McpProtocolError("invalid initialize response from MCP server")
            await self.notify("notifications/initialized")
            self.connected = True
            self.last_error = ""
            return result
        except Exception as exc:
            err = self._error_message(exc)
            tail = self.stderr_tail
            if tail and tail not in err:
                err = f"{err}: {tail}"
            self.last_error = self.sanitize(err)
            await self.close(silent=True)
            raise McpError(self.last_error) from None

    async def start(self, *, connect_timeout: float = DEFAULT_CONNECT_TIMEOUT) -> dict[str, Any]:
        return await self.connect(connect_timeout=connect_timeout)

    async def stop(self) -> None:
        await self.close()

    async def list_tools(self, *, timeout: float | None = None) -> list[dict[str, Any]]:
        result = await self.request("tools/list", {}, timeout=timeout if timeout is not None else self.timeout)
        if isinstance(result, dict):
            tools = result.get("tools")
        elif isinstance(result, list):
            tools = result
        else:
            tools = None
        if not isinstance(tools, list):
            raise McpProtocolError("invalid tools/list response from MCP server")
        out: list[dict[str, Any]] = []
        for item in tools:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            out.append(item)
        return out

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None, *,
                        timeout: float | None = None) -> dict[str, Any]:
        result = await self.request(
            "tools/call", {"name": str(name), "arguments": dict(arguments or {})},
            timeout=timeout if timeout is not None else self.timeout,
        )
        if isinstance(result, dict):
            return result
        raise McpProtocolError("invalid tools/call response from MCP server")

    async def close(self, *, silent: bool = False) -> None:
        if self.transport == "http":
            self._closing = True
            self.connected = False
            client = self._http
            self._http = None
            self._session_id = ""
            if client is not None:
                with suppress(Exception):
                    await client.aclose()
            self._closed = True
            self._closing = False
            return
        self._closing = True
        self.connected = False
        self._fail_all_pending(f"MCP server '{self.server_id}' closed")
        proc = self._proc
        tasks = [t for t in (self._reader_task, self._stderr_task) if t is not None]
        if proc is not None:
            if proc.stdin is not None:
                with suppress(Exception):
                    proc.stdin.close()
            if proc.returncode is None:
                with suppress(ProcessLookupError, Exception):
                    proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=2.0)
                except (asyncio.TimeoutError, Exception):
                    if proc.returncode is None:
                        with suppress(ProcessLookupError, Exception):
                            proc.kill()
                        with suppress(Exception):
                            await asyncio.wait_for(proc.wait(), timeout=2.0)
        # Let reader tasks drain EOF/stderr briefly, then cancel any stragglers.
        for task in tasks:
            if not task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(task), timeout=0.3)
                except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                    if not task.done():
                        task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await task
        if proc is not None:
            self._last_returncode = proc.returncode
        self._proc = None
        self._reader_task = None
        self._stderr_task = None
        self._pending.clear()
        self._closed = True
        self._closing = False


# ---------------------------------------------------------------- tool wrapper
class McpTool(Tool):
    def __init__(self, client: McpClient, *, server_id: str, server_name: str | None = None,
                 tool_name: str, registered_name: str, description: str = "",
                 parameters: dict[str, Any] | None = None, read_only: bool = False,
                 timeout: float = DEFAULT_TIMEOUT) -> None:
        self.client = client
        self.server_id = server_id
        self.server_name = server_name or server_id
        self.tool_name = tool_name
        self.name = registered_name
        self.description = f"[MCP {self.server_name}] {description}".strip()
        self.parameters = copy.deepcopy(parameters) if isinstance(parameters, dict) else copy.deepcopy(EMPTY_SCHEMA)
        self.permission = "read" if read_only is True else "execute"
        self.timeout = float(timeout)

    @property
    def connected(self) -> bool:
        return _client_is_alive(self.client)

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:  # noqa: ARG002
        meta = {"server": self.server_id, "tool": self.tool_name, "is_error": True}
        if not self.connected:
            err = self.client.sanitize(f"MCP server '{self.server_id}' is not connected")
            return ToolResult(ok=False, error=err, metadata=meta)
        try:
            result = await self.client.call_tool(self.tool_name, args if isinstance(args, dict) else {})
        except McpError as exc:
            error = self.client.sanitize(exc.message)
            return ToolResult(ok=False, error=error, metadata={**meta, "is_error": True})
        except Exception as exc:
            error = self.client.sanitize(f"MCP tool call failed ({type(exc).__name__})")
            return ToolResult(ok=False, error=error, metadata={**meta, "is_error": True})
        content = result.get("content") if isinstance(result, dict) else None
        pieces: list[str] = []
        if isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text" and isinstance(item.get("text"), str):
                    pieces.append(item["text"])
        output = "\n".join(pieces)
        is_error = bool(result.get("isError")) if isinstance(result, dict) else False
        metadata = {"server": self.server_id, "tool": self.tool_name, "is_error": is_error}
        if is_error:
            error = self.client.sanitize(output or "MCP tool returned an error")
            return ToolResult(ok=False, output=output, error=error, metadata=metadata)
        return ToolResult(ok=True, output=output, error="", metadata=metadata)


def _sanitize_tool_component(value: Any) -> str:
    text = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "")).strip("_")
    return text or "tool"


def _registered_tool_name(server_id: str, raw_tool_name: str, used: set[str]) -> str:
    prefix = f"mcp__{server_id}__"
    budget = max(1, MAX_TOOL_NAME - len(prefix))
    clean = _sanitize_tool_component(raw_tool_name)
    candidate = prefix + clean[:budget]
    if candidate not in used and len(candidate) <= MAX_TOOL_NAME:
        return candidate
    digest = hashlib.sha1(f"{server_id}:{raw_tool_name}".encode("utf-8")).hexdigest()[:6]
    suffix = "_" + digest
    if budget > len(suffix):
        candidate = prefix + clean[: budget - len(suffix)].rstrip("_") + suffix
    else:
        candidate = prefix + digest[:budget]
    counter = 1
    while candidate in used or len(candidate) > MAX_TOOL_NAME:
        suffix = f"_{digest[:4]}{counter}"
        room = budget - len(suffix)
        candidate = prefix + (clean[:room].rstrip("_") if room > 0 else "") + suffix
        counter += 1
    return candidate


# ---------------------------------------------------------------- manager
class McpManager:
    def __init__(self, data_dir: Any = None, workspace: str | Path = ".", tools: Any = None, *,
                 registry: Any = None, config_store: McpConfigStore | None = None,
                 client_factory: Callable[[dict[str, Any]], McpClient] | None = None,
                 connect_timeout: float = DEFAULT_CONNECT_TIMEOUT) -> None:
        if hasattr(data_dir, "data_dir") and tools is None and registry is None and config_store is None:
            container = data_dir
            data_dir = getattr(container, "data_dir", None)
            workspace = getattr(container, "workspace", workspace)
            tools = getattr(container, "tools", None)
        self.tools = tools if tools is not None else registry
        if self.tools is None:
            raise TypeError("McpManager requires a ToolRegistry")
        self.data_dir = Path(data_dir or ".")
        self.workspace = str(workspace or ".")
        self.store = config_store or McpConfigStore(self.data_dir / MCP_CONFIG_FILENAME)
        if client_factory is None:
            self._client_factory = lambda cfg: McpClient(cfg, workspace=self.workspace)
        elif isinstance(client_factory, type) and issubclass(client_factory, McpClient):
            self._client_factory = lambda cfg, factory=client_factory: factory(cfg, workspace=self.workspace)
        else:
            self._client_factory = client_factory
        self.connect_timeout = float(connect_timeout)
        self._clients: dict[str, McpClient] = {}
        self._raw_tools: dict[str, list[dict[str, Any]]] = {}
        self._registered_names: dict[str, list[str]] = {}
        self._errors: dict[str, str] = {}

    # -- redaction
    def _sanitize_for(self, server_id: str, text: Any) -> str:
        cfg = self.store.get(server_id) or {}
        return _sanitize_with_secrets(text, _cfg_secrets(cfg))

    # -- public status
    def status(self, server_id: str) -> dict[str, Any] | None:
        cfg = self.store.get(server_id)
        if cfg is None:
            return None
        client = self._clients.get(server_id)
        connected = _client_is_alive(client)
        tools_names = sorted(
            str(t.get("name")) for t in self._raw_tools.get(server_id, [])
            if isinstance(t, dict) and isinstance(t.get("name"), str)
        )
        last_error = self._errors.get(server_id, "")
        if not last_error and client is not None and client.last_error:
            last_error = client.sanitize(client.last_error)
        public = _public_server(cfg)
        public.update({
            "connected": connected,
            "tools_count": len(tools_names),
            "tools": tools_names,
            "last_error": self._sanitize_for(server_id, last_error) if last_error else "",
        })
        return public

    def list_servers(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for cfg in self.store.all():
            status = self.status(cfg["id"])
            if status is not None:
                out.append(status)
        return out

    def get_server(self, server_id: str) -> dict[str, Any] | None:
        return self.status(server_id)

    # -- registry bookkeeping
    def _unregister_server(self, server_id: str) -> None:
        for name in self._registered_names.pop(server_id, []):
            try:
                current = self.tools._tools.get(name) if hasattr(self.tools, "_tools") else None
                if current is None:
                    continue
                if getattr(current, "server_id", None) == server_id:
                    self.tools.unregister(name)
            except Exception:
                pass
        self._raw_tools.pop(server_id, None)

    async def _disconnect(self, server_id: str) -> None:
        client = self._clients.pop(server_id, None)
        self._unregister_server(server_id)
        if client is not None:
            try:
                await client.close()
            except Exception:
                pass

    def _register_tools(self, server_id: str, cfg: dict[str, Any], client: McpClient,
                        raw_tools: list[dict[str, Any]]) -> None:
        self._unregister_server(server_id)
        used = set(self.tools.names())
        registered: list[str] = []
        clean_tools: list[dict[str, Any]] = []
        for item in raw_tools:
            raw_name = str(item.get("name") or "").strip()
            if not raw_name:
                continue
            reg_name = _registered_tool_name(server_id, raw_name, used)
            used.add(reg_name)
            desc = str(item.get("description") or "").strip()
            annotations = item.get("annotations") if isinstance(item.get("annotations"), dict) else {}
            read_only = annotations.get("readOnlyHint") is True
            schema = item.get("inputSchema")
            params = copy.deepcopy(schema) if isinstance(schema, dict) else copy.deepcopy(EMPTY_SCHEMA)
            tool = McpTool(
                client, server_id=server_id, server_name=str(cfg.get("name") or server_id),
                tool_name=raw_name, registered_name=reg_name, description=desc,
                parameters=params, read_only=read_only, timeout=float(cfg.get("timeout", DEFAULT_TIMEOUT)),
            )
            self.tools.register(tool)
            registered.append(reg_name)
            clean_tools.append({
                "name": raw_name, "description": desc, "registered_name": reg_name,
                "read_only": read_only, "parameters": params,
            })
        self._registered_names[server_id] = registered
        self._raw_tools[server_id] = clean_tools

    async def _connect_server(self, cfg: dict[str, Any]) -> bool:
        server_id = cfg["id"]
        await self._disconnect(server_id)
        self._errors.pop(server_id, None)
        client: McpClient | None = None
        try:
            client = self._client_factory(copy.deepcopy(cfg))

            async def _open() -> list[dict[str, Any]]:
                await client.connect(connect_timeout=self.connect_timeout)
                return await client.list_tools()

            raw_tools = await asyncio.wait_for(_open(), timeout=self.connect_timeout)
            if not isinstance(raw_tools, list):
                raise McpProtocolError("invalid tools/list response from MCP server")
            self._clients[server_id] = client
            self._register_tools(server_id, cfg, client, raw_tools)
            return True
        except Exception as exc:
            message = getattr(exc, "message", None) if isinstance(exc, McpError) else None
            if not message:
                if isinstance(exc, asyncio.TimeoutError):
                    message = f"MCP server '{server_id}' connection timed out after {self.connect_timeout:g}s"
                else:
                    message = f"{type(exc).__name__}: {exc}"
            safe = self._sanitize_for(server_id, message)
            if client is not None:
                with suppress(Exception):
                    await client.close()
                tail = getattr(client, "stderr_tail", "")
                if tail and tail not in safe:
                    safe = self._sanitize_for(server_id, f"{safe}: {tail}")
            self._errors[server_id] = safe
            self._clients.pop(server_id, None)
            self._unregister_server(server_id)
            return False

    async def _connect_enabled(self) -> None:
        cfgs = [c for c in self.store.all() if c.get("enabled", True)]
        if not cfgs:
            return
        await asyncio.gather(*[self._connect_server(c) for c in cfgs], return_exceptions=True)

    # -- lifecycle
    async def start_all(self) -> list[dict[str, Any]]:
        try:
            self.store.load()
        except Exception:
            pass
        enabled_ids = {c["id"] for c in self.store.all() if c.get("enabled", True)}
        for server_id in list(self._clients.keys()):
            if server_id not in enabled_ids:
                await self._disconnect(server_id)
                self._errors.pop(server_id, None)
        for server_id in list(self._registered_names.keys()):
            if server_id not in enabled_ids:
                self._unregister_server(server_id)
        await self._connect_enabled()
        return self.list_servers()

    async def close(self) -> None:
        clients = list(self._clients.items())
        self._clients.clear()
        for server_id in list(self._registered_names.keys()):
            self._unregister_server(server_id)
        for _, client in clients:
            with suppress(Exception):
                await client.close()
        self._errors.clear()

    async def reload(self) -> list[dict[str, Any]]:
        clients = list(self._clients.items())
        self._clients.clear()
        for server_id in list(self._registered_names.keys()):
            self._unregister_server(server_id)
        self._registered_names.clear()
        self._raw_tools.clear()
        for _, client in clients:
            with suppress(Exception):
                await client.close()
        self._errors.clear()
        self.store.load()
        await self._connect_enabled()
        return self.list_servers()

    # -- config operations
    async def save_server(self, server_id: str, data: dict[str, Any] | None = None, **fields: Any) -> dict[str, Any]:
        patch = dict(data or {})
        patch.update(fields)
        if "env" in patch and patch.get("env") is None:
            patch.pop("env", None)
        if "headers" in patch and patch.get("headers") is None:
            patch.pop("headers", None)
        # Validate/persist first so an invalid update never disrupts an existing connection.
        cfg = self.store.upsert(server_id, patch)
        if server_id in self._clients or server_id in self._registered_names:
            await self._disconnect(server_id)
        self._errors.pop(server_id, None)
        if cfg.get("enabled", True):
            await self._connect_server(cfg)
        else:
            await self._disconnect(server_id)
        return self.status(server_id) or _public_server(cfg)

    async def delete_server(self, server_id: str) -> bool:
        await self._disconnect(server_id)
        self._errors.pop(server_id, None)
        return self.store.delete(server_id)

    async def set_enabled(self, server_id: str, enabled: bool) -> dict[str, Any]:
        cfg = self.store.set_enabled(server_id, enabled)
        if enabled:
            await self._connect_server(cfg)
        else:
            await self._disconnect(server_id)
            self._errors.pop(server_id, None)
        return self.status(server_id) or _public_server(cfg)

    async def test_server(self, server_id: str) -> dict[str, Any]:
        cfg = self.store.get(server_id)
        if cfg is None:
            raise McpNotFound(f"MCP server '{server_id}' not found")
        client: McpClient | None = None
        try:
            client = self._client_factory(copy.deepcopy(cfg))

            async def _test_open() -> list[dict[str, Any]]:
                await client.connect(connect_timeout=self.connect_timeout)
                return await client.list_tools()

            raw_tools = await asyncio.wait_for(_test_open(), timeout=self.connect_timeout)
            names = sorted(
                str(t.get("name")) for t in raw_tools
                if isinstance(t, dict) and isinstance(t.get("name"), str) and t.get("name")
            )
            if server_id not in self._clients:
                self._errors.pop(server_id, None)
            return {"ok": True, "tools": names, "error": None}
        except Exception as exc:
            message = getattr(exc, "message", None) if isinstance(exc, McpError) else None
            if not message:
                if isinstance(exc, asyncio.TimeoutError):
                    message = f"MCP server '{server_id}' test timed out after {self.connect_timeout:g}s"
                else:
                    message = f"{type(exc).__name__}: {exc}"
            safe = self._sanitize_for(server_id, message)
            if client is not None:
                tail = getattr(client, "stderr_tail", "")
                if tail and tail not in safe:
                    safe = self._sanitize_for(server_id, f"{safe}: {tail}")
            self._errors[server_id] = safe
            return {"ok": False, "tools": [], "error": safe}
        finally:
            if client is not None:
                with suppress(Exception):
                    await client.close()


__all__ = [
    "PROTOCOL_VERSION", "CLIENT_NAME", "CLIENT_VERSION", "MAX_SERVERS", "MAX_TOOL_NAME",
    "MAX_RESPONSE_LINE_BYTES", "MCP_CONFIG_FILENAME",
    "McpError", "McpConfigError", "McpLimitError", "McpNotFound",
    "McpTimeoutError", "McpProtocolError", "McpRpcError",
    "McpConfigStore", "McpClient", "McpTool", "McpManager", "_public_server",
    "TRANSPORTS", "MAX_HEADERS",
]
