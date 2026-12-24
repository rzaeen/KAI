"""Local skill revocation list (KAI-native, schema 1 extended with source identities).

KAI reads its own revocation file (default ``<data_dir>/revoked_skills.json``)
to refuse skills that must no longer be loaded, created or installed. Format::

    {
      "schema": 1,
      "revoked": [
        {
          "name": "risky-skill",
          "repos": ["owner/repository"],
          "urls": ["https://example.invalid/owner/repository"],
          "reason": "Why this skill or source must not be used",
          "revoked_at": "2026-12-23",
          "versions": ["1.0.0"]
        }
      ]
    }

Selectors:
- ``name``: skill name (case-insensitive).
- ``repos``: repository identifiers such as ``owner/repo`` or source URLs that
  point to a repository.
- ``urls``: HTTP(S) source URLs, with host/path case folding, percent-decoding,
  ``.git`` removal and account/project page mapping handled by
  :mod:`kai_skills.source_identity`.

An entry must have a written ``reason`` and at least one selector (``name`` or
``repos`` or ``urls``). ``revoked_at`` and ``versions`` are optional: when
``versions`` is omitted or empty every version is revoked, otherwise only the
listed versions are refused.

Every refusal includes a security notice: a skill may already have executed
code on the machine, and removing it does not undo a compromise.

Behaviour:
- A missing file means "nothing revoked" and is not an error.
- A revoked skill or source is refused at load time; files stay untouched.
- Creating, installing or updating a revoked name/version/source is refused.
- A corrupt or partially invalid file never stops other skills from loading:
  problems are collected in ``errors`` and valid entries still apply.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from .source_identity import (
    EMPTY_IDENTITY,
    SourceIdentity,
    identities_match,
    identity_for,
    identity_for_values,
    normalize_repo_selector,
    normalize_url_selector,
)

DEFAULT_REVOCATION_FILENAME = "revoked_skills.json"
REVOCATION_SCHEMA = 1

_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{1,48}$")
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?$")

SAFETY_NOTICE = (
    "Security notice: this skill may already have executed code on this machine. "
    "Deleting or disabling it does not remove an existing compromise; change your passwords "
    "and rotate API keys/tokens from a clean device."
)


def _norm_name(name: Any) -> str:
    return str(name).strip().lower() if isinstance(name, str) else ""


@dataclass(frozen=True)
class RevocationEntry:
    """One revoked skill/source selector. Empty versions means every version."""

    name: str
    reason: str
    revoked_at: str = ""
    versions: tuple[str, ...] = ()
    repos: tuple[str, ...] = ()
    urls: tuple[str, ...] = ()

    def applies_to(self, version: str | None = None) -> bool:
        if not self.versions:
            return True
        return bool(version) and version in self.versions

    def source_identity(self) -> SourceIdentity:
        result = EMPTY_IDENTITY
        for value in (*self.repos, *self.urls):
            result = result.merged(identity_for(value))
        return result

    def matches_name(self, name: str | None) -> bool:
        target = _norm_name(name)
        return bool(self.name and target and self.name == target)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "name": self.name,
            "reason": self.reason,
            "revoked_at": self.revoked_at,
            "versions": list(self.versions),
        }
        if self.repos:
            data["repos"] = list(self.repos)
        if self.urls:
            data["urls"] = list(self.urls)
        return data


def revocation_refusal(name: str, reason: str) -> str:
    """User-facing refusal message for a revoked skill (with security notice)."""
    label = f"skill '{name}' is revoked: {reason}" if name else f"skill source is revoked: {reason}"
    return f"{label}. {SAFETY_NOTICE}"


def source_revocation_refusal(reason: str) -> str:
    """Refusal for a blocked source before a skill/package is even installed."""
    return f"skill source is revoked: {reason}. {SAFETY_NOTICE}"


def _parse_selector_list(raw: Any, field_name: str, where: str, errors: list[str],
                         normalizer: Any) -> tuple[str, ...] | None:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        errors.append(f"{where}: '{field_name}' must be a list; skipped")
        return None
    result: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            errors.append(f"{where}: '{field_name}' entries must be non-empty strings; skipped")
            return None
        normalized = normalizer(item)
        if not normalized:
            errors.append(f"{where}: invalid '{field_name}' entry; skipped")
            return None
        if normalized not in result:
            result.append(normalized)
    return tuple(result)


class SkillRevocations:
    """In-memory view of a KAI revocation list plus load errors."""

    def __init__(
        self,
        entries: Iterable[RevocationEntry] = (),
        errors: Iterable[str] = (),
        source_path: str | Path | None = None,
    ) -> None:
        self._entries: list[RevocationEntry] = list(entries)
        self.errors: list[str] = list(errors)
        self.source_path = str(source_path) if source_path else ""

    @classmethod
    def load(cls, path: str | Path) -> "SkillRevocations":
        """Load a revocation list; never raises, problems go to ``errors``."""
        p = Path(path).expanduser()
        result = cls(source_path=p)
        try:
            if not p.exists():
                return result
            if not p.is_file():
                result.errors.append(f"revocation list '{p}' is not a regular file; ignored")
                return result
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            result.errors.append(f"cannot read revocation list '{p}': {type(exc).__name__}: {exc}")
            return result

        if not isinstance(raw, dict):
            result.errors.append(
                f"revocation list '{p}' must be a JSON object with a 'revoked' list; ignored"
            )
            return result
        schema = raw.get("schema", REVOCATION_SCHEMA)
        if not isinstance(schema, int) or isinstance(schema, bool) or schema != REVOCATION_SCHEMA:
            result.errors.append(
                f"revocation list '{p}' has unsupported schema {schema!r} "
                f"(expected {REVOCATION_SCHEMA}); ignored"
            )
            return result
        items = raw.get("revoked", [])
        if not isinstance(items, list):
            result.errors.append(f"revocation list '{p}': 'revoked' must be a list; ignored")
            return result

        entries: list[RevocationEntry] = []
        for index, item in enumerate(items, start=1):
            where = f"revocation list '{p}' entry #{index}"
            if not isinstance(item, dict):
                result.errors.append(f"{where}: must be an object; skipped")
                continue
            raw_name = item.get("name")
            has_name = raw_name not in (None, "")
            name = _norm_name(raw_name)
            if has_name and (not name or not _NAME_RE.match(name)):
                result.errors.append(
                    f"{where}: invalid 'name' "
                    "(2-49 lowercase letters, digits, hyphens); skipped"
                )
                continue
            repos = _parse_selector_list(item.get("repos"), "repos", where, result.errors,
                                         normalize_repo_selector)
            if repos is None:
                continue
            urls = _parse_selector_list(item.get("urls"), "urls", where, result.errors,
                                        normalize_url_selector)
            if urls is None:
                continue
            if not name and not repos and not urls:
                result.errors.append(
                    f"{where}: missing or invalid 'name' (or provide 'repos'/'urls'); skipped"
                )
                continue
            reason = item.get("reason")
            if not isinstance(reason, str) or not reason.strip():
                label = name or (repos[0] if repos else urls[0])
                result.errors.append(f"{where} ('{label}'): missing written 'reason'; skipped")
                continue
            revoked_at = item.get("revoked_at", "")
            if revoked_at is None:
                revoked_at = ""
            if not isinstance(revoked_at, str):
                label = name or (repos[0] if repos else urls[0])
                result.errors.append(f"{where} ('{label}'): 'revoked_at' must be a string; skipped")
                continue
            versions_raw = item.get("versions", [])
            if versions_raw is None:
                versions_raw = []
            if not isinstance(versions_raw, list) or not all(isinstance(v, str) for v in versions_raw):
                label = name or (repos[0] if repos else urls[0])
                result.errors.append(f"{where} ('{label}'): 'versions' must be a list of versions; skipped")
                continue
            versions = tuple(v.strip() for v in versions_raw if v.strip())
            bad_versions = [v for v in versions if not _SEMVER_RE.match(v)]
            if bad_versions:
                label = name or (repos[0] if repos else urls[0])
                result.errors.append(
                    f"{where} ('{label}'): invalid version(s) {', '.join(bad_versions)}; skipped"
                )
                continue
            entries.append(RevocationEntry(
                name=name, reason=reason.strip(), revoked_at=revoked_at.strip(), versions=versions,
                repos=repos, urls=urls,
            ))
        return cls(entries=entries, errors=result.errors, source_path=p)

    @property
    def entries(self) -> list[RevocationEntry]:
        return list(self._entries)

    def entry(self, name: str | None) -> RevocationEntry | None:
        target = _norm_name(name)
        if not target:
            return None
        for item in self._entries:
            if item.name == target:
                return item
        return None

    def _source_identity(self, source: Any = None, sources: Any = None) -> SourceIdentity:
        result = EMPTY_IDENTITY
        if source is not None:
            result = result.merged(identity_for_values(source))
        if sources is not None:
            result = result.merged(identity_for_values(sources))
        return result

    def source_reason(self, source: Any = None, sources: Any = None,
                      version: str | None = None) -> str:
        source_identity = self._source_identity(source=source, sources=sources)
        if not source_identity:
            return ""
        for item in self._entries:
            if not item.repos and not item.urls:
                continue
            if version is not None and not item.applies_to(version):
                continue
            if version is None and item.versions:
                # Cannot decide a version-scoped source entry before the package version is known.
                continue
            if identities_match(item.source_identity(), source_identity):
                return item.reason
        return ""

    def reason(self, name: str | None, version: str | None = None, *,
               source: Any = None, sources: Any = None) -> str:
        name_value = _norm_name(name)
        source_identity = self._source_identity(source=source, sources=sources)
        for item in self._entries:
            if version is not None and not item.applies_to(version):
                continue
            if name_value and item.matches_name(name_value):
                return item.reason
            if source_identity and (item.repos or item.urls) and identities_match(
                item.source_identity(), source_identity
            ):
                if item.versions and version is None:
                    continue
                return item.reason
        return ""

    def is_revoked(self, name: str | None, version: str | None = None, *,
                   source: Any = None, sources: Any = None) -> bool:
        return bool(self.reason(name, version, source=source, sources=sources))

    def list(self) -> list[dict[str, Any]]:
        return [entry.to_dict() for entry in self._entries]

    def __len__(self) -> int:
        return len(self._entries)

    def __bool__(self) -> bool:
        return bool(self._entries)


__all__ = [
    "DEFAULT_REVOCATION_FILENAME", "REVOCATION_SCHEMA", "SAFETY_NOTICE",
    "RevocationEntry", "SkillRevocations", "revocation_refusal", "source_revocation_refusal",
]
