"""Safe KAI skill package installer, lock file and update logic.

Supported sources:
- ``local``: a skill folder containing ``SKILL.md`` (plus optional resource
  folders) or a ``.zip`` archive with a single skill.
- ``github``: ``owner/repo@<commit>`` (pinned) or a branch/tag only when
  ``allow_branch=True`` is passed explicitly. The archive is downloaded from
  GitHub's codeload endpoint; a custom ``github_fetcher`` can be injected for
  tests/offline use.

Security rules (all enforced before anything is written):
- excluded registries (skills.sh, ClawHub) and unknown sources are refused via
  ``sources.py``;
- absolute paths, ``..`` traversal, backslashes, symlinks and encrypted zip
  entries are refused (zip-slip safe);
- limits: 200 files, 5 MB total, 1 MB per file;
- the static scanner refuses ``dangerous`` packages by default;
- writes happen only inside ``<data_dir>/skills/<category>/<name>/`` and never
  touch builtin skills.

The lock file ``<data_dir>/skills_lock.json`` is a JSON object keyed by skill
name::

    {
      "my-skill": {
        "source": "github",
        "identifier": "owner/repo",
        "commit": "<sha or ref>",
        "sha256": "<fingerprint of installed files>",
        "install_path": "category/my-skill",
        "installed_at": "2026-01-01T00:00:00+00:00",
        "version": "1.0.0",
        "trusted": true
      }
    }
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import stat
import tempfile
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from kai_core.errors import SkillError

from .loader import (
    CATEGORY_RE,
    NAME_RE,
    RESOURCE_KINDS,
    Skill,
    _list_field,
    _str_field,
    parse_frontmatter,
    validate_skill,
)
from .scanner import ScanResult, scan_skill_files
from .sources import is_trusted_source, validate_install_source

LOCK_FILENAME = "skills_lock.json"
DEFERRED_LOCK_FILENAME = "skills_lock.json.corrupt"

MAX_PACKAGE_FILES = 200
MAX_PACKAGE_FILE_BYTES = 1024 * 1024
MAX_PACKAGE_TOTAL_BYTES = 5 * 1024 * 1024
MAX_ARCHIVE_BYTES = 20 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 1000
MAX_GITHUB_DOWNLOAD_BYTES = 20 * 1024 * 1024

_SHA_REF_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")
_IDENT_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,100}$")
_REF_RE = re.compile(r"^[A-Za-z0-9._/\-]{1,200}$")
_RESOURCE_TOP = set(RESOURCE_KINDS)

GithubFetcher = Callable[[str, str, str], bytes | str | Path]


class SkillPackageError(SkillError):
    code = "skill_package_error"


class SkillNotFoundError(SkillError):
    code = "skill_not_found"


class SkillConflictError(SkillError):
    code = "skill_conflict"


class SkillScanRefusedError(SkillError):
    code = "skill_scan_refused"


# ----------------------------------------------------------------- lock helpers
def load_lock(path: str | Path | None) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Load ``skills_lock.json``; never raises, returns (entries, errors)."""
    errors: list[str] = []
    if path is None:
        return {}, errors
    p = Path(path).expanduser()
    if not p.exists() and not p.is_symlink():
        return {}, errors
    if p.is_symlink() or not p.is_file():
        return {}, [f"skills lock '{p}' is not a regular file; ignored"]
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {}, [f"cannot read skills lock '{p}': {type(exc).__name__}; ignored"]
    if not isinstance(raw, dict):
        return {}, [f"skills lock '{p}' must be a JSON object; ignored"]
    entries: dict[str, dict[str, Any]] = {}
    for name, entry in raw.items():
        if not isinstance(name, str) or not NAME_RE.match(name):
            errors.append(f"skills lock '{p}': invalid skill name {name!r}; skipped")
            continue
        if not isinstance(entry, dict):
            errors.append(f"skills lock '{p}' ('{name}'): entry must be an object; skipped")
            continue
        source = entry.get("source")
        if source not in ("local", "github"):
            errors.append(f"skills lock '{p}' ('{name}'): unsupported source; skipped")
            continue
        install_path = entry.get("install_path")
        if not isinstance(install_path, str) or not install_path or Path(install_path).is_absolute() or ".." in Path(install_path).parts:
            errors.append(f"skills lock '{p}' ('{name}'): invalid install_path; skipped")
            continue
        identifier = entry.get("identifier")
        if not isinstance(identifier, str) or not identifier:
            errors.append(f"skills lock '{p}' ('{name}'): missing identifier; skipped")
            continue
        normalized = {
            "source": source,
            "identifier": identifier,
            "commit": str(entry.get("commit") or ""),
            "sha256": str(entry.get("sha256") or ""),
            "install_path": install_path,
            "installed_at": str(entry.get("installed_at") or ""),
            "version": str(entry.get("version") or ""),
            "trusted": bool(entry.get("trusted", is_trusted_source(source))),
        }
        entries[name] = normalized
    return entries, errors


def save_lock(path: str | Path | None, entries: Mapping[str, Mapping[str, Any]]) -> None:
    if path is None:
        raise SkillPackageError("no skills lock path configured")
    p = Path(path).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    ordered = {name: dict(entries[name]) for name in sorted(entries)}
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(ordered, ensure_ascii=False, indent=2, sort_keys=False), encoding="utf-8")
    os.replace(tmp, p)


# ----------------------------------------------------------------- fingerprint
def package_fingerprint(files: Mapping[str, bytes | str]) -> str:
    digest = hashlib.sha256()
    for rel in sorted(files):
        raw = files[rel].encode("utf-8") if isinstance(files[rel], str) else bytes(files[rel])
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(len(raw)).encode("ascii"))
        digest.update(b"\0")
        digest.update(raw)
        digest.update(b"\0")
    return digest.hexdigest()


def fingerprint_directory(path: Path) -> tuple[str | None, bool]:
    """Return (fingerprint, safe). safe is False when symlinks or escapes exist."""
    files: dict[str, bytes] = {}
    if path.is_symlink() or not path.is_dir():
        return None, False
    for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
        current = Path(dirpath)
        for d in dirnames:
            if (current / d).is_symlink():
                return None, False
        for fname in filenames:
            child = current / fname
            if child.is_symlink() or not child.is_file():
                return None, False
            try:
                child.resolve(strict=True).relative_to(path.resolve())
            except Exception:
                return None, False
            rel = child.relative_to(path).as_posix()
            files[rel] = child.read_bytes()
    return package_fingerprint(files), True


# ----------------------------------------------------------------- source parsing
def _clean_identifier(source: str, identifier: str) -> str:
    text = (identifier or "").strip()
    if not text:
        raise SkillPackageError("identifier is required")
    if source == "github":
        owner, repo, ref = parse_github_identifier(text, commit=None, allow_branch=True)
        return f"{owner}/{repo}" + (f"@{ref}" if ref else "")
    return text


def parse_github_identifier(identifier: str, *, commit: str | None = None,
                            allow_branch: bool = False) -> tuple[str, str, str]:
    """Parse a GitHub identifier and return (owner, repo, ref).

    Accepted forms: ``owner/repo@ref``, ``owner/repo`` with ``commit=ref``,
    ``https://github.com/owner/repo`` and ``git@github.com:owner/repo.git``.
    A non-SHA ref (branch/tag) requires ``allow_branch=True``.
    """
    text = (identifier or "").strip()
    if not text:
        raise SkillPackageError("github identifier is required")
    ref_from_id = ""
    if text.startswith("http://") or text.startswith("https://"):
        parsed = urllib.parse.urlsplit(text)
        if (parsed.hostname or "").lower() != "github.com":
            raise SkillPackageError("only github.com repositories are supported for source 'github'")
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) != 2:
            raise SkillPackageError("github URL must be https://github.com/<owner>/<repo>")
        owner, repo = parts
    elif text.startswith("git@github.com:"):
        rest = text[len("git@github.com:"):]
        parts = [p for p in rest.split("/") if p]
        if len(parts) != 2:
            raise SkillPackageError("github identifier must be owner/repo")
        owner, repo = parts
    else:
        if "://" in text or text.startswith("@"):
            raise SkillPackageError("invalid github identifier")
        if "@" in text:
            base, ref_from_id = text.rsplit("@", 1)
        else:
            base = text
        parts = base.split("/")
        if len(parts) != 2:
            raise SkillPackageError("github identifier must be owner/repo@<commit>")
        owner, repo = parts
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not _IDENT_RE.match(owner) or not _IDENT_RE.match(repo) or owner in (".", "..") or repo in (".", ".."):
        raise SkillPackageError("invalid github owner or repository name")
    if commit and ref_from_id and commit.strip() != ref_from_id.strip():
        raise SkillPackageError("commit argument conflicts with the ref in the identifier")
    ref = (commit or ref_from_id or "").strip()
    if not ref:
        raise SkillPackageError("a pinned commit is required: use owner/repo@<commit> or pass commit")
    if not _REF_RE.match(ref) or ".." in ref or ref.startswith("/") or ref.endswith("/"):
        raise SkillPackageError("invalid github ref")
    if not _SHA_REF_RE.match(ref) and not allow_branch:
        raise SkillPackageError(
            "refusing to install a branch or tag without explicit approval; "
            "pass a full commit SHA or set allow_branch=True"
        )
    return owner, repo, ref


def fetch_github_archive(owner: str, repo: str, ref: str, *,
                         fetcher: GithubFetcher | None = None) -> bytes:
    if fetcher is not None:
        result = fetcher(owner, repo, ref)
        if isinstance(result, Path) or (isinstance(result, str) and os.path.exists(result)):
            return Path(result).read_bytes()
        if isinstance(result, str):
            return result.encode("utf-8")
        if isinstance(result, (bytes, bytearray)):
            return bytes(result)
        raise SkillPackageError("github fetcher returned unsupported data")
    url = f"https://codeload.github.com/{urllib.parse.quote(owner, safe='')}/{urllib.parse.quote(repo, safe='')}/zip/{urllib.parse.quote(ref, safe='')}"
    req = urllib.request.Request(url, headers={"User-Agent": "KAI-skill-installer/0.1", "Accept": "application/zip"})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:  # noqa: S310 - fixed github host built above
            data = resp.read(MAX_GITHUB_DOWNLOAD_BYTES + 1)
    except Exception as exc:
        raise SkillPackageError(f"github download failed ({type(exc).__name__})") from None
    if len(data) > MAX_GITHUB_DOWNLOAD_BYTES:
        raise SkillPackageError("github archive exceeds the 20 MB download limit")
    if not data:
        raise SkillPackageError("github archive is empty")
    return data


# ----------------------------------------------------------------- package reading
def _safe_rel(rel: str) -> str:
    if "\x00" in rel or "\\" in rel:
        raise SkillPackageError(f"unsafe path in skill package: {rel!r}")
    if rel.startswith("/") or rel.startswith("~") or re.match(r"^[A-Za-z]:", rel):
        raise SkillPackageError(f"absolute path not allowed in skill package: {rel!r}")
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts:
        raise SkillPackageError("empty path in skill package")
    if any(p == ".." for p in parts):
        raise SkillPackageError(f"path traversal not allowed in skill package: {rel!r}")
    if any(p == ".git" for p in parts):
        raise SkillPackageError(f"git metadata not allowed in skill package: {rel!r}")
    return "/".join(parts)


def _check_limits(files: Mapping[str, bytes]) -> None:
    if len(files) > MAX_PACKAGE_FILES:
        raise SkillPackageError(f"skill package has too many files (max {MAX_PACKAGE_FILES})")
    total = 0
    for rel, raw in files.items():
        _safe_rel(rel)
        if len(raw) > MAX_PACKAGE_FILE_BYTES:
            raise SkillPackageError(f"file too large (max 1 MB): {rel}")
        total += len(raw)
    if total > MAX_PACKAGE_TOTAL_BYTES:
        raise SkillPackageError("skill package exceeds the 5 MB total limit")


def read_skill_directory(root: str | Path) -> dict[str, bytes]:
    base = Path(root)
    if base.is_symlink():
        raise SkillPackageError("skill folder must not be a symlink")
    if not base.is_dir():
        raise SkillPackageError("skill folder does not exist")
    files: dict[str, bytes] = {}
    total = 0
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        current = Path(dirpath)
        for d in list(dirnames):
            if (current / d).is_symlink():
                raise SkillPackageError(f"symlink not allowed in skill package: {(current / d).relative_to(base).as_posix()}")
        dirnames.sort()
        for fname in sorted(filenames):
            child = current / fname
            rel = child.relative_to(base).as_posix()
            if child.is_symlink() or not child.is_file():
                raise SkillPackageError(f"symlink or special file not allowed in skill package: {rel}")
            _safe_rel(rel)
            if len(files) >= MAX_PACKAGE_FILES:
                raise SkillPackageError(f"skill package has too many files (max {MAX_PACKAGE_FILES})")
            size = child.stat().st_size
            if size > MAX_PACKAGE_FILE_BYTES:
                raise SkillPackageError(f"file too large (max 1 MB): {rel}")
            total += size
            if total > MAX_PACKAGE_TOTAL_BYTES:
                raise SkillPackageError("skill package exceeds the 5 MB total limit")
            files[rel] = child.read_bytes()
    if "SKILL.md" not in files:
        raise SkillPackageError("skill folder must contain SKILL.md at its root")
    _check_limits(files)
    return files


def read_skill_zip_bytes(data: bytes) -> dict[str, bytes]:
    if len(data) > MAX_ARCHIVE_BYTES:
        raise SkillPackageError("archive exceeds the 20 MB limit")
    all_files: dict[str, bytes] = {}
    total_declared = 0
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, OSError):
        raise SkillPackageError("invalid ZIP archive") from None
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ARCHIVE_ENTRIES:
            raise SkillPackageError(f"archive has too many entries (max {MAX_ARCHIVE_ENTRIES})")
        for info in infos:
            raw_name = info.filename
            if "\x00" in raw_name or "\\" in raw_name:
                raise SkillPackageError("unsafe path in archive")
            if raw_name.startswith("/") or raw_name.startswith("~") or re.match(r"^[A-Za-z]:", raw_name):
                raise SkillPackageError(f"absolute path not allowed in archive: {raw_name!r}")
            parts = [p for p in raw_name.split("/") if p not in ("", ".")]
            if any(p == ".." for p in parts):
                raise SkillPackageError(f"path traversal not allowed in archive: {raw_name!r}")
            if not parts or info.is_dir():
                continue
            mode = info.external_attr >> 16
            if mode and stat.S_ISLNK(mode):
                raise SkillPackageError(f"symlink not allowed in archive: {raw_name!r}")
            if info.flag_bits & 0x1:
                raise SkillPackageError("encrypted archives are not supported")
            if (info.external_attr >> 16) & 0o170000 not in (0, stat.S_IFREG):
                raise SkillPackageError(f"special file not allowed in archive: {raw_name!r}")
            rel = "/".join(parts)
            _safe_rel(rel)
            if info.file_size > MAX_PACKAGE_FILE_BYTES:
                raise SkillPackageError(f"file too large (max 1 MB): {rel}")
            total_declared += max(0, info.file_size)
            if total_declared > MAX_ARCHIVE_BYTES:
                raise SkillPackageError("archive exceeds the 20 MB limit")
            try:
                raw = zf.read(info)
            except Exception as exc:
                raise SkillPackageError(f"cannot read archive entry ({type(exc).__name__})") from None
            if len(raw) > MAX_PACKAGE_FILE_BYTES:
                raise SkillPackageError(f"file too large (max 1 MB): {rel}")
            if rel in all_files:
                raise SkillPackageError(f"duplicate path in archive: {rel}")
            all_files[rel] = raw

    # A GitHub/top-level wrapper folder is allowed; there must be exactly one SKILL.md.
    skill_mds = [rel for rel in all_files if rel == "SKILL.md" or rel.endswith("/SKILL.md")]
    if not skill_mds:
        raise SkillPackageError("archive must contain SKILL.md")
    if len(skill_mds) > 1:
        raise SkillPackageError("archive must contain exactly one skill (multiple SKILL.md files found)")
    md_parent = skill_mds[0][:-len("SKILL.md")].rstrip("/")
    if md_parent:
        prefix = md_parent + "/"
        stripped = {rel[len(prefix):]: raw for rel, raw in all_files.items() if rel.startswith(prefix)}
    else:
        stripped = dict(all_files)
    if "SKILL.md" not in stripped:
        raise SkillPackageError("archive must contain SKILL.md at the skill root")
    _check_limits(stripped)
    return stripped


def read_skill_zip(path: str | Path) -> dict[str, bytes]:
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise SkillPackageError("archive file does not exist")
    if p.stat().st_size > MAX_ARCHIVE_BYTES:
        raise SkillPackageError("archive exceeds the 20 MB limit")
    try:
        data = p.read_bytes()
    except OSError as exc:
        raise SkillPackageError(f"cannot read archive ({type(exc).__name__})") from None
    return read_skill_zip_bytes(data)


def _skill_from_package_files(files: Mapping[str, bytes], source: str) -> Skill:
    try:
        text = files["SKILL.md"].decode("utf-8")
    except UnicodeDecodeError:
        raise SkillPackageError("SKILL.md must be UTF-8 text") from None
    try:
        meta, instructions = parse_frontmatter(text)
    except ValueError as exc:
        raise SkillPackageError(f"invalid SKILL.md: {exc}") from None
    category = str(meta.get("category") or "general").strip()
    declared_source = str(meta.get("source") or meta.get("install_source") or "")
    resource_files = [
        {"path": rel, "kind": rel.split("/", 1)[0], "size": len(raw)}
        for rel, raw in sorted(files.items())
        if "/" in rel and rel.split("/", 1)[0] in _RESOURCE_TOP
    ]
    metadata = {k: v for k, v in meta.items() if k not in {
        "name", "version", "description", "tools", "dependencies", "author", "license",
        "source", "install_source", "category", "tags", "triggers", "platforms",
        "related_skills", "requires_tools",
    }}
    return Skill(
        name=str(meta.get("name") or ""),
        version=str(meta.get("version") or "0.0.0"),
        description=str(meta.get("description") or ""),
        instructions=instructions,
        tools=_list_field(meta, "tools"),
        dependencies=_list_field(meta, "dependencies"),
        author=_str_field(meta, "author"),
        license=_str_field(meta, "license"),
        path="",
        source=declared_source or source,
        metadata=metadata,
        category=category,
        tags=_list_field(meta, "tags"),
        triggers=_list_field(meta, "triggers"),
        platforms=_list_field(meta, "platforms"),
        related_skills=_list_field(meta, "related_skills"),
        requires_tools=_list_field(meta, "requires_tools"),
        content=text,
        files=resource_files,
    )


def _install_source_values(source: str, identifier: str, commit: str | None = None) -> list[str]:
    """Source repository/URL candidates for revocation checks.

    For ``github`` packages this expands ``owner/repo@ref`` into both the repo
    slug and its web URL so revocation lists can match either form. Local
    absolute paths are intentionally not treated as repository identities.
    """
    values: list[str] = []
    if isinstance(identifier, str) and identifier.strip():
        values.append(identifier.strip())
    src = str(source or "").strip().lower()
    if src == "github" and isinstance(identifier, str):
        try:
            owner, repo, _ref = parse_github_identifier(identifier, commit=commit, allow_branch=True)
            values.extend([f"{owner}/{repo}", f"https://github.com/{owner}/{repo}"])
        except Exception:
            from .source_identity import identity_for
            raw = identifier.strip()
            candidates = [raw]
            if raw.startswith("git@github.com:"):
                raw = raw[len("git@github.com:"):]
                candidates.append(raw)
            if "@" in raw and "://" not in raw:
                candidates.append(raw.rsplit("@", 1)[0])
            for candidate in candidates:
                for repo in identity_for(candidate).repos:
                    values.extend([repo, f"https://github.com/{repo}"])
    elif src == "local" and isinstance(identifier, str):
        try:
            values.append(str(Path(identifier).expanduser().resolve()))
        except Exception:
            pass
    return values


def fetch_package(source: str, identifier: str, *, commit: str | None = None,
                  allow_branch: bool = False, github_fetcher: GithubFetcher | None = None) -> tuple[dict[str, bytes], dict[str, str]]:
    src = (source or "").strip().lower()
    refusal = validate_install_source(source_id=src, identifier=identifier)
    if refusal:
        raise SkillPackageError(refusal)
    if src not in ("local", "github"):
        raise SkillPackageError(f"unsupported skill source '{source}'; allowed: local, github")
    if src == "local":
        text = (identifier or "").strip()
        if not text or "://" in text:
            raise SkillPackageError("local installs need a filesystem folder or .zip path")
        p = Path(text).expanduser()
        if not p.exists():
            raise SkillPackageError("local skill path does not exist")
        if p.is_symlink():
            raise SkillPackageError("local skill path must not be a symlink")
        p = p.resolve()
        if p.is_dir():
            files = read_skill_directory(p)
        elif p.suffix.lower() == ".zip":
            files = read_skill_zip(p)
        else:
            raise SkillPackageError("local installs need a skill folder or .zip archive")
        return files, {"source": "local", "identifier": str(p), "commit": ""}
    owner, repo, ref = parse_github_identifier(identifier, commit=commit, allow_branch=allow_branch)
    archive = fetch_github_archive(owner, repo, ref, fetcher=github_fetcher)
    files = read_skill_zip_bytes(archive)
    return files, {"source": "github", "identifier": f"{owner}/{repo}", "commit": ref}


# ----------------------------------------------------------------- package manager
class SkillPackageManager:
    """Installs, updates and removes managed skill packages for a registry."""

    def __init__(self, registry: Any) -> None:
        self.registry = registry

    @property
    def user_root(self) -> Path:
        if not self.registry.dirs:
            raise SkillPackageError("no skills directory configured")
        return self.registry.dirs[-1].expanduser()

    def _lock_path(self) -> Path | None:
        return self.registry.lock_path

    def _read_lock(self) -> dict[str, dict[str, Any]]:
        entries, errors = load_lock(self._lock_path())
        if errors and self._lock_path() is not None:
            raise SkillPackageError("skills lock file is unreadable; fix or remove it before managing packages")
        return entries

    def _target_for(self, skill: Skill) -> Path:
        root = self.user_root
        root.mkdir(parents=True, exist_ok=True)
        category = skill.category or "general"
        if not CATEGORY_RE.match(category):
            raise SkillPackageError("invalid skill category")
        target = (root / category / skill.name).resolve()
        try:
            target.relative_to(root.resolve())
        except Exception:
            raise SkillPackageError("target skill path escapes the skills directory") from None
        if target == root.resolve():
            raise SkillPackageError("invalid skill target path")
        return target

    def _existing_user_dirs(self, name: str) -> list[Path]:
        root = self.user_root
        if not root.is_dir():
            return []
        found = []
        legacy = root / name
        if legacy.exists():
            found.append(legacy)
        for child in root.glob(f"*/{name}"):
            if child.is_dir() and child not in found:
                found.append(child)
        return found

    def _write_files_atomic(self, target: Path, files: Mapping[str, bytes]) -> None:
        root = self.user_root.resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix=".tmp-skill-", dir=str(target.parent)))
        try:
            tmp_resolved = tmp.resolve()
            tmp_resolved.relative_to(root)
            for rel, raw in files.items():
                safe = _safe_rel(rel)
                dest = (tmp_resolved / safe).resolve()
                dest.relative_to(tmp_resolved)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(raw)
            if target.exists():
                backup = target.with_name(target.name + f".bak-{os.getpid()}")
                if backup.exists():
                    shutil.rmtree(backup)
                os.replace(target, backup)
                try:
                    os.replace(tmp_resolved, target)
                except Exception:
                    os.replace(backup, target)
                    raise
                shutil.rmtree(backup, ignore_errors=True)
            else:
                os.replace(tmp_resolved, target)
        finally:
            if tmp.exists():
                shutil.rmtree(tmp, ignore_errors=True)

    def install(self, source: str, identifier: str, *, commit: str | None = None,
                allow_branch: bool = False, allow_dangerous: bool = False,
                github_fetcher: GithubFetcher | None = None) -> tuple[Skill, ScanResult]:
        source_values = _install_source_values(source, identifier, commit)
        source_revoked = self.registry.revocations.source_reason(sources=source_values)
        if source_revoked:
            from .revocation import source_revocation_refusal
            raise SkillPackageError(source_revocation_refusal(source_revoked))
        fetcher = github_fetcher if github_fetcher is not None else getattr(self.registry, "github_fetcher", None)
        files, meta = fetch_package(
            source, identifier, commit=commit, allow_branch=allow_branch, github_fetcher=fetcher,
        )
        candidate = _skill_from_package_files(files, meta["source"])
        errs = validate_skill(candidate, known_tools=self.registry.known_tools)
        if errs:
            raise SkillPackageError("invalid skill package: " + "; ".join(errs))
        source_values = source_values + [
            str(meta.get("identifier") or ""), str(meta.get("source") or ""), str(candidate.source or ""),
        ] + self.registry._skill_source_candidates(candidate, meta)
        revoked = self.registry.revocation_reason(
            candidate.name, version=candidate.version, sources=source_values,
        )
        if revoked:
            from .revocation import revocation_refusal
            raise SkillPackageError(revocation_refusal(candidate.name, revoked))
        if (candidate.name in self.registry._skills
                or candidate.name in getattr(self.registry, "_disabled_skills", {})
                or candidate.name in self.registry.errors
                or self._existing_user_dirs(candidate.name)):
            raise SkillConflictError(f"skill '{candidate.name}' already exists")
        scan = scan_skill_files(files)
        if scan.dangerous and not allow_dangerous:
            rules = ", ".join(sorted({f.rule for f in scan.findings if f.severity == "dangerous"}))
            raise SkillScanRefusedError(
                f"skill package '{candidate.name}' was refused by the safety scanner "
                f"(dangerous findings: {rules}); no files were written"
            )
        target = self._target_for(candidate)
        rel_path = target.relative_to(self.user_root.resolve()).as_posix()
        lock = self._read_lock()
        self._write_files_atomic(target, files)
        entry = {
            "source": meta["source"],
            "identifier": meta["identifier"],
            "commit": meta["commit"],
            "sha256": package_fingerprint(files),
            "install_path": rel_path,
            "installed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "version": candidate.version,
            "trusted": bool(is_trusted_source(meta["source"])),
        }
        lock[candidate.name] = entry
        save_lock(self._lock_path(), lock)
        self.registry.last_scan = scan
        self.registry.reload()
        loaded = self.registry.get(candidate.name) or self.registry.get_any(candidate.name)
        if loaded is None:
            raise SkillPackageError(
                "skill was written but failed to load: " + "; ".join(self.registry.errors.get(candidate.name, []))
            )
        return loaded, scan

    def update(self, name: str, *, force: bool = False, allow_dangerous: bool = False,
               github_fetcher: GithubFetcher | None = None) -> tuple[Skill, ScanResult]:
        if not NAME_RE.match(name or ""):
            raise SkillNotFoundError("skill not found")
        builtin_root = (Path(__file__).resolve().parent / "builtin_skills").resolve()
        current = self.registry.get(name) or self.registry.get_any(name)
        if current is not None and current.path:
            try:
                if Path(current.path).resolve() == builtin_root or Path(current.path).resolve().is_relative_to(builtin_root):
                    raise SkillConflictError("builtin skills cannot be updated")
            except ValueError:
                pass
        lock = self._read_lock()
        entry = lock.get(name)
        if entry is None:
            if current is not None:
                raise SkillConflictError(
                    f"skill '{name}' was not installed from a managed source and cannot be updated"
                )
            raise SkillNotFoundError(f"skill '{name}' not found")
        old_target = (self.user_root / entry["install_path"]).resolve()
        root = self.user_root.resolve()
        try:
            old_target.relative_to(root)
        except Exception:
            raise SkillConflictError(f"managed path for '{name}' is outside the skills directory") from None
        if not old_target.is_dir():
            raise SkillConflictError(f"installed files for '{name}' are missing; reinstall instead")
        current_fp, safe = fingerprint_directory(old_target)
        if not safe:
            raise SkillConflictError(f"local changes or unsafe entries detected in '{name}'; updating would replace them")
        if current_fp != entry.get("sha256"):
            if not force:
                raise SkillConflictError(
                    f"local changes were detected in '{name}'; updating would replace your local copy. "
                    "Run update again with force to approve replacing it."
                )
        fetcher = github_fetcher if github_fetcher is not None else getattr(self.registry, "github_fetcher", None)
        commit = entry.get("commit") or None
        allow_branch = entry["source"] == "github" and bool(commit) and not _SHA_REF_RE.match(commit)
        source_values = _install_source_values(entry.get("source", ""), entry.get("identifier", ""), commit)
        source_revoked = self.registry.revocations.source_reason(sources=source_values)
        if source_revoked:
            from .revocation import source_revocation_refusal
            raise SkillPackageError(source_revocation_refusal(source_revoked))
        files, meta = fetch_package(
            entry["source"], entry["identifier"], commit=commit, allow_branch=allow_branch, github_fetcher=fetcher,
        )
        candidate = _skill_from_package_files(files, meta["source"])
        if candidate.name != name:
            raise SkillConflictError(
                f"updated package name '{candidate.name}' does not match installed skill '{name}'"
            )
        errs = validate_skill(candidate, known_tools=self.registry.known_tools)
        if errs:
            raise SkillPackageError("invalid skill package: " + "; ".join(errs))
        source_values = source_values + [
            str(meta.get("identifier") or ""), str(meta.get("source") or ""), str(candidate.source or ""),
        ] + self.registry._skill_source_candidates(candidate, meta)
        revoked = self.registry.revocation_reason(
            candidate.name, version=candidate.version, sources=source_values,
        )
        if revoked:
            from .revocation import revocation_refusal
            raise SkillPackageError(revocation_refusal(candidate.name, revoked))
        scan = scan_skill_files(files)
        if scan.dangerous and not allow_dangerous:
            rules = ", ".join(sorted({f.rule for f in scan.findings if f.severity == "dangerous"}))
            raise SkillScanRefusedError(
                f"updated skill package '{name}' was refused by the safety scanner "
                f"(dangerous findings: {rules}); existing files were kept"
            )
        new_target = self._target_for(candidate)
        if new_target != old_target and new_target.exists():
            raise SkillConflictError(f"another skill already exists at the new target path for '{name}'")
        rel_path = new_target.relative_to(root).as_posix()
        self._write_files_atomic(new_target, files)
        if new_target != old_target and old_target.exists():
            try:
                old_target.relative_to(root)
                shutil.rmtree(old_target)
            except Exception:
                pass
        new_entry = {
            "source": meta["source"],
            "identifier": meta["identifier"],
            "commit": meta["commit"],
            "sha256": package_fingerprint(files),
            "install_path": rel_path,
            "installed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "version": candidate.version,
            "trusted": bool(is_trusted_source(meta["source"])),
        }
        lock[name] = new_entry
        save_lock(self._lock_path(), lock)
        self.registry.last_scan = scan
        self.registry.reload()
        loaded = self.registry.get(name) or self.registry.get_any(name)
        if loaded is None:
            raise SkillPackageError(
                "skill was updated but failed to load: " + "; ".join(self.registry.errors.get(name, []))
            )
        return loaded, scan

    def uninstall(self, name: str) -> bool:
        if not NAME_RE.match(name or ""):
            return False
        builtin_root = (Path(__file__).resolve().parent / "builtin_skills").resolve()
        path: Path | None = None
        current = self.registry.get_any(name)
        if current is not None and current.path:
            path = Path(current.path).resolve()
        if path is None:
            # also find a disabled/revoked on-disk copy in the user skills root
            if self.user_root.is_dir():
                legacy = self.user_root / name
                if (legacy / "SKILL.md").is_file():
                    path = legacy.resolve()
                else:
                    matches = sorted(p.parent.resolve() for p in self.user_root.glob(f"*/{name}/SKILL.md"))
                    if matches:
                        path = matches[0]
        if path is None:
            lock = {}
            try:
                lock, _ = load_lock(self._lock_path())
            except Exception:
                pass
            if name in lock:
                path = (self.user_root / lock[name]["install_path"]).resolve()
            else:
                return False
        if path == builtin_root or path.is_relative_to(builtin_root):
            raise SkillError("builtin skills cannot be deleted")
        root = self.user_root.resolve()
        try:
            path.relative_to(root)
        except Exception:
            raise SkillConflictError("refusing to delete a skill outside the user skills directory") from None
        if path == root:
            raise SkillConflictError("refusing to delete the skills directory itself")
        if path.exists():
            shutil.rmtree(path)
        # clean lock entry if readable
        entries, _ = load_lock(self._lock_path())
        if name in entries:
            entries.pop(name, None)
            save_lock(self._lock_path(), entries)
        # drop any stale disabled entry for the removed skill
        try:
            disabled_path = getattr(self.registry, "disabled_path", None)
            if disabled_path and name in self.registry.disabled_names():
                from .registry import _write_disabled_file
                _write_disabled_file(disabled_path, [n for n in self.registry.disabled_names() if n != name])
        except Exception:
            pass
        self.registry.reload()
        return True
