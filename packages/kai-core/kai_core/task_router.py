"""Deterministic task classifier and routing-chain helpers for KAI.

This is an original KAI implementation: no model call, no randomness and no
hidden state. It classifies one user message into one of five KAI task classes
(``chat``, ``research``, ``code``, ``tools-heavy``, ``summarize``) using
Arabic/English keyword, regex and code-fence signals, then selects the first
available ``provider:model`` entry from the configured chain for that class.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .skill_router import normalize_arabic

TASK_CLASSES: tuple[str, ...] = ("chat", "research", "code", "tools-heavy", "summarize")
DEFAULT_CHAIN_LIMIT = 16

_PROVIDER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
# Model ids may contain dots, colons (qwen2.5:7b), slashes and other safe symbols.
_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,199}$")


def default_routing_chains() -> dict[str, list[str]]:
    return {task_class: [] for task_class in TASK_CLASSES}


# ---------------------------------------------------------------- chain parsing
def parse_chain_entry(entry: Any) -> tuple[str, str] | None:
    """Parse one ``provider:model`` chain entry or return None when invalid."""
    if not isinstance(entry, str):
        return None
    text = entry.strip()
    if not text or ":" not in text:
        return None
    provider, model = text.split(":", 1)
    if not provider or not model:
        return None
    if not _PROVIDER_RE.fullmatch(provider):
        return None
    if not _MODEL_RE.fullmatch(model):
        return None
    return provider, model


def validate_routing_chains(value: Any, *, base: dict[str, Any] | None = None) -> dict[str, list[str]] | None:
    """Validate/normalise a routing-chains mapping.

    ``value`` must be a mapping whose keys are only known task classes and
    whose values are lists of valid ``provider:model`` strings. Invalid shapes
    or entries return ``None`` (caller keeps the previous settings safely).
    Missing classes are filled with empty lists; ``base`` optionally supplies
    previous valid chains for partial updates.
    """
    if not isinstance(value, dict):
        return None
    result = default_routing_chains()
    if isinstance(base, dict):
        for task_class in TASK_CLASSES:
            existing = base.get(task_class)
            if isinstance(existing, list):
                cleaned: list[str] = []
                for item in existing:
                    parsed = parse_chain_entry(item)
                    if parsed is None:
                        continue
                    canonical = item.strip()
                    if canonical not in cleaned:
                        cleaned.append(canonical)
                result[task_class] = cleaned[:DEFAULT_CHAIN_LIMIT]
    for key, items in value.items():
        if key not in TASK_CLASSES:
            return None
        if not isinstance(items, (list, tuple)):
            return None
        cleaned = []
        for item in items:
            parsed = parse_chain_entry(item)
            if parsed is None:
                return None
            canonical = item.strip()
            if canonical not in cleaned:
                cleaned.append(canonical)
        if len(cleaned) > DEFAULT_CHAIN_LIMIT:
            return None
        result[key] = cleaned
    return result


def chain_entry_available(router: Any, provider_id: str, model_id: str) -> bool:
    """Whether a chain entry can be used with the current model router.

    The provider must be registered. If the provider publishes an explicit
    model list (for example ``default_models`` from provider configuration),
    the model must be in it; dynamic providers without a static list are
    accepted as configured.
    """
    providers_fn = getattr(router, "providers", None)
    providers = providers_fn() if callable(providers_fn) else {}
    if not isinstance(providers, dict) or provider_id not in providers:
        return False
    provider = providers[provider_id]
    for attr in ("default_models", "models"):
        value = getattr(provider, attr, None)
        known: set[str] = set()
        if isinstance(value, dict) and value:
            known = {str(k) for k in value.keys()}
        elif isinstance(value, (list, tuple, set)) and value:
            known = {str(x) for x in value}
        if known and model_id not in known:
            return False
    return True


def select_chain_entry(router: Any, chains: Any, task_class: str) -> tuple[str, str] | None:
    """Pick the first available ``provider:model`` from the class chain."""
    if not isinstance(chains, dict):
        return None
    entries = chains.get(task_class)
    if not isinstance(entries, (list, tuple)):
        return None
    for entry in entries:
        parsed = parse_chain_entry(entry)
        if parsed is None:
            continue
        provider_id, model_id = parsed
        if chain_entry_available(router, provider_id, model_id):
            return provider_id, model_id
    return None


# ---------------------------------------------------------------- classification
@dataclass
class TaskRouteDecision:
    task_class: str
    reason: str
    matched_signals: list[str] = field(default_factory=list)

    @property
    def signals(self) -> list[str]:
        return list(self.matched_signals)

    @property
    def matched(self) -> list[str]:
        return list(self.matched_signals)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_class": self.task_class,
            "reason": self.reason,
            "matched_signals": list(self.matched_signals),
        }


# Class names are deliberately KAI's own; do not copy names or prompt text from
# another project. Order below is the deterministic tie-break priority.
_CLASS_PRIORITY: tuple[str, ...] = ("code", "research", "summarize", "tools-heavy", "chat")


def _contains_term(norm_text: str, term: str) -> bool:
    term_norm = normalize_arabic(term)
    if not term_norm:
        return False
    if re.search(r"[a-z]", term_norm):
        pattern = r"(?<![a-z0-9])" + re.escape(term_norm) + r"(?![a-z0-9])"
        return re.search(pattern, norm_text) is not None
    return term_norm in norm_text


# (class, label, weight, terms) — each matched term contributes once.
_TERM_RULES: list[tuple[str, str, int, tuple[str, ...]]] = [
    # code (Arabic)
    ("code", "ar:كود", 5, ("كود",)),
    ("code", "ar:برمجة", 4, ("برمجة", "برمجي", "برمجياً")),
    ("code", "ar:بايثون", 4, ("بايثون", "جافاسكربت", "جافا", "سكربت")),
    ("code", "ar:دالة/كلاس", 4, ("دالة", "دوال", "كلاس", "متغير", "متغيرات")),
    ("code", "ar:خوارزمية", 3, ("خوارزمية", "خوارزميات",)),
    ("code", "ar:تصحيح برمجي", 5, ("خطأ برمجي", "تصحيح الأخطاء", "ديباج", "دي باج", "شيفرة")),
    # code (English)
    ("code", "en:programming", 4, ("programming", "program", "algorithm", "refactor", "compile")),
    ("code", "en:code", 5, ("code", "source code", "debug", "debugging", "traceback", "stack trace")),
    ("code", "en:keywords", 4, ("def", "class", "function", "import", "return", "async", "await",
                                "const", "let", "var", "exception", "syntaxerror", "typeerror",
                                "python", "javascript", "typescript", "java", "sql", "bug", "error")),
    ("code", "en:dev-tools", 3, ("pytest", "npm", "git diff", "unit test", "unit tests")),
    # research (Arabic)
    ("research", "ar:ابحث", 4, ("ابحث", "بحث", "استطلاع",)),
    ("research", "ar:مصادر", 5, ("مصادر", "مصدر", "مراجع", "مرجع",)),
    ("research", "ar:تحقق", 5, ("تحقق", "تحقق من", "التحقق من المعلومات", "تأكد من المعلومات")),
    ("research", "ar:دراسة/مقال", 3, ("دراسة", "مقال", "مقالات", "حقائق", "أدلة")),
    ("research", "ar:اجمع معلومات", 4, ("اجمع معلومات", "قارن بين", "معلومات موثوقة")),
    # research (English)
    ("research", "en:research", 5, ("research", "investigate", "survey", "literature")),
    ("research", "en:search", 4, ("search for", "look up", "lookup", "find information", "search")),
    ("research", "en:sources", 5, ("sources", "source", "cite", "citation", "references", "references list")),
    ("research", "en:verify", 5, ("verify", "fact-check", "fact check", "cross-check")),
    # summarize (Arabic)
    ("summarize", "ar:لخص", 5, ("لخص", "تلخيص", "ملخص", "ملخصات")),
    ("summarize", "ar:اختصر", 5, ("اختصر", "اختصر لي", "خلاصة", "خلاصه", "باختصار")),
    ("summarize", "ar:موجز", 4, ("موجز", "اجعله قصيراً", "اجعله قصير")),
    # summarize (English)
    ("summarize", "en:summarize", 5, ("summarize", "summarise", "summary", "summaries", "summarization")),
    ("summarize", "en:condense", 4, ("condense", "shorten", "recap", "tl;dr", "tldr", "briefly summarize")),
    # tools-heavy (Arabic)
    ("tools-heavy", "ar:ملفات", 4, ("ملف", "ملفات", "مجلد", "مجلدات", "اقرأ", "اقرا", "اكتب", "احفظ")),
    ("tools-heavy", "ar:تنفيذ", 4, ("نفذ", "نفّذ", "تنفيذ", "شغل", "شغّل", "أمر الطرفية", "الطرفية")),
    ("tools-heavy", "ar:أدوات", 5, ("الأداة", "أداة", "أدوات", "استخدم أداة", "استخدم الأداة")),
    ("tools-heavy", "ar:بحث ويب", 5, ("بحث ويب", "الويب", "تصفح", "افتح الرابط", "افتح")),
    ("tools-heavy", "ar:مهام متعددة", 5, ("مهام متعددة", "عدة مهام", "مهمتين", "خطوات متعددة", "دفعة واحدة")),
    ("tools-heavy", "ar:تشغيل", 3, ("اختبر", "الاختبارات", "اختبارات", "حمّل", "ثبت", "ثبّت")),
    # tools-heavy (English)
    ("tools-heavy", "en:files", 4, ("file", "files", "folder", "directory", "read file", "write file", "save")),
    ("tools-heavy", "en:execute", 4, ("run", "execute", "command", "shell", "terminal", "run tests", "tests")),
    ("tools-heavy", "en:tools", 5, ("tool", "tools", "use tool", "use the tool")),
    ("tools-heavy", "en:web", 5, ("web search", "search the web", "browse", "open url", "download", "install", "web")),
    ("tools-heavy", "en:multi-task", 5, ("multiple tasks", "several tasks", "parallel tasks", "parallel", "batch")),
]

_CODE_FENCE_RE = re.compile(r"```|~~~")
_INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
_CODE_EXT_RE = re.compile(
    r"(?<![A-Za-z0-9_])[A-Za-z0-9_./-]+\.(?:py|js|ts|tsx|jsx|java|cpp|cc|h|rs|go|rb|php|cs|sh|ps1|sql|html|css)\b",
    re.IGNORECASE,
)


class TaskRouter:
    """Deterministic heuristics classifier for KAI task classes."""

    @staticmethod
    def classify(text: Any) -> TaskRouteDecision:
        raw = "" if text is None else str(text)
        norm = normalize_arabic(raw)
        scores: dict[str, int] = {cls: 0 for cls in TASK_CLASSES}
        signals: dict[str, list[str]] = {cls: [] for cls in TASK_CLASSES}

        def add_signal(cls: str, signal: str) -> None:
            if signal not in signals[cls]:
                signals[cls].append(signal)

        def add_weight(cls: str, weight: int) -> None:
            scores[cls] += weight

        # Strong raw-code signals (need punctuation that normalisation removes).
        if _CODE_FENCE_RE.search(raw):
            add_signal("code", "fence:```")
            add_weight("code", 10)
        if _INLINE_CODE_RE.search(raw):
            add_signal("code", "inline-code")
            add_weight("code", 5)
        if _CODE_EXT_RE.search(raw):
            add_signal("code", "code-extension")
            add_weight("code", 6)

        for cls, _label, weight, terms in _TERM_RULES:
            matched_terms = [term for term in terms if _contains_term(norm, term)]
            if matched_terms:
                for term in matched_terms:
                    add_signal(cls, term)
                add_weight(cls, weight)

        winner = "chat"
        best_score = -1
        for cls in _CLASS_PRIORITY:
            score = scores.get(cls, 0)
            if score > best_score:
                best_score = score
                winner = cls
        if best_score <= 0:
            return TaskRouteDecision(
                task_class="chat",
                reason="no strong task signals; default chat",
                matched_signals=[],
            )
        matched = list(signals[winner])
        reason = f"matched {winner} signals: " + ", ".join(matched[:6])
        return TaskRouteDecision(task_class=winner, reason=reason, matched_signals=matched)

    @staticmethod
    def route(text: Any) -> TaskRouteDecision:
        return TaskRouter.classify(text)

    def __call__(self, text: Any) -> TaskRouteDecision:
        return self.classify(text)


# Module-level alias so callers can import RouteDecision from this module
# without colliding with the skills router's RouteDecision at package level.
RouteDecision = TaskRouteDecision

_DEFAULT_ROUTER = TaskRouter()


def classify(text: Any) -> TaskRouteDecision:
    return _DEFAULT_ROUTER.classify(text)


classify_text = classify
route = classify

__all__ = [
    "TASK_CLASSES",
    "DEFAULT_CHAIN_LIMIT",
    "TaskRouteDecision",
    "RouteDecision",
    "TaskRouter",
    "classify",
    "classify_text",
    "route",
    "default_routing_chains",
    "parse_chain_entry",
    "validate_routing_chains",
    "chain_entry_available",
    "select_chain_entry",
]
