"""Capture the Evidence UI screenshots from a real run in a throwaway server.

Privacy: the script never touches the user's KAI data directory or providers. It
starts the real KAI gateway in-process on a temporary ``KAI_DATA_DIR`` and
workspace with a scripted demo model (no network, no API keys), runs two real
``python_runner`` calls (a failing check followed by a passing unittest run),
expands the real evidence list and saves ``13-evidence-ar.png`` and
``13-evidence-en.png``.

Usage::

    python scripts/capture_evidence_screenshots.py [--out docs/screenshots]
"""
from __future__ import annotations

import argparse
import asyncio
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

FAILING_CHECK = '''print("check failed: expected 4, got 3")
raise SystemExit(1)'''

PASSING_UNITTEST = '''import io
import unittest

class DemoCheck(unittest.TestCase):
    def test_addition(self):
        self.assertEqual(2 + 2, 4)

buf = io.StringIO()
result = unittest.TextTestRunner(stream=buf, verbosity=0).run(
    unittest.defaultTestLoader.loadTestsFromTestCase(DemoCheck)
)
for line in buf.getvalue().splitlines():
    stripped = line.strip()
    if stripped.startswith("Ran ") or stripped in ("OK",) or stripped.startswith("FAILED"):
        print(stripped)
raise SystemExit(0 if result.wasSuccessful() else 1)'''

PROMPTS = {
    "ar": "تحقق من الإصلاح: شغّل الاختبارات",
    "en": "Verify the fix: run the tests",
}

FINAL_TEXT = {
    "ar": "شغّلت الأداة مرتين: فشل الفحص الأول ثم نجح اختبار unittest التالي. النتيجة مُتحقَّقة من مخرجات الأدوات.",
    "en": "I ran the tool twice: the first check failed, then the unittest run passed. The result is verified by the tool output.",
}


class DemoEvidenceProvider:
    """Scripted demo model: two real python_runner calls, then a final answer."""

    name = PROVIDER_ID

    async def stream(
        self,
        messages: list[Any],
        *,
        model: str,
        tools: list[dict[str, Any]] | None = None,
        system: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 2048,
        cancel_event: Any | None = None,
    ) -> AsyncIterator[Any]:
        from kai_core.types import ModelResponse, ResponseDone, TextDelta, ToolCall, Usage

        last = messages[-1]
        last_user = next((m for m in reversed(messages) if m.role == "user"), None)
        is_arabic = bool(last_user and any("\u0600" <= ch <= "\u06ff" for ch in (last_user.content or "")))
        lang = "ar" if is_arabic else "en"
        text = ""
        tool_calls: list[ToolCall] = []
        if last.role == "user":
            tool_calls = [ToolCall(
                id="demo-check-1",
                name="python_runner",
                arguments={"code": FAILING_CHECK, "timeout": 20},
            )]
        elif last.role == "tool":
            if last.tool_call_id == "demo-check-1":
                tool_calls = [ToolCall(
                    id="demo-check-2",
                    name="python_runner",
                    arguments={"code": PASSING_UNITTEST, "timeout": 20},
                )]
            else:
                text = FINAL_TEXT[lang]
        else:
            text = FINAL_TEXT[lang]
        for i in range(0, len(text), 4):
            yield TextDelta(text=text[i:i + 4])
            await asyncio.sleep(0.01)
        yield ResponseDone(message=ModelResponse(content=text, tool_calls=tool_calls, usage=Usage(12, 6, 18)))

    async def list_models(self) -> list[Any]:
        from kai_core.types import ModelInfo

        return [ModelInfo(provider=PROVIDER_ID, id=MODEL_ID, label="Scripted demo model", local=True)]

    async def test_connection(self) -> dict[str, Any]:
        return {"ok": True, "message": "Scripted demo provider ready", "latency_ms": 1}


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def capture_language(browser: Any, out: Path, lang: str) -> None:
    import uvicorn

    from kai_api.container import AppContainer
    from kai_gateway import create_app

    if not (WEB_DIST / "index.html").exists():
        raise RuntimeError("apps/web/dist is missing: run `cd apps/web && npm run build` first")
    with tempfile.TemporaryDirectory(prefix="kai-evidence-demo-", ignore_cleanup_errors=True) as tmp:
        workspace = Path(tmp) / "workspace"
        workspace.mkdir()
        container = AppContainer(Path(tmp) / "data", workspace, start_scheduler=False)
        server = None
        thread = None
        try:
            container.router.register(PROVIDER_ID, DemoEvidenceProvider())
            container.set_active_model(PROVIDER_ID, MODEL_ID)
            container.update_settings({
                "language": lang,
                "theme": "dark",
                # Demo-only: execute approvals are auto-approved so the scripted
                # run can show real tool results without user interaction.
                "auto_approve": ["execute"],
            })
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
            try:
                page.goto(base, wait_until="networkidle", timeout=45000)
                page.wait_for_selector(".sidebar", timeout=15000)
                page.fill("textarea", PROMPTS[lang])
                page.press("textarea", "Enter")
                page.wait_for_selector(".evidence-toggle", timeout=30000)
                page.wait_for_selector(".evidence-badge.evidence-verified", timeout=10000)
                page.locator(".evidence-toggle").click()
                page.wait_for_selector(".evidence-panel .evidence-item", timeout=5000)
                count = page.locator(".evidence-panel .evidence-item").count()
                if count != 2:
                    raise RuntimeError(f"expected 2 evidence entries, got {count}")
                page.wait_for_timeout(800)
                block = page.locator(".evidence-block")
                block.scroll_into_view_if_needed()
                page.wait_for_timeout(300)
                page.screenshot(path=str(out / f"13-evidence-{lang}.png"))
            finally:
                context.close()
        finally:
            if server is not None:
                server.should_exit = True
            if thread is not None:
                thread.join(timeout=10)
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
    expected = ("13-evidence-ar.png", "13-evidence-en.png")
    missing = [name for name in expected if not (out / name).is_file()]
    if missing:
        print("missing screenshots:", ", ".join(missing))
        return 1
    print("evidence screenshots written to", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
