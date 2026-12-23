"""Playwright end-to-end tests of the real KAI web UI + gateway + scripted model."""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e


def send(page, text: str) -> None:
    page.fill("textarea", text)
    page.press("textarea", "Enter")


def test_rtl_welcome_avatar_and_streaming_chat(page):
    assert page.locator("html").get_attribute("dir") == "rtl"
    assert page.locator("html").get_attribute("lang") == "ar"
    page.wait_for_selector("text=مرحباً، أنا كاي")
    avatar = page.locator(".welcome-avatar img")
    assert avatar.is_visible()
    assert avatar.get_attribute("src") == "/brand/kai-avatar.png"
    # suggestion cards
    assert page.locator(".suggestion").count() == 3
    send(page, "مرحبا")
    page.wait_for_selector(".msg-user-bubble:has-text('مرحبا')")
    page.wait_for_selector(".msg-assistant .markdown:has-text('أهلاً بك في كاي!')")
    # copy button appears with the answer
    assert page.locator(".msg-assistant button:has-text('نسخ الرد')").count() >= 1
    # sidebar keeps the brand mark and version
    assert page.locator(".sidebar").inner_text().find("KAI · كاي") >= 0


def test_approval_granted_writes_file(page, e2e_server):
    send(page, "اكتب ملفاً")
    page.wait_for_selector(".approval-card")
    card = page.locator(".approval-card")
    text = card.inner_text()
    assert "تأكيد العملية" in text and "file_manager" in text and "e2e.txt" in text
    card.locator("button:has-text('موافقة')").click()
    page.wait_for_selector(".msg-assistant .markdown:has-text('كتبت الملف بعد الموافقة')")
    target = e2e_server["workspace"] / "e2e.txt"
    assert target.exists() and target.read_text(encoding="utf-8") == "تمت الكتابة"
    # tool chip is marked completed
    page.wait_for_selector(".tool-chip:has-text('مكتملة')")


def test_approval_rejected_does_not_write(page, e2e_server):
    send(page, "اكتب ملف rejected")
    page.wait_for_selector(".approval-card")
    page.locator(".approval-card button:has-text('رفض')").click()
    page.wait_for_selector(".msg-assistant .markdown:has-text('تم رفض العملية')")
    assert not (e2e_server["workspace"] / "rejected.txt").exists()


def test_tool_call_roundtrip_in_chat(page):
    send(page, "اقرأ note.txt")
    page.wait_for_selector(".msg-assistant .markdown:has-text('محتوى الملف: مرحبا من كاي')")
    chip = page.locator(".tool-chip")
    assert chip.count() >= 1
    assert "file_manager" in chip.first.inner_text()
    # expand details
    chip.first.locator("button").click()
    page.wait_for_selector(".tool-chip pre")


def test_new_chat_clears_conversation(page):
    send(page, "مرحبا")
    page.wait_for_selector(".msg-assistant .markdown:has-text('أهلاً بك في كاي!')")
    page.get_by_role("button", name="محادثة جديدة", exact=True).click()
    page.wait_for_selector("text=مرحباً، أنا كاي")
    assert page.locator(".msg-user-bubble").count() == 0


def test_panels_skills_models_tools_tasks(page):
    page.get_by_role("button", name="المهارات", exact=True).click()
    page.wait_for_selector(".panel-title:has-text('المهارات')")
    page.wait_for_selector(".card:has-text('software-development')")
    assert page.locator(".card .badge:has-text('مدمجة')").count() >= 5

    page.get_by_role("button", name="النماذج", exact=True).click()
    page.wait_for_selector(".panel-title:has-text('النماذج')")
    page.wait_for_selector(".card:has-text('e2e-model')")
    page.wait_for_selector(".card:has-text('Ollama (Local)')")

    page.get_by_role("button", name="الأدوات", exact=True).click()
    page.wait_for_selector(".panel-title:has-text('الأدوات')")
    page.wait_for_selector(".card:has-text('file_manager')")
    assert page.locator(".card:has-text('terminal')").count() >= 1

    page.get_by_role("button", name="المهام", exact=True).click()
    page.wait_for_selector(".panel-title:has-text('المهام')")
    page.locator(".panel-actions button:has-text('إنشاء مهمة')").click()
    page.fill("#task-name", "مهمة اختبار")
    page.fill("#task-prompt", "اكتب ملخصاً قصيراً")
    page.fill("#task-expr", "300")
    page.locator(".card button:has-text('إنشاء مهمة')").click()
    page.wait_for_selector(".card:has-text('مهمة اختبار')")
    page.wait_for_selector(".card button:has-text('إيقاف مؤقت')")
    # pause it
    page.locator(".card button:has-text('إيقاف مؤقت')").first.click()
    page.wait_for_selector(".card .badge:has-text('متوقفة مؤقتاً')")


def test_memory_add_and_delete(page):
    page.get_by_role("button", name="الذاكرة", exact=True).click()
    page.wait_for_selector(".panel-title:has-text('الذاكرة')")
    page.fill(".panel-inner textarea", "المستخدم يفضل الردود المختصرة")
    page.get_by_role("button", name="إضافة ذكرى", exact=True).click()
    page.wait_for_selector(".memory-card:has-text('المستخدم يفضل الردود المختصرة')")
    page.wait_for_selector(".toast:has-text('أُضيفت الذكرى')")
    page.once("dialog", lambda d: d.accept())
    page.locator(".memory-card button.btn-danger").first.click()
    page.wait_for_selector(".empty-state")


def test_language_switch_ar_en_without_reload(page):
    page.get_by_role("button", name="الإعدادات", exact=True).click()
    page.wait_for_selector(".panel-title:has-text('الإعدادات')")
    page.select_option("#st-lang", "en")
    page.wait_for_selector(".panel-title:has-text('Settings')")
    assert page.locator("html").get_attribute("dir") == "ltr"
    page.get_by_role("button", name="Save", exact=True).click()
    page.wait_for_selector(".toast:has-text('Saved')")
    assert page.locator(".nav-item").first.inner_text().find("Chat History") >= 0
    page.select_option("#st-lang", "ar")
    page.wait_for_selector(".panel-title:has-text('الإعدادات')")
    page.get_by_role("button", name="حفظ", exact=True).click()
    page.wait_for_selector(".toast:has-text('تم الحفظ')")
    assert page.locator("html").get_attribute("dir") == "rtl"


def test_theme_toggle_persists(page):
    page.locator("button[title='المظهر']").click()
    assert page.locator("html").get_attribute("data-theme") == "light"
    page.reload(wait_until="networkidle")
    page.wait_for_selector(".sidebar")
    assert page.locator("html").get_attribute("data-theme") == "light"
    page.locator("button[title='المظهر']").click()
    assert page.locator("html").get_attribute("data-theme") == "dark"
