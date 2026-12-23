"""HTTP client tool for calling APIs (http/https only, approval-gated)."""
from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import httpx

from kai_core.tools import Tool, ToolContext
from kai_core.types import ToolResult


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

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        url = str(args.get("url") or "").strip()
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return ToolResult(ok=False, error="only http(s) URLs are allowed")
        method = str(args.get("method") or "GET").upper()
        timeout = max(1.0, min(float(args.get("timeout") or 15), 30.0))
        headers = {str(k): str(v) for k, v in (args.get("headers") or {}).items()}
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                if args.get("json") is not None:
                    resp = await client.request(method, url, headers=headers, json=args["json"])
                elif args.get("body") is not None:
                    resp = await client.request(method, url, headers=headers, content=str(args["body"]).encode("utf-8"))
                else:
                    resp = await client.request(method, url, headers=headers)
            body = resp.text[:15000]
            if len(resp.text) > 15000:
                body += "\n...[truncated]"
            return ToolResult(ok=resp.status_code < 400, output=f"HTTP {resp.status_code}\n{body}",
                              error="" if resp.status_code < 400 else f"HTTP {resp.status_code}",
                              metadata={"status": resp.status_code})
        except httpx.HTTPError as e:
            return ToolResult(ok=False, error=f"request failed: {type(e).__name__}: {e}")
