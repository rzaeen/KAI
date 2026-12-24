"""Safe preview/apply importers for common AI assistant data layouts.

Sources: OpenClaw, Claude, Codex and Cursor. Preview is read-only. Apply requires
``confirm=True`` and never copies API keys, tokens, secrets or credentials; any
detected secret line is discarded/redacted and reported as a warning.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from kai_memory.store import contains_secret, redact_secrets

MAX_FILES = 500
MAX_FILE_BYTES = 256 * 1024
MAX_MEMORY_CHARS = 4000
MAX_SKILLS = 50

SOURCES: dict[str, dict[str, str]] = {
    "openclaw": {"name": "OpenClaw", "description": "بيانات OpenClaw المحلية (ذاكرة ومهارات).", "home": ".openclaw"},
    "claude": {"name": "Claude", "description": "ملفات Claude المحلية (ذاكرة وتعليمات ومهارات).", "home": ".claude"},
    "codex": {"name": "Codex", "description": "ملفات Codex المحلية (ذاكرة وتعليمات ومهارات).", "home": ".codex"},
    "cursor": {"name": "Cursor", "description": "قواعد وذاكرة Cursor المحلية.", "home": ".cursor"},
}

_SECRET_NAME_RE = re.compile(
    r"(?i)(^|[._-])(env|secret|secrets|credential|credentials|token|tokens|auth|cookie|cookies|"
    r"settings|config|providers|telegram|mcp|keyring|private)([._-]|$)"
)
_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", "cache"}
_MEMORY_FIELDS = ("memories", "memory", "notes", "instructions", "preferences", "facts", "rules")
ALLOWED_SETTING_KEYS = {
    "language", "theme", "accent", "font_scale", "sidebar_density", "reduce_motion",
    "temperature", "max_steps", "max_seconds", "max_tool_calls", "max_tokens",
    "max_output_tokens", "max_context_tokens", "skills_auto_route", "routing_enabled",
    "memory_recall_tokens", "context_compression", "context_compression_ratio",
    "context_keep_recent", "terminal_backend",
}
_SETTINGS_FILENAMES = {"settings.json", "config.json", "preferences.json"}
_INSTRUCTION_FILENAMES = {"agents.md", "claude.md", "instructions.md", ".cursorrules", "cursorrules", "rules.md"}


def _extract_safe_settings(raw: Any, warnings: list[str]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    skipped_secret = 0
    secret_word = re.compile(r"(?i)(api[_-]?key|token|secret|password|passwd|credential|cookie|auth)")
    for key, value in raw.items():
        if not isinstance(key, str) or secret_word.search(key):
            skipped_secret += 1
            continue
        if key not in ALLOWED_SETTING_KEYS:
            continue
        if isinstance(value, bool):
            out[key] = value
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            out[key] = value
        elif isinstance(value, str) and len(value) <= 200 and not contains_secret(value):
            out[key] = value
    if skipped_secret:
        msg = f"skipped {skipped_secret} sensitive setting key(s); secrets are never imported"
        if msg not in warnings:
            warnings.append(msg)
    return out
_TEXT_FIELDS = ("content", "text", "memory", "note", "value", "instruction")


class ImportErrorKai(ValueError):
    pass


class ImportConfirmationRequired(ImportErrorKai):
    pass


class ImportSourceError(ImportErrorKai):
    pass


def _normalize(text: str) -> str:
    return " ".join(str(text or "").lower().split())


def source_root(source: str, data_dir: str | Path, *, env: dict[str, str] | None = None) -> Path:
    sid = str(source or "").strip().lower()
    if sid not in SOURCES:
        raise ImportSourceError("unknown import source")
    environ = os.environ if env is None else env
    env_key = f"KAI_IMPORT_{sid.upper()}"
    env_value = str(environ.get(env_key) or "").strip()
    base = Path(data_dir)
    if env_value:
        return Path(env_value).expanduser()
    for local in (base / "imports" / sid, base / sid):
        if local.exists():
            return local
    return Path.home() / SOURCES[sid]["home"]


def list_sources(data_dir: str | Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for sid, meta in SOURCES.items():
        root = source_root(sid, data_dir)
        available = bool(root.is_dir() and not root.is_symlink())
        out.append({
            "id": sid,
            "name": meta["name"],
            "description": meta["description"],
            "available": available,
            "path": str(root),
            "root": str(root),
        })
    return out


def _safe_read_text(path: Path) -> str | None:
    try:
        if path.is_symlink() or not path.is_file():
            return None
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _sanitize_content(text: str, warnings: list[str], source: str) -> str:
    cleaned_lines: list[str] = []
    redacted_any = False
    for line in str(text or "").splitlines():
        if contains_secret(line):
            redacted_any = True
            continue
        if "[REDACTED]" in redact_secrets(line) and not contains_secret(line):
            redacted_any = True
            continue
        cleaned_lines.append(line)
    if redacted_any:
        msg = f"redacted potential secret line(s) from {source} content"
        if msg not in warnings:
            warnings.append(msg)
    return "\n".join(cleaned_lines).strip()


def _clean_candidate(content: str, warnings: list[str], origin: str) -> str:
    text = _sanitize_content(content, warnings, origin)
    if len(text) > MAX_MEMORY_CHARS:
        text = text[:MAX_MEMORY_CHARS].rstrip()
    return text


def _extract_json_candidates(path: Path, raw: Any, relative: str, warnings: list[str]) -> list[dict[str, Any]]:
    items: list[Any] = []
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, dict):
        for field in _MEMORY_FIELDS:
            val = raw.get(field)
            if isinstance(val, list):
                items.extend(val)
            elif isinstance(val, str) and val.strip():
                items.append(val)
        # Never recurse into arbitrary config objects (could contain credentials).
    out: list[dict[str, Any]] = []
    for entry in items:
        content = ""
        if isinstance(entry, str):
            content = entry
        elif isinstance(entry, dict):
            for field in _TEXT_FIELDS:
                val = entry.get(field)
                if isinstance(val, str) and val.strip():
                    content = val
                    break
        if not content.strip():
            continue
        cleaned = _clean_candidate(content, warnings, relative)
        if cleaned:
            out.append({"content": cleaned, "origin": relative})
    return out


def _skill_folder_safe(folder: Path) -> tuple[bool, str]:
    """Reject skill folders containing symlinks, secret-named files or secret text."""
    if folder.is_symlink():
        return False, "symlink folder"
    count = 0
    for dirpath, dirnames, filenames in os.walk(folder, topdown=True, followlinks=False):
        current = Path(dirpath)
        for d in list(dirnames):
            if (current / d).is_symlink():
                return False, "symlink directory"
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        for fname in filenames:
            path = current / fname
            if path.is_symlink():
                return False, "symlink file"
            if _SECRET_NAME_RE.search(fname.lower()):
                return False, "secret-like filename"
            count += 1
            if count > 100:
                return False, "too many files"
            if path.suffix.lower() in (".md", ".txt", ".json", ".jsonl", ".py", ".yaml", ".yml", ".toml", ".env"):
                text = _safe_read_text(path)
                if text is None:
                    return False, "unreadable file"
                if contains_secret(text):
                    return False, "file contains a secret"
    return True, ""


def _scan_root(root: Path, source: str, warnings: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, dict[str, Any], list[dict[str, Any]]]:
    memories: list[dict[str, Any]] = []
    skills: list[dict[str, Any]] = []
    settings_out: dict[str, Any] = {}
    instructions: list[dict[str, Any]] = []
    skipped = 0
    if not root.is_dir() or root.is_symlink():
        warnings.append(f"import source directory not found: {source}")
        return memories, skills, 0, settings_out, instructions
    seen_files = 0
    seen_skill_dirs: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        current = Path(dirpath)
        try:
            depth = len(current.relative_to(root).parts)
        except Exception:
            continue
        if depth >= 5:
            dirnames[:] = []
            continue
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in _SKIP_DIRS and not d.startswith(".") and not (current / d).is_symlink()
        )
        for fname in sorted(filenames):
            if seen_files >= MAX_FILES:
                warnings.append("import file limit reached; remaining files were skipped")
                return memories, skills, skipped, settings_out, instructions
            path = current / fname
            if path.is_symlink() or not path.is_file():
                continue
            rel = str(path.relative_to(root)).replace("\\", "/")
            low_name = fname.lower()
            if low_name in _SETTINGS_FILENAMES:
                seen_files += 1
                text = _safe_read_text(path)
                if text is not None:
                    try:
                        parsed_cfg = json.loads(text)
                        if isinstance(parsed_cfg, dict):
                            raw_cfg = parsed_cfg.get("settings") if isinstance(parsed_cfg.get("settings"), dict) else parsed_cfg
                            settings_out.update(_extract_safe_settings(raw_cfg, warnings))
                        else:
                            skipped += 1
                    except Exception:
                        skipped += 1
                        warnings.append(f"invalid settings JSON skipped at {rel}")
                else:
                    skipped += 1
                continue
            if _SECRET_NAME_RE.search(low_name):
                skipped += 1
                continue
            if low_name in _INSTRUCTION_FILENAMES or "instructions" in low_name:
                seen_files += 1
                text = _safe_read_text(path)
                if text is None:
                    skipped += 1
                    continue
                cleaned = _clean_candidate(text, warnings, rel)
                if cleaned:
                    instructions.append({"name": fname, "origin": rel, "content": cleaned})
                else:
                    skipped += 1
                continue
            seen_files += 1
            if fname == "SKILL.md":
                folder = current
                key = str(folder.resolve())
                if key in seen_skill_dirs:
                    continue
                seen_skill_dirs.add(key)
                if len(skills) >= MAX_SKILLS:
                    skipped += 1
                    continue
                try:
                    safe_folder, reason = _skill_folder_safe(folder)
                    if not safe_folder:
                        skipped += 1
                        warnings.append(f"skill at {rel} skipped: {reason}")
                        continue
                    from kai_skills.loader import load_skill_file
                    skill = load_skill_file(path)
                    skills.append({
                        "name": skill.name,
                        "description": skill.description,
                        "version": skill.version,
                        "folder": str(folder),
                        "origin": rel,
                    })
                except Exception as exc:
                    skipped += 1
                    warnings.append(f"invalid skill at {rel}: {type(exc).__name__}")
                continue
            suffix = path.suffix.lower()
            if suffix not in (".md", ".txt", ".json", ".jsonl"):
                continue
            if rel.lower().startswith("readme"):
                skipped += 1
                continue
            text = _safe_read_text(path)
            if text is None:
                skipped += 1
                warnings.append(f"skipped unreadable or oversized file at {rel}")
                continue
            if suffix in (".md", ".txt"):
                cleaned = _clean_candidate(text, warnings, rel)
                if cleaned:
                    memories.append({"content": cleaned, "origin": rel})
                else:
                    skipped += 1
            elif suffix == ".json":
                try:
                    raw = json.loads(text)
                except (json.JSONDecodeError, ValueError):
                    skipped += 1
                    warnings.append(f"invalid JSON skipped at {rel}")
                    continue
                for item in _extract_json_candidates(path, raw, rel, warnings):
                    memories.append(item)
            elif suffix == ".jsonl":
                for line_no, line in enumerate(text.splitlines(), 1):
                    if not line.strip():
                        continue
                    try:
                        obj = json.loads(line)
                    except (json.JSONDecodeError, ValueError):
                        skipped += 1
                        warnings.append(f"invalid JSONL line skipped at {rel}")
                        continue
                    rows = _extract_json_candidates(path, [obj], rel, warnings) if isinstance(obj, dict) else []
                    if not rows and isinstance(obj, dict):
                        rows = _extract_json_candidates(path, {"memory": [obj]}, rel, warnings)
                    for item in rows:
                        memories.append(item)
    return memories, skills, skipped, settings_out, instructions


def collect_candidates(source: str, data_dir: str | Path, *, env: dict[str, str] | None = None) -> dict[str, Any]:
    sid = str(source or "").strip().lower()
    if sid not in SOURCES:
        raise ImportSourceError("unknown import source")
    root = source_root(sid, data_dir, env=env)
    warnings: list[str] = []
    memories, skills, skipped, settings_out, instructions = _scan_root(root, sid, warnings)
    return {
        "source": sid,
        "root": str(root),
        "memories": memories,
        "skills": skills,
        "settings": settings_out,
        "instructions": instructions,
        "skipped": int(skipped),
        "warnings": warnings,
    }


def preview_import(source: str, data_dir: str | Path, *, env: dict[str, str] | None = None) -> dict[str, Any]:
    collected = collect_candidates(source, data_dir, env=env)
    warnings = list(collected["warnings"])
    memories = collected["memories"]
    skills = collected["skills"]
    settings_safe = collected.get("settings") or {}
    instructions = collected.get("instructions") or []
    preview_memories = [
        {"content": m["content"][:400], "origin": m["origin"], "length": len(m["content"])}
        for m in memories[:100]
    ]
    preview_skills = [
        {"name": s["name"], "description": s["description"], "version": s["version"], "origin": s["origin"]}
        for s in skills[:MAX_SKILLS]
    ]
    if len(memories) > 100:
        warnings.append("preview truncated to 100 memory candidates")
    instructions_flag = bool(instructions)
    counts = {
        "memories": len(memories), "skills": len(skills), "settings": len(settings_safe),
        "instructions": instructions_flag, "skipped": int(collected["skipped"]),
    }
    return {
        "source": collected["source"],
        "available": Path(collected["root"]).is_dir(),
        "root": collected["root"],
        "items": {"memories": counts["memories"], "skills": counts["skills"],
                  "settings": counts["settings"], "instructions": instructions_flag},
        "memories": preview_memories,
        "skills": preview_skills,
        "settings": settings_safe,
        "instructions": [{"name": i.get("name"), "origin": i.get("origin"), "length": len(i.get("content") or "")}
                         for i in instructions],
        "counts": counts,
        "skipped": int(collected["skipped"]),
        "warnings": warnings,
    }


def apply_import(source: str, data_dir: str | Path, container: Any, *, confirm: Any = False,
                 overwrite: Any = False, env: dict[str, str] | None = None) -> dict[str, Any]:
    if confirm is not True:
        raise ImportConfirmationRequired("confirm=true is required to apply an import")
    collected = collect_candidates(source, data_dir, env=env)
    warnings = list(collected["warnings"])
    imported = 0
    skipped = int(collected["skipped"])
    # Deduplicate against existing memories and within the import set.
    existing = set()
    try:
        for m in container.memory.list_memories():
            existing.add(_normalize(m.get("content") or ""))
    except Exception:
        pass
    for item in collected["memories"]:
        content = str(item.get("content") or "").strip()
        if not content:
            skipped += 1
            continue
        key = _normalize(content)
        if key in existing or contains_secret(content):
            skipped += 1
            continue
        try:
            container.memory.add_memory(
                content, kind="fact", tags=f"import,{collected['source']}",
                scope="global", reason=f"Imported from {collected['source']}",
            )
            existing.add(key)
            imported += 1
        except Exception as exc:
            skipped += 1
            warnings.append(f"memory skipped ({type(exc).__name__})")
    existing_skills: set[str] = set()
    try:
        existing_skills = {str(n) for n in container.skills.names()}
    except Exception:
        try:
            existing_skills = {str(s.name) for s in container.skills.list()}
        except Exception:
            existing_skills = set()
    for skill in collected["skills"]:
        name = str(skill.get("name") or "")
        if not name or name in existing_skills:
            skipped += 1
            continue
        try:
            container.skills.install("local", str(skill["folder"]), allow_dangerous=False)
            existing_skills.add(name)
            imported += 1
        except Exception as exc:
            skipped += 1
            warnings.append(f"skill '{name}' skipped ({type(exc).__name__})")
    # Safe non-secret settings import (allowlist only).
    safe_settings = collected.get("settings") or {}
    if safe_settings:
        try:
            if hasattr(container, "update_settings"):
                before = dict(getattr(container, "settings", {}) or {})
                container.update_settings(safe_settings)
                applied = 0
                for k, v in safe_settings.items():
                    if getattr(container, "settings", {}).get(k) == v:
                        applied += 1
                imported += applied
                skipped += max(0, len(safe_settings) - applied)
            else:
                skipped += len(safe_settings)
        except Exception:
            skipped += len(safe_settings)
            warnings.append("safe settings skipped (update failed)")
    # Instructions: write workspace AGENTS.md only with overwrite=true when it already exists.
    instructions = collected.get("instructions") or []
    if instructions:
        workspace = Path(getattr(container, "workspace", data_dir)) if getattr(container, "workspace", None) else Path(data_dir)
        target = workspace / "AGENTS.md"
        if target.exists() and not bool(overwrite):
            skipped += len(instructions)
            warnings.append("instructions skipped: AGENTS.md exists (pass overwrite=true to replace with .bak backup)")
        else:
            try:
                workspace.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    backup = workspace / "AGENTS.md.bak"
                    tmp_bak = workspace / f".AGENTS.md.bak.tmp-{os.getpid()}"
                    tmp_bak.write_bytes(target.read_bytes())
                    os.replace(tmp_bak, backup)
                    try:
                        os.chmod(backup, 0o600)
                    except Exception:
                        pass
                blocks = ["# Imported instructions\n\n" + f"## {i.get('name')}\n\n{i.get('content')}\n" for i in instructions]
                content = "\n".join(blocks)
                if contains_secret(content):
                    skipped += len(instructions)
                    warnings.append("instructions skipped: secret content detected")
                else:
                    tmp = workspace / f".AGENTS.md.tmp-{os.getpid()}"
                    tmp.write_text(content, encoding="utf-8")
                    os.replace(tmp, target)
                    imported += 1
            except Exception as exc:
                skipped += len(instructions)
                warnings.append(f"instructions skipped ({type(exc).__name__})")
    return {"imported": imported, "skipped": skipped, "warnings": warnings}
