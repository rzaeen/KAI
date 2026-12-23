"""Capture the Persistent goals tab screenshots from a throwaway demo server.

Privacy: the script never touches the user's KAI data directory, providers,
keys or workspace. It starts the real KAI gateway in-process on a temporary
``KAI_DATA_DIR`` and workspace with an offline demo provider (no network or
API keys), creates two clearly fake demo goals through the real REST API
(``POST /api/goals``), then seeds their fictional rounds, approaches, budgets
and final states in the throwaway ``plans.db`` (one verified goal and one
completed_unverified goal) so the real Persistent goals tab renders both
statuses, round history, approach history and budget meters. It saves
``20-goals-ar.png`` and ``20-goals-en.png``.

Usage::

    python scripts/capture_goals_screenshots.py [--out docs/screenshots]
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


class DemoGoalsProvider:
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


def demo_goals(language: str) -> list[dict[str, Any]]:
    """Clearly fake goals: older verified goal + newest unverified goal."""
    if language == "ar":
        verified = {
            "create": {
                "goal": "هدف تجريبي: التحقق من قائمة الفحص",
                "done_criteria": "معيار تجريبي: نجاح فحص تجريبي بدليل مُتحقق.",
                "max_rounds": 2, "max_seconds": 120, "max_tokens": 5000,
            },
            "status": "completed", "current_round": 1,
            "used_tokens": 1200, "used_seconds": 12.5,
            "approach_history": ["direct"], "error": "",
            "rounds": [
                {
                    "round_no": 1, "approach": "direct",
                    "prompt": "هدف تجريبي: نفّذ الفحص التجريبي.",
                    "output": "مخرجات تجريبية: نجح الفحص بدليل مُتحقق.",
                    "evidence_status": "verified", "ok": True, "failure_signature": "",
                    "tokens": 1200, "seconds": 12.5,
                },
            ],
        }
        unverified = {
            "create": {
                "goal": "هدف تجريبي: إعداد التقرير الأسبوعي",
                "done_criteria": "معيار تجريبي: اكتمال المسودة مع دليل تحقق.",
                "max_rounds": 3, "max_seconds": 120, "max_tokens": 5000,
            },
            "status": "completed_unverified", "current_round": 3,
            "used_tokens": 3600, "used_seconds": 48.0,
            "approach_history": ["direct", "direct", "stepwise"],
            "error": "max_rounds reached (3) without verified evidence",
            "rounds": [
                {
                    "round_no": 1, "approach": "direct",
                    "prompt": "هدف تجريبي: اكتب مسودة التقرير.",
                    "output": "مخرجات تجريبية: مسودة أولى دون دليل تحقق.",
                    "evidence_status": "reported_done", "ok": True,
                    "failure_signature": "evidence:reported_done",
                    "tokens": 1200, "seconds": 16.0,
                },
                {
                    "round_no": 2, "approach": "direct",
                    "prompt": "هدف تجريبي: أعد المحاولة بالأسلوب المباشر.",
                    "output": "مخرجات تجريبية: إعادة المحاولة دون دليل تحقق.",
                    "evidence_status": "reported_done", "ok": True,
                    "failure_signature": "evidence:reported_done",
                    "tokens": 1200, "seconds": 16.0,
                },
                {
                    "round_no": 3, "approach": "stepwise",
                    "prompt": "هدف تجريبي: أعد المحاولة خطوة بخطوة.",
                    "output": "مخرجات تجريبية: خطوات منظمة دون دليل تحقق كافٍ.",
                    "evidence_status": "reported_done", "ok": True,
                    "failure_signature": "evidence:reported_done",
                    "tokens": 1200, "seconds": 16.0,
                },
            ],
        }
        return [verified, unverified]
    verified = {
        "create": {
            "goal": "Demo goal: verify the release checklist",
            "done_criteria": "Demo criteria: a fictional check passes with verified evidence.",
            "max_rounds": 2, "max_seconds": 120, "max_tokens": 5000,
        },
        "status": "completed", "current_round": 1,
        "used_tokens": 1200, "used_seconds": 12.5,
        "approach_history": ["direct"], "error": "",
        "rounds": [
            {
                "round_no": 1, "approach": "direct",
                "prompt": "Demo goal: run the fictional release check.",
                "output": "Demo output: fictional check passed with verified evidence.",
                "evidence_status": "verified", "ok": True, "failure_signature": "",
                "tokens": 1200, "seconds": 12.5,
            },
        ],
    }
    unverified = {
        "create": {
            "goal": "Demo goal: prepare the weekly report",
            "done_criteria": "Demo criteria: draft complete with verification evidence.",
            "max_rounds": 3, "max_seconds": 120, "max_tokens": 5000,
        },
        "status": "completed_unverified", "current_round": 3,
        "used_tokens": 3600, "used_seconds": 48.0,
        "approach_history": ["direct", "direct", "stepwise"],
        "error": "max_rounds reached (3) without verified evidence",
        "rounds": [
            {
                "round_no": 1, "approach": "direct",
                "prompt": "Demo goal: draft the fictional weekly report.",
                "output": "Demo output: first draft without verification evidence.",
                "evidence_status": "reported_done", "ok": True,
                "failure_signature": "evidence:reported_done",
                "tokens": 1200, "seconds": 16.0,
            },
            {
                "round_no": 2, "approach": "direct",
                "prompt": "Demo goal: retry with the direct approach.",
                "output": "Demo output: retry completed without verification evidence.",
                "evidence_status": "reported_done", "ok": True,
                "failure_signature": "evidence:reported_done",
                "tokens": 1200, "seconds": 16.0,
            },
            {
                "round_no": 3, "approach": "stepwise",
                "prompt": "Demo goal: retry step by step.",
                "output": "Demo output: stepwise attempt still lacked verification evidence.",
                "evidence_status": "reported_done", "ok": True,
                "failure_signature": "evidence:reported_done",
                "tokens": 1200, "seconds": 16.0,
            },
        ],
    }
    return [verified, unverified]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def seed_goals(container: Any, base: str, language: str) -> None:
    """Create demo goals through REST, then set fictional rounds/usage states."""
    import httpx

    specs = demo_goals(language)
    created: list[dict[str, Any]] = []
    with httpx.Client(base_url=base, timeout=15.0) as client:
        for spec in specs:
            response = client.post("/api/goals", json=spec["create"])
            response.raise_for_status()
            created.append(response.json()["goal"])

    now = time.time()
    for spec, goal in zip(specs, created):
        gid = goal["id"]
        for offset, item in enumerate(spec["rounds"]):
            container.plans.add_goal_round(
                gid,
                round_no=item["round_no"],
                approach=item["approach"],
                prompt=item["prompt"],
                output=item["output"],
                evidence_status=item["evidence_status"],
                ok=item["ok"],
                failure_signature=item["failure_signature"],
                tokens=item["tokens"],
                seconds=item["seconds"],
                started_at=now - 120 + offset * 20,
                finished_at=now - 110 + offset * 20,
            )
        container.plans.update_goal(
            gid,
            status=spec["status"],
            current_round=spec["current_round"],
            used_tokens=spec["used_tokens"],
            used_seconds=spec["used_seconds"],
            approach_history=spec["approach_history"],
            error=spec["error"],
        )


def capture_language(browser: Any, out: Path, lang: str) -> None:
    import uvicorn

    from kai_api.container import AppContainer
    from kai_gateway import create_app

    if not (WEB_DIST / "index.html").exists():
        raise RuntimeError("apps/web/dist is missing: run `cd apps/web && npm run build` first")
    with tempfile.TemporaryDirectory(prefix="kai-goals-demo-", ignore_cleanup_errors=True) as tmp:
        workspace = Path(tmp) / "workspace"
        workspace.mkdir()
        container = AppContainer(Path(tmp) / "data", workspace, start_scheduler=False)
        server = None
        thread = None
        try:
            container.router.register(PROVIDER_ID, DemoGoalsProvider())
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
            seed_goals(container, base, lang)
            selected_goal = demo_goals(lang)[1]["create"]["goal"]
            verified_goal = demo_goals(lang)[0]["create"]["goal"]

            # A taller viewport keeps the tabs, create form, goal list and full
            # round/approach/budget detail visible together for this rich tab.
            context = browser.new_context(
                viewport={"width": 1440, "height": 1950},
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
                page.wait_for_selector(".plans-tabs", timeout=15000)
                goals_tab = "الأهداف الدائمة" if lang == "ar" else "Persistent goals"
                page.get_by_role("tab", name=goals_tab, exact=True).click()
                page.wait_for_selector(".goals-tab .goal-detail-card", timeout=15000)
                page.wait_for_selector(".goal-list-card", timeout=15000)
                page.locator(".goal-list-card", has_text=selected_goal).first.click()
                page.wait_for_function(
                    "(goal) => document.querySelector('.goal-detail-card .plan-detail-goal')?.textContent?.includes(goal)",
                    arg=selected_goal,
                    timeout=10000,
                )
                cards = page.locator(".goal-list-card").count()
                rounds = page.locator(".goal-detail-card .goal-round-card").count()
                if cards != 2 or rounds != 3:
                    raise RuntimeError(f"expected 2 goals and 3 rounds, got {cards} goals and {rounds} rounds")
                if page.locator(".goal-unverified-notice").count() != 1:
                    raise RuntimeError("completed_unverified notice missing")
                text = page.locator(".goal-list").inner_text()
                verified_label = "مكتمل" if lang == "ar" else "Completed"
                unverified_label = "مكتمل غير مُتحقق" if lang == "ar" else "Completed unverified"
                if verified_label not in text or unverified_label not in text:
                    raise RuntimeError("verified/completed_unverified statuses not both shown in the list")
                if verified_goal not in text:
                    raise RuntimeError("verified demo goal missing from list")
                page.wait_for_timeout(700)
                page.screenshot(path=str(out / f"20-goals-{lang}.png"))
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
    expected = ("20-goals-ar.png", "20-goals-en.png")
    missing = [name for name in expected if not (out / name).is_file()]
    if missing:
        print("missing screenshots:", ", ".join(missing))
        return 1
    print("goals screenshots written to", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
