"""Capture Memory v0.2 screenshots from a throwaway demo server.

Privacy: the script never touches the user's KAI data directory, providers or
keys. It starts the real KAI gateway in-process on a temporary ``KAI_DATA_DIR``
and workspace, registers a scripted demo provider (no network), seeds clearly
fake ``Demo`` memories and proposals through the real MemoryStore, sets a
temporary 100-token recall budget, then uses the real UI to capture:

* ``14-memory-review-{ar,en}.png``: the Review queue tab with fake proposals,
  scope badges, written proposal reasons and Admit/Refuse buttons.
* ``15-memory-recall-{ar,en}.png``: the Active tab's "Why wasn't it recalled?"
  preview with a fake query, one used memory and excluded memories with reasons.

All text starts with "Demo"/"عرض تجريبي" or "اقتراح تجريبي" and no real user
data, memory, token or model name is rendered.

Usage::

    python scripts/capture_memory_screenshots.py [--out docs/screenshots]
"""
from __future__ import annotations

import argparse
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
DEMO_BUDGET = 100
DEMO_WORKSPACE_OTHER = "/demo/other-workspace"


class DemoMemoryProvider:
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


def demo_data(language: str) -> dict[str, Any]:
    """Clearly fake memory rows and review proposals for one language."""
    if language == "ar":
        prefix = "عرض تجريبي للاسترجاع: "
        return {
            "query": "عرض تجريبي للاسترجاع",
            "active": [
                {
                    "content": prefix + "أفضّل إجابات مختصرة مع قوائم تحقق قصيرة.",
                    "kind": "preference", "tags": "تجريبي، تفضيل", "scope": "global",
                    "reason": "أضافها المستخدم يدوياً (بيانات تجريبية)",
                },
                {
                    "content": prefix + "خطوات الإصدار موثقة في docs/release.md.",
                    "kind": "fact", "tags": "تجريبي، مشروع", "scope": "project",
                    "project_path": DEMO_WORKSPACE_OTHER,
                    "reason": "ذكرى مشروع تجريبية من مساحة عمل أخرى",
                },
                {
                    "content": prefix + "مهمة الجلسة الحالية كتابة ملاحظات الإصدار.",
                    "kind": "fact", "tags": "تجريبي، جلسة", "scope": "session",
                    "session_id": "demo-session",
                    "reason": "سياق جلسة تجريبي",
                },
                {
                    "content": prefix + ("هذه ذكرى تجريبية طويلة جداً لاختبار ميزانية التوكنات. " * 5),
                    "kind": "fact", "tags": "تجريبي، طويلة", "scope": "global",
                    "reason": "ذكرى تجريبية طويلة لاختبار الميزانية",
                },
                {
                    "content": "ملاحظة تجريبية: الاسم الرمزي للمشروع هو Kestrel.",
                    "kind": "fact", "tags": "تجريبي", "scope": "global",
                    "reason": "ذكرى تجريبية لا تطابق الاستعلام",
                },
            ],
            "proposals": [
                {
                    "content": "اقتراح تجريبي: اعرض نتائج مراجعة الكود في قائمة تحقق قصيرة.",
                    "kind": "preference", "tags": "تجريبي، مراجعة", "scope": "project",
                    "project_path": DEMO_WORKSPACE_OTHER,
                    "reason": "اقتُرح في محادثة تجريبية بعد تكرار التفضيل.",
                },
                {
                    "content": "اقتراح تجريبي: مشروع العينة يستخدم Python 3.12 وNode.",
                    "kind": "fact", "tags": "تجريبي، تقنيات", "scope": "global",
                    "reason": "اقترحه الوكيل التجريبي من ملاحظات متكررة.",
                },
                {
                    "content": "اقتراح تجريبي: اسأل قبل إنشاء ملفات إضافية.",
                    "kind": "preference", "tags": "تجريبي", "scope": "session",
                    "session_id": "demo-session",
                    "reason": "تذكير تجريبي مقترح لهذه الجلسة.",
                },
            ],
        }
    prefix = "Demo recall: "
    return {
        "query": "Demo recall",
        "active": [
            {
                "content": prefix + "I prefer concise answers with short checklists.",
                "kind": "preference", "tags": "demo, tone", "scope": "global",
                "reason": "Added manually as demo data",
            },
            {
                "content": prefix + "release steps live in docs/release.md.",
                "kind": "fact", "tags": "demo, project", "scope": "project",
                "project_path": DEMO_WORKSPACE_OTHER,
                "reason": "Demo project memory from another workspace",
            },
            {
                "content": prefix + "the current session task is writing release notes.",
                "kind": "fact", "tags": "demo, session", "scope": "session",
                "session_id": "demo-session",
                "reason": "Demo session context",
            },
            {
                "content": prefix + ("This is a long demo memory used only to test the token budget. " * 5),
                "kind": "fact", "tags": "demo, long", "scope": "global",
                "reason": "Long demo memory for the token-budget check",
            },
            {
                "content": "Demo note: the project codename is Kestrel.",
                "kind": "fact", "tags": "demo", "scope": "global",
                "reason": "Demo memory that does not match the query",
            },
        ],
        "proposals": [
            {
                "content": "Demo proposal: show code-review findings as a short checklist.",
                "kind": "preference", "tags": "demo, review", "scope": "project",
                "project_path": DEMO_WORKSPACE_OTHER,
                "reason": "Proposed in a demo chat after a repeated preference.",
            },
            {
                "content": "Demo proposal: the sample project uses Python 3.12 and Node.",
                "kind": "fact", "tags": "demo, stack", "scope": "global",
                "reason": "Proposed by the demo agent from repeated notes.",
            },
            {
                "content": "Demo proposal: ask before creating extra files.",
                "kind": "preference", "tags": "demo", "scope": "session",
                "session_id": "demo-session",
                "reason": "Demo reminder proposed for this session.",
            },
        ],
    }


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def seed_memory(container: Any, data: dict[str, Any]) -> None:
    for item in data["active"]:
        container.memory.add_memory(
            item["content"], kind=item.get("kind", "fact"), tags=item.get("tags", ""),
            scope=item.get("scope", "global"), reason=item.get("reason", ""),
            project_path=item.get("project_path", ""), session_id=item.get("session_id", ""),
        )
    for item in data["proposals"]:
        container.memory.propose_memory(
            item["content"], kind=item.get("kind", "fact"), tags=item.get("tags", ""),
            scope=item.get("scope", "global"), reason=item.get("reason"),
            project_path=item.get("project_path", ""), session_id=item.get("session_id", ""),
        )


def capture_language(browser: Any, out: Path, lang: str) -> None:
    import uvicorn

    from kai_api.container import AppContainer
    from kai_gateway import create_app

    if not (WEB_DIST / "index.html").exists():
        raise RuntimeError("apps/web/dist is missing: run `cd apps/web && npm run build` first")
    data = demo_data(lang)
    with tempfile.TemporaryDirectory(prefix="kai-memory-demo-", ignore_cleanup_errors=True) as tmp:
        workspace = Path(tmp) / "workspace"
        workspace.mkdir()
        container = AppContainer(Path(tmp) / "data", workspace, start_scheduler=False)
        server = None
        thread = None
        try:
            container.router.register(PROVIDER_ID, DemoMemoryProvider())
            container.set_active_model(PROVIDER_ID, MODEL_ID)
            container.update_settings({
                "language": lang,
                "theme": "dark",
                "memory_recall_tokens": DEMO_BUDGET,
            })
            seed_memory(container, data)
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
                nav_memory = "الذاكرة" if lang == "ar" else "Memory"
                page.get_by_role("button", name=nav_memory, exact=True).first.click()
                page.wait_for_selector("#memory-tab-review", timeout=15000)
                page.wait_for_selector(".memory-card", timeout=15000)

                # 14: Review queue with fake proposals, scopes, reasons and actions.
                page.locator("#memory-tab-review").click()
                page.wait_for_selector(".memory-review-card", timeout=10000)
                review_count = page.locator(".memory-review-card").count()
                if review_count != 3:
                    raise RuntimeError(f"expected 3 demo review cards, got {review_count}")
                page.wait_for_timeout(700)
                page.screenshot(path=str(out / f"14-memory-review-{lang}.png"))

                # 15: Active tab with the real recall preview (used + discarded reasons).
                page.locator("#memory-tab-active").click()
                page.wait_for_selector(".memory-recall-section", timeout=10000)
                page.locator(".memory-recall-form input").fill(data["query"])
                page.locator(".memory-recall-form button[type='submit']").click()
                page.wait_for_selector(".memory-recall-result", timeout=10000)
                result = page.locator(".memory-recall-result")
                if result.locator(".memory-recall-column").count() != 2:
                    raise RuntimeError("expected used and discarded recall columns")
                page.locator(".memory-recall-section").evaluate(
                    "el => { const scroller = el.closest('.panel-scroll'); if (scroller) scroller.scrollTop = Math.max(0, el.offsetTop - 70); else el.scrollIntoView(); }"
                )
                page.wait_for_timeout(700)
                page.screenshot(path=str(out / f"15-memory-recall-{lang}.png"))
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
        "14-memory-review-ar.png", "14-memory-review-en.png",
        "15-memory-recall-ar.png", "15-memory-recall-en.png",
    )
    missing = [name for name in expected if not (out / name).is_file()]
    if missing:
        print("missing screenshots:", ", ".join(missing))
        return 1
    print("memory screenshots written to", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
