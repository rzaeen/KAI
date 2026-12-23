"""Skills registry: discovers, validates, lists and creates user skills."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import yaml

from kai_core.errors import SkillError
from .loader import NAME_RE, Skill, load_skill_file, validate_skill
from .sources import source_refusal_notice, validate_install_source

class SkillsRegistry:
    def __init__(self, dirs: list[str | Path], known_tools: list[str] | None = None) -> None:
        self.dirs = [Path(d) for d in dirs]
        self.known_tools = known_tools
        self._skills: dict[str, Skill] = {}
        self.errors: dict[str, list[str]] = {}
        self.load()

    def load(self) -> None:
        self._skills = {}
        self.errors = {}
        for root in self.dirs:
            if not root.is_dir():
                continue
            for skill_md in sorted(root.glob("*/SKILL.md")):
                try:
                    skill = load_skill_file(skill_md)
                except Exception as e:
                    self.errors[skill_md.parent.name] = [str(e)]
                    continue
                errs = validate_skill(skill, known_tools=self.known_tools, skills_root=str(root))
                if errs:
                    self.errors[skill.name] = errs
                    continue
                if skill.name in self._skills:
                    # first directory wins (builtin skills cannot be shadowed by user skills)
                    continue
                self._skills[skill.name] = skill

    def reload(self) -> None:
        self.load()

    def names(self) -> list[str]:
        return sorted(self._skills)

    def get(self, name: str) -> Skill | None:
        return self._skills.get(name)

    def all(self) -> list[Skill]:
        return [self._skills[n] for n in sorted(self._skills)]

    def list(self) -> list[dict[str, Any]]:
        return [s.summary() for s in self.all()]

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
        refusal = validate_install_source(source_id=source, identifier=name)
        if refusal:
            raise SkillError(refusal)
        if not NAME_RE.match(name or ""):
            raise SkillError("skill name must be 2-49 chars: lowercase letters, digits and hyphen")
        if not self.dirs:
            raise SkillError("no skills directory configured")
        if not isinstance(tools, (list, type(None))) or not isinstance(dependencies, (list, type(None))):
            raise SkillError("tools and dependencies must be lists of names")
        user_root = self.dirs[-1].resolve()
        target_dir = user_root / name  # user dir is last
        existing = self._skills.get(name)
        if existing is not None:
            if not overwrite:
                raise SkillError(f"skill '{name}' already exists")
            if not Path(existing.path).resolve().is_relative_to(user_root):
                # never shadow or overwrite a builtin skill with a user copy
                raise SkillError(f"builtin skill '{name}' cannot be overwritten; choose a new name")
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

    def delete(self, name: str) -> bool:
        skill = self._skills.get(name)
        if not skill:
            return False
        # never delete builtin skills (they live in the package directory), nor a
        # configured skills root itself; compare resolved paths with a real
        # prefix check (str.startswith would accept sibling dirs like skills-evil).
        path = Path(skill.path).resolve()
        protected_roots = [(Path(__file__).resolve().parent / "builtin_skills").resolve()]
        if len(self.dirs) >= 2:
            protected_roots.append(self.dirs[0].resolve())
        for base in protected_roots:
            if path == base or path.is_relative_to(base):
                raise SkillError("builtin skills cannot be deleted")
        for root in self.dirs:
            if path == root.resolve():
                raise SkillError("refusing to delete the skills directory itself")
        shutil.rmtree(path)
        self.reload()
        return True
