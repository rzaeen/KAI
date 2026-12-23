"""Capture the TaskGraph Plans panel screenshots from a throwaway demo server.

Privacy: the script never touches the user's KAI data directory, providers,
keys or workspace. It starts the real KAI gateway in-process on a temporary
``KAI_DATA_DIR`` and workspace with an offline demo provider (no network, no
API keys), creates three clearly fake demo plans through the real REST API
(``POST /api/plans``), then seeds their demo node states in the throwaway
``plans.db`` so the panel renders running/verified/failed plans alongside
done/running/pending/failed/skipped nodes and dependency layers. It opens the
real Plans panel and saves ``18-plans-ar.png`` and ``18-plans-en.png``.

Usage::

    python scripts/capture_plans_screenshots.py [--out docs/screenshots]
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


class DemoPlansProvider:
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


def demo_plans(language: str) -> list[dict[str, Any]]:
    """Clearly fake plans created through the real API, then demo-seeded."""
    if language == "ar":
        return [
            {
                "goal": "خطة تجريبية: إعداد التقرير الأسبوعي",
                "max_parallel": 2,
                "status": "running",
                "nodes": [
                    {
                        "id": "collect", "title": "جمع الملاحظات",
                        "prompt": "خطة تجريبية: اجمع ملاحظات التقرير الأسبوعي (بيانات وهمية).",
                        "depends_on": [], "verify": False, "status": "done",
                        "output": "مخرجات تجريبية: جُمعت 3 ملاحظات وهمية.",
                        "evidence_status": "verified",
                    },
                    {
                        "id": "draft", "title": "صياغة المسودة",
                        "prompt": "خطة تجريبية: اكتب مسودة من ثلاثة أقسام.",
                        "depends_on": ["collect"], "verify": False, "status": "done",
                        "output": "مخرجات تجريبية: مسودة من ثلاثة أقسام.",
                        "evidence_status": "reported_done",
                    },
                    {
                        "id": "review", "title": "مراجعة الأرقام",
                        "prompt": "خطة تجريبية: راجع أرقام المسودة.",
                        "depends_on": ["collect"], "verify": True, "status": "running",
                        "output": "", "evidence_status": "",
                    },
                    {
                        "id": "assemble", "title": "تجميع التقرير",
                        "prompt": "خطة تجريبية: جمّع النسخة النهائية بعد المراجعة.",
                        "depends_on": ["draft", "review"], "verify": True, "status": "pending",
                        "output": "", "evidence_status": "",
                    },
                ],
            },
            {
                "goal": "خطة تجريبية: قائمة فحص الإصدار",
                "max_parallel": 1,
                "status": "verified",
                "nodes": [
                    {
                        "id": "check", "title": "فحص الاختبارات",
                        "prompt": "خطة تجريبية: شغّل فحوص الإصدار.",
                        "depends_on": [], "verify": True, "status": "done",
                        "output": "مخرجات تجريبية: نجحت الفحوص.",
                        "evidence_status": "verified",
                    },
                    {
                        "id": "notes", "title": "كتابة ملاحظات الإصدار",
                        "prompt": "خطة تجريبية: اكتب ملاحظات الإصدار.",
                        "depends_on": ["check"], "verify": True, "status": "done",
                        "output": "مخرجات تجريبية: ملاحظات الإصدار جاهزة.",
                        "evidence_status": "verified",
                    },
                ],
            },
            {
                "goal": "خطة تجريبية: مسودة النشرة",
                "max_parallel": 2,
                "status": "failed",
                "error": "عرض تجريبي: فشلت عقدة 'verify'.",
                "nodes": [
                    {
                        "id": "outline", "title": "مخطط النشرة",
                        "prompt": "خطة تجريبية: اكتب مخطط النشرة.",
                        "depends_on": [], "verify": False, "status": "done",
                        "output": "مخرجات تجريبية: مخطط من 3 عناصر.",
                        "evidence_status": "verified",
                    },
                    {
                        "id": "verify", "title": "التحقق من المسودة",
                        "prompt": "خطة تجريبية: تحقق من مسودة النشرة.",
                        "depends_on": ["outline"], "verify": True, "status": "failed",
                        "output": "", "error": "عرض تجريبي: لا يوجد دليل تحقق كافٍ.",
                        "evidence_status": "",
                    },
                    {
                        "id": "publish", "title": "نشر النشرة",
                        "prompt": "خطة تجريبية: انشر النشرة بعد التحقق.",
                        "depends_on": ["verify"], "verify": False, "status": "skipped",
                        "output": "", "error": "عرض تجريبي: الاعتمادية 'verify' لم تكتمل.",
                        "evidence_status": "",
                    },
                ],
            },
        ]
    return [
        {
            "goal": "Demo plan: prepare the weekly report",
            "max_parallel": 2,
            "status": "running",
            "nodes": [
                {
                    "id": "collect", "title": "Collect notes",
                    "prompt": "Demo plan: collect notes for the weekly report (fictional data).",
                    "depends_on": [], "verify": False, "status": "done",
                    "output": "Demo output: 3 fictional notes collected.",
                    "evidence_status": "verified",
                },
                {
                    "id": "draft", "title": "Draft the report",
                    "prompt": "Demo plan: write a three-section draft.",
                    "depends_on": ["collect"], "verify": False, "status": "done",
                    "output": "Demo output: three-section draft ready.",
                    "evidence_status": "reported_done",
                },
                {
                    "id": "review", "title": "Check the figures",
                    "prompt": "Demo plan: review the figures in the draft.",
                    "depends_on": ["collect"], "verify": True, "status": "running",
                    "output": "", "evidence_status": "",
                },
                {
                    "id": "assemble", "title": "Assemble the report",
                    "prompt": "Demo plan: assemble the final version after review.",
                    "depends_on": ["draft", "review"], "verify": True, "status": "pending",
                    "output": "", "evidence_status": "",
                },
            ],
        },
        {
            "goal": "Demo plan: release checklist",
            "max_parallel": 1,
            "status": "verified",
            "nodes": [
                {
                    "id": "check", "title": "Run release checks",
                    "prompt": "Demo plan: run the release checks.",
                    "depends_on": [], "verify": True, "status": "done",
                    "output": "Demo output: fictional checks passed.",
                    "evidence_status": "verified",
                },
                {
                    "id": "notes", "title": "Write release notes",
                    "prompt": "Demo plan: write the release notes.",
                    "depends_on": ["check"], "verify": True, "status": "done",
                    "output": "Demo output: release notes ready.",
                    "evidence_status": "verified",
                },
            ],
        },
        {
            "goal": "Demo plan: newsletter draft",
            "max_parallel": 2,
            "status": "failed",
            "error": "Demo: node 'verify' failed.",
            "nodes": [
                {
                    "id": "outline", "title": "Outline the newsletter",
                    "prompt": "Demo plan: outline the newsletter.",
                    "depends_on": [], "verify": False, "status": "done",
                    "output": "Demo output: three-item outline.",
                    "evidence_status": "verified",
                },
                {
                    "id": "verify", "title": "Verify the draft",
                    "prompt": "Demo plan: verify the newsletter draft.",
                    "depends_on": ["outline"], "verify": True, "status": "failed",
                    "output": "", "error": "Demo: verification evidence is missing.",
                    "evidence_status": "",
                },
                {
                    "id": "publish", "title": "Publish the newsletter",
                    "prompt": "Demo plan: publish after verification.",
                    "depends_on": ["verify"], "verify": False, "status": "skipped",
                    "output": "", "error": "Demo: dependency 'verify' did not complete.",
                    "evidence_status": "",
                },
            ],
        },
    ]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def seed_plans(container: Any, base: str, language: str) -> None:
    """Create demo plans through REST, then set demo-only node/run states."""
    import httpx

    specs = demo_plans(language)
    created: list[dict[str, Any]] = []
    with httpx.Client(base_url=base, timeout=15.0) as client:
        for spec in specs:
            response = client.post(
                "/api/plans",
                json={
                    "goal": spec["goal"],
                    "max_parallel": spec["max_parallel"],
                    "nodes": [
                        {
                            "id": n["id"], "title": n["title"], "prompt": n["prompt"],
                            "depends_on": n["depends_on"], "verify": n["verify"],
                        }
                        for n in spec["nodes"]
                    ],
                },
            )
            response.raise_for_status()
            created.append(response.json()["plan"])

    now = time.time()
    for spec, plan in zip(specs, created):
        run_id = plan["id"]
        for offset, node in enumerate(spec["nodes"]):
            status = node["status"]
            if status == "pending":
                continue
            started = now - 60 + offset if status in ("done", "running", "failed") else None
            finished = now - 30 + offset if status in ("done", "failed", "skipped") else None
            container.plans.update_node(
                run_id,
                node["id"],
                status=status,
                output=node.get("output", ""),
                error=node.get("error", ""),
                evidence_status=node.get("evidence_status", ""),
                started_at=started,
                finished_at=finished,
            )
        container.plans.update_run(run_id, status=spec["status"], error=spec.get("error", ""))


def capture_language(browser: Any, out: Path, lang: str) -> None:
    import uvicorn

    from kai_api.container import AppContainer
    from kai_gateway import create_app

    if not (WEB_DIST / "index.html").exists():
        raise RuntimeError("apps/web/dist is missing: run `cd apps/web && npm run build` first")
    with tempfile.TemporaryDirectory(prefix="kai-plans-demo-", ignore_cleanup_errors=True) as tmp:
        workspace = Path(tmp) / "workspace"
        workspace.mkdir()
        container = AppContainer(Path(tmp) / "data", workspace, start_scheduler=False)
        server = None
        thread = None
        try:
            container.router.register(PROVIDER_ID, DemoPlansProvider())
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
            seed_plans(container, base, lang)
            selected_goal = demo_plans(lang)[0]["goal"]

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
                nav_label = "الخطط" if lang == "ar" else "Plans"
                page.locator(".sidebar button.nav-item", has_text=nav_label).first.click()
                page.wait_for_selector(".plans-layout", timeout=15000)
                page.wait_for_selector(".plan-detail-card", timeout=15000)
                page.locator(".plan-list-card", has_text=selected_goal).first.click()
                page.wait_for_function(
                    "(goal) => document.querySelector('.plan-detail-goal')?.textContent?.includes(goal)",
                    arg=selected_goal,
                    timeout=10000,
                )
                # Assert the panel really rendered the demo plans, layers and node states.
                cards = page.locator(".plan-list-card").count()
                nodes = page.locator(".plan-detail-card .plan-node-card").count()
                if cards < 3 or nodes != 4:
                    raise RuntimeError(f"expected >=3 plans and 4 nodes, got {cards} plans and {nodes} nodes")
                page.wait_for_timeout(500)
                # Scroll the panel so the plan list and dependency-layered detail fill the view.
                page.evaluate(
                    """() => {
                        const sc = document.querySelector('.panel-scroll');
                        const el = document.querySelector('.plans-layout');
                        if (!sc || !el) return;
                        const delta = el.getBoundingClientRect().top - sc.getBoundingClientRect().top;
                        sc.scrollTop += delta - 14;
                    }"""
                )
                page.wait_for_timeout(600)
                page.screenshot(path=str(out / f"18-plans-{lang}.png"))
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
    expected = ("18-plans-ar.png", "18-plans-en.png")
    missing = [name for name in expected if not (out / name).is_file()]
    if missing:
        print("missing screenshots:", ", ".join(missing))
        return 1
    print("plans screenshots written to", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
