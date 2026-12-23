"""Capture KAI UI screenshots against a throwaway demo server.

Privacy: screenshots never use the user's real KAI data directory. The script
starts ``kai serve`` with a temporary ``KAI_DATA_DIR`` and replaces the live
Telegram connection payload with clearly fake demo values through Playwright
route interception. No real bot token or user ID is ever rendered.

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
        data.setdefault("settings", {})["language"] = language
        route.fulfill(status=response.status, content_type="application/json", body=json.dumps(data))

    page.route("**/api/connections", handle_connections)
    page.route("**/api/settings", handle_settings)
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
            tab_catalog = "الكتالوج" if lang == "ar" else "Catalog"

            page.get_by_role("button", name=nav_connections, exact=True).first.click()
            page.wait_for_timeout(1200)
            page.screenshot(path=str(out / f"08-connections-{lang}.png"))

            page.get_by_role("button", name=nav_skills, exact=True).first.click()
            page.wait_for_selector("#skills-tab-catalog", timeout=15000)
            page.locator("#skills-tab-catalog").click()
            page.wait_for_timeout(900)
            page.screenshot(path=str(out / f"04-skills-{lang}.png"))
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
        if not any((Path(args.out) / f).exists() for f in ("08-connections-ar.png",)):
            print(log_path.read_text(encoding="utf-8", errors="replace")[-2000:])
            return 1
    print("screenshots written to", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
