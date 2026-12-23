"""Skill manifest loading and validation.

A skill is a folder containing `SKILL.md` with YAML frontmatter:
---
name: my-skill
version: 1.0.0
description: One line about the skill
tools: [file_manager]        # optional: narrows the tools available while the skill is active
dependencies: []             # optional informational list (e.g. python packages)
---
Markdown instructions follow.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .sources import is_trusted_source

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{1,48}$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?$")


@dataclass
class Skill:
    name: str
    version: str
    description: str
    instructions: str
    tools: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    author: str = ""
    license: str = ""
    path: str = ""
    source: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def source_trusted(self) -> bool:
        return is_trusted_source(self.source)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["source_trusted"] = self.source_trusted
        return data

    def summary(self) -> dict[str, Any]:
        return {
            "name": self.name, "version": self.version, "description": self.description,
            "tools": self.tools, "dependencies": self.dependencies,
            "author": self.author, "license": self.license, "path": self.path,
            "source": self.source, "source_trusted": self.source_trusted,
        }


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    text = text.lstrip("\ufeff")
    if not text.startswith("---"):
        raise ValueError("SKILL.md must start with YAML frontmatter (---)")
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise ValueError("SKILL.md frontmatter is not closed with ---")
    meta = yaml.safe_load(parts[1]) or {}
    if not isinstance(meta, dict):
        raise ValueError("frontmatter must be a YAML mapping")
    return meta, parts[2].strip()


def validate_skill(skill: Skill, known_tools: list[str] | None = None, skills_root: str | None = None) -> list[str]:
    errors: list[str] = []
    if not NAME_RE.match(skill.name or ""):
        errors.append("name must be 2-49 chars, lowercase letters/digits/hyphen")
    if not SEMVER_RE.match(skill.version or ""):
        errors.append("version must be semantic version, e.g. 1.0.0")
    if not skill.description or len(skill.description) > 240:
        errors.append("description is required (max 240 chars)")
    if len(skill.instructions.strip()) < 20:
        errors.append("instructions must be at least 20 characters")
    if not isinstance(skill.tools, list) or not all(isinstance(t, str) for t in skill.tools):
        errors.append("tools must be a list of tool names")
    elif known_tools is not None:
        unknown = [t for t in skill.tools if t not in known_tools]
        if unknown:
            errors.append("unknown tools: " + ", ".join(unknown))
    if not isinstance(skill.dependencies, list) or not all(isinstance(d, str) for d in skill.dependencies):
        errors.append("dependencies must be a list of strings")
    if skills_root and skill.path:
        try:
            Path(skill.path).resolve().relative_to(Path(skills_root).resolve())
        except Exception:
            errors.append("skill path must be inside the skills directory")
    return errors


def load_skill_file(path: str | Path) -> Skill:
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    meta, instructions = parse_frontmatter(text)
    declared_source = str(meta.get("source") or meta.get("install_source") or "")
    return Skill(
        name=str(meta.get("name") or p.parent.name),
        version=str(meta.get("version") or "0.0.0"),
        description=str(meta.get("description") or ""),
        instructions=instructions,
        tools=list(meta.get("tools") or []),
        dependencies=list(meta.get("dependencies") or []),
        author=str(meta.get("author") or ""),
        license=str(meta.get("license") or ""),
        path=str(p.parent),
        source=declared_source,
        metadata={k: v for k, v in meta.items() if k not in (
            "name", "version", "description", "tools", "dependencies", "author", "license", "source", "install_source")},
    )
