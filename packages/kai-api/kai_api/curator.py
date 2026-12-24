"""Skill curator: bounded improvement proposals with evidence, explicit approval and rollback."""
from __future__ import annotations

import difflib
import json
import re
from pathlib import Path
from typing import Any

from kai_memory import contains_secret, redact_secrets
from .memory_intel import call_model_text, _extract_json, _material_text

MAX_PROPOSAL_INSTRUCTIONS = 12000
MAX_PROPOSAL_DESCRIPTION = 500


def _is_user_skill(container: Any, skill: Any) -> bool:
    try:
        root = (Path(container.data_dir) / "skills").resolve()
        return root in Path(str(skill.path)).resolve().parents
    except Exception:
        return False


def skill_diff(old_text: str, new_text: str, max_chars: int = 6000) -> str:
    diff = "\n".join(difflib.unified_diff(
        str(old_text or "").splitlines(), str(new_text or "").splitlines(),
        fromfile="current", tofile="proposed", lineterm="",
    ))
    return diff[:max_chars]


async def propose_skill_improvement(container: Any, skill_name: str) -> dict[str, Any]:
    skill = container.skills.get(skill_name)
    if skill is None:
        raise ValueError(f"skill '{skill_name}' not found")
    memory = container.memory
    evidence_lines: list[str] = []
    source_session = ""
    try:
        for r in memory.recent_success_evidence(limit=20):
            tools = str(r.get("tools_json") or "")
            if skill_name in tools or skill_name in str(r.get("user_text") or "") or len(evidence_lines) < 5:
                evidence_lines.append(f"- إيصال #{r.get('id')}: {str(r.get('user_text') or '')[:200]} | أدوات {tools[:200]}")
                if not source_session:
                    source_session = str(r.get("session_id") or "")
    except Exception:
        pass
    try:
        material = memory.recent_reflection_material(days=14, limit=10)
        for m in material.get("memories") or []:
            if skill_name in str(m.get("content") or "") or len(evidence_lines) < 8:
                evidence_lines.append(f"- ذكرى #{m.get('id')}: {str(m.get('content') or '')[:240]}")
    except Exception:
        pass
    evidence_text = redact_secrets("\n".join(evidence_lines))[:5000]
    system = ("You are a conservative skill curator for KAI. Propose a BOUNDED improvement to one skill "
              "based only on the provided evidence. Return ONLY JSON with {description, instructions, evidence}. "
              "Keep the skill concise and procedural; never include secrets; do not add new tools or permissions.")
    prompt = (f"Skill: {skill.name} v{skill.version}\nCurrent description: {skill.description}\n"
              f"Current instructions:\n{skill.instructions[:8000]}\n\nEvidence:\n{evidence_text or '(no direct evidence)'}\n\n"
              "Return the updated description and instructions as JSON.")
    raw = await call_model_text(container, system, prompt, max_tokens=1800)
    data = _extract_json(raw)
    if not isinstance(data, dict):
        raise ValueError("model did not return skill improvement JSON")
    description = str(data.get("description") or skill.description or "").strip()[:MAX_PROPOSAL_DESCRIPTION]
    instructions = str(data.get("instructions") or "").strip()
    if not instructions or len(instructions) > MAX_PROPOSAL_INSTRUCTIONS:
        raise ValueError("proposed instructions are empty or exceed the bound")
    if contains_secret(instructions) or contains_secret(description):
        raise ValueError("proposal contains a secret; refused")
    if instructions.strip() == str(skill.instructions or "").strip() and description.strip() == str(skill.description or "").strip():
        raise ValueError("proposal does not change the skill")
    diff = skill_diff(skill.instructions, instructions)
    draft = memory.propose_skill_draft(
        skill.name, base_skill=skill.name, kind="improvement",
        description=description, instructions=instructions,
        tags="curator,evidence,improvement", source_session_id=source_session,
        reason=redact_secrets(f"curator base_version={skill.version} evidence={len(evidence_lines)} diff={diff[:350]}")[:500],
    )
    draft = dict(draft)
    draft["diff"] = diff
    draft["base_version"] = skill.version
    draft["evidence_count"] = len(evidence_lines)
    draft["skill"] = skill.name
    return {"ok": True, "draft": draft, "diff": diff, "skill": skill.name,
            "base_version": skill.version, "evidence_count": len(evidence_lines)}


def apply_skill_draft(container: Any, draft: dict[str, Any], *, reason: str = "", reviewer: str = "user") -> dict[str, Any]:
    memory = container.memory
    name = str(draft.get("base_skill") or draft.get("name") or "").strip()
    kind = str(draft.get("kind") or "new")
    if kind == "new":
        existing = container.skills.get(name) if name else None
        if existing is not None or not name:
            return {"ok": False, "error": "a skill with this name already exists"}
        try:
            skill = container.skills.create(
                name, str(draft.get("description") or "Skill draft approved from review queue"),
                str(draft.get("instructions") or "") or "Follow the reviewed workflow.",
            )
            return {"ok": True, "skill": skill.to_dict()}
        except Exception as exc:
            return {"ok": False, "error": type(exc).__name__}
    if kind != "improvement":
        return {"ok": False, "error": "unsupported skill draft kind"}
    skill = container.skills.get(name)
    if skill is None:
        return {"ok": False, "error": "target skill not found"}
    if not _is_user_skill(container, skill):
        return {"ok": False, "error": "built-in skills cannot be modified; create a user copy first"}
    new_description = str(draft.get("description") or skill.description).strip()[:MAX_PROPOSAL_DESCRIPTION]
    new_instructions = str(draft.get("instructions") or "").strip()
    if not new_instructions or len(new_instructions) > MAX_PROPOSAL_INSTRUCTIONS:
        return {"ok": False, "error": "invalid proposed instructions"}
    if contains_secret(new_instructions) or contains_secret(new_description):
        return {"ok": False, "error": "proposal contains a secret"}
    # Save current version for rollback (full previous content).
    version_id = memory.save_skill_version(
        skill.name, version=skill.version, description=skill.description,
        instructions=skill.instructions, source_draft_id=draft.get("id"),
    )
    try:
        parts = str(skill.version or "1.0.0").split(".")
        try:
            parts[-1] = str(int(re.sub(r"[^0-9].*$", "", parts[-1]) or "0") + 1)
        except Exception:
            parts = ["1", "0", "1"]
        next_version = ".".join(parts[:3])
        updated = container.skills.create(
            skill.name, new_description or skill.description, new_instructions,
            version=next_version, overwrite=True,
        )
        return {"ok": True, "skill": updated.to_dict(), "backup_version_id": version_id,
                "previous_version": skill.version, "new_version": updated.version}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__, "backup_version_id": version_id}


def rollback_skill(container: Any, skill_name: str) -> dict[str, Any]:
    skill = container.skills.get(skill_name)
    if skill is None:
        raise ValueError(f"skill '{skill_name}' not found")
    if not _is_user_skill(container, skill):
        raise ValueError("built-in skills cannot be rolled back")
    versions = container.memory.list_skill_versions(skill_name, limit=1)
    if not versions:
        raise ValueError("no saved version found for this skill")
    prev = versions[0]
    memory = container.memory
    current_version_id = memory.save_skill_version(
        skill.name, version=skill.version, description=skill.description, instructions=skill.instructions,
    )
    updated = container.skills.create(
        skill.name, prev["description"] or skill.description, prev["instructions"],
        version=prev["version"] or skill.version, overwrite=True,
    )
    return {"ok": True, "skill": updated.to_dict(), "restored_version_id": int(prev["id"]),
            "replaced_version_id": current_version_id}
