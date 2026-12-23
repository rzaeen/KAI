"""E2E fixtures: launch the real KAI gateway in-process with a deterministic model."""
from __future__ import annotations

import asyncio
import socket
import threading
import time
from pathlib import Path
from typing import Any, AsyncIterator

import pytest

from kai_core.types import Message, ModelInfo, ModelResponse, ResponseDone, StreamEvent, TextDelta, ToolCall, Usage

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIST = REPO_ROOT / "apps" / "web" / "dist"


class DynamicProvider:
    """Model stand-in driven by the last user message and tool results."""

    name = "e2e"

    async def stream(self, messages: list[Message], *, model: str, tools: list[dict[str, Any]] | None = None,
                     system: str | None = None, temperature: float = 0.7, max_tokens: int = 2048,
                     cancel_event: Any | None = None) -> AsyncIterator[StreamEvent]:
        last = messages[-1]
        last_user = next((m for m in reversed(messages) if m.role == "user"), None)
        text = ""
        tool_calls: list[ToolCall] = []
        if last.role == "tool":
            if last.tool_call_id == "t-write":
                if last.content.startswith("ERROR"):
                    text = "تم رفض العملية ولم يُكتب الملف."
                else:
                    text = "كتبت الملف بعد الموافقة."
            elif last.tool_call_id == "t-read":
                text = "محتوى الملف: مرحبا من كاي"
            else:
                text = "انتهى تنفيذ الأداة."
        elif last.role == "user":
            body = last.content or ""
            if "اقرأ" in body:
                tool_calls = [ToolCall(id="t-read", name="file_manager", arguments={"action": "read", "path": "note.txt"})]
            elif "اكتب" in body:
                name = "rejected.txt" if "rejected" in body else "e2e.txt"
                tool_calls = [ToolCall(id="t-write", name="file_manager", arguments={"action": "write", "path": name, "content": "تمت الكتابة"})]
            else:
                text = "أهلاً بك في كاي!"
        else:
            text = "أهلاً بك في كاي!"
        for i in range(0, len(text), 3):
            yield TextDelta(text=text[i:i + 3])
            await asyncio.sleep(0.01)
        yield ResponseDone(message=ModelResponse(content=text, tool_calls=tool_calls, usage=Usage(12, 6, 18)))

    async def list_models(self) -> list[ModelInfo]:
        return [ModelInfo(provider="e2e", id="e2e-model", label="E2E model", local=True)]

    async def test_connection(self) -> dict[str, Any]:
        return {"ok": True, "message": "E2E provider ready", "latency_ms": 1}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="session")
def e2e_server(tmp_path_factory):
    pytest.importorskip("playwright.sync_api")
    if not (WEB_DIST / "index.html").exists():
        pytest.skip("web UI is not built: run `cd apps/web && npm run build` first")
    import uvicorn
    from kai_api.container import AppContainer
    from kai_gateway import create_app

    tmp = tmp_path_factory.mktemp("e2e")
    workspace = tmp / "workspace"
    workspace.mkdir()
    (workspace / "note.txt").write_text("مرحبا من كاي", encoding="utf-8")
    container = AppContainer(tmp / "data", workspace, start_scheduler=False)
    container.router.register("e2e", DynamicProvider())
    container.router.set_active("e2e", "e2e-model")
    container.settings["active_provider"] = "e2e"
    container.settings["active_model"] = "e2e-model"
    app = create_app(container, web_dist=WEB_DIST)
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started, "gateway did not start"
    yield {"url": f"http://127.0.0.1:{port}", "workspace": workspace, "container": container}
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture()
def page(e2e_server):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ar")
        pg = context.new_page()
        pg.goto(e2e_server["url"], wait_until="networkidle")
        pg.wait_for_selector(".sidebar")
        yield pg
        context.close()
        browser.close()


def pytest_collection_modifyitems(config, items):  # noqa: ARG001
    """Skip e2e tests cleanly when playwright is not installed."""
    try:
        import playwright.sync_api  # noqa: F401
    except Exception:
        for item in items:
            if "e2e" in item.keywords:
                item.add_marker(pytest.mark.skip(reason="playwright is not installed (pip install playwright && playwright install chromium)"))
