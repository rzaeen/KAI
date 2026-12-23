"""Lightweight deterministic skill index for prompt injection.

The index lists every loadable skill with a short description (capped at 100
characters), category, tags and declared tools. It is rendered in a fixed
sorted order and always fits a token budget (default 1200, estimated
conservatively at ~3 characters per token for mixed Arabic/English text).

When the full entries do not fit, rendering degrades deterministically:
full entries -> compact entries -> names grouped by category -> trimmed name
list. The result never exceeds the requested budget.
"""
from __future__ import annotations

from typing import Any, Iterable

DEFAULT_INDEX_TOKEN_BUDGET = 1200
MAX_INDEX_DESCRIPTION = 100
DEFAULT_CATEGORY_LABEL = "core"


def estimate_index_tokens(text: str) -> int:
    if not text:
        return 0
    return len(text) // 3 + 1


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _short(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    if limit <= 1:
        return text[:limit]
    return text[: limit - 1].rstrip() + "…"


def _str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [_clean(v) for v in value if isinstance(v, str) and v.strip()]


def build_index_entries(skills: Iterable[Any]) -> list[dict[str, Any]]:
    """Build sorted, compact index entries from Skill objects (or mappings)."""
    entries: list[dict[str, Any]] = []
    for item in skills:
        if isinstance(item, dict):
            name = _clean(item.get("name"))
            description = _clean(item.get("description"))
            category = _clean(item.get("category")) or DEFAULT_CATEGORY_LABEL
            tags = _str_list(item.get("tags"))
            tools = _str_list(item.get("tools"))
        else:
            name = _clean(getattr(item, "name", ""))
            description = _clean(getattr(item, "description", ""))
            category = _clean(getattr(item, "category", "")) or DEFAULT_CATEGORY_LABEL
            tags = _str_list(getattr(item, "tags", []))
            tools = _str_list(getattr(item, "tools", []))
        if not name:
            continue
        entries.append({
            "name": name,
            "description": _short(description, MAX_INDEX_DESCRIPTION),
            "category": category,
            "tags": tags[:6],
            "tools": tools[:8],
        })
    entries.sort(key=lambda e: (e["category"], e["name"]))
    return entries


def _full_lines(entries: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for e in entries:
        parts = [f"- {e['name']} [{e['category']}] {e['description']}".rstrip()]
        if e["tags"]:
            parts.append("tags: " + ", ".join(e["tags"][:4]))
        if e["tools"]:
            parts.append("tools: " + ", ".join(e["tools"][:5]))
        lines.append(" | ".join(parts))
    return lines


def _compact_lines(entries: list[dict[str, Any]]) -> list[str]:
    return [
        f"- {e['name']} [{e['category']}] {_short(e['description'], 60)}".rstrip()
        for e in entries
    ]


def _grouped_lines(entries: list[dict[str, Any]]) -> list[str]:
    groups: dict[str, list[str]] = {}
    for e in entries:
        groups.setdefault(e["category"], []).append(e["name"])
    return [f"- {cat}: {', '.join(groups[cat])}" for cat in sorted(groups)]


def _fits(text: str, max_tokens: int) -> bool:
    return estimate_index_tokens(text) <= max_tokens


def _assemble(header: str, lines: list[str], max_tokens: int) -> str:
    text = "\n".join([header, *lines])
    return text


def _trim_line(header: str, lines: list[str], max_tokens: int, suffix: str = " …") -> str:
    """Trim lines one by one to fit the budget, always reporting truncation."""
    if not lines:
        return header if _fits(header, max_tokens) else _clip_to_budget(header, max_tokens)
    for count in range(len(lines), 0, -1):
        kept = list(lines[:count])
        omitted = len(lines) - count
        if omitted > 0:
            kept.append(f"... (+{omitted} more)")
        candidate = _assemble(header, kept, max_tokens)
        if _fits(candidate, max_tokens):
            return candidate
    # not even one full line fits: clip the shortest form
    one = lines[0]
    room_header = header
    budget = max(1, max_tokens)
    candidate = _clip_to_budget(room_header + "\n" + one, budget)
    return candidate


def _clip_to_budget(text: str, max_tokens: int) -> str:
    """Hard clip so estimate_index_tokens(result) <= max_tokens."""
    if max_tokens <= 0 or not text:
        return ""
    max_chars = max(0, max_tokens * 3 - 3)
    if max_chars <= 0:
        return ""
    return text[:max_chars]


def build_skill_index(skills: Iterable[Any], *, max_tokens: int = DEFAULT_INDEX_TOKEN_BUDGET) -> str:
    """Render a deterministic skill index that fits ``max_tokens``.

    ``skills`` may be Skill objects or the dicts returned by
    :func:`build_index_entries`.
    """
    entries = build_index_entries(skills)
    if not entries:
        return ""
    if not isinstance(max_tokens, int) or max_tokens <= 0:
        return ""
    header = "Skills index (use a skill when it clearly matches the task):"

    full = _full_lines(entries)
    text = _assemble(header, full, max_tokens)
    if _fits(text, max_tokens):
        return text

    compact = _compact_lines(entries)
    text = _assemble(header, compact, max_tokens)
    if _fits(text, max_tokens):
        return text

    grouped = _grouped_lines(entries)
    text = _assemble(header, grouped, max_tokens)
    if _fits(text, max_tokens):
        return text

    names_only = [f"- {e['name']} [{e['category']}]" for e in entries]
    text = _assemble(header, names_only, max_tokens)
    if _fits(text, max_tokens):
        return text

    return _trim_line(header, names_only, max_tokens)


def render_skill_index(skills: Iterable[Any], *, max_tokens: int = DEFAULT_INDEX_TOKEN_BUDGET) -> str:
    """Alias kept for callers that prefer an explicit rendering name."""
    return build_skill_index(skills, max_tokens=max_tokens)


def index_stats(text: str) -> dict[str, int]:
    return {
        "tokens": estimate_index_tokens(text),
        "chars": len(text),
        "lines": len(text.splitlines()) if text else 0,
    }
