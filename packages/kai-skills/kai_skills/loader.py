"""Skill manifest loading, validation and safe resource discovery (loader v2).

A skill is a folder containing ``SKILL.md`` with YAML frontmatter. Two layouts
are supported:

    <skills_root>/<name>/SKILL.md                  (legacy, still works)
    <skills_root>/<category>/<name>/SKILL.md       (categorised)

Required frontmatter fields: ``name``, ``version``, ``description``. Optional
fields: ``tools`` (narrows the tool set while active; never widens it),
``dependencies``, ``category``, ``tags``, ``triggers``, ``platforms``,
``related_skills``, ``requires_tools`` (informational), ``author``, ``license``
and ``source`` / ``install_source``. Unknown keys are kept in ``metadata``.

A skill folder may contain resource folders ``references/``, ``templates/``,
``assets/`` and ``scripts/``. Every resource path is checked to stay inside
the skill folder; symlinks are refused and a single resource file is capped at
1 MB (200 files / 5 MB in total).
"""
from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .sources import is_trusted_source

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{1,48}$")
CATEGORY_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{0,48}$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?$")

RESOURCE_KINDS = ("references", "templates", "assets", "scripts")
MAX_SKILL_FILE_BYTES = 1024 * 1024
MAX_RESOURCE_FILES = 200
MAX_RESOURCE_TOTAL_BYTES = 5 * 1024 * 1024

# Optional list fields and their reasonable upper bounds.
OPTIONAL_LIST_FIELDS: dict[str, tuple[int, int]] = {
    "tags": (16, 60),
    "triggers": (24, 160),
    "platforms": (12, 40),
    "related_skills": (16, 49),
    "requires_tools": (24, 80),
}
_KNOWN_FRONTMATTER = {
    "name", "version", "description", "tools", "dependencies", "author", "license",
    "source", "install_source", "category", "tags", "triggers", "platforms",
    "related_skills", "requires_tools",
}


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
    category: str = ""
    tags: list[str] = field(default_factory=list)
    triggers: list[str] = field(default_factory=list)
    platforms: list[str] = field(default_factory=list)
    related_skills: list[str] = field(default_factory=list)
    requires_tools: list[str] = field(default_factory=list)
    content: str = ""
    files: list[dict[str, Any]] = field(default_factory=list)

    @property
    def source_trusted(self) -> bool:
        return is_trusted_source(self.source)

    @property
    def references_count(self) -> int:
        return sum(1 for f in self.files if str(f.get("path", "")).startswith("references/"))

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["source_trusted"] = self.source_trusted
        data["references_count"] = self.references_count
        return data

    def summary(self) -> dict[str, Any]:
        return {
            "name": self.name, "version": self.version, "description": self.description,
            "tools": self.tools, "dependencies": self.dependencies,
            "author": self.author, "license": self.license, "path": self.path,
            "source": self.source, "source_trusted": self.source_trusted,
            "category": self.category, "tags": self.tags, "triggers": self.triggers,
            "platforms": self.platforms, "related_skills": self.related_skills,
            "requires_tools": self.requires_tools,
            "references_count": self.references_count,
            "files_count": len(self.files),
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


def _list_field(meta: dict[str, Any], key: str) -> Any:
    """Return a raw list field; invalid shapes are kept for validate_skill to report."""
    value = meta.get(key)
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return value


def _str_field(meta: dict[str, Any], key: str) -> str:
    value = meta.get(key)
    if value is None:
        return ""
    return str(value)


def folder_identity(path: str | Path) -> tuple[Any, ...]:
    """Stable real-folder identity for deduplicating skill discovery rows.

    Uses ``(st_dev, st_ino)`` when the filesystem provides a usable inode;
    otherwise falls back to ``realpath`` with ``normcase``. Symlink aliases to
    the same directory share the same identity.
    """
    folder = Path(path)
    try:
        st = os.stat(folder)
        ino = getattr(st, "st_ino", None)
        dev = getattr(st, "st_dev", None)
        if ino not in (None, 0):
            return ("inode", int(dev or 0), int(ino))
    except OSError:
        pass
    try:
        real = os.path.realpath(str(folder))
    except OSError:
        real = str(folder)
    return ("path", os.path.normcase(real))


def discover_skill_files(root: str | Path) -> list[tuple[Path, str]]:
    """Find SKILL.md files in a skills root.

    Returns sorted ``(skill_md_path, category_hint)`` pairs. Both the legacy
    ``<name>/SKILL.md`` and ``<category>/<name>/SKILL.md`` layouts are found.
    Duplicate rows that point at the same real folder (overlapping/symlinked
    roots or directory aliases) are collapsed by real folder identity.
    """
    base = Path(root)
    if not base.is_dir():
        return []
    found: list[tuple[str, Path, str]] = []
    for md in base.glob("*/SKILL.md"):
        found.append((md.relative_to(base).as_posix(), md, ""))
    for md in base.glob("*/*/SKILL.md"):
        found.append((md.relative_to(base).as_posix(), md, md.parent.parent.name))
    found.sort(key=lambda item: item[0])
    seen: set[tuple[Any, ...]] = set()
    out: list[tuple[Path, str]] = []
    for _, md, hint in found:
        key = (folder_identity(md.parent), md.name)
        if key in seen:
            continue
        seen.add(key)
        out.append((md, hint))
    return out


def scan_skill_resources(skill_dir: str | Path) -> list[dict[str, Any]]:
    """List resource files safely (no symlinks, no escapes, bounded size).

    Scans only the known resource folders. Raises ``ValueError`` when a symlink,
    an escaping path, an unexpected non-directory entry or a size/count limit is
    encountered so the caller can refuse the skill.
    """
    base = Path(skill_dir)
    if base.is_symlink():
        raise ValueError("skill directory must not be a symlink")
    base_resolved = base.resolve()
    files: list[dict[str, Any]] = []
    total = 0
    for kind in RESOURCE_KINDS:
        folder = base / kind
        if not folder.exists() and not folder.is_symlink():
            continue
        if folder.is_symlink():
            raise ValueError(f"symlink not allowed in skill resources: {kind}")
        if not folder.is_dir():
            raise ValueError(f"resource path '{kind}' must be a directory")
        for dirpath, dirnames, filenames in os.walk(folder, followlinks=False):
            current = Path(dirpath)
            # os.walk lists symlinked dirs in dirnames; refuse them and do not descend.
            for d in sorted(dirnames):
                child = current / d
                if child.is_symlink():
                    rel = child.relative_to(base).as_posix()
                    raise ValueError(f"symlink not allowed in skill resources: {rel}")
            # deterministic order
            dirnames.sort()
            for fname in sorted(filenames):
                child = current / fname
                rel = child.relative_to(base).as_posix()
                if child.is_symlink():
                    raise ValueError(f"symlink not allowed in skill resources: {rel}")
                if not child.is_file():
                    raise ValueError(f"unsupported resource entry: {rel}")
                try:
                    resolved = child.resolve(strict=True)
                    resolved.relative_to(base_resolved)
                except Exception:
                    raise ValueError(f"resource escapes the skill folder: {rel}") from None
                if ".." in Path(rel).parts or Path(rel).is_absolute():
                    raise ValueError(f"unsafe resource path: {rel}")
                size = child.stat().st_size
                if size > MAX_SKILL_FILE_BYTES:
                    raise ValueError(f"resource file too large (max 1 MB): {rel}")
                total += size
                if total > MAX_RESOURCE_TOTAL_BYTES:
                    raise ValueError("skill resources exceed the 5 MB total limit")
                files.append({"path": rel, "kind": kind, "size": size})
                if len(files) > MAX_RESOURCE_FILES:
                    raise ValueError("skill resources exceed the 200 files limit")
    files.sort(key=lambda f: f["path"])
    return files


def validate_skill(skill: Skill, known_tools: list[str] | None = None, skills_root: str | None = None) -> list[str]:
    errors: list[str] = []
    if not isinstance(skill.name, str) or not NAME_RE.match(skill.name or ""):
        errors.append("name must be 2-49 chars, lowercase letters/digits/hyphen")
    if not isinstance(skill.version, str) or not SEMVER_RE.match(skill.version or ""):
        errors.append("version must be semantic version, e.g. 1.0.0")
    if not isinstance(skill.description, str) or not skill.description or len(skill.description) > 240:
        errors.append("description is required (max 240 chars)")
    if not isinstance(skill.instructions, str) or len(skill.instructions.strip()) < 20:
        errors.append("instructions must be at least 20 characters")
    if not isinstance(skill.tools, list) or not all(isinstance(t, str) and t.strip() for t in skill.tools):
        errors.append("tools must be a list of tool names")
    elif known_tools is not None:
        unknown = [t for t in skill.tools if t not in known_tools]
        if unknown:
            errors.append("unknown tools: " + ", ".join(unknown))
    if not isinstance(skill.dependencies, list) or not all(isinstance(d, str) and d.strip() for d in skill.dependencies):
        errors.append("dependencies must be a list of strings")
    if skill.category and (not isinstance(skill.category, str) or not CATEGORY_RE.match(skill.category)):
        errors.append("category must be lowercase letters/digits/hyphen (max 49 chars)")
    for field_name, (max_items, max_len) in OPTIONAL_LIST_FIELDS.items():
        value = getattr(skill, field_name)
        if not isinstance(value, list):
            errors.append(f"{field_name} must be a list of strings")
            continue
        if len(value) > max_items:
            errors.append(f"{field_name} has too many items (max {max_items})")
        bad = [x for x in value if not isinstance(x, str) or not x.strip() or len(x) > max_len]
        if bad:
            errors.append(f"{field_name} items must be non-empty strings (max {max_len} chars)")
        if field_name == "related_skills":
            bad_names = [x for x in value if isinstance(x, str) and x and not NAME_RE.match(x)]
            if bad_names:
                errors.append("related_skills contains invalid skill names")
    for f in skill.files or []:
        rel = str(f.get("path", "")) if isinstance(f, dict) else ""
        p = Path(rel)
        if not rel or p.is_absolute() or ".." in p.parts:
            errors.append("skill resource paths must be relative and stay inside the skill folder")
            break
    if skills_root and skill.path:
        try:
            Path(skill.path).resolve().relative_to(Path(skills_root).resolve())
        except Exception:
            errors.append("skill path must be inside the skills directory")
    return errors


def load_skill_file(path: str | Path, *, category_hint: str = "") -> Skill:
    p = Path(path)
    if p.is_symlink():
        raise ValueError("SKILL.md must not be a symlink")
    if not p.is_file():
        raise ValueError("SKILL.md is missing")
    size = p.stat().st_size
    if size > MAX_SKILL_FILE_BYTES:
        raise ValueError("SKILL.md is too large (max 1 MB)")
    text = p.read_text(encoding="utf-8")
    meta, instructions = parse_frontmatter(text)
    skill_dir = p.resolve().parent
    files = scan_skill_resources(skill_dir)
    declared_source = str(meta.get("source") or meta.get("install_source") or "")
    category = str(meta.get("category") or category_hint or "").strip()
    metadata = {k: v for k, v in meta.items() if k not in _KNOWN_FRONTMATTER}
    return Skill(
        name=str(meta.get("name") or p.parent.name),
        version=str(meta.get("version") or "0.0.0"),
        description=str(meta.get("description") or ""),
        instructions=instructions,
        tools=_list_field(meta, "tools"),
        dependencies=_list_field(meta, "dependencies"),
        author=_str_field(meta, "author"),
        license=_str_field(meta, "license"),
        path=str(skill_dir),
        source=declared_source,
        metadata=metadata,
        category=category,
        tags=_list_field(meta, "tags"),
        triggers=_list_field(meta, "triggers"),
        platforms=_list_field(meta, "platforms"),
        related_skills=_list_field(meta, "related_skills"),
        requires_tools=_list_field(meta, "requires_tools"),
        content=text,
        files=files,
    )
