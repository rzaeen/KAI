"""Skill source trust policy (single policy point for every surface).

KAI accepts skills from ``builtin``, ``local`` (created in the user skills folder)
and explicit ``github`` repositories. Registries that do not vet what they list
are refused for discovery, sourcing, filters, snapshot imports and update checks:
``skills.sh`` and ``ClawHub``. Already-installed local copies are never deleted:
they still load, are reported as ``source_trusted: false``, and receive no updates.

This mirrors the behaviour adopted upstream by Hermes Agent (refuse sourcing from
skills.sh and ClawHub, keep installed copies) with KAI's own implementation.
"""
from __future__ import annotations

from urllib.parse import urlsplit

# id -> canonical label shown to the user
_EXCLUDED_REGISTRIES: dict[str, str] = {
    "skills.sh": "skills.sh",
    "skills-sh": "skills.sh",
    "clawhub": "ClawHub",
    "clawhub.ai": "ClawHub",
}
TRUSTED_INSTALL_SOURCES = ("builtin", "local", "github")
_TRUSTED_ALIASES = {"": "", "builtin": "builtin", "local": "local", "github": "github"}

_HOST_LABELS: dict[str, str] = {
    "skills.sh": "skills.sh",
    "www.skills.sh": "skills.sh",
    "clawhub.ai": "ClawHub",
    "www.clawhub.ai": "ClawHub",
}


def _norm(value: str | None) -> str:
    return (value or "").strip().lower()


def excluded_registry(source: str | None) -> str:
    """Canonical label when ``source`` names an excluded registry, else ``""``."""
    entry = _norm(source)
    if not entry:
        return ""
    if entry in _EXCLUDED_REGISTRIES:
        return _EXCLUDED_REGISTRIES[entry]
    # a URL pointing at an excluded registry
    if "://" in entry:
        host = (urlsplit(entry).hostname or "").lower()
        if host in _HOST_LABELS:
            return _HOST_LABELS[host]
    return ""


def excluded_label_from_identifier(identifier: str | None) -> str:
    """Refuse identifiers that address skills.sh / ClawHub directly or by shorthand.

    Recognised forms: ``skills-sh/<owner>/<repo>/<skill>``, ``clawhub/<slug>``,
    ``@<slug>`` (ClawHub shorthand), ``skills.sh/...``, ``clawhub.ai/...``, and
    ``http(s)://(www.)skills.sh|clawhub.ai/...`` URLs.
    """
    text = (identifier or "").strip()
    lower = text.lower()
    if not text:
        return ""
    if text.startswith("@"):
        return "ClawHub"
    if lower.startswith(("http://", "https://")):
        host = (urlsplit(text).hostname or "").lower()
        return _HOST_LABELS.get(host, "")
    prefix = lower.split("/", 1)[0]
    if prefix in _EXCLUDED_REGISTRIES:
        return _EXCLUDED_REGISTRIES[prefix]
    return ""


def excluded_label(source_id: str | None = "", identifier: str | None = "") -> str:
    return excluded_registry(source_id) or excluded_label_from_identifier(identifier)


def source_refusal_notice(source_id: str | None = "", identifier: str | None = "") -> str:
    """Clear refusal message for an excluded registry, or ``""`` when sourcing is allowed."""
    label = excluded_label(source_id=source_id, identifier=identifier)
    if label:
        return (f"KAI no longer sources skills from {label}. "
                "Existing installed copies are left unchanged.")
    return ""


def validate_install_source(source_id: str | None = "", identifier: str | None = "") -> str:
    """Return a refusal notice when installing from this source/identifier must not happen.

    Excluded registries get the specific notice; any other source outside the
    trusted allow-list (builtin, local, github) is refused as unsupported.
    """
    notice = source_refusal_notice(source_id=source_id, identifier=identifier)
    if notice:
        return notice
    source = _norm(source_id)
    if source not in _TRUSTED_ALIASES:
        return (f"Unsupported skill source '{source_id}'. "
                f"Allowed sources: {', '.join(TRUSTED_INSTALL_SOURCES)}.")
    return ""


def is_trusted_source(declared_source: str | None) -> bool:
    """Whether a skill's declared source (frontmatter ``source``) is trusted.

    Empty / local / builtin / github declarations and github.com URLs are trusted.
    Anything else, including excluded registries, is untrusted (still loadable if
    it is already installed on disk).
    """
    source = _norm(declared_source)
    if source in _TRUSTED_ALIASES:
        return True
    if source.startswith(("https://github.com/", "http://github.com/", "git@github.com:")):
        return True
    return False
