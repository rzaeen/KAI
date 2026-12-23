"""Capture conversation export/import UI screenshots from a throwaway demo server.

Privacy: the script never touches the user's KAI data directory, providers or
keys. It starts the real KAI gateway in-process on a temporary ``KAI_DATA_DIR``
and workspace, registers a scripted demo provider (no network), seeds clearly
fake ``Demo`` / «عرض تجريبي» sessions and messages through the real store, then
captures two views per language with the real UI:

* ``16-chat-export-{ar,en}.png``: a demo chat with the Markdown/JSON export
  buttons and a real success message after downloading Markdown.
* ``17-history-import-{ar,en}.png``: Chat History with the Import conversation
  button after a real import of a fake ``kai.session.v1`` JSON file, showing the
  imported demo session and the real success toast.

Export lives in the chat view and import lives in Chat History, so two separate
screenshots are clearer than one. Everything rendered is temporary demo data.

Usage::

    python scripts/capture_export_screenshots.py [--out docs/screenshots]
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


class DemoExportProvider:
    """Offline placeholder provider so /api/models never shows real models."""

    name = PROVIDER_ID

    async def stream(self, messages: list[Any], **kwargs: Any) -> AsyncIterator[Any]:
        from kai_core.types import ModelResponse, ResponseDone, Usage

        yield ResponseDone(message=ModelResponse(content="Demo provider", usage=Usage(2, 2, 4)))

    async def list_models(self) -> list[Any]:
        from kai_core.types import ModelInfo

        return [ModelInfo(provider=PROVIDER_ID, id=MODEL_ID, label="Scripted demo model", local=True)]

    async def test_connection(self) -> dict[str, Any]:
        return {"ok": True, "message": "Scripted demo provider ready", "latency_ms": 1}


def demo_sessions(language: str) -> list[dict[str, Any]]:
    """Clearly fake sessions and messages for the export/import screenshots."""
    if language == "ar":
        return [
            {
                "title": "عرض تجريبي: ترتيب مهام الأسبوع",
                "messages": [
                    ("user", "عرض تجريبي: اقترح طريقة بسيطة لترتيب مهام الأسبوع."),
                    ("assistant", "عرض تجريبي: ابدأ بثلاث مهام مهمة، ثم خصّص وقتاً للمراجعة اليومية."),
                ],
            },
            {
                "title": "عرض تجريبي: مسودة إعلان",
                "messages": [
                    ("user", "عرض تجريبي: اكتب مسودة إعلان قصيرة لمتجر خيالي."),
                    ("assistant", "عرض تجريبي: مسودة إعلان لمتجر خيالي — افتح أبوابنا هذا الأسبوع واستمتع بعرض تجريبي."),
                ],
            },
            {
                "title": "عرض تجريبي: محادثة للاستيراد",
                "messages": [
                    ("user", "عرض تجريبي: هذه محادثة محفوظة لاختبار الاستيراد."),
                    ("assistant", "عرض تجريبي: تم استيراد هذه الرسائل إلى جلسة جديدة."),
                ],
            },
        ]
    return [
        {
            "title": "Demo chat: weekly task plan",
            "messages": [
                ("user", "Demo chat: suggest a simple way to plan my week."),
                ("assistant", "Demo chat: pick three important tasks, then leave time for a daily review."),
            ],
        },
        {
            "title": "Demo chat: announcement draft",
            "messages": [
                ("user", "Demo chat: draft a short announcement for a fictional shop."),
                ("assistant", "Demo chat: draft announcement for a fictional shop — doors open this week with a demo offer."),
            ],
        },
        {
            "title": "Demo chat: import me",
            "messages": [
                ("user", "Demo chat: this saved conversation tests the import flow."),
                ("assistant", "Demo chat: these messages were imported into a new session."),
            ],
        },
    ]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def seed_sessions(container: Any, language: str, tmp_root: Path) -> Path:
    from kai_core.types import Message

    sessions = demo_sessions(language)
    for item in sessions:
        created = container.bots.create_session(item["title"])
        sid = created["id"]
        for role, content in item["messages"]:
            container.memory.add_message(sid, Message(role=role, content=content))
    # Export the third demo session as the fake kai.session.v1 file the UI imports.
    all_sessions = container.bots.list_sessions()
    target = next(s for s in all_sessions if s["title"] == sessions[2]["title"])
    payload = container.memory.export_session(target["id"], "json")
    file_path = tmp_root / "demo-import.json"
    file_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return file_path


def capture_language(browser: Any, out: Path, lang: str) -> None:
    import uvicorn

    from kai_api.container import AppContainer
    from kai_gateway import create_app

    if not (WEB_DIST / "index.html").exists():
        raise RuntimeError("apps/web/dist is missing: run `cd apps/web && npm run build` first")
    with tempfile.TemporaryDirectory(prefix="kai-export-demo-", ignore_cleanup_errors=True) as tmp:
        workspace = Path(tmp) / "workspace"
        workspace.mkdir()
        container = AppContainer(Path(tmp) / "data", workspace, start_scheduler=False)
        server = None
        thread = None
        try:
            container.router.register(PROVIDER_ID, DemoExportProvider())
            container.set_active_model(PROVIDER_ID, MODEL_ID)
            container.update_settings({"language": lang, "theme": "dark"})
            import_path = seed_sessions(container, lang, Path(tmp))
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
                accept_downloads=True,
            )
            page = context.new_page()
            try:
                page.goto(base, wait_until="networkidle", timeout=45000)
                page.wait_for_selector(".sidebar", timeout=15000)
                first_title = demo_sessions(lang)[0]["title"]
                page.locator(".sidebar .session-item", has_text=first_title).first.click()
                page.wait_for_selector(".chat-export-bar", timeout=15000)
                page.locator(".chat-export-actions button").nth(1).wait_for(timeout=10000)
                # Click the real Markdown export; the browser download is harmless.
                export_label = "تصدير Markdown" if lang == "ar" else "Export Markdown"
                page.get_by_role("button", name=export_label, exact=True).click()
                page.wait_for_selector(".chat-export-feedback.ok", timeout=15000)
                page.wait_for_timeout(600)
                page.screenshot(path=str(out / f"16-chat-export-{lang}.png"))

                # Open Chat History and import the fake kai.session.v1 JSON file.
                nav_history = "سجل المحادثات" if lang == "ar" else "Chat History"
                page.locator(".sidebar button.nav-item", has_text=nav_history).first.click()
                page.wait_for_selector(".panel-title", timeout=10000)
                page.locator('input[type="file"][accept*=".json"]').set_input_files(str(import_path))
                # A successful import opens the new session; return to History to show it listed.
                page.wait_for_function(
                    "() => document.querySelector('.chat-export-bar') !== null",
                    timeout=15000,
                )
                page.locator(".sidebar button.nav-item", has_text=nav_history).first.click()
                page.wait_for_selector(".panel-title", timeout=10000)
                import_title = ("عرض تجريبي: محادثة للاستيراد" if lang == "ar"
                                else "Demo chat: import me")
                page.wait_for_selector(f".panel-scroll :text('{import_title}')", timeout=10000)
                # Close the success toast so it does not cover the Import conversation button.
                toast_close = page.locator(".toast-close")
                if toast_close.count() > 0:
                    toast_close.first.click()
                page.wait_for_timeout(500)
                page.get_by_role(
                    "button", name="استيراد محادثة" if lang == "ar" else "Import conversation", exact=True
                ).wait_for(timeout=10000)
                page.screenshot(path=str(out / f"17-history-import-{lang}.png"))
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
    expected = (
        "16-chat-export-ar.png", "16-chat-export-en.png",
        "17-history-import-ar.png", "17-history-import-en.png",
    )
    missing = [name for name in expected if not (out / name).is_file()]
    if missing:
        print("missing screenshots:", ", ".join(missing))
        return 1
    print("export/import screenshots written to", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
