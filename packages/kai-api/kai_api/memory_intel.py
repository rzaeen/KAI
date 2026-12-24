"""Original memory intelligence services: reflect, graph extraction, instinct extraction."""
from __future__ import annotations

import json
import re
from typing import Any

from kai_core.types import Message, ResponseDone, TextDelta
from kai_memory import contains_secret, redact_secrets


def _extract_json(text: str) -> Any:
    raw = str(text or "").strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I)
    raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except Exception:
        pass
    for opener, closer in (("[", "]"), ("{", "}")):
        a = raw.find(opener); b = raw.rfind(closer)
        if a >= 0 and b > a:
            try:
                return json.loads(raw[a:b + 1])
            except Exception:
                continue
    return None


async def call_model_text(container: Any, system: str, prompt: str, *, max_tokens: int = 1200,
                          timeout: float = 30.0, model_ref: str | None = None) -> str:
    router = getattr(container, "router", None)
    if router is None:
        raise ValueError("no model router available")
    try:
        provider_name, model = router.resolve(model_ref if model_ref is not None else getattr(container, "_model_ref", lambda x: None)(None))
        provider = router.provider(provider_name)
    except Exception as exc:
        raise ValueError(f"no model configured ({type(exc).__name__})") from None
    out = ""

    async def _consume() -> str:
        text = ""
        async for ev in provider.stream([Message(role="user", content=prompt)], model=model,
                                        system=system, temperature=0.2, max_tokens=max_tokens, tools=None):
            if isinstance(ev, TextDelta) and ev.text:
                text += ev.text
            elif isinstance(ev, ResponseDone) and getattr(ev.message, "content", None):
                text = str(ev.message.content)
        return text

    import asyncio
    try:
        out = await asyncio.wait_for(_consume(), timeout=max(1.0, float(timeout)))
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        raise ValueError(f"model call failed ({type(exc).__name__})") from None
    if not str(out or "").strip():
        raise ValueError("model returned empty response")
    return str(out)


def _material_text(material: dict[str, Any], max_chars: int = 6000) -> str:
    parts: list[str] = []
    for item in material.get("summaries") or []:
        parts.append(f"- ملخص جلسة {item.get('session_id')}: {str(item.get('content') or '')[:500]}")
    for item in material.get("memories") or []:
        parts.append(f"- ذكرى #{item.get('id')} ({item.get('kind')}): {str(item.get('content') or '')[:400]}")
    for item in material.get("receipts") or []:
        parts.append(f"- إيصال #{item.get('id')} [{item.get('status')}] {str(item.get('user_text') or '')[:240]} {str(item.get('tools_json') or '')[:160]}")
    return redact_secrets("\n".join(parts))[:max_chars]


async def reflect_memories(container: Any, *, days: int | None = None, limit: int | None = None) -> dict[str, Any]:
    memory = container.memory
    settings = getattr(container, "settings", {}) or {}
    if not bool(getattr(memory, "memory_reflect_enabled", settings.get("memory_reflect_enabled", False))):
        raise ValueError("memory_reflect_enabled is false; enable it in settings to reflect")
    d = int(days if days is not None else settings.get("memory_reflect_days", 7))
    lim = int(limit if limit is not None else settings.get("memory_reflect_limit", 5))
    d = max(1, min(365, d)); lim = max(1, min(20, lim))
    material = memory.recent_reflection_material(days=d, limit=max(lim * 3, 10))
    text = _material_text(material)
    if not text.strip():
        return {"ok": True, "source": "reflect", "days": d, "created": [], "skipped": 0, "message": "no recent material"}
    system = ("You create concise evidence-backed memory insights for KAI. Return ONLY a JSON array of objects "
              "with {content, kind, tags, evidence}. Never invent facts, never include secrets or credentials. "
              "Each content must be a short self-contained insight grounded in the provided summaries/memories.")
    prompt = f"Recent material (last {d} days):\n{text}\n\nReturn at most {lim} new insight proposals as JSON."
    raw = await call_model_text(container, system, prompt)
    data = _extract_json(raw)
    if isinstance(data, dict):
        data = data.get("proposals") or data.get("insights") or data.get("items") or []
    if not isinstance(data, list):
        raise ValueError("model did not return a JSON proposal list")
    created: list[dict[str, Any]] = []
    skipped = 0
    for item in data[:lim]:
        content = item.get("content") if isinstance(item, dict) else (str(item) if isinstance(item, str) else "")
        content = str(content or "").strip()
        if not content or len(content) > 3000 or contains_secret(content):
            skipped += 1; continue
        kind = str((item.get("kind") if isinstance(item, dict) else "") or "insight")[:32]
        tags = (item.get("tags") if isinstance(item, dict) and isinstance(item.get("tags"), list) else [])
        tag_text = ",".join(str(t)[:30] for t in tags[:5]) if tags else ""
        evidence = (item.get("evidence") if isinstance(item, dict) else "") or ""
        if isinstance(evidence, (dict, list)):
            evidence = json.dumps(evidence, ensure_ascii=False)
        reason = redact_secrets(f"reflect {d}d · دليل: {str(evidence)[:300]}")[:500]
        try:
            review = memory.propose_memory(content, kind=kind or "insight",
                                           tags=("reflect," + tag_text).strip(","), scope="global",
                                           reason=reason)
            created.append(review)
        except Exception:
            skipped += 1
    return {"ok": True, "source": "reflect", "days": d, "created": created, "skipped": skipped,
            "count": len(created), "model": getattr(getattr(container, "router", None), "active_model", "")}


async def extract_graph(container: Any, *, memory_id: int | None = None, text: str | None = None) -> dict[str, Any]:
    memory = container.memory
    settings = getattr(container, "settings", {}) or {}
    if not bool(getattr(memory, "memory_graph_enabled", settings.get("memory_graph_enabled", False))):
        raise ValueError("memory_graph_enabled is false; enable it to extract graph data")
    source_id = None
    content = str(text or "").strip()
    if memory_id is not None:
        mem = memory.get_memory(int(memory_id))
        if mem is None:
            raise ValueError("memory not found")
        source_id = int(mem["id"])
        content = str(mem["content"])
    if not content or len(content) > 8000:
        raise ValueError("memory_id or text is required (text max 8000)")
    system = ("Extract a small knowledge graph from the text for KAI. Return ONLY JSON: "
              '{"entities":[{"name","kind"}],"relations":[{"source","target","relation_type","valid_from","valid_to"}]}. '
              "Max 15 entities and 25 relations. valid_from/valid_to are unix timestamps or null. No secrets.")
    raw = await call_model_text(container, system, f"Text:\n{content}", max_tokens=900)
    data = _extract_json(raw)
    if not isinstance(data, dict):
        raise ValueError("model did not return graph JSON")
    entities_in = data.get("entities") if isinstance(data.get("entities"), list) else []
    relations_in = data.get("relations") if isinstance(data.get("relations"), list) else []
    created_entities: list[dict[str, Any]] = []
    by_name: dict[str, dict[str, Any]] = {}
    for ent in entities_in[:15]:
        if not isinstance(ent, dict):
            continue
        name = str(ent.get("name") or "").strip()[:120]
        if not name or contains_secret(name):
            continue
        try:
            e = memory.upsert_entity(name, str(ent.get("kind") or "thing")[:40])
            created_entities.append(e)
            by_name[e["normalized_name"]] = e
        except Exception:
            continue
    created_relations: list[dict[str, Any]] = []
    for rel in relations_in[:25]:
        if not isinstance(rel, dict):
            continue
        src_name = str(rel.get("source") or "").strip()[:120]
        dst_name = str(rel.get("target") or "").strip()[:120]
        if not src_name or not dst_name or contains_secret(src_name + dst_name):
            continue
        try:
            from kai_memory.arabic import normalize_arabic
            src = by_name.get(normalize_arabic(src_name)) or memory.upsert_entity(src_name, "thing")
            dst = by_name.get(normalize_arabic(dst_name)) or memory.upsert_entity(dst_name, "thing")
            vf = rel.get("valid_from"); vt = rel.get("valid_to")
            r = memory.add_memory_relation(src, dst, str(rel.get("relation_type") or "related_to"),
                                           source_memory_id=source_id,
                                           valid_from=float(vf) if isinstance(vf, (int, float)) else None,
                                           valid_to=float(vt) if isinstance(vt, (int, float)) else None)
            created_relations.append(r)
        except Exception:
            continue
    return {"ok": True, "memory_id": source_id, "entities": created_entities, "relations": created_relations,
            "entity_count": len(created_entities), "relation_count": len(created_relations)}


async def extract_instincts(container: Any, *, limit: int | None = None) -> dict[str, Any]:
    memory = container.memory
    lim = max(1, min(10, int(limit or 5)))
    receipts = memory.recent_success_evidence(limit=20)
    if not receipts:
        return {"ok": True, "created": [], "skipped": 0, "source": "successful_tasks", "count": 0}
    lines = []
    for r in receipts[:20]:
        tools = str(r.get("tools_json") or "")[:300]
        lines.append(f"- مهمة: {str(r.get('user_text') or '')[:200]} | أدوات: {tools} | نتيجة ناجحة")
    system = ("Create short reusable behavioral instincts for KAI from successful task evidence. "
              "Return ONLY a JSON array of {text, tags, confidence, evidence}. Each text is one concise lesson, "
              "no secrets, tags are short topic keywords.")
    raw = await call_model_text(container, system, redact_secrets("\n".join(lines))[:5000] + f"\nReturn at most {lim}.", max_tokens=700)
    data = _extract_json(raw)
    if isinstance(data, dict):
        data = data.get("instincts") or data.get("proposals") or []
    if not isinstance(data, list):
        raise ValueError("model did not return instinct proposals")
    created = []; skipped = 0
    for item in data[:lim]:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text or len(text) > 1000 or contains_secret(text):
            skipped += 1; continue
        tags = item.get("tags") if isinstance(item.get("tags"), list) else [str(item.get("tags") or "")]
        evidence = item.get("evidence") if item.get("evidence") is not None else []
        try:
            inst = memory.create_instinct(
                text, tags=[str(t)[:30] for t in tags if str(t).strip()], status="pending",
                confidence=item.get("confidence", 0.6) if isinstance(item.get("confidence"), (int, float)) else 0.6,
                evidence=evidence if isinstance(evidence, list) else [str(evidence)[:300]],
            )
            created.append(inst)
        except Exception:
            skipped += 1
    return {"ok": True, "created": created, "skipped": skipped, "source": "successful_tasks", "count": len(created)}
