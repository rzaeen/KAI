"""Web search tool (DuckDuckGo HTML endpoint, no API key)."""
from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from kai_core.tools import Tool, ToolContext
from kai_core.types import ToolResult

RESULT_RE = re.compile(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.DOTALL)
SNIPPET_RE = re.compile(r'class="result__snippet"[^>]*>(.*?)</(?:a|div)>', re.DOTALL)
TAG_RE = re.compile(r"<[^>]+>")


def _clean(s: str) -> str:
    return html.unescape(TAG_RE.sub("", s)).strip()


def _real_url(href: str) -> str:
    if href.startswith("//"):
        href = "https:" + href
    if "uddg=" in href:
        try:
            q = parse_qs(urlparse(href).query)
            if q.get("uddg"):
                return unquote(q["uddg"][0])
        except Exception:
            pass
    return href


def parse_ddg_html(text: str, limit: int = 5) -> list[dict[str, str]]:
    links = RESULT_RE.findall(text)
    snippets = SNIPPET_RE.findall(text)
    out = []
    for i, (href, title) in enumerate(links[:limit]):
        out.append({
            "title": _clean(title),
            "url": _real_url(html.unescape(href)),
            "snippet": _clean(snippets[i]) if i < len(snippets) else "",
        })
    return out


class WebSearchTool(Tool):
    name = "web_search"
    description = "Search the web and return titles, URLs and snippets. Fails cleanly when offline."
    permission = "read"
    timeout = 20.0
    parameters = {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "max_results": {"type": "integer", "default": 5, "minimum": 1, "maximum": 10},
        },
        "required": ["query"],
        "additionalProperties": False,
    }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        query = str(args.get("query") or "").strip()
        if not query:
            return ToolResult(ok=False, error="query is required")
        limit = max(1, min(int(args.get("max_results") or 5), 10))
        try:
            async with httpx.AsyncClient(timeout=12.0, follow_redirects=True,
                                         headers={"User-Agent": "Mozilla/5.0 (KAI agent; +https://github.com/kai-framework/kai)"}) as client:
                resp = await client.post("https://html.duckduckgo.com/html/", data={"q": query})
            if resp.status_code >= 400:
                return ToolResult(ok=False, error=f"search provider error {resp.status_code}")
            results = parse_ddg_html(resp.text, limit)
            if not results:
                return ToolResult(ok=True, output="No results found.")
            lines = [f"{i+1}. {r['title']}\n   {r['url']}\n   {r['snippet']}" for i, r in enumerate(results)]
            return ToolResult(ok=True, output="\n\n".join(lines), metadata={"count": len(results)})
        except httpx.HTTPError as e:
            return ToolResult(ok=False, error=f"network unavailable: {type(e).__name__}")
