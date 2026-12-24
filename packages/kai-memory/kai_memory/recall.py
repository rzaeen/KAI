"""Deterministic memory recall packs with scope filtering and token budgets.

Scope rules:
- ``global`` memories are always eligible.
- ``project`` memories are eligible only when their ``project_path`` matches
  the current ``workspace``.
- ``session`` memories are eligible only for the same ``session_id``.
Pending/refused reviews live in ``memory_reviews`` and never enter this pack.

Ranking preference: ``preference`` before ``fact`` before other kinds, then
newer memories first (updated_at/created_at, then id). Duplicate contents are
collapsed; the pack is truncated to the token budget and ``limit``. Every
discard carries one of: ``scope_mismatch``, ``no_match``, ``token_budget``,
``duplicate``.
"""
from __future__ import annotations

import os
import re
from typing import Any

DEFAULT_RECALL_TOKENS = 600
MIN_RECALL_TOKENS = 100
MAX_RECALL_TOKENS = 4000

MEMORY_SCOPES = ("global", "project", "session")


def clamp_recall_tokens(value: Any, default: int = DEFAULT_RECALL_TOKENS) -> int:
    if value is None or isinstance(value, bool):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if isinstance(value, float) and not value == value:  # NaN
        return default
    return max(MIN_RECALL_TOKENS, min(MAX_RECALL_TOKENS, number))


def estimate_recall_tokens(text: str) -> int:
    """Conservative estimate for mixed Arabic/English text (~3 chars/token)."""
    if not text:
        return 0
    return max(1, len(str(text)) // 3 + 1)


def _kind_priority(kind: Any) -> int:
    value = str(kind or "").strip().lower()
    if value == "preference":
        return 2
    if value == "fact":
        return 1
    return 0


def _recency(memory: dict[str, Any]) -> float:
    for key in ("updated_at", "created_at"):
        try:
            value = float(memory.get(key) or 0.0)
        except (TypeError, ValueError):
            value = 0.0
        if value:
            return value
    return 0.0


def _norm_path(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    text = text.replace("\\", "/")
    try:
        text = os.path.normpath(text)
    except Exception:
        pass
    return os.path.normcase(text)


def _discard(memory: dict[str, Any], reason: str) -> dict[str, Any]:
    return {
        "id": memory.get("id"),
        "content": memory.get("content", ""),
        "kind": memory.get("kind", "fact"),
        "scope": memory.get("scope") or "global",
        "reason": reason,
    }


def _eligible(memory: dict[str, Any], *, session_id: str | None, workspace: str | None,
              explicit_scope: str | None) -> bool:
    scope = str(memory.get("scope") or "global").strip().lower()
    if scope not in MEMORY_SCOPES:
        return False
    if explicit_scope is not None:
        return scope == explicit_scope
    if scope == "global":
        return True
    if scope == "project":
        project = _norm_path(memory.get("project_path"))
        current = _norm_path(workspace)
        return bool(project) and bool(current) and project == current
    if scope == "session":
        current_sid = "" if session_id is None else str(session_id)
        return bool(current_sid) and str(memory.get("session_id") or "") == current_sid
    return False


def build_recall_pack_for_store(
    store: Any,
    query: str,
    *,
    token_budget: int = DEFAULT_RECALL_TOKENS,
    session_id: str | None = None,
    workspace: str | None = None,
    task_class: str | None = None,  # accepted for future ranking hints
    limit: int = 5,
    scope: str | None = None,
    record_usage: bool = True,
) -> dict[str, Any]:
    budget = clamp_recall_tokens(token_budget)
    if isinstance(limit, bool):
        limit_value = 5
    else:
        try:
            limit_value = int(limit)
        except (TypeError, ValueError):
            limit_value = 5
    limit_value = max(1, min(50, limit_value))
    explicit_scope: str | None = None
    if scope is not None and str(scope).strip():
        explicit_scope = str(scope).strip().lower()
        if explicit_scope not in MEMORY_SCOPES:
            from .store import MemoryValidationError
            raise MemoryValidationError("scope must be one of: global, project, session")

    all_memories = [dict(m) for m in store.list_memories()]
    all_by_id = {int(m["id"]): m for m in all_memories}
    query_text = str(query or "").strip()
    matched_ids: set[int] = set()
    if query_text and all_memories:
        explained = getattr(store, "search_memories_explained", None)
        matched = (explained(query_text, limit=max(1, len(all_memories)))
                   if callable(explained) else store.search_memories(query_text, limit=max(1, len(all_memories))))
        for item in matched:
            try:
                mid = int(item["id"])
            except (KeyError, TypeError, ValueError):
                continue
            if mid in all_by_id:
                matched_ids.add(mid)
                if isinstance(item.get("scores"), dict):
                    all_by_id[mid]["scores"] = dict(item["scores"])
                    all_by_id[mid]["score"] = item.get("score", 0.0)
                    all_by_id[mid]["match_type"] = item.get("match_type", "keyword")

    discarded: list[dict[str, Any]] = []
    # Non-matching active memories are reported as no_match for the explainer.
    for mem in all_memories:
        if int(mem["id"]) not in matched_ids:
            discarded.append(_discard(mem, "no_match"))

    eligible_matched: list[dict[str, Any]] = []
    for mem in all_memories:
        mid = int(mem["id"])
        if mid not in matched_ids:
            continue
        if not _eligible(mem, session_id=session_id, workspace=workspace, explicit_scope=explicit_scope):
            discarded.append(_discard(mem, "scope_mismatch"))
        else:
            eligible_matched.append(mem)

    eligible_matched.sort(
        key=lambda m: (-_kind_priority(m.get("kind")), -_recency(m), -int(m.get("id") or 0))
    )

    unique: list[dict[str, Any]] = []
    seen_contents: set[str] = set()
    for mem in eligible_matched:
        key = re.sub(r"\s+", " ", str(mem.get("content") or "").strip()).casefold()
        if key in seen_contents:
            discarded.append(_discard(mem, "duplicate"))
            continue
        seen_contents.add(key)
        unique.append(mem)

    # Cross-session recall: matching LLM session summaries are eligible as
    # global summary items when no explicit non-global scope was requested.
    summary_items: list[dict[str, Any]] = []
    if query_text and explicit_scope in (None, "global"):
        search_summaries = getattr(store, "search_summaries", None)
        if callable(search_summaries):
            try:
                try:
                    summaries = list(search_summaries(
                        query_text, limit=max(2, limit_value),
                        exclude_session_id=session_id,
                    ))
                except TypeError:
                    summaries = list(search_summaries(query_text, limit=max(2, limit_value)))
            except Exception:
                summaries = []
            for item in summaries:
                if not isinstance(item, dict):
                    continue
                if session_id and str(item.get("session_id") or "") == str(session_id):
                    continue
                content = str(item.get("content") or "").strip()
                if not content:
                    continue
                key = re.sub(r"\s+", " ", content).casefold()
                if key in seen_contents:
                    continue
                seen_contents.add(key)
                summary_items.append({
                    "id": f"summary:{item.get('id')}",
                    "summary_id": item.get("id"),
                    "content": content,
                    "kind": "summary",
                    "scope": "global",
                    "tags": "session-summary",
                    "session_id": item.get("session_id"),
                    "title": item.get("title") or "",
                    "score": 0.5,
                    "_summary": True,
                })
    unique.extend(summary_items)

    items: list[dict[str, Any]] = []
    used_tokens = 0
    used_ids: list[int] = []
    total = len(unique)
    for index, mem in enumerate(unique):
        content = str(mem.get("content") or "")
        cost = estimate_recall_tokens(content)
        if len(items) >= limit_value or used_tokens + cost > budget:
            discarded.append(_discard(mem, "token_budget"))
            continue
        # Monotonic score consistent with the deterministic order above:
        # preference > fact > other, then newer/earlier in the sorted list.
        recency_part = 1.0 - (index / (total + 1))
        score = round(float(_kind_priority(mem.get("kind"))) + recency_part, 4)
        vec_score = float((mem.get("scores") or {}).get("vector") or 0.0) if isinstance(mem.get("scores"), dict) else 0.0
        if isinstance(mem.get("score"), (int, float)) and (vec_score > 0.0 or mem.get("match_type") == "vector"):
            score = round(float(mem["score"]), 4)
        is_summary = bool(mem.get("_summary"))
        item_payload = {
            "id": mem.get("summary_id") and f"summary:{mem.get('summary_id')}" if is_summary else int(mem["id"]),
            "content": content,
            "kind": "summary" if is_summary else (mem.get("kind") or "fact"),
            "scope": mem.get("scope") or "global",
            "tags": mem.get("tags") or "",
            "score": score,
        }
        if isinstance(mem.get("scores"), dict) and vec_score > 0.0:
            sc = dict(mem["scores"])
            if vec_score <= 0.0 and "combined" in sc:
                sc["combined"] = score
            item_payload["scores"] = sc
            item_payload["match_type"] = mem.get("match_type", "keyword")
        if is_summary:
            item_payload["summary_id"] = mem.get("summary_id")
            item_payload["session_id"] = mem.get("session_id")
            item_payload["title"] = mem.get("title") or ""
        items.append(item_payload)
        used_tokens += cost
        if not is_summary:
            used_ids.append(int(mem["id"]))

    if record_usage and used_ids:
        touch = getattr(store, "touch_memories_used", None)
        if callable(touch):
            touch(used_ids)

    discarded.sort(key=lambda d: (int(d.get("id") or 0), str(d.get("reason") or "")))
    graph_relations: list[dict[str, Any]] = []
    if getattr(store, "memory_graph_enabled", False) and used_ids:
        fn = getattr(store, "graph_relations_for_memories", None)
        if callable(fn):
            try:
                graph_relations = list(fn(used_ids) or [])
            except Exception:
                graph_relations = []
    hybrid_used = any(isinstance(i.get("scores"), dict) and float((i.get("scores") or {}).get("vector") or 0.0) > 0 for i in items)
    result = {
        "items": items,
        "used_tokens": used_tokens,
        "budget": budget,
        "discarded": discarded,
    }
    if hybrid_used:
        result["search_mode"] = "hybrid"
        result["vector_weight"] = float(getattr(store, "vector_weight", 0.55) or 0.55)
    if getattr(store, "memory_graph_enabled", False):
        result["graph_relations"] = graph_relations
    return result


def build_recall_pack(
    query: Any = None,
    *args: Any,
    token_budget: int = DEFAULT_RECALL_TOKENS,
    session_id: str | None = None,
    workspace: str | None = None,
    task_class: str | None = None,
    limit: int = 5,
    scope: str | None = None,
    record_usage: bool = True,
    store: Any | None = None,
) -> dict[str, Any]:
    """Public recall entry point.

    Supports both ``build_recall_pack(query, store=store, ...)`` and
    ``build_recall_pack(store, query, ...)`` in addition to the primary
    ``MemoryStore.build_recall_pack(query, ...)`` method.
    """
    store_obj = store
    if hasattr(query, "list_memories") and hasattr(query, "search_memories"):
        store_obj = query
        query_text = args[0] if args else ""
    else:
        query_text = "" if query is None else str(query)
        if store_obj is None and args:
            candidate = args[0]
            if hasattr(candidate, "list_memories") and hasattr(candidate, "search_memories"):
                store_obj = candidate
    if store_obj is None:
        raise ValueError("memory store is required")
    return build_recall_pack_for_store(
        store_obj, str(query_text), token_budget=token_budget, session_id=session_id,
        workspace=workspace, task_class=task_class, limit=limit, scope=scope,
        record_usage=record_usage,
    )


__all__ = [
    "DEFAULT_RECALL_TOKENS", "MIN_RECALL_TOKENS", "MAX_RECALL_TOKENS", "MEMORY_SCOPES",
    "clamp_recall_tokens", "estimate_recall_tokens",
    "build_recall_pack_for_store", "build_recall_pack",
]
