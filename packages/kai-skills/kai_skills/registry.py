"""Skills registry: discovery, validation, lifecycle, index and catalog.

Supports the legacy ``<name>/SKILL.md`` layout and categorised
``<category>/<name>/SKILL.md`` folders, safe package install/update/uninstall,
a reversible disabled list (``<data_dir>/disabled_skills.json``) and KAI's
revocation list (``<data_dir>/revoked_skills.json``).
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

import yaml

from kai_core.errors import SkillError
from .index import (
    DEFAULT_INDEX_TOKEN_BUDGET,
    build_index_entries,
    build_skill_index,
    estimate_index_tokens,
    index_stats,
)
from .loader import NAME_RE, Skill, discover_skill_files, folder_identity, load_skill_file, validate_skill
from .package import (
    DEFERRED_LOCK_FILENAME,
    LOCK_FILENAME,
    SkillConflictError,
    SkillNotFoundError,
    SkillPackageError,
    SkillPackageManager,
    load_lock,
)
from .revocation import SkillRevocations, revocation_refusal
from .source_identity import identity_for_values
from .sources import source_refusal_notice, validate_install_source

DISABLED_FILENAME = "disabled_skills.json"
DISABLED_SCHEMA = 1


def _read_disabled_file(path: str | Path | None) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    if path is None:
        return [], errors
    p = Path(path).expanduser()
    if not p.exists() and not p.is_symlink():
        return [], errors
    if p.is_symlink() or not p.is_file():
        return [], [f"disabled skills list '{p}' is not a regular file; ignored"]
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [], [f"cannot read disabled skills list '{p}': {type(exc).__name__}; ignored"]
    items: Any
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, dict):
        schema = raw.get("schema", DISABLED_SCHEMA)
        if not isinstance(schema, int) or isinstance(schema, bool) or schema != DISABLED_SCHEMA:
            return [], [f"disabled skills list '{p}' has unsupported schema {schema!r}; ignored"]
        items = raw.get("disabled", [])
    else:
        return [], [f"disabled skills list '{p}' must be a JSON object; ignored"]
    if not isinstance(items, list):
        return [], [f"disabled skills list '{p}': 'disabled' must be a list; ignored"]
    names: list[str] = []
    for index, item in enumerate(items, start=1):
        if not isinstance(item, str) or not NAME_RE.match(item):
            errors.append(f"disabled skills list '{p}' entry #{index}: invalid skill name; skipped")
            continue
        if item not in names:
            names.append(item)
    return sorted(names), errors


def _write_disabled_file(path: Path, names: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"schema": DISABLED_SCHEMA, "disabled": sorted(set(names))}
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


class SkillsRegistry:
    def __init__(
        self,
        dirs: list[str | Path],
        known_tools: list[str] | None = None,
        *,
        revocations: SkillRevocations | None = None,
        revoked_path: str | Path | None = None,
        disabled_path: str | Path | None = None,
        lock_path: str | Path | None = None,
        github_fetcher: Any = None,
    ) -> None:
        self.dirs = [Path(d) for d in dirs]
        self.known_tools = known_tools
        self.github_fetcher = github_fetcher
        self._skills: dict[str, Skill] = {}
        self._disabled_skills: dict[str, Skill] = {}
        self._disabled_names: list[str] = []
        self.errors: dict[str, list[str]] = {}
        self._blocked_reasons: dict[str, tuple[str | None, str]] = {}
        self._fixed_revocations: SkillRevocations | None = revocations
        self.revoked_path: Path | None = Path(revoked_path).expanduser() if revoked_path is not None else None
        self.revocations: SkillRevocations = revocations or SkillRevocations()
        self.revocation_errors: list[str] = []

        default_parent = Path(self.dirs[-1]).expanduser().parent if len(self.dirs) >= 2 else None
        self.disabled_path: Path | None = (
            Path(disabled_path).expanduser() if disabled_path is not None
            else (default_parent / DISABLED_FILENAME if default_parent is not None else None)
        )
        self.lock_path: Path | None = (
            Path(lock_path).expanduser() if lock_path is not None
            else (default_parent / LOCK_FILENAME if default_parent is not None else None)
        )
        self.disabled_errors: list[str] = []
        self.lock_errors: list[str] = []
        self.lock_data: dict[str, dict[str, Any]] = {}
        self.last_scan: Any = None
        self.packages = SkillPackageManager(self)
        self.load()

    # ------------------------------------------------------------ reload helpers
    def _refresh_revocations(self) -> None:
        if self._fixed_revocations is not None:
            self.revocations = self._fixed_revocations
        elif self.revoked_path is not None:
            self.revocations = SkillRevocations.load(self.revoked_path)
        else:
            self.revocations = SkillRevocations()
        self.revocation_errors = list(self.revocations.errors)

    def _refresh_disabled(self) -> None:
        self._disabled_names, self.disabled_errors = _read_disabled_file(self.disabled_path)

    def _refresh_lock(self) -> None:
        self.lock_data, self.lock_errors = load_lock(self.lock_path)

    def configure_revocations(
        self,
        *,
        revocations: SkillRevocations | None = None,
        revoked_path: str | Path | None = None,
    ) -> None:
        """Replace the revocation source and reload every skill."""
        self._fixed_revocations = revocations
        self.revoked_path = Path(revoked_path).expanduser() if revoked_path is not None else None
        self.load()

    def revocation_reason(self, name: str, version: str | None = None, *,
                          source: Any = None, sources: Any = None) -> str:
        reason = self.revocations.reason(name, version, source=source, sources=sources)
        if reason:
            return reason
        if source is None and sources is None and isinstance(name, str):
            blocked = self._blocked_reasons.get(name.strip().lower())
            if blocked is not None:
                blocked_version, blocked_reason = blocked
                if version is None or version == blocked_version:
                    return blocked_reason
        return ""

    def revocation_entry(self, name: str):
        return self.revocations.entry(name)

    def is_revoked(self, name: str, version: str | None = None, *,
                   source: Any = None, sources: Any = None) -> bool:
        return bool(self.revocation_reason(name, version, source=source, sources=sources))

    @staticmethod
    def _skill_source_candidates(skill: Skill, lock_entry: dict[str, Any] | None = None) -> list[str]:
        """Collect source repository/URL strings associated with a loaded skill."""
        values: list[str] = []

        def add(value: Any) -> None:
            if isinstance(value, str):
                text = value.strip()
                if text and text not in values:
                    values.append(text)
            elif isinstance(value, (list, tuple)):
                for item in value:
                    add(item)

        if lock_entry:
            identifier = lock_entry.get("identifier")
            add(identifier)
            add(lock_entry.get("source"))
            if (isinstance(identifier, str) and "@" in identifier
                    and str(lock_entry.get("source") or "").lower() == "github"):
                add(identifier.rsplit("@", 1)[0])
        add(getattr(skill, "source", ""))
        metadata = getattr(skill, "metadata", None) or {}
        if isinstance(metadata, dict):
            for key in ("repo", "repository", "repo_url", "repository_url", "source_url",
                        "source_repo", "source_repo_url", "source_repository", "url",
                        "homepage", "code_url", "source_identifier", "install_source"):
                add(metadata.get(key))
        return values

    def revoked(self) -> list[dict[str, Any]]:
        return self.revocations.list()

    # ------------------------------------------------------------ disabled list
    def disabled_names(self) -> list[str]:
        return sorted(set(self._disabled_names) | set(self._disabled_skills))

    def is_disabled(self, name: str) -> bool:
        return name in self._disabled_names or name in self._disabled_skills

    def is_enabled(self, name: str) -> bool:
        return name in self._skills

    def all_disabled(self) -> list[Skill]:
        return [self._disabled_skills[n] for n in sorted(self._disabled_skills)]

    def disable(self, name: str) -> bool:
        if not isinstance(name, str) or not NAME_RE.match(name):
            raise SkillNotFoundError("skill not found")
        if self.get(name) is None and self.get_any(name) is None:
            reason = self.revocation_reason(name)
            if reason:
                raise SkillError(revocation_refusal(name, reason))
            raise SkillNotFoundError(f"skill '{name}' not found")
        if name in self.disabled_names():
            return True
        if self.disabled_path is None:
            raise SkillPackageError("no disabled skills list configured")
        names = self.disabled_names()
        if name not in names:
            names.append(name)
        _write_disabled_file(self.disabled_path, names)
        self.reload()
        return True

    def enable(self, name: str) -> bool:
        if not isinstance(name, str) or not NAME_RE.match(name):
            raise SkillNotFoundError("skill not found")
        if name not in self.disabled_names():
            if self.get_any(name) is not None:
                return True
            reason = self.revocation_reason(name)
            if reason:
                raise SkillError(revocation_refusal(name, reason))
            raise SkillNotFoundError(f"skill '{name}' not found")
        if self.disabled_path is None:
            raise SkillPackageError("no disabled skills list configured")
        names = [n for n in self.disabled_names() if n != name]
        _write_disabled_file(self.disabled_path, names)
        self.reload()
        if self.get_any(name) is None and self.revocation_reason(name):
            raise SkillError(revocation_refusal(name, self.revocation_reason(name)))
        return True

    # ------------------------------------------------------------ loading
    def load(self) -> None:
        self._skills = {}
        self._disabled_skills = {}
        self.errors = {}
        self._blocked_reasons = {}
        self._refresh_revocations()
        self._refresh_disabled()
        self._refresh_lock()
        if self.revocation_errors:
            self.errors["revoked_skills"] = list(self.revocation_errors)
        if self.disabled_errors:
            self.errors["disabled_skills"] = list(self.disabled_errors)
        if self.lock_errors:
            self.errors["skills_lock"] = list(self.lock_errors)
        disabled = set(self.disabled_names())
        seen_identities: set[tuple[Any, ...]] = set()
        seen_names: set[str] = set()
        for root in self.dirs:
            if not root.is_dir():
                continue
            for skill_md, category_hint in discover_skill_files(root):
                fallback_key = skill_md.parent.name
                identity = folder_identity(skill_md.parent)
                identity_key = (identity, skill_md.name)
                if identity_key in seen_identities:
                    continue  # same real folder reached through overlapping/symlinked roots
                seen_identities.add(identity_key)
                try:
                    skill = load_skill_file(skill_md, category_hint=category_hint)
                except Exception as e:
                    if skill_md.parent.name not in seen_names:
                        self.errors[fallback_key] = [str(e)]
                    seen_names.add(skill_md.parent.name)
                    continue
                entry = self.lock_data.get(skill.name)
                if entry and not skill.source:
                    skill.source = str(entry.get("source") or "")
                source_values = self._skill_source_candidates(skill, entry)
                reason = (
                    self.revocations.reason(skill.name, version=skill.version, sources=source_values)
                    or self.revocations.reason(skill_md.parent.name, version=skill.version, sources=source_values)
                )
                if reason:
                    # Refuse every copy (builtin or user) and keep files on disk
                    # untouched; the name stays globally unusable while revoked.
                    self.errors[skill.name] = [revocation_refusal(skill.name, reason)]
                    self._blocked_reasons.setdefault(skill.name, (skill.version, reason))
                    seen_names.add(skill.name)
                    continue
                errs = validate_skill(skill, known_tools=self.known_tools, skills_root=str(root))
                if errs:
                    if skill.name not in self.errors:
                        self.errors[skill.name] = errs
                    seen_names.add(skill.name)
                    continue
                if skill.name in self._skills or skill.name in self._disabled_skills:
                    # first directory wins (builtin skills cannot be shadowed by user skills)
                    continue
                if skill.name in disabled:
                    self._disabled_skills[skill.name] = skill
                    seen_names.add(skill.name)
                    continue
                self._skills[skill.name] = skill
                seen_names.add(skill.name)

    def reload(self) -> None:
        self.load()

    # ------------------------------------------------------------ queries
    def names(self) -> list[str]:
        return sorted(self._skills)

    def get(self, name: str) -> Skill | None:
        return self._skills.get(name)

    def get_any(self, name: str) -> Skill | None:
        return self._skills.get(name) or self._disabled_skills.get(name)

    def all(self) -> list[Skill]:
        return [self._skills[n] for n in sorted(self._skills)]

    def _with_status(self, skill: Skill) -> dict[str, Any]:
        entry = skill.summary()
        disabled = self.is_disabled(skill.name)
        entry.update({
            "enabled": not disabled,
            "disabled": disabled,
            "revoked": False,
            "revocation_reason": "",
        })
        return entry

    def list(self, *, include_disabled: bool = False) -> list[dict[str, Any]]:
        skills = self.all()
        if include_disabled:
            skills = skills + self.all_disabled()
        skills = sorted(skills, key=lambda s: ((s.category or ""), s.name))
        return [self._with_status(s) for s in skills]

    def index_entries(self) -> list[dict[str, Any]]:
        return build_index_entries(self.all())

    def index_text(self, *, max_tokens: int = DEFAULT_INDEX_TOKEN_BUDGET) -> str:
        return build_skill_index(self.all(), max_tokens=max_tokens)

    def build_index(self, *, max_tokens: int = DEFAULT_INDEX_TOKEN_BUDGET) -> str:
        return self.index_text(max_tokens=max_tokens)

    def index_tokens(self, *, max_tokens: int = DEFAULT_INDEX_TOKEN_BUDGET) -> int:
        return estimate_index_tokens(self.index_text(max_tokens=max_tokens))

    def catalog(self) -> list[dict[str, Any]]:
        """All discovered builtin/installed skills with status flags (including disabled/revoked)."""
        builtin_root = (Path(__file__).resolve().parent / "builtin_skills").resolve()
        user_root = self.dirs[-1].resolve() if len(self.dirs) >= 2 else None
        seen: set[str] = set()
        seen_identities: set[tuple[Any, ...]] = set()
        items: list[dict[str, Any]] = []
        disabled = set(self.disabled_names())
        for root in self.dirs:
            if not root.is_dir():
                continue
            for skill_md, category_hint in discover_skill_files(root):
                identity_key = (folder_identity(skill_md.parent), skill_md.name)
                if identity_key in seen_identities:
                    continue
                try:
                    skill = load_skill_file(skill_md, category_hint=category_hint)
                except Exception:
                    continue
                seen_identities.add(identity_key)
                if skill.name in seen:
                    continue
                seen.add(skill.name)
                entry = self.lock_data.get(skill.name)
                if entry and not skill.source:
                    skill.source = str(entry.get("source") or "")
                path = Path(skill.path).resolve()
                builtin = path == builtin_root or path.is_relative_to(builtin_root)
                installed = bool(user_root is not None and (path == user_root or path.is_relative_to(user_root)))
                source_values = self._skill_source_candidates(skill, entry)
                reason = (
                    self.revocations.reason(skill.name, version=skill.version, sources=source_values)
                    or self.revocations.reason(skill_md.parent.name, version=skill.version, sources=source_values)
                )
                is_disabled = skill.name in disabled
                data = skill.summary()
                data.update({
                    "enabled": not is_disabled and not reason and skill.name in self._skills,
                    "disabled": is_disabled,
                    "revoked": bool(reason),
                    "revocation_reason": reason,
                    "builtin": builtin,
                    "installed": installed and not builtin,
                    "managed": bool(entry),
                })
                items.append(data)
        items.sort(key=lambda d: ((d.get("category") or ""), d["name"]))
        return items

    def show(self, name: str) -> dict[str, Any]:
        skill = self.get_any(name)
        reason = self.revocation_reason(name)
        if skill is None:
            if reason:
                raise SkillNotFoundError(revocation_refusal(name, reason))
            raise SkillNotFoundError(f"skill '{name}' not found")
        data = skill.to_dict()
        disabled = self.is_disabled(name)
        data.update({
            "enabled": not disabled,
            "disabled": disabled,
            "revoked": False,
            "revocation_reason": "",
        })
        return data

    def files(self, name: str) -> list[dict[str, Any]]:
        skill = self.get_any(name)
        if skill is None:
            reason = self.revocation_reason(name)
            if reason:
                raise SkillNotFoundError(revocation_refusal(name, reason))
            raise SkillNotFoundError(f"skill '{name}' not found")
        return list(skill.files)

    # ------------------------------------------------------------ create/delete
    def create(
        self,
        name: str,
        description: str,
        instructions: str,
        *,
        version: str = "0.1.0",
        tools: list[str] | None = None,
        dependencies: list[str] | None = None,
        author: str = "KAI user",
        overwrite: bool = False,
        source: str = "local",
    ) -> Skill:
        source_revoked = self.revocations.reason(name, version=version, source=source)
        if source_revoked:
            raise SkillError(revocation_refusal(name, source_revoked))
        refusal = validate_install_source(source_id=source, identifier=name)
        if refusal:
            raise SkillError(refusal)
        if not NAME_RE.match(name or ""):
            raise SkillError("skill name must be 2-49 chars: lowercase letters, digits and hyphen")
        revoked_reason = self.revocations.reason(name, version=version)
        if revoked_reason:
            raise SkillError(revocation_refusal(name, revoked_reason))
        if not self.dirs:
            raise SkillError("no skills directory configured")
        if not isinstance(tools, (list, type(None))) or not isinstance(dependencies, (list, type(None))):
            raise SkillError("tools and dependencies must be lists of names")
        user_root = self.dirs[-1].resolve()
        target_dir = user_root / name  # legacy user dir is last
        existing = self._skills.get(name)
        if existing is not None:
            if not overwrite:
                raise SkillError(f"skill '{name}' already exists")
            if not Path(existing.path).resolve().is_relative_to(user_root):
                # never shadow or overwrite a builtin skill with a user copy
                raise SkillError(f"builtin skill '{name}' cannot be overwritten; choose a new name")
        if name in self.disabled_names():
            raise SkillError(f"skill '{name}' is disabled; enable or uninstall it instead")
        if target_dir.exists() and not overwrite:
            raise SkillError(f"skill '{name}' already exists")
        tools = list(tools or [])
        dependencies = list(dependencies or [])
        candidate = Skill(
            name=name, version=version, description=description, instructions=instructions,
            tools=tools, dependencies=dependencies, author=author, license="Apache-2.0",
            path=str(target_dir), source=source,
        )
        errs = validate_skill(candidate, known_tools=self.known_tools, skills_root=str(user_root))
        if errs:
            raise SkillError("invalid skill: " + "; ".join(errs))
        target_dir.mkdir(parents=True, exist_ok=True)
        # Build the frontmatter with a real YAML serializer so free-text fields
        # (description, author, tool names) can never inject extra frontmatter keys.
        meta = {
            "name": name,
            "version": version,
            "description": " ".join(str(description).split()),
            "author": str(author),
            "license": "Apache-2.0",
            "tools": tools,
            "dependencies": dependencies,
            "source": source,
        }
        frontmatter = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip()
        title = name.replace("-", " ").title()
        md = f"---\n{frontmatter}\n---\n\n# {title}\n\n{instructions.strip()}\n"
        (target_dir / "SKILL.md").write_text(md, encoding="utf-8")
        self.reload()
        skill = self.get(name)
        if skill is None:
            raise SkillError("skill was written but failed validation: " + "; ".join(self.errors.get(name, [])))
        return skill

    @staticmethod
    def install_refusal(source_id: str = "", identifier: str = "") -> str:
        """Public policy check for any future skill installer / update path."""
        return validate_install_source(source_id=source_id, identifier=identifier)

    @staticmethod
    def excluded_source_notice(source_id: str = "", identifier: str = "") -> str:
        return source_refusal_notice(source_id=source_id, identifier=identifier)

    # ------------------------------------------------------------ package ops
    def install(self, source: str, identifier: str, *, commit: str | None = None,
                allow_branch: bool = False, allow_dangerous: bool = False,
                github_fetcher: Any = None) -> Skill:
        skill, scan = self.packages.install(
            source, identifier, commit=commit, allow_branch=allow_branch,
            allow_dangerous=allow_dangerous, github_fetcher=github_fetcher,
        )
        self.last_scan = scan
        return skill

    def update(self, name: str, *, force: bool = False, allow_dangerous: bool = False,
               github_fetcher: Any = None) -> Skill:
        skill, scan = self.packages.update(
            name, force=force, allow_dangerous=allow_dangerous, github_fetcher=github_fetcher,
        )
        self.last_scan = scan
        return skill

    def uninstall(self, name: str) -> bool:
        return self.packages.uninstall(name)

    def delete(self, name: str) -> bool:
        return self.uninstall(name)
