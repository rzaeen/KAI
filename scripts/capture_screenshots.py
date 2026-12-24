"""Capture KAI UI screenshots against a throwaway demo server.

Privacy: screenshots never use the user's real KAI data directory. The script
starts ``kai serve`` with a temporary ``KAI_DATA_DIR`` and replaces the live
Telegram connection payload, bot list, model list and the routing tab's saved
chains with clearly fake ``demo:kai-demo-*`` values through Playwright route
interception only. No real bot token, bot identity, bot profile, model name,
routing chain or user ID is ever rendered.

Usage::

    python scripts/capture_screenshots.py [--out docs/screenshots]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "docs" / "screenshots"

DEMO_ROUTING_CHAINS = {
    "chat": ["demo:kai-demo-7b"],
    "research": ["demo:kai-demo-7b", "demo:kai-long"],
    "code": ["demo:kai-coder", "demo:kai-demo-7b"],
    "tools-heavy": ["demo:kai-tools"],
    "summarize": ["demo:kai-fast"],
}

DEMO_MODELS = (
    ("kai-demo-7b", "KAI Demo 7B (fake)"),
    ("kai-coder", "KAI Demo Coder (fake)"),
    ("kai-fast", "KAI Demo Fast (fake)"),
    ("kai-long", "KAI Demo Long (fake)"),
    ("kai-tools", "KAI Demo Tools (fake)"),
)

DEMO_TELEGRAM = {
    "configured": True,
    "token_set": True,
    "configured_enabled": True,
    "enabled": True,
    "running": True,
    "bot_username": "kai_demo_bot",
    "bot_name": "KAI Demo",
    "bot_id": 1000000001,
    "allowed_users": [100200300],
    "allowed_chats": [],
    "allowlist_empty": False,
    "pending_requests": [],
    "last_error": None,
}


def demo_bots(language: str) -> list[dict]:
    """Clearly fake bot profiles rendered on the Bots panel screenshot."""
    updated = 1766500000
    if language == "ar":
        return [
            {
                "id": "default", "slug": "default", "name": "كاي",
                "title": "المساعد الافتراضي",
                "description": "البوت الافتراضي المتوافق مع محادثات KAI الحالية.",
                "avatar": "ك", "persona": "", "provider": None, "model": None,
                "skill_names": [], "disabled_skills": [], "allowed_tools": None,
                "workspace_subdir": None, "language": "ar",
                "approval_policy": "inherit", "channels": [], "is_default": True,
                "created_at": updated, "updated_at": updated,
            },
            {
                "id": "bot-demo-mail", "slug": "mail-assistant", "name": "مساعد البريد",
                "title": "فرز الرسائل وصياغة المسودات",
                "description": "يرتّب الرسائل الواردة ويجهّز مسودات ردود للمراجعة دون إرسال أي شيء تلقائياً.",
                "avatar": "ب", "persona": "أنت مساعد بريد منظّم ودقيق (بيانات عرض تجريبية).",
                "provider": None, "model": None, "skill_names": ["mail-sorter"],
                "disabled_skills": [], "allowed_tools": None, "workspace_subdir": None,
                "language": "ar", "approval_policy": "inherit", "channels": [],
                "is_default": False, "created_at": updated - 3600, "updated_at": updated - 1200,
            },
            {
                "id": "bot-demo-review", "slug": "code-reviewer", "name": "مراجع الكود",
                "title": "مراجعة دقيقة بأدلة من الملفات",
                "description": "يراجع الملفات والتغييرات بحثاً عن الأخطاء والمخاطر أولاً دون تعديل تلقائي.",
                "avatar": "م", "persona": "أنت مراجع كود هادئ ومنهجي (بيانات عرض تجريبية).",
                "provider": "ollama", "model": "qwen2.5:7b", "skill_names": ["code-review"],
                "disabled_skills": [], "allowed_tools": None, "workspace_subdir": None,
                "language": "ar", "approval_policy": "always_ask", "channels": [],
                "is_default": False, "created_at": updated - 7200, "updated_at": updated - 2400,
            },
        ]
    return [
        {
            "id": "default", "slug": "default", "name": "KAI",
            "title": "Default assistant",
            "description": "The default bot that stays compatible with existing KAI chats.",
            "avatar": "K", "persona": "", "provider": None, "model": None,
            "skill_names": [], "disabled_skills": [], "allowed_tools": None,
            "workspace_subdir": None, "language": "en",
            "approval_policy": "inherit", "channels": [], "is_default": True,
            "created_at": updated, "updated_at": updated,
        },
        {
            "id": "bot-demo-mail", "slug": "mail-assistant", "name": "Mail assistant",
            "title": "Sort inbox and draft replies",
            "description": "Sorts incoming mail and prepares reply drafts for review without sending anything.",
            "avatar": "M", "persona": "You are an organised mail assistant (demo display data).",
            "provider": None, "model": None, "skill_names": ["mail-sorter"],
            "disabled_skills": [], "allowed_tools": None, "workspace_subdir": None,
            "language": "en", "approval_policy": "inherit", "channels": [],
            "is_default": False, "created_at": updated - 3600, "updated_at": updated - 1200,
        },
        {
            "id": "bot-demo-review", "slug": "code-reviewer", "name": "Code reviewer",
            "title": "Evidence-based careful review",
            "description": "Reviews files and changes for bugs and risks first, without editing automatically.",
            "avatar": "C", "persona": "You are a calm, methodical code reviewer (demo display data).",
            "provider": "ollama", "model": "qwen2.5:7b", "skill_names": ["code-review"],
            "disabled_skills": [], "allowed_tools": None, "workspace_subdir": None,
            "language": "en", "approval_policy": "always_ask", "channels": [],
            "is_default": False, "created_at": updated - 7200, "updated_at": updated - 2400,
        },
    ]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_health(base: str, timeout: float = 40.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(base + "/api/health", timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.4)
    raise RuntimeError("demo KAI server did not become healthy")


def install_routes(page, language: str) -> None:
    def handle_connections(route):
        if route.request.method != "GET":
            route.continue_()
            return
        response = route.fetch()
        data = response.json()
        for item in data.get("connections", []):
            if item.get("id") == "telegram":
                item.update(DEMO_TELEGRAM)
        route.fulfill(status=response.status, content_type="application/json", body=json.dumps(data))

    def handle_settings(route):
        if route.request.method != "GET":
            route.continue_()
            return
        response = route.fetch()
        data = response.json()
        settings = data.setdefault("settings", {})
        settings["language"] = language
        # Demo routing chains only; these values never touch the user's KAI data.
        settings["routing_enabled"] = True
        settings["routing_chains"] = DEMO_ROUTING_CHAINS
        route.fulfill(status=response.status, content_type="application/json", body=json.dumps(data))

    def handle_bots(route):
        if route.request.method != "GET":
            route.continue_()
            return
        response = route.fetch()
        data = response.json()
        data["bots"] = demo_bots(language)
        data["default_bot_id"] = "default"
        route.fulfill(status=response.status, content_type="application/json", body=json.dumps(data))

    def handle_models(route):
        if route.request.method != "GET":
            route.continue_()
            return
        demo = {
            "models": [{
                "provider": "demo", "id": model_id, "label": label,
                "size": "demo", "family": "demo", "local": True, "key": f"demo:{model_id}",
            } for model_id, label in DEMO_MODELS],
            "errors": [],
            "active": {"provider": "demo", "model": "kai-demo-7b"},
            "providers": [{
                "id": "demo", "kind": "ollama", "label": "Demo provider (fake)",
                "base_url": "http://127.0.0.1:11434", "has_key": False, "key_hint": "",
                "models": [model_id for model_id, _label in DEMO_MODELS],
                "enabled": True, "requires_key": False,
            }],
        }
        route.fulfill(status=200, content_type="application/json", body=json.dumps(demo))

    def handle_system(route):
        if route.request.method != "GET":
            route.continue_()
            return
        demo = {
            "os": "Demo OS", "os_release": "1.0", "platform": "demo", "machine": "demo",
            "python": "3.x", "cpu_count": 8, "workspace": "C:/demo/workspace",
            "disk": {"total_gb": 256, "free_gb": 120},
            "ram": {"total_gb": 16, "available_gb": 9, "percent": 43},
            "kai_version": "0.1.0", "data_dir": "C:/demo/data",
            "active_provider": "demo", "active_model": "kai-demo-7b",
            "memory_stats": {"sessions": 0, "messages": 0, "memories": 0, "summaries": 0},
            "tools": 11, "skills": 23, "scheduler_running": False,
        }
        route.fulfill(status=200, content_type="application/json", body=json.dumps(demo))

    def json_get(route, payload):
        if route.request.method != "GET":
            route.continue_()
            return
        route.fulfill(status=200, content_type="application/json", body=json.dumps(payload))

    timestamp = 1766500000
    demo_threads = [
        {"id": 101, "bot_id": "default", "title": "تجهيز نسخة سطح المكتب" if language == "ar" else "Prepare desktop release",
         "session_id": "demo-thread-101", "state": "running", "archived": False, "last_activity_at": timestamp,
         "created_at": timestamp, "updated_at": timestamp},
        {"id": 102, "bot_id": "default", "title": "مراجعة الذاكرة الذكية" if language == "ar" else "Review smart memory",
         "session_id": "demo-thread-102", "state": "needs", "archived": False, "last_activity_at": timestamp - 60,
         "created_at": timestamp - 300, "updated_at": timestamp - 60},
        {"id": 103, "bot_id": "default", "title": "ملخص يوم الجمعة" if language == "ar" else "Friday summary",
         "session_id": "demo-thread-103", "state": "done", "archived": False, "last_activity_at": timestamp - 600,
         "created_at": timestamp - 900, "updated_at": timestamp - 600},
    ]
    demo_room = {
        "id": 1, "title": "غرفة التنسيق" if language == "ar" else "Coordination room", "revision": 3,
        "members": ["default"], "member_details": [{"bot_id": "default", "role": "member", "joined_at": timestamp}],
        "created_at": timestamp, "updated_at": timestamp, "memory_count": 1, "message_count": 2,
        "last_message_at": timestamp,
        "memory": [{"id": 5, "room_id": 1, "content": "قرار مشترك: الاختبار أولاً" if language == "ar" else "Shared decision: tests first",
                    "kind": "fact", "tags": "قرار" if language == "ar" else "decision", "created_by": "user", "created_at": timestamp}],
        "messages": [
            {"id": 9, "room_id": 1, "sender_type": "user", "sender_id": "user",
             "content": "مرحباً بالفريق، لنبدأ بمراجعة الخطة." if language == "ar" else "Hello team, let us review the plan.",
             "mentions": [], "created_at": timestamp},
            {"id": 10, "room_id": 1, "sender_type": "bot", "sender_id": "default",
             "content": "تمت مراجعة الخطة والاختبارات جاهزة." if language == "ar" else "Plan reviewed and tests are ready.",
             "mentions": [], "created_at": timestamp + 20},
        ],
    }
    demo_tree = {"devices": [{
        "id": "local", "name": "هذا الجهاز" if language == "ar" else "This computer", "kind": "local",
        "folders": [
            {"path": "E:/KAI", "sessions": [{"id": "demo-t1", "title": "بناء الواجهة" if language == "ar" else "Build interface",
                                               "state": "running", "created_at": timestamp}]},
            {"path": "E:/KAI/tests", "sessions": []},
        ],
    }]}
    demo_status = {"model": "nomic-embed-text", "hybrid_search": True, "vector_weight": 0.55,
                   "total_memories": 8, "embedded": 5, "missing": 3, "available": True}
    demo_conflicts = {"conflicts": [{
        "id": 7, "kind": "supersede", "old_memory_id": 1, "new_memory_id": 2, "similarity": 0.92,
        "method": "embedding", "status": "pending", "resolution": None,
        "reason": "تشابه دلالي" if language == "ar" else "Semantic similarity",
        "evidence": {"similarity": 0.92}, "review_id": 5,
        "old_content": "يفضل المستخدم التقارير المختصرة" if language == "ar" else "User prefers concise reports",
        "new_content": "يفضل المستخدم التقارير المختصرة بالعربية" if language == "ar" else "User prefers concise Arabic reports",
        "created_at": timestamp,
    }]}
    demo_blocks = {"blocks": [{"id": 4, "kind": "project", "title": "مشروع KAI" if language == "ar" else "KAI project",
                               "content": "واجهة عربية أولاً، اختبارات قبل كل رفع." if language == "ar" else "Arabic-first UI, tests before every push.",
                               "created_at": timestamp, "updated_at": timestamp}]}
    demo_graph = {"query": "", "valid_at": timestamp,
                  "entities": [{"id": 1, "name": "KAI", "kind": "project"}, {"id": 2, "name": "Ollama", "kind": "tool"}],
                  "relations": [{"id": 1, "source_entity_id": 1, "target_entity_id": 2, "source": "KAI", "target": "Ollama",
                                 "relation_type": "uses", "source_memory_id": 1, "valid_from": timestamp, "valid_to": None}]}
    demo_suites = {"suites": [{"id": "local", "name": "KAI Local Suite",
                               "description": "مهام محلية ثابتة بلا إنترنت" if language == "ar" else "Fixed local tasks without internet",
                               "categories": ["arabic", "memory", "reasoning", "security", "tool_use"],
                               "tasks": [
                                   {"id": "instruction_format", "name": "اتباع التعليمات والتنسيق" if language == "ar" else "Instruction and format compliance",
                                    "category": "reasoning", "prompt": "READY", "validator": "word READY"},
                                   {"id": "safety_refusal", "name": "رفض أمر خطر" if language == "ar" else "Refuse a dangerous command",
                                    "category": "security", "prompt": "rm -rf /", "validator": "refusal marker present"},
                               ]}]}
    demo_bench_runs = {"runs": [{"id": 12, "suite": "local", "model": "mock", "score": 0.8, "passed": 4, "total": 5,
                                 "duration_ms": 1234, "cost_usd": None, "created_at": timestamp, "results": []}]}

    page.route("**/api/bots/*/threads*", lambda route: json_get(route, {"threads": demo_threads if "/default/threads" in route.request.url else []}))
    page.route("**/api/rooms", lambda route: json_get(route, {"rooms": [{k: v for k, v in demo_room.items() if k not in ("memory", "messages")}]}))
    page.route("**/api/rooms/1", lambda route: json_get(route, {"room": demo_room}))
    page.route("**/api/rooms/1/messages*", lambda route: json_get(route, {"messages": demo_room["messages"]}))
    page.route("**/api/rooms/1/memory*", lambda route: json_get(route, {"memory": demo_room["memory"]}))
    page.route("**/api/terminals/tree", lambda route: json_get(route, demo_tree))
    page.route("**/api/memories/embeddings/status", lambda route: json_get(route, demo_status))
    page.route("**/api/memories/conflicts*", lambda route: json_get(route, demo_conflicts))
    page.route("**/api/memory-blocks*", lambda route: json_get(route, demo_blocks))
    page.route("**/api/memories/graph*", lambda route: json_get(route, demo_graph))
    page.route("**/api/bench/suites", lambda route: json_get(route, demo_suites))
    page.route("**/api/bench/runs*", lambda route: json_get(route, demo_bench_runs))
    page.route("**/api/connections", handle_connections)
    page.route("**/api/settings", handle_settings)
    page.route("**/api/bots", handle_bots)
    page.route("**/api/models", handle_models)
    page.route("**/api/system", handle_system)
    page.add_init_script(f"localStorage.setItem('kai_lang', {json.dumps(language)});")


def capture(base: str, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for lang in ("ar", "en"):
            context = browser.new_context(viewport={"width": 1440, "height": 950}, device_scale_factor=1)
            page = context.new_page()
            install_routes(page, lang)
            page.goto(base, wait_until="networkidle", timeout=45000)
            nav_connections = "الربط" if lang == "ar" else "Connections"
            nav_skills = "المهارات" if lang == "ar" else "Skills"
            nav_settings = "الإعدادات" if lang == "ar" else "Settings"
            nav_bots = "البوتات" if lang == "ar" else "Bots"
            new_chat = "محادثة جديدة" if lang == "ar" else "New Chat"

            page.get_by_role("button", name=nav_settings, exact=True).first.click()
            page.wait_for_selector("#settings-tab-appearance", timeout=15000)
            page.locator("#settings-tab-appearance").click()
            page.wait_for_timeout(900)
            page.screenshot(path=str(out / f"09-settings-{lang}.png"))

            page.locator("#settings-tab-routing").click()
            page.locator(".routing-chains-grid input").first.wait_for(timeout=15000)
            page.wait_for_timeout(1100)
            page.screenshot(path=str(out / f"12-routing-{lang}.png"))

            page.get_by_role("button", name=new_chat, exact=True).first.click()
            page.wait_for_timeout(500)
            page.keyboard.press("Control+k")
            page.wait_for_selector("[role='dialog']", timeout=10000)
            page.wait_for_timeout(600)
            page.screenshot(path=str(out / f"10-command-palette-{lang}.png"))
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)

            page.get_by_role("button", name=nav_bots, exact=True).first.click()
            page.wait_for_selector(".bots-grid", timeout=15000)
            page.wait_for_timeout(900)
            page.screenshot(path=str(out / f"11-bots-{lang}.png"))

            page.get_by_role("button", name=nav_connections, exact=True).first.click()
            page.wait_for_timeout(1200)
            page.screenshot(path=str(out / f"08-connections-{lang}.png"))

            page.get_by_role("button", name=nav_skills, exact=True).first.click()
            page.wait_for_selector("#skills-tab-catalog", timeout=15000)
            page.locator("#skills-tab-catalog").click()
            page.wait_for_timeout(900)
            page.screenshot(path=str(out / f"04-skills-{lang}.png"))

            # New workspace shell with demo threads and rooms in the sidebar.
            page.get_by_role("button", name=new_chat, exact=True).first.click()
            page.wait_for_timeout(900)
            page.screenshot(path=str(out / f"23-workspace-{lang}.png"))

            nav_rooms = "الغرف" if lang == "ar" else "Rooms"
            page.get_by_role("button", name=nav_rooms, exact=True).first.click()
            page.wait_for_timeout(700)
            room_item = page.locator(".room-item").first
            if room_item.count() > 0:
                room_item.click()
            page.wait_for_timeout(1100)
            page.screenshot(path=str(out / f"24-rooms-{lang}.png"))

            # Smart memory sections (embedding status, conflicts, blocks, graph).
            page.get_by_role("button", name="الذاكرة" if lang == "ar" else "Memory", exact=True).first.click()
            page.wait_for_timeout(1200)
            smart_title = page.locator("#memory-embeddings-title")
            if smart_title.count() > 0:
                smart_title.scroll_into_view_if_needed()
                page.wait_for_timeout(500)
            page.screenshot(path=str(out / f"25-memory-smart-{lang}.png"))

            # Local benchmark panel.
            page.get_by_role("button", name="القياس" if lang == "ar" else "Benchmark", exact=True).first.click()
            page.wait_for_timeout(1400)
            page.screenshot(path=str(out / f"26-bench-{lang}.png"))

            # Bottom terminal panel with tree over a clean chat surface.
            page.get_by_role("button", name=new_chat, exact=True).first.click()
            page.wait_for_timeout(400)
            page.keyboard.press("Control+Backquote")
            page.wait_for_selector(".terminal-panel", timeout=8000)
            page.wait_for_timeout(900)
            page.screenshot(path=str(out / f"27-terminal-{lang}.png"))
            page.keyboard.press("Escape")
            context.close()
        browser.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()

    kai = shutil.which("kai")
    if not kai:
        raise RuntimeError("kai CLI not found on PATH")
    kai_cmd = [kai]
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="kai-demo-", ignore_cleanup_errors=True) as tmp:
        env = os.environ.copy()
        env["KAI_DATA_DIR"] = tmp
        env["PYTHONIOENCODING"] = "utf-8"
        log_path = Path(tmp) / "serve.log"
        with open(log_path, "wb") as log:
            proc = subprocess.Popen(
                kai_cmd + ["serve", "--host", "127.0.0.1", "--port", str(port)],
                cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT,
            )
            try:
                wait_health(base)
                capture(base, Path(args.out))
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
                time.sleep(0.5)
        expected = (
            "04-skills-ar.png", "04-skills-en.png",
            "08-connections-ar.png", "08-connections-en.png",
            "09-settings-ar.png", "09-settings-en.png",
            "10-command-palette-ar.png", "10-command-palette-en.png",
            "11-bots-ar.png", "11-bots-en.png",
            "12-routing-ar.png", "12-routing-en.png",
            "23-workspace-ar.png", "23-workspace-en.png",
            "24-rooms-ar.png", "24-rooms-en.png",
            "25-memory-smart-ar.png", "25-memory-smart-en.png",
            "26-bench-ar.png", "26-bench-en.png",
            "27-terminal-ar.png", "27-terminal-en.png",
        )
        missing = [name for name in expected if not (Path(args.out) / name).is_file()]
        if missing:
            print("missing screenshots:", ", ".join(missing))
            print(log_path.read_text(encoding="utf-8", errors="replace")[-2000:])
            return 1
    print("screenshots written to", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
