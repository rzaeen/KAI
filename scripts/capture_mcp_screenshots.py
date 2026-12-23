"""Capture the Tools panel MCP servers screenshots from a throwaway demo server.

Privacy: the script never touches the user's KAI data directory, providers,
keys, workspace or ``mcp.json``. It starts the real KAI gateway in-process on a
temporary ``KAI_DATA_DIR`` and workspace with an offline demo provider (no
network, no API keys, no MCP subprocess), then uses Playwright route
interception to return clearly fake ``/api/mcp/servers`` and ``/api/tools``
payloads only: one connected demo server with two fictional tools and one
fictional env key name (never a value), and one demo server in an error state
with a fictional error message. It opens the real Tools panel, expands the
connected server's tools and saves ``19-mcp-ar.png`` and ``19-mcp-en.png``.

Usage::

    python scripts/capture_mcp_screenshots.py [--out docs/screenshots]
"""
from __future__ import annotations

import argparse
import json
import socket
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, AsyncIterator

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "docs" / "screenshots"
WEB_DIST = ROOT / "apps" / "web" / "dist"

PROVIDER_ID = "demo"
MODEL_ID = "scripted-demo"


class DemoMcpProvider:
    """Offline placeholder provider so the UI never shows real models."""

    name = PROVIDER_ID

    async def stream(self, messages: list[Any], **kwargs: Any) -> AsyncIterator[Any]:
        from kai_core.types import ModelResponse, ResponseDone, Usage

        yield ResponseDone(message=ModelResponse(content="Demo provider", usage=Usage(2, 2, 4)))

    async def list_models(self) -> list[Any]:
        from kai_core.types import ModelInfo

        return [ModelInfo(provider=PROVIDER_ID, id=MODEL_ID, label="Scripted demo model", local=True)]

    async def test_connection(self) -> dict[str, Any]:
        return {"ok": True, "message": "Scripted demo provider ready", "latency_ms": 1}


def demo_servers(language: str) -> list[dict[str, Any]]:
    """Clearly fake MCP server statuses; env values are never present."""
    if language == "ar":
        return [
            {
                "id": "demo-docs",
                "name": "خادم التوثيق التجريبي",
                "command": "demo-mcp",
                "args": ["--profile", "demo"],
                "enabled": True,
                "connected": True,
                "tools_count": 2,
                "tools": ["read_demo_note", "publish_demo_report"],
                "env_keys": ["DEMO_API_KEY"],
                "last_error": "",
                "timeout": 30,
            },
            {
                "id": "demo-broken",
                "name": "خادم تجريبي معطوب",
                "command": "demo-missing-mcp",
                "args": [],
                "enabled": True,
                "connected": False,
                "tools_count": 0,
                "tools": [],
                "env_keys": ["DEMO_TOKEN"],
                "last_error": "عرض تجريبي: خرج الخادم بالرمز 2 (خطأ وهمي)",
                "timeout": 10,
            },
        ]
    return [
        {
            "id": "demo-docs",
            "name": "Demo docs server",
            "command": "demo-mcp",
            "args": ["--profile", "demo"],
            "enabled": True,
            "connected": True,
            "tools_count": 2,
            "tools": ["read_demo_note", "publish_demo_report"],
            "env_keys": ["DEMO_API_KEY"],
            "last_error": "",
            "timeout": 30,
        },
        {
            "id": "demo-broken",
            "name": "Demo broken server",
            "command": "demo-missing-mcp",
            "args": [],
            "enabled": True,
            "connected": False,
            "tools_count": 0,
            "tools": [],
            "env_keys": ["DEMO_TOKEN"],
            "last_error": "Demo: server exited with code 2 (fictional error)",
            "timeout": 10,
        },
    ]


def demo_tools(language: str) -> list[dict[str, Any]]:
    """Clearly fake tool registry entries shown under the MCP section."""
    if language == "ar":
        return [
            {
                "name": "read_file",
                "description": "أداة عرض تجريبية لقراءة ملف من مساحة العمل.",
                "permission": "read", "timeout": 30,
                "parameters": {"type": "object", "properties": {"path": {"type": "string"}}},
            },
            {
                "name": "mcp__demo-docs__read_demo_note",
                "description": "[MCP خادم التوثيق التجريبي] قراءة ملاحظة تجريبية (readOnlyHint).",
                "permission": "read", "timeout": 30,
                "parameters": {"type": "object", "properties": {"note": {"type": "string"}}},
            },
            {
                "name": "mcp__demo-docs__publish_demo_report",
                "description": "[MCP خادم التوثيق التجريبي] نشر تقرير تجريبي (يتطلب موافقة تنفيذ).",
                "permission": "execute", "timeout": 30,
                "parameters": {"type": "object", "properties": {"report": {"type": "string"}}},
            },
        ]
    return [
        {
            "name": "read_file",
            "description": "Demo display tool for reading a file from the workspace.",
            "permission": "read", "timeout": 30,
            "parameters": {"type": "object", "properties": {"path": {"type": "string"}}},
        },
        {
            "name": "mcp__demo-docs__read_demo_note",
            "description": "[MCP Demo docs server] Read a demo note (readOnlyHint).",
            "permission": "read", "timeout": 30,
            "parameters": {"type": "object", "properties": {"note": {"type": "string"}}},
        },
        {
            "name": "mcp__demo-docs__publish_demo_report",
            "description": "[MCP Demo docs server] Publish a demo report (execute approval required).",
            "permission": "execute", "timeout": 30,
            "parameters": {"type": "object", "properties": {"report": {"type": "string"}}},
        },
    ]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def install_routes(page: Any, language: str) -> None:
    servers_payload = {"servers": demo_servers(language)}
    tools_payload = {"tools": demo_tools(language)}

    def handle_servers(route: Any) -> None:
        if route.request.method != "GET":
            route.continue_()
            return
        route.fulfill(status=200, content_type="application/json", body=json.dumps(servers_payload))

    def handle_tools(route: Any) -> None:
        if route.request.method != "GET":
            route.continue_()
            return
        route.fulfill(status=200, content_type="application/json", body=json.dumps(tools_payload))

    page.route("**/api/mcp/servers", handle_servers)
    page.route("**/api/tools", handle_tools)


def capture_language(browser: Any, out: Path, lang: str) -> None:
    import uvicorn

    from kai_api.container import AppContainer
    from kai_gateway import create_app

    if not (WEB_DIST / "index.html").exists():
        raise RuntimeError("apps/web/dist is missing: run `cd apps/web && npm run build` first")
    with tempfile.TemporaryDirectory(prefix="kai-mcp-demo-", ignore_cleanup_errors=True) as tmp:
        workspace = Path(tmp) / "workspace"
        workspace.mkdir()
        container = AppContainer(Path(tmp) / "data", workspace, start_scheduler=False)
        server = None
        thread = None
        try:
            container.router.register(PROVIDER_ID, DemoMcpProvider())
            container.set_active_model(PROVIDER_ID, MODEL_ID)
            container.update_settings({"language": lang, "theme": "dark"})
            app = create_app(container, web_dist=WEB_DIST)
            port = free_port()
            config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on")
            server = uvicorn.Server(config)
            thread = threading.Thread(target=server.run, daemon=True)
            thread.start()
            deadline = time.time() + 20
            while time.time() < deadline and not server.started:
                time.sleep(0.05)
            if not server.started:
                raise RuntimeError("demo gateway did not start")
            base = f"http://127.0.0.1:{port}"

            context = browser.new_context(
                viewport={"width": 1440, "height": 950},
                device_scale_factor=1,
                locale="ar" if lang == "ar" else "en-US",
                color_scheme="dark",
            )
            page = context.new_page()
            install_routes(page, lang)
            try:
                page.goto(base, wait_until="networkidle", timeout=45000)
                page.wait_for_selector(".sidebar", timeout=15000)
                nav_label = "الأدوات" if lang == "ar" else "Tools"
                page.locator(".sidebar button.nav-item", has_text=nav_label).first.click()
                page.wait_for_selector(".mcp-section", timeout=15000)
                page.wait_for_selector(".mcp-server-card", timeout=15000)
                cards = page.locator(".mcp-server-card").count()
                if cards != 2:
                    raise RuntimeError(f"expected 2 demo MCP servers, got {cards}")
                connected_name = "خادم التوثيق التجريبي" if lang == "ar" else "Demo docs server"
                card = page.locator(".mcp-server-card", has_text=connected_name).first
                toggle_label = "عرض الأدوات (2)" if lang == "ar" else "Show tools (2)"
                card.get_by_role("button", name=toggle_label, exact=True).click()
                page.wait_for_selector(".mcp-tools-list .mcp-tool-list li", timeout=10000)
                listed = page.locator(".mcp-tools-list .mcp-tool-list li").count()
                if listed != 2:
                    raise RuntimeError(f"expected 2 demo MCP tools, got {listed}")
                page.wait_for_timeout(600)
                page.screenshot(path=str(out / f"19-mcp-{lang}.png"))
            finally:
                context.close()
        finally:
            if server is not None:
                server.should_exit = True
            if thread is not None:
                thread.join(timeout=10)
            container.plans.close()
            container.bots.close()
            container.memory.close()
            container.scheduler_store.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for lang in ("ar", "en"):
                capture_language(browser, out, lang)
        finally:
            browser.close()
    expected = ("19-mcp-ar.png", "19-mcp-en.png")
    missing = [name for name in expected if not (out / name).is_file()]
    if missing:
        print("missing screenshots:", ", ".join(missing))
        return 1
    print("mcp screenshots written to", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
