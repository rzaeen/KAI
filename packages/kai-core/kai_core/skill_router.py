"""Deterministic Arabic/English skill router for KAI.

The router selects at most one skill automatically when the match is clearly
confident, asks the user to choose (``suggest`` with up to three candidates)
when the result is ambiguous, and otherwise returns ``none``. It never uses a
model call, randomness or hidden state:

1. Arabic/English text is normalised (tashkeel, tatweel, hamza forms, ta
   marbuta and alef maqsura are folded).
2. Declared ``triggers`` phrases get a high weight when they occur in the
   query after normalisation.
3. A small BM25 ranking over the skill name, description, tags and triggers
   adds a lexical score for queries that do not match a trigger verbatim.
4. A confidence threshold and a margin over the runner-up decide between
   ``load_one`` / ``suggest`` / ``none``. Disabled, revoked and untrusted
   skills are excluded before scoring.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Iterable

# Arabic diacritics (harakat, tanween, shadda, sukun, superscript alef, etc.)
_ARABIC_DIACRITICS_RE = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
_TATWEEL = "\u0640"
_TOKEN_RE = re.compile(r"[a-z0-9\u0600-\u06FF]+", re.UNICODE)
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

# Common function words ignored by BM25 (trigger phrase matching still uses the
# full normalised query so multi-word triggers with prepositions keep working).
_STOPWORDS = frozenset("""
ما ماذا من في علي عن الي هذا هذه ذلك تلك هو هي هم هن انا انت انتم نحن كان كانت يكون هل لم لن قد ثم او و ف لا لماذا كيف متي اين اي كل بعض مع عند بين حتي اذا ان أريد اريد please
a an the is are was were be to of in on for and or with this that these those please can could you do does did me my i it its what how why when where at by from as about into should would will
""".split())

# Fold hamza/alef/teh-marbuta/alef-maqsura variants to their bare forms.
_FOLD_TABLE = str.maketrans({
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
    "ؤ": "و", "ئ": "ي",
    "ة": "ه", "ى": "ي", "ء": "",
})

DEFAULT_LOAD_THRESHOLD = 6.0
DEFAULT_BM25_LOAD_THRESHOLD = 3.8
DEFAULT_SUGGEST_THRESHOLD = 2.5
DEFAULT_MARGIN = 1.8
DEFAULT_RELATIVE_MARGIN = 0.12
DEFAULT_MAX_SUGGESTIONS = 3
DEFAULT_TRIGGER_WEIGHT = 10.0
DEFAULT_TRIGGER_TOKEN_BONUS = 0.4
DEFAULT_TRIGGER_BONUS_CAP = 2.0
DEFAULT_BM25_K1 = 1.2
DEFAULT_BM25_B = 0.75


def normalize_arabic(text: Any) -> str:
    """Normalise Arabic/English text for deterministic matching.

    - NFKC + lower-case
    - remove tashkeel/diacritics and tatweel
    - fold أ/إ/آ/ٱ -> ا, ؤ -> و, ئ -> ي, ة -> ه, ى -> ي
    - collapse whitespace and strip punctuation
    """
    if text is None:
        return ""
    value = unicodedata.normalize("NFKC", str(text)).lower()
    value = value.translate(_ARABIC_DIGITS).translate(_FOLD_TABLE)
    # Drop the accusative tanween alif (اختباراً -> اختبار) before stripping marks.
    value = re.sub(r"\u0627\u064B|\u064B\u0627", "", value)
    value = _ARABIC_DIACRITICS_RE.sub("", value)
    value = value.replace(_TATWEEL, "")
    # Keep letters/digits from Arabic + Latin blocks; everything else is a separator.
    value = re.sub(r"[^0-9a-z\u0600-\u06FF]+", " ", value)
    return " ".join(value.split())


# Common public alias
normalize_text = normalize_arabic


def tokenize(text: Any) -> list[str]:
    """Return normalised tokens (Arabic/Latin letters and digits)."""
    norm = normalize_arabic(text)
    if not norm:
        return []
    return _TOKEN_RE.findall(norm)


def _content_tokens(text: Any) -> list[str]:
    return [t for t in tokenize(text) if t not in _STOPWORDS]


def _strip_conjunction(token: str) -> str:
    """Fold the common Arabic conjunction prefix و/ف for matching variants."""
    if len(token) > 3 and token[0] in ("و", "ف") and token[1:] not in _STOPWORDS:
        return token[1:]
    return token


def _strip_article(token: str) -> str:
    """Fold the Arabic definite article ال for matching variants."""
    if len(token) > 3 and token.startswith("ال"):
        return token[2:]
    return token


def _token_variants(token: str) -> list[str]:
    out = [token]
    for candidate in (_strip_conjunction(token), _strip_article(_strip_conjunction(token)), _strip_article(token)):
        if candidate and candidate not in out:
            out.append(candidate)
    return out


def _expand_tokens(tokens: Iterable[str]) -> list[str]:
    out: list[str] = []
    for tok in tokens:
        out.extend(_token_variants(tok))
    return out


def _phrase_variants(normalized_phrase: str) -> tuple[str, ...]:
    words = normalized_phrase.split()
    if not words:
        return ()
    candidates = [" ".join(words)]
    for fn in (
        lambda t: _strip_conjunction(t),
        lambda t: _strip_article(t),
        lambda t: _strip_article(_strip_conjunction(t)),
    ):
        candidate = " ".join(fn(w) for w in words)
        if candidate and candidate not in candidates:
            candidates.append(candidate)
    return tuple(candidates)


def _is_trusted_source(source: Any) -> bool:
    s = str(source or "").strip().lower()
    if s in ("", "builtin", "local", "github"):
        return True
    return s.startswith(("https://github.com/", "http://github.com/", "git@github.com:"))


def _field(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


@dataclass(frozen=True)
class SkillCandidate:
    name: str
    score: float
    bm25: float = 0.0
    trigger_score: float = 0.0
    matched_triggers: tuple[str, ...] = ()
    matched_terms: tuple[str, ...] = ()
    matched_by: str = "bm25"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "score": round(self.score, 4),
            "bm25": round(self.bm25, 4),
            "trigger_score": round(self.trigger_score, 4),
            "matched_triggers": list(self.matched_triggers),
            "matched_terms": list(self.matched_terms),
            "matched_by": self.matched_by,
        }


@dataclass
class RouteDecision:
    action: str
    query: str
    skill: str | None = None
    candidates: list[SkillCandidate] = field(default_factory=list)
    score: float = 0.0
    margin: float = 0.0
    reason: str = ""

    @property
    def decision(self) -> str:
        return self.action

    @property
    def kind(self) -> str:
        return self.action

    @property
    def names(self) -> list[str]:
        return [c.name for c in self.candidates]

    @property
    def skill_names(self) -> list[str]:
        return self.names

    @property
    def mode(self) -> str:
        return self.action

    @property
    def outcome(self) -> str:
        return self.action

    @property
    def skill_name(self) -> str | None:
        return self.skill

    @property
    def selected(self) -> str | None:
        return self.skill

    def __getitem__(self, key: str) -> Any:
        return self.to_dict()[key]

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "decision": self.action,
            "query": self.query,
            "skill": self.skill,
            "candidates": [c.to_dict() for c in self.candidates],
            "names": self.names,
            "score": round(self.score, 4),
            "margin": round(self.margin, 4),
            "reason": self.reason,
        }


@dataclass
class _RouterDoc:
    name: str
    tf: Counter[str]
    length: int
    triggers: list[tuple[tuple[str, ...], str]]  # (normalised phrase variants, original phrase)
    norm_text: str


class SkillRouter:
    """Deterministic router over a skill provider (for example SkillsRegistry)."""

    def __init__(
        self,
        provider: Any | None = None,
        *,
        load_threshold: float = DEFAULT_LOAD_THRESHOLD,
        bm25_load_threshold: float = DEFAULT_BM25_LOAD_THRESHOLD,
        suggest_threshold: float = DEFAULT_SUGGEST_THRESHOLD,
        margin: float = DEFAULT_MARGIN,
        relative_margin: float = DEFAULT_RELATIVE_MARGIN,
        max_suggestions: int = DEFAULT_MAX_SUGGESTIONS,
        k1: float = DEFAULT_BM25_K1,
        b: float = DEFAULT_BM25_B,
        trigger_weight: float = DEFAULT_TRIGGER_WEIGHT,
        trigger_token_bonus: float = DEFAULT_TRIGGER_TOKEN_BONUS,
        trigger_bonus_cap: float = DEFAULT_TRIGGER_BONUS_CAP,
        bm25_weight: float = 1.0,
    ) -> None:
        self.provider = provider
        self.load_threshold = float(load_threshold)
        self.bm25_load_threshold = float(bm25_load_threshold)
        self.suggest_threshold = float(suggest_threshold)
        self.margin = float(margin)
        self.relative_margin = float(relative_margin)
        self.max_suggestions = max(1, int(max_suggestions))
        self.k1 = float(k1)
        self.b = float(b)
        self.trigger_weight = float(trigger_weight)
        self.trigger_token_bonus = float(trigger_token_bonus)
        self.trigger_bonus_cap = float(trigger_bonus_cap)
        self.bm25_weight = float(bm25_weight)

    # ------------------------------------------------------------ provider access
    def _provider_skills(self) -> Iterable[Any]:
        provider = self.provider
        if provider is None:
            return []
        if isinstance(provider, dict):
            return list(provider.values())
        if isinstance(provider, (list, tuple, set)):
            return list(provider)
        all_fn = getattr(provider, "all", None)
        if callable(all_fn):
            try:
                return list(all_fn())
            except Exception:
                return []
        names_fn = getattr(provider, "names", None)
        get_fn = getattr(provider, "get", None)
        if callable(names_fn) and callable(get_fn):
            out = []
            for name in names_fn():
                try:
                    skill = get_fn(name)
                except Exception:
                    skill = None
                if skill is not None:
                    out.append(skill)
            return out
        list_fn = getattr(provider, "list", None)
        if callable(list_fn):
            try:
                value = list_fn()
                if isinstance(value, list):
                    return value
            except Exception:
                pass
        skills_attr = getattr(provider, "skills", None)
        if isinstance(skills_attr, (list, tuple, dict)):
            return list(skills_attr.values()) if isinstance(skills_attr, dict) else list(skills_attr)
        return []

    def _eligible_skills(self) -> list[Any]:
        provider = self.provider
        out: list[Any] = []
        for skill in self._provider_skills():
            name = str(_field(skill, "name", "") or "")
            if not name:
                continue
            trusted_attr = _field(skill, "source_trusted", None)
            trusted = bool(trusted_attr) if trusted_attr is not None else _is_trusted_source(_field(skill, "source", ""))
            if not trusted:
                continue
            for method_name in ("is_disabled", "is_revoked"):
                fn = getattr(provider, method_name, None)
                if callable(fn):
                    try:
                        if fn(name):
                            break
                    except Exception:
                        pass
            else:
                out.append(skill)
        return out

    # ------------------------------------------------------------ corpus
    @staticmethod
    def _build_doc(skill: Any) -> _RouterDoc | None:
        name = str(_field(skill, "name", "") or "").strip()
        if not name:
            return None
        description = str(_field(skill, "description", "") or "")
        tags = _field(skill, "tags", []) or []
        triggers_raw = _field(skill, "triggers", []) or []
        if isinstance(tags, str):
            tags = [tags]
        if isinstance(triggers_raw, str):
            triggers_raw = [triggers_raw]

        tf: Counter[str] = Counter()
        # Field weights: name 3, description 2, tags 2, triggers 3.
        for tok in _expand_tokens(_content_tokens(name.replace("-", " ").replace("_", " "))):
            tf[tok] += 3
        for tok in _expand_tokens(_content_tokens(description)):
            tf[tok] += 2
        for tag in tags:
            for tok in _expand_tokens(_content_tokens(tag)):
                tf[tok] += 2
        triggers: list[tuple[tuple[str, ...], str]] = []
        for raw in triggers_raw:
            phrase = normalize_arabic(raw)
            if not phrase:
                continue
            for tok in _expand_tokens(_content_tokens(raw)):
                tf[tok] += 3
            triggers.append((_phrase_variants(phrase), str(raw).strip()))
        length = sum(tf.values())
        if length <= 0:
            # A skill with no searchable text still exists; give it a tiny length.
            length = 1
        return _RouterDoc(
            name=name, tf=tf, length=length, triggers=triggers,
            norm_text=normalize_arabic(" ".join([name.replace("-", " "), description, " ".join(str(t) for t in tags)])),
        )

    # ------------------------------------------------------------ scoring
    def route(self, query: str) -> RouteDecision:
        raw_query = "" if query is None else str(query)
        norm_query = normalize_arabic(raw_query)
        raw_tokens = tokenize(raw_query)
        q_tokens = [t for t in raw_tokens if t not in _STOPWORDS]
        if not norm_query or not q_tokens:
            return RouteDecision(action="none", query=raw_query, reason="empty query")
        # Include conjunction/article-stripped variants for matching and BM25.
        q_tokens = list(dict.fromkeys(_expand_tokens(q_tokens)))

        docs: list[_RouterDoc] = []
        for skill in self._eligible_skills():
            doc = self._build_doc(skill)
            if doc is not None:
                docs.append(doc)
        if not docs:
            return RouteDecision(action="none", query=raw_query, reason="no eligible skills")

        n_docs = len(docs)
        avgdl = sum(d.length for d in docs) / max(1, n_docs)
        df: Counter[str] = Counter()
        for doc in docs:
            for term in set(doc.tf):
                df[term] += 1
        idf: dict[str, float] = {}
        for term in set(q_tokens):
            f = df.get(term, 0)
            # BM25+ style positive idf so common terms never become negative.
            idf[term] = math.log(1.0 + (n_docs - f + 0.5) / (f + 0.5))
        q_counts = Counter(q_tokens)

        padded_queries = [f" {variant} " for variant in _phrase_variants(norm_query)]
        scored: list[SkillCandidate] = []
        for doc in docs:
            bm25 = 0.0
            matched_terms: list[str] = []
            for term, qtf in q_counts.items():
                tf_val = doc.tf.get(term, 0)
                if not tf_val:
                    continue
                denom = tf_val + self.k1 * (1.0 - self.b + self.b * (doc.length / avgdl))
                if denom <= 0:
                    continue
                bm25 += qtf * idf.get(term, 0.0) * (tf_val * (self.k1 + 1.0) / denom)
                if term not in matched_terms:
                    matched_terms.append(term)
            matched: list[str] = []
            for phrase_variants, original in doc.triggers:
                if any(
                    f" {phrase} " in padded_query
                    for phrase in phrase_variants
                    for padded_query in padded_queries
                ):
                    matched.append(original)
            trigger_score = 0.0
            for phrase in matched:
                toks = tokenize(phrase)
                bonus = min(self.trigger_bonus_cap, self.trigger_token_bonus * len(toks))
                trigger_score += self.trigger_weight + bonus
            score = trigger_score + self.bm25_weight * bm25
            if score <= 0:
                continue
            if matched and bm25 > 0:
                matched_by = "trigger+bm25"
            elif matched:
                matched_by = "trigger"
            else:
                matched_by = "bm25"
            scored.append(SkillCandidate(
                name=doc.name,
                score=score,
                bm25=bm25,
                trigger_score=trigger_score,
                matched_triggers=tuple(matched),
                matched_terms=tuple(matched_terms),
                matched_by=matched_by,
            ))

        if not scored:
            return RouteDecision(action="none", query=raw_query, reason="no skill matched the query")

        # Deterministic ordering: higher score first, then name ascending.
        scored.sort(key=lambda c: (-c.score, c.name))
        top = scored[0]
        second = scored[1] if len(scored) > 1 else None
        margin = top.score - (second.score if second is not None else 0.0)
        needed_margin = max(self.margin, self.relative_margin * top.score)
        ambiguous = second is not None and second.score > 0 and margin < needed_margin
        # Two skills whose trigger phrases both occur in the query is a
        # multi-intent/ambiguous request unless one clearly dominates.
        if (
            second is not None
            and top.matched_triggers
            and second.matched_triggers
            and top.score < second.score * 1.45
        ):
            ambiguous = True

        trigger_confident = bool(top.matched_triggers) and top.score >= self.load_threshold
        bm25_confident = (
            not top.matched_triggers
            and top.bm25 >= self.bm25_load_threshold
            and len(top.matched_terms) >= 2
        )
        if (trigger_confident or bm25_confident) and not ambiguous:
            chosen = [c for c in scored[: self.max_suggestions]]
            reason = f"confident {top.matched_by} match"
            if top.matched_triggers:
                reason += ": " + ", ".join(top.matched_triggers[:2])
            return RouteDecision(
                action="load_one",
                query=raw_query,
                skill=top.name,
                candidates=chosen,
                score=top.score,
                margin=margin,
                reason=reason,
            )

        if top.score >= self.suggest_threshold:
            candidates = scored[: self.max_suggestions]
            if ambiguous:
                reason = "ambiguous match: top candidates are too close"
            else:
                reason = "moderate confidence: ask the user to choose"
            return RouteDecision(
                action="suggest",
                query=raw_query,
                skill=None,
                candidates=candidates,
                score=top.score,
                margin=margin,
                reason=reason,
            )

        return RouteDecision(
            action="none",
            query=raw_query,
            reason="best score below confidence threshold",
            score=top.score,
            margin=margin,
        )

    def route_skills(self, query: str) -> RouteDecision:
        return self.route(query)

    def match(self, query: str) -> RouteDecision:
        return self.route(query)

    def select(self, query: str) -> RouteDecision:
        return self.route(query)

    def __call__(self, query: str) -> RouteDecision:
        return self.route(query)


def route_skills(query: str, provider: Any | None = None, **options: Any) -> RouteDecision:
    """Convenience function: route one query with defaults or custom thresholds."""
    if isinstance(provider, SkillRouter) and not options:
        return provider.route(query)
    return SkillRouter(provider, **options).route(query)


# Short aliases for callers that prefer ``route(...)`` / ``route_skill(...)``.
route = route_skills
route_skill = route_skills

__all__ = [
    "DEFAULT_LOAD_THRESHOLD",
    "DEFAULT_BM25_LOAD_THRESHOLD",
    "DEFAULT_SUGGEST_THRESHOLD",
    "DEFAULT_MARGIN",
    "DEFAULT_MAX_SUGGESTIONS",
    "RouteDecision",
    "SkillCandidate",
    "SkillRouter",
    "route",
    "route_skills",
    "route_skill",
    "normalize_arabic",
    "normalize_text",
    "tokenize",
]
