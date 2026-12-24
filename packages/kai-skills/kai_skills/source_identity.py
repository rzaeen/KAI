"""Normalise skill source identities (repository slugs and HTTP(S) URLs).

Used by KAI's local revocation list so an administrator can revoke a skill by
its source repository or URL as well as by name/version. Rules:
- host and path are case-folded; percent-encoding is decoded repeatedly;
- trailing slashes, duplicate slashes, dot-segments and query/fragment are removed;
- a trailing ``.git`` is stripped from repository names;
- code-hosting web URLs and raw/archive URLs map to the same owner/repo slug;
- account and project pages on ``*.github.io`` map to their repository slugs.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

_SEGMENT_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,99}$")
_REPO_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,99}/[a-z0-9][a-z0-9._-]{0,99}$")
_SCHEMELESS_HOST_RE = re.compile(r"^[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?:[/?#]|$)")


@dataclass(frozen=True)
class SourceIdentity:
    urls: frozenset[tuple[str, str]] = frozenset()
    repos: frozenset[str] = frozenset()

    def __bool__(self) -> bool:
        return bool(self.urls or self.repos)

    def merged(self, other: "SourceIdentity") -> "SourceIdentity":
        if not other:
            return self
        if not self:
            return other
        return SourceIdentity(self.urls | other.urls, self.repos | other.repos)


EMPTY_IDENTITY = SourceIdentity()


def _decode(value: str) -> str:
    text = str(value or "")
    for _ in range(3):
        decoded = unquote(text)
        if decoded == text:
            break
        text = decoded
    return text.replace("\\", "/")


def _normalise_path(raw_path: str, *, host: str = "") -> str:
    decoded = _decode(raw_path).strip()
    parts = [p for p in decoded.split("/") if p not in ("", ".")]
    stack: list[str] = []
    for part in parts:
        if part == "..":
            if stack:
                stack.pop()
            continue
        stack.append(part.lower())
    if host in ("github.com", "www.github.com") and len(stack) >= 2:
        if stack[1].endswith(".git"):
            stack[1] = stack[1][:-4]
    if stack and stack[-1].endswith(".git"):
        stack[-1] = stack[-1][:-4]
    return "/".join(p for p in stack if p)


def _normalise_host(raw_host: str) -> str:
    host = _decode(raw_host).strip().lower().rstrip(".")
    if host == "www.github.com":
        return "github.com"
    return host


def _repo_slug_from_parts(value: str) -> str | None:
    text = _decode(value).strip().strip("/")
    if not text or ":" in text or "\\" in text:
        return None
    parts = [p for p in text.split("/") if p]
    if len(parts) != 2:
        return None
    owner, repo = parts[0].lower(), parts[1].lower()
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not owner or not repo or owner in (".", "..") or repo in (".", ".."):
        return None
    slug = f"{owner}/{repo}"
    return slug if _REPO_SLUG_RE.fullmatch(slug) else None


def _repo_from_url(host: str, path: str, raw_parts: list[str]) -> str | None:
    if host in ("github.com", "raw.githubusercontent.com", "codeload.github.com"):
        if len(raw_parts) >= 2:
            owner = raw_parts[0].lower()
            repo = raw_parts[1].lower()
            if repo.endswith(".git"):
                repo = repo[:-4]
            if _SEGMENT_RE.fullmatch(owner) and _SEGMENT_RE.fullmatch(repo):
                return f"{owner}/{repo}"
    if host == "api.github.com" and len(raw_parts) >= 3 and raw_parts[0].lower() == "repos":
        owner = raw_parts[1].lower()
        repo = raw_parts[2].lower()
        if repo.endswith(".git"):
            repo = repo[:-4]
        if _SEGMENT_RE.fullmatch(owner) and _SEGMENT_RE.fullmatch(repo):
            return f"{owner}/{repo}"
    if host.endswith(".github.io"):
        labels = host.split(".")
        # account.github.io or www.account.github.io / account.github.io
        account = labels[-3] if len(labels) >= 3 else ""
        if not _SEGMENT_RE.fullmatch(account or ""):
            return None
        project = raw_parts[0].lower() if raw_parts else f"{account}.github.io"
        if project.endswith(".git"):
            project = project[:-4]
        if _SEGMENT_RE.fullmatch(project):
            return f"{account}/{project}"
    return None


def identity_for(value: object) -> SourceIdentity:
    """Return the normalised source identity represented by *value*."""
    if isinstance(value, SourceIdentity):
        return value
    if not isinstance(value, str):
        return EMPTY_IDENTITY
    text = value.strip()
    if not text:
        return EMPTY_IDENTITY
    # Local filesystem paths and generic source labels are not repo/URL identities.
    if text.startswith("/") or text.startswith("\\") or re.match(r"^[A-Za-z]:[\\/]", text):
        return EMPTY_IDENTITY
    candidate = text
    git_ssh = re.match(r"^[^@\s]+@([^:\s]+):(.+)$", candidate)
    if git_ssh and "." in git_ssh.group(1):
        candidate = "https://" + git_ssh.group(1) + "/" + git_ssh.group(2)
    if candidate.startswith("//"):
        candidate = "https:" + candidate
    elif not candidate.lower().startswith(("http://", "https://")):
        if _SCHEMELESS_HOST_RE.match(candidate):
            candidate = "https://" + candidate
        else:
            repo = _repo_slug_from_parts(candidate)
            if repo is None:
                return EMPTY_IDENTITY
            return SourceIdentity(urls=frozenset(), repos=frozenset({repo}))

    try:
        parsed = urlsplit(candidate)
    except Exception:
        return EMPTY_IDENTITY
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        return EMPTY_IDENTITY
    host = _normalise_host(parsed.hostname or "")
    if not host:
        return EMPTY_IDENTITY
    raw_path = _decode(parsed.path)
    path = _normalise_path(raw_path, host=host)
    raw_parts = [p for p in raw_path.split("/") if p not in ("", ".")]
    repo = _repo_from_url(host, path, raw_parts)
    repos = frozenset({repo}) if repo else frozenset()
    return SourceIdentity(urls=frozenset({(host, path)}), repos=repos)


def identity_for_values(values: object) -> SourceIdentity:
    if values is None:
        return EMPTY_IDENTITY
    if isinstance(values, str):
        return identity_for(values)
    result = EMPTY_IDENTITY
    try:
        iterator = list(values)  # type: ignore[arg-type]
    except TypeError:
        return EMPTY_IDENTITY
    for item in iterator:
        result = result.merged(identity_for(item))
    return result


def normalize_repo_selector(value: object) -> str | None:
    """Return a canonical repository slug (or normalised URL) for a repos entry."""
    ident = identity_for(value)
    if not ident:
        return None
    if len(ident.repos) == 1:
        return next(iter(ident.repos))
    if ident.repos:
        return sorted(ident.repos)[0]
    return normalize_url_selector(value)


def normalize_url_selector(value: object) -> str | None:
    """Return a canonical lower-case http(s) URL (host/path normalised)."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    elif not text.lower().startswith(("http://", "https://")):
        if _SCHEMELESS_HOST_RE.match(text):
            text = "https://" + text
        else:
            return None
    try:
        parsed = urlsplit(text)
    except Exception:
        return None
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        return None
    host = _normalise_host(parsed.hostname or "")
    if not host:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    authority = host
    if port is not None and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        authority = f"{host}:{port}"
    path = _normalise_path(parsed.path, host=host)
    return f"{scheme}://{authority}" + (f"/{path}" if path else "")


def identities_match(selector: SourceIdentity, source: SourceIdentity) -> bool:
    """Whether a revocation selector identity matches a skill source identity."""
    if not selector or not source:
        return False
    if selector.repos & source.repos:
        return True
    for sel_host, sel_path in selector.urls:
        for src_host, src_path in source.urls:
            if sel_host != src_host:
                continue
            if not sel_path or src_path == sel_path or src_path.startswith(sel_path + "/"):
                return True
    return False


__all__ = [
    "SourceIdentity", "EMPTY_IDENTITY", "identity_for", "identity_for_values",
    "normalize_repo_selector", "normalize_url_selector", "identities_match",
]
