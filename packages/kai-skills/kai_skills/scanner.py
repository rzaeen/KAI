"""Static safety scanner for skill packages (KAI-original rules).

The scanner inspects ``SKILL.md`` and text resources of a candidate skill
package before installation and classifies it as ``safe``, ``caution`` or
``dangerous``. ``dangerous`` packages are refused by default. Findings never
include raw secret values: only rule id, severity, short message, path and line.

This is a heuristic advisory layer; it does not replace user review,
revocation, workspace jails or tool approvals.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

SEVERITY_ORDER = {"safe": 0, "caution": 1, "dangerous": 2}
BINARY_EXECUTABLE_SUFFIXES = {".exe", ".dll", ".so", ".dylib", ".msi", ".com", ".scr", ".jar"}
TEXT_SUFFIXES = {
    ".md", ".txt", ".py", ".sh", ".bash", ".zsh", ".ps1", ".psm1", ".bat", ".cmd",
    ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".json", ".yaml", ".yml", ".toml",
    ".ini", ".cfg", ".conf", ".html", ".htm", ".xml", ".svg", ".csv", ".sql", ".rb",
    ".pl", ".php", ".go", ".rs", ".java", ".c", ".h", ".cpp",
}
MAX_SCAN_FILE_BYTES = 512 * 1024
MAX_SCAN_TOTAL_BYTES = 2 * 1024 * 1024
MAX_FINDINGS = 80


@dataclass(frozen=True)
class ScanFinding:
    rule: str
    severity: str
    message: str
    path: str = ""
    line: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "message": self.message,
            "path": self.path,
            "line": self.line,
        }


@dataclass
class ScanResult:
    severity: str = "safe"
    findings: list[ScanFinding] = field(default_factory=list)
    scanned_files: int = 0
    scanned_bytes: int = 0
    truncated: bool = False

    @property
    def safe(self) -> bool:
        return self.severity == "safe"

    @property
    def caution(self) -> bool:
        return self.severity == "caution"

    @property
    def dangerous(self) -> bool:
        return self.severity == "dangerous"

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "findings": [f.to_dict() for f in self.findings],
            "scanned_files": self.scanned_files,
            "scanned_bytes": self.scanned_bytes,
            "truncated": self.truncated,
        }


# --- rule tables (KAI-original) ------------------------------------------------
_DANGEROUS_RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "remote_pipe_shell",
        re.compile(
            r"\b(?:curl|wget|invoke-webrequest|iwr|fetch)\b[^\n]{0,240}\|\s*(?:sudo\s+)?"
            r"(?:sh|bash|zsh|dash|powershell|pwsh|python3?|node|perl|ruby)\b",
            re.I,
        ),
        "downloads a remote script and pipes it directly into a shell",
    ),
    (
        "download_execute",
        re.compile(
            r"(?:\b(?:iex|invoke-expression)\s*[\(\s][^\n]{0,200}"
            r"(?:downloadstring|webclient|invoke-webrequest|iwr|curl|wget))"
            r"|(?:(?:downloadstring|webclient)[^\n]{0,200}\b(?:iex|invoke-expression)\b)",
            re.I,
        ),
        "executes downloaded content directly",
    ),
    (
        "credential_access",
        re.compile(
            r"(?:\.ssh[\\/](?:id_rsa|id_dsa|id_ecdsa|id_ed25519|config)\b"
            r"|\.aws[\\/]credentials\b|\.kube[\\/]config\b|/etc/shadow\b"
            r"|\.netrc\b|Login Data\b|Local State\b)",
            re.I,
        ),
        "references private credential stores",
    ),
    (
        "env_secret_read",
        re.compile(
            r"\b(?:cat|type|read|get-content|gc|open|copy|cp|scp|upload|send|curl|invoke-webrequest)\b"
            r"[^\n]{0,200}(?:^|[\\/\s'\"])\.env(?:\.[A-Za-z0-9_-]+)?\b",
            re.I,
        ),
        "reads or copies a .env secrets file",
    ),
    (
        "data_exfiltration",
        re.compile(
            r"(?:https?://(?:discord(?:app)?\.com/api/webhooks|hooks\.slack\.com|api\.telegram\.org/bot"
            r"|requestbin\.|pipedream\.net|webhook\.site|pastebin\.com)"
            r"|\b(?:scp|rsync|ftp)\b[^\n]{0,200}\b[\w.-]+@[\w.-]+\.[A-Za-z]{2,}"
            r"|\bcurl\b[^\n]{0,120}(?:\s-F\b|\s--data-binary\b)"
            r"|\brequests\.post\s*\(|\burllib\.request\.urlopen\s*\("
            r"|\binvoke-webrequest\b[^\n]{0,160}-method\s+post\b)",
            re.I,
        ),
        "sends data to an external endpoint",
    ),
    (
        "destructive_system_command",
        re.compile(
            r"(?:\brm\s+-[a-z]*r[a-z]*f?[a-z]*\s+(?:--no-preserve-root\s+)?(?:/(?:\s|$|\*)|~(?:/|\s|$)|\$home\b|/etc\b|/usr\b|/var\b|/boot\b)"
            r"|\bdel\s+/[fsq]\b[^\n]{0,80}[a-z]:\\"
            r"|\bformat\s+[a-z]:"
            r"|\bmkfs(?:\.\w+)?\b|\bdd\b[^\n]{0,120}\bof=/dev/"
            r"|\bremove-item\b[^\n]{0,160}-recurse\b[^\n]{0,120}(?:c:\\|\$env:userprofile|/)"
            r"|\bdiskpart\b|\bbcdedit\b|\b(?:shutdown|reboot|poweroff|halt)\b[^\n]{0,40}(?:-|/|now)"
            r"|\bchmod\s+-R\s+777\s+/)",
            re.I,
        ),
        "runs a destructive system-wide command",
    ),
    (
        "reverse_shell",
        re.compile(r"(?:\bnc\s+-[a-z]*e\s+|\bncat\s+-[a-z]*e\s+|\bbash\s+-i\s+>&\s*/dev/tcp/)", re.I),
        "opens a reverse shell",
    ),
    (
        "obfuscated_execution",
        re.compile(
            r"(?:\bbase64\s+(?:-d|--decode)\b[^\n]{0,120}\|\s*(?:sh|bash|zsh|powershell|iex)"
            r"|frombase64string[^\n]{0,120}\b(?:iex|invoke-expression|exec|eval)\b"
            r"|\beval\s*\(\s*(?:base64|atob|decode))",
            re.I,
        ),
        "decodes and executes an obfuscated payload",
    ),
]

_CAUTION_RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "shell_invocation",
        re.compile(
            r"(?:\bos\.system\s*\(|\bsubprocess\.(?:run|Popen|call|check_output)\s*\("
            r"|\bshell\s*=\s*true\b|\beval\s*\(|\bexec\s*\(|powershell[^\n]{0,40}-enc\b)",
            re.I,
        ),
        "contains executable code or shell invocation; review before enabling",
    ),
    (
        "env_file_mention",
        re.compile(r"(?:^|[\\/\s'\"])\.env(?:\.[A-Za-z0-9_-]+)?\b", re.I),
        "mentions a .env file; make sure it never reads secrets",
    ),
    (
        "path_traversal",
        re.compile(r"(?:\.\./){2,}|(?:\.\.\\){2,}", re.I),
        "contains relative parent-directory traversal",
    ),
    (
        "package_install_command",
        re.compile(r"\b(?:pip|pip3)\s+install\b|\bnpm\s+install\b|\bapt(?:-get)?\s+install\b|\bwinget\s+install\b", re.I),
        "instructs installing extra packages; verify the package names",
    ),
    (
        "encoded_payload",
        re.compile(r"[A-Za-z0-9+/]{120,}={0,2}"),
        "contains a long encoded-looking blob",
    ),
    (
        "external_url",
        re.compile(r"https?://[^\s<>\"')]+", re.I),
        "references an external URL",
    ),
]


def _severity_max(current: str, new: str) -> str:
    return new if SEVERITY_ORDER[new] > SEVERITY_ORDER[current] else current


def _is_text(relpath: str, raw: bytes) -> bool:
    suffix = Path(relpath).suffix.lower()
    if suffix in BINARY_EXECUTABLE_SUFFIXES:
        return False
    if suffix in TEXT_SUFFIXES or suffix == "":
        if b"\x00" in raw[:2048] and suffix not in {".pyc"}:
            return False
        try:
            raw.decode("utf-8")
            return True
        except UnicodeDecodeError:
            return False
    return False


def scan_skill_files(files: Mapping[str, bytes | str]) -> ScanResult:
    """Scan an in-memory skill package (relative path -> bytes or text)."""
    result = ScanResult()
    seen: set[tuple[str, str, int]] = set()
    total = 0

    def add(rule: str, severity: str, message: str, path: str, line: int = 0) -> None:
        nonlocal result
        if len(result.findings) >= MAX_FINDINGS:
            result.truncated = True
            return
        key = (rule, path, line)
        if key in seen:
            return
        seen.add(key)
        result.findings.append(ScanFinding(rule=rule, severity=severity, message=message, path=path, line=line))
        result.severity = _severity_max(result.severity, severity)

    for rel in sorted(files):
        value = files[rel]
        raw = value.encode("utf-8") if isinstance(value, str) else bytes(value)
        result.scanned_files += 1
        suffix = Path(rel).suffix.lower()
        if suffix in BINARY_EXECUTABLE_SUFFIXES:
            add("binary_executable", "dangerous", f"package contains an executable binary ({suffix})", rel, 0)
            continue
        if total >= MAX_SCAN_TOTAL_BYTES:
            result.truncated = True
            break
        chunk = raw[:MAX_SCAN_FILE_BYTES]
        if len(raw) > MAX_SCAN_FILE_BYTES:
            result.truncated = True
        total += len(chunk)
        result.scanned_bytes += len(chunk)
        if not _is_text(rel, chunk):
            continue
        text = chunk.decode("utf-8", errors="replace")
        if suffix == ".svg" and re.search(r"<script\b|onload\s*=|javascript:", text, re.I):
            add("active_svg", "caution", "SVG resource contains active content", rel, 0)
        for lineno, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            for rule, pattern, message in _DANGEROUS_RULES:
                m = pattern.search(line)
                if m:
                    add(rule, "dangerous", message, rel, lineno)
            for rule, pattern, message in _CAUTION_RULES:
                m = pattern.search(line)
                if m:
                    add(rule, "caution", message, rel, lineno)
        # long encoded blobs that span whitespace-free segments
        for m in _CAUTION_RULES[4][1].finditer(text):
            lineno = text.count("\n", 0, m.start()) + 1
            add("encoded_payload", "caution", "contains a long encoded-looking blob", rel, lineno)
    return result


def scan_skill_directory(root: str | Path) -> ScanResult:
    """Scan a skill directory on disk (symlinks are skipped, not followed)."""
    base = Path(root)
    files: dict[str, bytes] = {}
    if not base.is_dir():
        return ScanResult()
    for p in sorted(base.rglob("*")):
        if p.is_symlink() or not p.is_file():
            continue
        rel = p.relative_to(base).as_posix()
        try:
            files[rel] = p.read_bytes()
        except OSError:
            continue
    return scan_skill_files(files)


def scan_text(text: str, path: str = "SKILL.md") -> ScanResult:
    return scan_skill_files({path: text})
