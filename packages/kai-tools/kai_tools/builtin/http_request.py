"""HTTP client tool with SSRF protection (http/https only, approval-gated).

By default every request target is resolved with ``socket.getaddrinfo`` and all
resolved addresses must be public. Loopback, RFC1918 private, link-local,
unspecified, multicast, reserved and IPv4-mapped IPv6 addresses are refused,
as are localhost/*.localhost/*.local/*.internal hostnames. Redirects are handled
manually (max 5) and every redirect target is re-validated before the next
request. ``http_allow_private=True`` opts in explicitly to private/local
addresses while keeping the http(s)-only rule and redirect limit.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from kai_core.tools import Tool, ToolContext
from kai_core.types import ToolResult

BLOCKED_PRIVATE_ERROR = "blocked non-public address"
SCHEME_ERROR = "only http(s) URLs are allowed"
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
MAX_REDIRECTS = 5
MAX_RESPONSE_CHARS = 15000


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        # All IPv4-mapped IPv6 addresses are refused to avoid IPv4 checks bypass.
        if ip.ipv4_mapped is not None:
            return True
        if ip.is_site_local:
            return True
    return bool(
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_unspecified
        or ip.is_multicast
        or ip.is_reserved
        or not ip.is_global
    )


def _host_is_local_name(host: str) -> bool:
    name = host.strip().lower().rstrip(".")
    if not name:
        return True
    if name in ("localhost", "local", "internal"):
        return True
    return name.endswith(".localhost") or name.endswith(".local") or name.endswith(".internal")


class HttpRequestTool(Tool):
    name = "http_request"
    description = "Send an HTTP request (GET/POST/PUT/DELETE) to an http(s) URL and return the response body."
    permission = "execute"
    timeout = 35.0
    parameters = {
        "type": "object",
        "properties": {
            "method": {"type": "string", "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"], "default": "GET"},
            "url": {"type": "string"},
            "headers": {"type": "object", "additionalProperties": {"type": "string"}},
            "body": {"type": "string"},
            "json": {"type": "object"},
            "timeout": {"type": "number", "default": 15},
        },
        "required": ["url"],
        "additionalProperties": False,
    }

    def __init__(self, *, allow_private: bool = False, http_allow_private: bool | None = None,
                 client: httpx.AsyncClient | None = None,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._allow_private = bool(allow_private if http_allow_private is None else http_allow_private)
        self._client = client
        self._transport = transport

    @property
    def allow_private(self) -> bool:
        return self._allow_private

    @allow_private.setter
    def allow_private(self, value: Any) -> None:
        self._allow_private = bool(value)

    @property
    def http_allow_private(self) -> bool:
        return self._allow_private

    @http_allow_private.setter
    def http_allow_private(self, value: Any) -> None:
        self._allow_private = bool(value)

    async def _validate_url(self, url: str) -> tuple[bool, str]:
        if not isinstance(url, str) or not url.strip():
            return False, "url is required"
        url = url.strip()
        if any(ch in url for ch in ("\r", "\n", "\x00")):
            return False, "invalid URL"
        try:
            parsed = urlparse(url)
        except Exception:
            return False, "invalid URL"
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            return False, SCHEME_ERROR
        host = (parsed.hostname or "").strip().lower()
        if not host:
            return False, "invalid URL"
        try:
            port = parsed.port
        except ValueError:
            return False, "invalid URL"
        if port is not None and not (1 <= port <= 65535):
            return False, "invalid URL"
        if self._allow_private:
            return True, ""
        if "%" in host:
            return False, BLOCKED_PRIVATE_ERROR
        bare_host = host.rstrip(".")
        if _host_is_local_name(bare_host):
            return False, BLOCKED_PRIVATE_ERROR
        # IP literals are checked directly (and never rely on DNS re-parsing).
        try:
            literal = ipaddress.ip_address(bare_host)
        except ValueError:
            literal = None
        if literal is not None:
            if _is_blocked_ip(literal):
                return False, BLOCKED_PRIVATE_ERROR
            return True, ""
        resolve_port = port if port is not None else (443 if parsed.scheme.lower() == "https" else 80)
        try:
            infos = await asyncio.to_thread(socket.getaddrinfo, bare_host, resolve_port)
        except Exception:
            return False, "could not resolve host"
        if not infos:
            return False, "could not resolve host"
        for info in infos:
            try:
                sockaddr = info[4]
                raw = str(sockaddr[0]).split("%", 1)[0]
                address = ipaddress.ip_address(raw)
            except Exception:
                return False, BLOCKED_PRIVATE_ERROR
            if _is_blocked_ip(address):
                return False, BLOCKED_PRIVATE_ERROR
        return True, ""

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:  # noqa: ARG002
        raw_url = args.get("url")
        url = str(raw_url or "").strip()
        ok, error = await self._validate_url(url)
        if not ok:
            return ToolResult(ok=False, error=error)
        method = str(args.get("method") or "GET").upper()
        try:
            timeout_value = float(args.get("timeout") if args.get("timeout") is not None else 15)
        except (TypeError, ValueError):
            timeout_value = 15.0
        timeout = max(1.0, min(timeout_value, 30.0))
        headers = {str(k): str(v) for k, v in (args.get("headers") or {}).items()}
        body_arg = args.get("body")
        json_arg = args.get("json")
        current_url = url
        redirects = 0
        current_host = (urlparse(current_url).hostname or "").lower()

        client = self._client
        owns_client = client is None
        if owns_client:
            client = httpx.AsyncClient(
                timeout=timeout,
                follow_redirects=False,
                trust_env=False,
                transport=self._transport,
            )
        try:
            while True:
                try:
                    kwargs: dict[str, Any] = {"headers": headers}
                    if json_arg is not None:
                        kwargs["json"] = json_arg
                    elif body_arg is not None:
                        kwargs["content"] = str(body_arg).encode("utf-8")
                    resp = await client.request(method, current_url, **kwargs)
                except httpx.HTTPError as e:
                    return ToolResult(ok=False, error=f"request failed: {type(e).__name__}: {e}")
                except Exception as e:
                    return ToolResult(ok=False, error=f"request failed: {type(e).__name__}")

                location = resp.headers.get("location") if resp.status_code in REDIRECT_STATUSES else None
                if resp.status_code in REDIRECT_STATUSES and location:
                    if redirects >= MAX_REDIRECTS:
                        return ToolResult(ok=False, error=f"too many redirects (max {MAX_REDIRECTS})")
                    redirects += 1
                    next_url = urljoin(current_url, str(location).strip())
                    next_ok, next_error = await self._validate_url(next_url)
                    if not next_ok:
                        return ToolResult(ok=False, error=next_error)
                    next_host = (urlparse(next_url).hostname or "").lower()
                    if next_host != current_host:
                        headers = {
                            k: v for k, v in headers.items()
                            if k.lower() not in ("authorization", "cookie", "proxy-authorization")
                        }
                    if resp.status_code == 303 or (
                        resp.status_code in (301, 302) and method not in ("GET", "HEAD")
                    ):
                        method = "GET"
                        body_arg = None
                        json_arg = None
                    current_url = next_url
                    current_host = next_host
                    continue
                break
        finally:
            if owns_client and client is not None:
                try:
                    await client.aclose()
                except Exception:
                    pass

        body = resp.text[:MAX_RESPONSE_CHARS]
        if len(resp.text) > MAX_RESPONSE_CHARS:
            body += "\n...[truncated]"
        return ToolResult(
            ok=resp.status_code < 400,
            output=f"HTTP {resp.status_code}\n{body}",
            error="" if resp.status_code < 400 else f"HTTP {resp.status_code}",
            metadata={"status": resp.status_code, "redirects": redirects},
        )
