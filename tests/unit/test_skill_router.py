"""Deterministic skill router tests: Arabic/English, triggers, BM25, thresholds."""
from __future__ import annotations

import json

import yaml

from kai_core import RouteDecision, SkillRouter, normalize_arabic, route_skills, tokenize
from kai_skills import SkillsRegistry
from kai_skills.paths import builtin_skills_dir
from kai_tools import create_default_registry


def make_registry(tmp_path):
    user = tmp_path / "skills"
    user.mkdir(parents=True, exist_ok=True)
    return SkillsRegistry([builtin_skills_dir(), user], known_tools=create_default_registry().names())


def write_skill(root, name, *, description, triggers=None, tags=None, tools=None,
                body="اتبع هذه الخطوات بدقة ثم تحقق من النتيجة قبل الإجابة.", category="tests", source=None):
    folder = root / category / name
    folder.mkdir(parents=True, exist_ok=True)
    meta = {
        "name": name, "version": "1.0.0", "description": description,
        "tools": list(tools if tools is not None else ["file_manager"]),
        "tags": list(tags or []), "triggers": list(triggers or []),
        "category": category, "author": "KAI", "license": "Apache-2.0",
    }
    if source:
        meta["source"] = source
    text = "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip() + "\n---\n\n"
    text += f"# {name}\n\n{body}\n"
    (folder / "SKILL.md").write_text(text, encoding="utf-8")
    return folder


class FakeSkill:
    def __init__(self, name, description, tags=(), triggers=(), source="local"):
        self.name = name
        self.description = description
        self.tags = list(tags)
        self.triggers = list(triggers)
        self.source = source
        self.source_trusted = source in ("", "local", "builtin", "github")


# ---------------------------------------------------------------- normalisation
def test_arabic_normalisation_rules():
    assert normalize_arabic("لَخِّصْ يَوْمِي") == "لخص يومي"
    assert normalize_arabic("أَعِدْ صِيَاغَةَ النَّصِّ") == "اعد صياغه النص"
    assert normalize_arabic("ـمُتَابَعَةـ") == "متابعه"
    assert normalize_arabic("عَلَى") == "علي"
    assert normalize_arabic("اختباراً") == "اختبار"
    assert normalize_arabic("  اختباراتٌ   كَثيرة!! ") == "اختبارات كثيره"
    assert normalize_arabic("Daily_Digest!") == "daily digest"
    assert tokenize("لَخِّصْ يَوْمِي 123") == ["لخص", "يومي", "123"]
    assert normalize_arabic("") == "" and tokenize(None) == []


# ---------------------------------------------------------------- Arabic / English routing
def test_arabic_triggers_route_to_expected_builtin(tmp_path):
    reg = make_registry(tmp_path)
    router = SkillRouter(reg)
    cases = [
        ("لخّص يومي من فضلك", "daily-digest"),
        ("أَعِدْ صِيَاغَة النَّص", "arabic-style"),
        ("راجع الكود", "code-review"),
        ("رتّب الملفات", "file-tidy"),
        ("حلل ملف CSV", "data-insights"),
        ("جهّز الإصدار", "release-notes"),
        ("اكتب اختباراً جديداً", "test-authoring"),
        ("ساعدني في فرز البريد", "mail-sorter"),
    ]
    for query, expected in cases:
        decision = router.route(query)
        assert isinstance(decision, RouteDecision)
        assert decision.action == "load_one", (query, decision.to_dict())
        assert decision.decision == decision.action and decision.kind == decision.action
        assert decision.skill == expected
        assert decision.candidates and decision.candidates[0].name == expected
        assert decision.candidates[0].matched_triggers
        assert decision.candidates[0].matched_by in ("trigger", "trigger+bm25")
        assert decision.score > 0 and decision.margin > 0
        assert decision.reason
        # deterministic repeat
        again = router.route(query)
        assert again.to_dict() == decision.to_dict()


def test_english_triggers_route_and_are_case_insensitive(tmp_path):
    reg = make_registry(tmp_path)
    router = SkillRouter(reg)
    cases = [
        ("Please do a CODE REVIEW on this file", "code-review"),
        ("write release notes for v1.2", "release-notes"),
        ("can you make a daily digest", "daily-digest"),
        ("I need a learning plan for Python", "learning-plan"),
        ("prepare meeting minutes from these notes", "meeting-minutes"),
    ]
    for query, expected in cases:
        decision = router.route(query)
        assert decision.action == "load_one", (query, decision.to_dict())
        assert decision.skill == expected
        assert decision.candidates[0].matched_triggers


def test_conjunction_and_definite_article_variants_match(tmp_path):
    root = tmp_path / "skills"
    write_skill(root, "budget-helper", description="يبني ميزانية شهرية بسيطة",
                triggers=["ميزانية شهرية"], tags=["ميزانية"])
    reg = SkillsRegistry([root], known_tools=create_default_registry().names())
    decision = SkillRouter(reg).route("أريد الميزانية الشهرية")
    assert decision.action == "load_one"
    assert decision.skill == "budget-helper"
    assert decision.candidates[0].matched_triggers == ("ميزانية شهرية",)


# ---------------------------------------------------------------- BM25-only and thresholds
def test_bm25_routes_without_trigger_and_respects_thresholds():
    skills = [
        FakeSkill("sales-analyzer", "يحلل مبيعات المتاجر الإلكترونية ويستخرج مؤشرات الأداء",
                  tags=["مبيعات", "متاجر", "تحليل"]),
        FakeSkill("invoice-writer", "يصدر فواتير ضريبية بصيغة PDF", tags=["فواتير", "محاسبة"]),
        FakeSkill("garden-guide", "دليل العناية بالنباتات المنزلية", tags=["نباتات", "حديقة"]),
    ]
    router = SkillRouter(skills)
    decision = router.route("مبيعات المتاجر الإلكترونية")
    assert decision.action == "load_one"
    assert decision.skill == "sales-analyzer"
    assert decision.candidates[0].matched_by == "bm25"
    assert decision.candidates[0].matched_triggers == ()
    assert len(decision.candidates[0].matched_terms) >= 2

    # A single generic term is not enough confidence.
    assert router.route("مبيعات").action == "none"
    # Irrelevant query is none, never a random pick.
    assert router.route("وصفة كعك بالشوكولاتة").action == "none"
    # Two clear lexical terms are enough for a confident BM25 match.
    moderate = router.route("فواتير ضريبية")
    assert moderate.action == "load_one" and moderate.skill == "invoice-writer"
    assert moderate.candidates[0].matched_by == "bm25"

    # Explicit thresholds are honoured and allow callers to tune strictness.
    strict = SkillRouter(skills, bm25_load_threshold=99.0, suggest_threshold=99.0)
    assert strict.route("مبيعات المتاجر الإلكترونية").action == "none"
    strict_suggest = SkillRouter(skills, bm25_load_threshold=99.0)
    suggest = strict_suggest.route("فواتير ضريبية")
    assert suggest.action == "suggest" and suggest.skill is None
    assert suggest.candidates[0].name == "invoice-writer"
    assert strict_suggest.route("مبيعات المتاجر الإلكترونية").action == "suggest"
    loose = SkillRouter(skills, bm25_load_threshold=1.0, suggest_threshold=0.5, margin=0.0)
    assert loose.route("مبيعات").action in ("load_one", "suggest")


def test_conflict_returns_suggest_with_at_most_three_candidates(tmp_path):
    reg = make_registry(tmp_path)
    router = SkillRouter(reg)
    for query in ("راجع الكود واكتب اختبار", "راجع الكود ثم اكتب اختبار"):
        decision = router.route(query)
        assert decision.action == "suggest", decision.to_dict()
        assert decision.skill is None
        assert 2 <= len(decision.candidates) <= 3
        names = decision.names
        assert "code-review" in names and "test-authoring" in names
        assert len(names) <= 3
        assert "ambiguous" in decision.reason
        assert decision.candidates[0].matched_triggers
        assert decision.candidates[1].matched_triggers


def test_many_equal_candidates_capped_and_deterministic(tmp_path):
    root = tmp_path / "skills"
    for name in ("zeta-helper", "alpha-helper", "mid-helper", "beta-helper", "omega-helper"):
        write_skill(root, name, description="يساعد في إعداد ميزانية واضحة",
                    triggers=["ميزانية"], tags=["ميزانية"])
    reg = SkillsRegistry([root], known_tools=create_default_registry().names())
    router = SkillRouter(reg, max_suggestions=3)
    decision = router.route("أحتاج ميزانية")
    assert decision.action == "suggest"
    assert decision.skill is None
    assert len(decision.candidates) == 3
    # ties are sorted by name ascending
    assert [c.name for c in decision.candidates] == ["alpha-helper", "beta-helper", "mid-helper"]
    assert router.route("أحتاج ميزانية").to_dict() == decision.to_dict()
    assert SkillRouter(reg, max_suggestions=1).route("أحتاج ميزانية").names == ["alpha-helper"]


def test_empty_query_no_provider_and_no_skills():
    assert SkillRouter(None).route("لخص يومي").action == "none"
    assert SkillRouter([]).route("لخص يومي").action == "none"
    assert SkillRouter([FakeSkill("a-skill", "وصف")]).route("").action == "none"
    assert SkillRouter([FakeSkill("a-skill", "وصف")]).route("!!! ...").action == "none"
    decision = route_skills("لخص يومي", None)
    assert decision.action == "none"


# ---------------------------------------------------------------- exclusions & filters
def test_disabled_and_revoked_skills_are_excluded(tmp_path):
    root = tmp_path / "skills"
    write_skill(root, "secret-trigger", description="مهارة خاصة",
                triggers=["كلمة إطلاق فريدة"], tags=["فريدة"])
    reg = SkillsRegistry([root], known_tools=create_default_registry().names(),
                         disabled_path=tmp_path / "disabled_skills.json")
    router = SkillRouter(reg)
    assert router.route("كلمة إطلاق فريدة").action == "load_one"

    reg.disable("secret-trigger")
    assert router.route("كلمة إطلاق فريدة").action == "none"
    assert "secret-trigger" not in router.route("كلمة إطلاق فريدة").names

    reg.enable("secret-trigger")
    assert router.route("كلمة إطلاق فريدة").action == "load_one"

    revoked_path = tmp_path / "revoked_skills.json"
    revoked_path.write_text(json.dumps({"schema": 1, "revoked": [
        {"name": "secret-trigger", "reason": "اختبار السحب"},
    ]}, ensure_ascii=False), encoding="utf-8")
    reg.configure_revocations(revoked_path=revoked_path)
    decision = router.route("كلمة إطلاق فريدة")
    assert decision.action == "none"
    assert "secret-trigger" not in decision.names


def test_untrusted_source_is_excluded_from_router():
    trusted = FakeSkill("trusted-skill", "يساعد في تلخيص التقارير", triggers=["لخص التقرير"])
    untrusted = FakeSkill("untrusted-skill", "يساعد في تلخيص التقارير", triggers=["لخص التقرير"], source="clawhub")
    router = SkillRouter([trusted, untrusted])
    decision = router.route("لخص التقرير")
    assert decision.action == "load_one"
    assert decision.skill == "trusted-skill"
    assert "untrusted-skill" not in decision.names

    only_untrusted = SkillRouter([untrusted])
    assert only_untrusted.route("لخص التقرير").action == "none"


def test_builtin_registry_router_excludes_disabled(tmp_path):
    reg = make_registry(tmp_path)
    router = SkillRouter(reg)
    reg.disable("daily-digest")
    decision = router.route("لخص يومي من فضلك")
    assert decision.action != "load_one" or decision.skill != "daily-digest"
    assert "daily-digest" not in decision.names
