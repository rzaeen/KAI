"""Deterministic TaskRouter classification and routing-chain validation tests."""
from __future__ import annotations

import pytest

from kai_core import ModelRouter, TASK_CLASSES, TaskRouter
from kai_core.task_router import (
    RouteDecision,
    TaskRouteDecision,
    chain_entry_available,
    classify,
    classify_text,
    default_routing_chains,
    parse_chain_entry,
    select_chain_entry,
    validate_routing_chains,
)


class DummyProvider:
    def __init__(self, default_models=None):
        if default_models is not None:
            self.default_models = list(default_models)


def router_with(**providers):
    r = ModelRouter()
    for name, value in providers.items():
        r.register(name, value or DummyProvider())
    if providers:
        r.set_active(next(iter(providers)), "m-active")
    return r


# ---------------------------------------------------------------- classification
@pytest.mark.parametrize("text", [
    "مرحبا كيف حالك؟",
    "شكراً جزيلاً على المساعدة",
    "hello there, how are you doing?",
    "tell me a short joke",
    "",
])
def test_chat_fallback_arabic_and_english(text):
    d = classify(text)
    assert isinstance(d, TaskRouteDecision)
    assert d.task_class == "chat"
    assert d.reason
    assert d.matched_signals == []
    assert d.to_dict() == {"task_class": "chat", "reason": d.reason, "matched_signals": []}


@pytest.mark.parametrize("text", [
    "اكتب لي دالة بايثون للبحث الثنائي",
    "راجع الكود وأصلح الخطأ البرمجي",
    "```python\ndef add(a, b):\n    return a + b\n```",
    "write a python function to parse json",
    "fix this bug in src/app.py",
    "please refactor this class and add unit tests",
])
def test_code_classification_arabic_and_english(text):
    d = classify(text)
    assert d.task_class == "code", d.to_dict()
    assert d.matched_signals
    assert any(sig in d.reason for sig in d.matched_signals)
    assert "code" in d.reason


@pytest.mark.parametrize("text", [
    "ابحث عن مصادر موثوقة حول تغير المناخ",
    "تحقق من هذه المعلومة وهات المراجع",
    "اجمع معلومات وقارن بين الدراسات",
    "research reliable sources and verify the facts",
    "look up primary references for this topic",
    "fact-check this claim and cite sources",
])
def test_research_classification_arabic_and_english(text):
    d = classify(text)
    assert d.task_class == "research", d.to_dict()
    assert d.matched_signals


@pytest.mark.parametrize("text", [
    "لخص لي هذا النص في ثلاث نقاط",
    "أعطني ملخصاً سريعاً للتقرير",
    "اختصر هذه الرسالة من فضلك",
    "summarize this article in three bullets",
    "give me a quick recap",
    "condense these notes into a short summary",
])
def test_summarize_classification_arabic_and_english(text):
    d = classify(text)
    assert d.task_class == "summarize", d.to_dict()
    assert d.matched_signals


@pytest.mark.parametrize("text", [
    "اقرأ الملف ونفذ الأمر في الطرفية",
    "شغّل الاختبارات ثم احفظ النتيجة في ملف",
    "استخدم الأداة وابحث في الويب عن الأخبار",
    "نفذ عدة مهام بالتوازي في مجلد العمل",
    "read the file and run the command in the shell",
    "use the web search tool and download the page",
    "run several tasks in parallel with the file tools",
])
def test_tools_heavy_classification_arabic_and_english(text):
    d = classify(text)
    assert d.task_class == "tools-heavy", d.to_dict()
    assert d.matched_signals


def test_classification_is_deterministic_and_uses_priority():
    assert classify("write a function in python").to_dict() == classify("write a function in python").to_dict()
    # explicit code fence + code keywords win over incidental words
    d = classify("لخص هذا الكود ```x = 1```")
    assert d.task_class == "code"
    assert any("fence" in s for s in d.matched_signals)
    # a long mixed message keeps the same deterministic answer
    text = "please " * 40 + "summarize this report"
    assert classify(text).task_class == "summarize"


def test_task_router_class_and_module_api():
    router = TaskRouter()
    d1 = router.classify("لخّص التقرير")
    d2 = router.route("لخّص التقرير")
    d3 = router("لخّص التقرير")
    assert d1.task_class == d2.task_class == d3.task_class == "summarize"
    assert d1.to_dict() == d2.to_dict() == d3.to_dict()
    assert classify_text("hello").task_class == "chat"
    assert RouteDecision is TaskRouteDecision
    assert d1.signals == d1.matched_signals and d1.matched == d1.matched_signals
    assert TASK_CLASSES == ("chat", "research", "code", "tools-heavy", "summarize")


# ---------------------------------------------------------------- chains
def test_default_chains_and_entry_parsing():
    chains = default_routing_chains()
    assert list(chains) == list(TASK_CLASSES)
    assert all(v == [] for v in chains.values())
    assert parse_chain_entry("fake:fake-1") == ("fake", "fake-1")
    assert parse_chain_entry("ollama:qwen2.5:7b") == ("ollama", "qwen2.5:7b")
    assert parse_chain_entry("  openrouter:vendor/model  ") == ("openrouter", "vendor/model")
    for bad in (None, 123, "", "no-colon", ":model", "provider:", "bad provider:model",
                "provider:bad model", "bad/provider:model", "provider:" + "x" * 201):
        assert parse_chain_entry(bad) is None, bad


def test_validate_routing_chains_sanitizes_and_rejects_invalid():
    assert validate_routing_chains({}) == default_routing_chains()
    valid = validate_routing_chains({"code": ["fake:fake-1", "alt:m2", "fake:fake-1"]})
    assert valid["code"] == ["fake:fake-1", "alt:m2"]
    assert valid["chat"] == [] and set(valid) == set(TASK_CLASSES)
    # partial update can preserve previous values from base
    updated = validate_routing_chains({"chat": ["fake:chat-model"]}, base=valid)
    assert updated["code"] == ["fake:fake-1", "alt:m2"]
    assert updated["chat"] == ["fake:chat-model"]
    # invalid shapes/entries reject the whole value safely (returns None)
    for bad in (
        None, [], "x", {"unknown-class": ["fake:m"]}, {"code": "fake:m"},
        {"code": ["bad-entry"]}, {"code": ["fake:m", ":bad"]}, {"code": [123]},
        {"code": [f"fake:m{i}" for i in range(17)]},
    ):
        assert validate_routing_chains(bad) is None, bad


def test_chain_availability_and_first_available_selection():
    r = router_with(fake=DummyProvider(), alt=DummyProvider(default_models=["a1", "a2"]))
    assert chain_entry_available(r, "fake", "anything") is True
    assert chain_entry_available(r, "alt", "a1") is True
    assert chain_entry_available(r, "alt", "missing") is False
    assert chain_entry_available(r, "ghost", "m") is False
    chains = {
        "code": ["ghost:m", "alt:missing", "alt:a2", "fake:fake-2"],
        "chat": [],
    }
    # unavailable first entries are skipped, first available is chosen
    assert select_chain_entry(r, chains, "code") == ("alt", "a2")
    assert select_chain_entry(r, chains, "chat") is None
    assert select_chain_entry(r, {"code": ["ghost:m"]}, "code") is None
    assert select_chain_entry(r, {"code": []}, "code") is None
