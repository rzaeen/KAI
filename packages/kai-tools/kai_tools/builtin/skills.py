"""Safe read-only skill tools for the KAI agent.

``skills_list`` returns the deterministic compact skill index (within the
1200-token budget) and ``skill_view`` returns a skill's SKILL.md plus its
resource list, or one requested resource file on demand. Both tools are
``read`` permission (no approval needed) and enforce the skill-folder jail at
read time: absolute paths, ``..`` segments, symlinks and files outside the
skill folder are refused even if the registry changed after loading.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from kai_core.tools import Tool, ToolContext
from kai_core.types import ToolResult

MAX_INDEX_TOKENS = 1200
MAX_SKILL_VIEW_CHARS = 4000
MAX_RESOURCE_VIEW_CHARS = 60_000
MAX_SKILL_FILE_BYTES = 1024 * 1024


def _estimate_tokens(text: str) -> int:
    return len(text) // 3 + 1 if text else 0


def _provider_error(provider: Any) -> str | None:
    return None if provider is not None else "skill registry is not available"


def _field(skill: Any, key: str, default: Any = None) -> Any:
    if isinstance(skill, dict):
        return skill.get(key, default)
    return getattr(skill, key, default)


def _safe_files(skill: Any) -> list[dict[str, Any]]:
    files = _field(skill, "files", None)
    if isinstance(files, list):
        return [dict(f) for f in files if isinstance(f, dict) and isinstance(f.get("path"), str)]
    # Fallback for a provider that did not populate ``files``: scan safely.
    path = str(_field(skill, "path", "") or "")
    if not path:
        return []
    try:
        from kai_skills.loader import scan_skill_resources
        return scan_skill_resources(path)
    except Exception as exc:
        raise ValueError(f"cannot scan skill resources: {exc}") from None


def _files_listing(files: list[dict[str, Any]]) -> list[str]:
    if not files:
        return ["Files (0): (none)"]
    lines = [f"Files ({len(files)}):"]
    for item in files:
        lines.append(f"- {item.get('path')} ({item.get('kind', 'file')}, {item.get('size', 0)} B)")
    return lines


def _truncate(text: str, limit: int, total: int, hint: str) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    marker = f"\n...[truncated: {total} chars total; {hint}]"
    if len(marker) >= limit:
        return marker[:limit], True
    keep = max(0, limit - len(marker))
    return text[:keep].rstrip() + marker, True


def _check_base(skill: Any) -> Path:
    raw = str(_field(skill, "path", "") or "")
    if not raw:
        raise ValueError("skill folder is unavailable")
    base = Path(raw)
    if base.is_symlink():
        raise ValueError("symlink not allowed in skill folder")
    try:
        resolved = base.resolve(strict=True)
    except FileNotFoundError:
        raise ValueError("skill folder is unavailable") from None
    if not resolved.is_dir():
        raise ValueError("skill folder is unavailable")
    return resolved


def _read_safe_file(base: Path, parts: list[str], *, raw_for_error: str) -> Path:
    current = base
    for i, part in enumerate(parts):
        current = current / part
        try:
            is_link = current.is_symlink()
        except OSError:
            is_link = False
        if is_link:
            rel = "/".join(parts[: i + 1])
            raise ValueError(f"symlink not allowed in skill files: {rel}")
    try:
        candidate = current.resolve(strict=True)
    except FileNotFoundError:
        raise ValueError(f"file not found in skill: {raw_for_error}") from None
    try:
        candidate.relative_to(base)
    except ValueError:
        raise ValueError("file_path must stay inside the skill folder") from None
    if not candidate.is_file():
        raise ValueError(f"not a regular file: {raw_for_error}")
    try:
        size = candidate.stat().st_size
    except OSError:
        raise ValueError(f"cannot read skill file: {raw_for_error}") from None
    if size > MAX_SKILL_FILE_BYTES:
        raise ValueError("skill file is too large (max 1 MB)")
    return candidate


def _normalise_relative(file_path: str) -> str:
    raw = str(file_path)
    if "\x00" in raw:
        raise ValueError("invalid file_path")
    if raw.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", raw):
        raise ValueError("file_path must be relative to the skill folder")
    norm = raw.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    if not norm or norm in (".", ".."):
        raise ValueError("file_path must stay inside the skill folder")
    if ":" in norm:
        raise ValueError("file_path must stay inside the skill folder")
    parts = norm.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError("file_path must stay inside the skill folder")
    return norm


def _read_text(path: Path, *, raw_for_error: str) -> str:
    try:
        data = path.read_bytes()
    except OSError:
        raise ValueError(f"cannot read file: {raw_for_error}") from None
    if len(data) > MAX_SKILL_FILE_BYTES:
        raise ValueError("skill file is too large (max 1 MB)")
    return data.decode("utf-8", errors="replace")


def _unavailable_reason(provider: Any, name: str) -> str | None:
    fn = getattr(provider, "revocation_reason", None)
    reason = ""
    if callable(fn):
        try:
            reason = str(fn(name) or "")
        except Exception:
            reason = ""
    if not reason:
        fn = getattr(provider, "is_revoked", None)
        if callable(fn):
            try:
                if fn(name):
                    reason = "revoked"
            except Exception:
                pass
    if reason:
        return f"skill '{name}' is revoked: {reason}"
    fn = getattr(provider, "is_disabled", None)
    if callable(fn):
        try:
            if fn(name):
                return f"skill '{name}' is disabled"
        except Exception:
            pass
    return None


class SkillsListTool(Tool):
    name = "skills_list"
    description = (
        "List the available KAI skills as a compact deterministic index (name, short description, "
        "category, tags and declared tools) within a bounded budget. Disabled and revoked skills "
        "are not listed. Use skill_view to read a skill's full instructions or reference files."
    )
    permission = "read"
    timeout = 10.0
    parameters = {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }

    def __init__(self, skill_provider: Any | None = None, *, max_tokens: int = MAX_INDEX_TOKENS) -> None:
        self.skill_provider = skill_provider
        self.max_tokens = max(1, int(max_tokens))

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:  # noqa: ARG002
        provider = self.skill_provider
        err = _provider_error(provider)
        if err:
            return ToolResult(ok=False, error=err)
        text = ""
        fn = getattr(provider, "index_text", None)
        if callable(fn):
            try:
                try:
                    value = fn(max_tokens=self.max_tokens)
                except TypeError:
                    value = fn()
                if isinstance(value, str):
                    text = value
            except Exception:
                text = ""
        if not text:
            fn = getattr(provider, "build_index", None)
            if callable(fn):
                try:
                    value = fn(max_tokens=self.max_tokens)
                    if isinstance(value, str):
                        text = value
                except Exception:
                    text = ""
        if not text:
            return ToolResult(ok=True, output="No skills are available.", metadata={"count": 0, "tokens": 0})
        tokens = _estimate_tokens(text)
        if tokens > self.max_tokens:
            max_chars = max(0, self.max_tokens * 3 - 3)
            if len(text) > max_chars:
                suffix = " …"
                if max_chars > len(suffix):
                    text = text[: max_chars - len(suffix)].rstrip() + suffix
                else:
                    text = text[:max_chars]
            tokens = _estimate_tokens(text)
        count = 0
        names_fn = getattr(provider, "names", None)
        if callable(names_fn):
            try:
                count = len(list(names_fn()))
            except Exception:
                count = 0
        if not count:
            count = sum(1 for line in text.splitlines() if line.startswith("- "))
        return ToolResult(
            ok=True,
            output=text,
            metadata={"count": count, "tokens": tokens, "budget": self.max_tokens},
        )


class SkillViewTool(Tool):
    name = "skill_view"
    description = (
        "Read a KAI skill safely. With no file_path, returns the SKILL.md text and the list of "
        "bundle files (references/templates/assets/scripts). With file_path, returns that one "
        "resource file. Absolute paths, '..' escapes and symlinks are refused; disabled and "
        "revoked skills cannot be viewed. Read-only and approval-free."
    )
    permission = "read"
    timeout = 10.0
    parameters = {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "Skill name, as listed by skills_list"},
            "file_path": {
                "type": "string",
                "description": "Optional resource path inside the skill folder, e.g. references/guide.md",
            },
        },
        "required": ["name"],
        "additionalProperties": False,
    }

    def __init__(self, skill_provider: Any | None = None) -> None:
        self.skill_provider = skill_provider

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:  # noqa: ARG002
        provider = self.skill_provider
        err = _provider_error(provider)
        if err:
            return ToolResult(ok=False, error=err)
        if not isinstance(args, dict):
            return ToolResult(ok=False, error="arguments must be a JSON object")
        name = args.get("name")
        if not isinstance(name, str) or not name.strip():
            return ToolResult(ok=False, error="name is required")
        name = name.strip()
        reason = _unavailable_reason(provider, name)
        if reason:
            return ToolResult(ok=False, error=reason)
        skill = None
        get_fn = getattr(provider, "get", None)
        if callable(get_fn):
            try:
                skill = get_fn(name)
            except Exception:
                skill = None
        if skill is None:
            return ToolResult(ok=False, error=f"skill '{name}' not found")
        if not _field(skill, "source_trusted", True):
            return ToolResult(ok=False, error=f"skill '{name}' is from an untrusted source")

        file_path = args.get("file_path")
        if file_path is not None and not isinstance(file_path, str):
            return ToolResult(ok=False, error="file_path must be a string")
        try:
            files = _safe_files(skill)
            version = str(_field(skill, "version", "") or "")
            category = str(_field(skill, "category", "") or "")
            description = str(_field(skill, "description", "") or "")
            header = [f"Skill: {name} (v{version})" + (f" [{category}]" if category else "")]
            if description:
                header.append(f"Description: {description}")

            if file_path is None or not str(file_path).strip():
                # SKILL.md (main instructions) with safe read-time path checks.
                text = ""
                base_raw = str(_field(skill, "path", "") or "")
                if base_raw:
                    base = _check_base(skill)
                    md_path = _read_safe_file(base, ["SKILL.md"], raw_for_error="SKILL.md")
                    text = _read_text(md_path, raw_for_error="SKILL.md")
                else:
                    text = str(_field(skill, "content", "") or _field(skill, "instructions", "") or "")
                if not text:
                    return ToolResult(ok=False, error=f"SKILL.md is unavailable for skill '{name}'")
                body, truncated = _truncate(
                    text, MAX_SKILL_VIEW_CHARS, len(text),
                    "full text is in SKILL.md",
                )
                output = "\n".join(header + _files_listing(files) + ["", "--- SKILL.md ---", body])
                return ToolResult(
                    ok=True,
                    output=output,
                    metadata={
                        "name": name, "version": version, "file_path": None,
                        "files": files, "files_count": len(files), "truncated": truncated,
                        "chars": len(text),
                    },
                )

            norm = _normalise_relative(file_path)
            if norm.lower() == "skill.md":
                base = _check_base(skill)
                md_path = _read_safe_file(base, ["SKILL.md"], raw_for_error="SKILL.md")
                text = _read_text(md_path, raw_for_error="SKILL.md")
                body, truncated = _truncate(text, MAX_SKILL_VIEW_CHARS, len(text), "full text is in SKILL.md")
                output = "\n".join(header + _files_listing(files) + ["", "--- SKILL.md ---", body])
                return ToolResult(
                    ok=True,
                    output=output,
                    metadata={
                        "name": name, "version": version, "file_path": "SKILL.md",
                        "files": files, "files_count": len(files), "truncated": truncated,
                        "chars": len(text),
                    },
                )

            by_path = {str(item.get("path", "")): item for item in files}
            entry = by_path.get(norm)
            if entry is None:
                return ToolResult(ok=False, error=f"file not found in skill '{name}': {norm}")
            base = _check_base(skill)
            parts = norm.split("/")
            candidate = _read_safe_file(base, parts, raw_for_error=norm)
            text = _read_text(candidate, raw_for_error=norm)
            body, truncated = _truncate(
                text, MAX_RESOURCE_VIEW_CHARS, len(text),
                "full text is in the resource file",
            )
            kind = str(entry.get("kind", "file"))
            output = "\n".join(
                [header[0], f"File: {norm} ({kind}, {entry.get('size', 0)} B)"]
                + _files_listing(files)
                + ["", "--- File content ---", body]
            )
            return ToolResult(
                ok=True,
                output=output,
                metadata={
                    "name": name, "version": version, "file_path": norm, "kind": kind,
                    "files": files, "files_count": len(files), "truncated": truncated,
                    "chars": len(text),
                },
            )
        except ValueError as exc:
            return ToolResult(ok=False, error=str(exc))
        except Exception as exc:
            return ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")
