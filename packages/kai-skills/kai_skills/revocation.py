"""Local skill revocation list (KAI-native).

KAI reads its own revocation file (default ``<data_dir>/revoked_skills.json``)
to refuse skills that must no longer be loaded or created. Format::

    {
      "schema": 1,
      "revoked": [
        {
          "name": "risky-skill",
          "reason": "Why this skill must not be used",
          "revoked_at": "2026-12-23",
          "versions": ["1.0.0"]
        }
      ]
    }

``reason`` is required. ``revoked_at`` and ``versions`` are optional: when
``versions`` is omitted or empty every version of the skill is revoked,
otherwise only the listed versions are refused (so a fixed release can be
installed under the same name).

Behaviour:
- A missing file means "nothing revoked" and is not an error.
- A revoked skill is refused at load time: it is absent from the registry and
  the reason is recorded in the registry's ``errors``. Existing files on disk
  are left untouched (disable, do not delete).
- Creating or overwriting a revoked skill name/version is refused.
- A corrupt or partially invalid file never stops other skills from loading:
  problems are collected in ``errors`` and valid entries still apply.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

DEFAULT_REVOCATION_FILENAME = "revoked_skills.json"
REVOCATION_SCHEMA = 1

_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{1,48}$")
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?$")


def _norm_name(name: Any) -> str:
    return str(name).strip().lower() if isinstance(name, str) else ""


@dataclass(frozen=True)
class RevocationEntry:
    """One revoked skill. Empty ``versions`` means every version is revoked."""

    name: str
    reason: str
    revoked_at: str = ""
    versions: tuple[str, ...] = ()

    def applies_to(self, version: str | None = None) -> bool:
        if not self.versions:
            return True
        return bool(version) and version in self.versions

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "reason": self.reason,
            "revoked_at": self.revoked_at,
            "versions": list(self.versions),
        }


def revocation_refusal(name: str, reason: str) -> str:
    """User-facing refusal message for a revoked skill."""
    return f"skill '{name}' is revoked: {reason}"


class SkillRevocations:
    """In-memory view of a KAI revocation list plus load errors."""

    def __init__(
        self,
        entries: Iterable[RevocationEntry] = (),
        errors: Iterable[str] = (),
        source_path: str | Path | None = None,
    ) -> None:
        self._entries: dict[str, RevocationEntry] = {}
        for entry in entries:
            self._entries.setdefault(entry.name, entry)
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
            name = _norm_name(item.get("name"))
            if not name or not _NAME_RE.match(name):
                result.errors.append(
                    f"{where}: missing or invalid 'name' "
                    "(2-49 lowercase letters, digits, hyphens); skipped"
                )
                continue
            reason = item.get("reason")
            if not isinstance(reason, str) or not reason.strip():
                result.errors.append(f"{where} ('{name}'): missing written 'reason'; skipped")
                continue
            revoked_at = item.get("revoked_at", "")
            if revoked_at is None:
                revoked_at = ""
            if not isinstance(revoked_at, str):
                result.errors.append(f"{where} ('{name}'): 'revoked_at' must be a string; skipped")
                continue
            versions_raw = item.get("versions", [])
            if versions_raw is None:
                versions_raw = []
            if not isinstance(versions_raw, list) or not all(isinstance(v, str) for v in versions_raw):
                result.errors.append(f"{where} ('{name}'): 'versions' must be a list of versions; skipped")
                continue
            versions = tuple(v.strip() for v in versions_raw if v.strip())
            bad_versions = [v for v in versions if not _SEMVER_RE.match(v)]
            if bad_versions:
                result.errors.append(
                    f"{where} ('{name}'): invalid version(s) {', '.join(bad_versions)}; skipped"
                )
                continue
            entries.append(
                RevocationEntry(name=name, reason=reason.strip(), revoked_at=revoked_at.strip(), versions=versions)
            )
        return cls(entries=entries, errors=result.errors, source_path=p)

    def entry(self, name: str | None) -> RevocationEntry | None:
        return self._entries.get(_norm_name(name))

    def reason(self, name: str | None, version: str | None = None) -> str:
        entry = self.entry(name)
        if entry is None:
            return ""
        if version is not None and not entry.applies_to(version):
            return ""
        return entry.reason

    def is_revoked(self, name: str | None, version: str | None = None) -> bool:
        return bool(self.reason(name, version))

    def list(self) -> list[dict[str, Any]]:
        return [entry.to_dict() for entry in self._entries.values()]

    def __len__(self) -> int:
        return len(self._entries)

    def __bool__(self) -> bool:
        return bool(self._entries)
