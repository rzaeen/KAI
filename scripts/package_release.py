#!/usr/bin/env python3
"""Create a clean source archive for a KAI release and run pre-release safety checks."""
from __future__ import annotations

import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = "0.1.0"
EXCLUDED_PREFIXES = (
    "research/hermes-agent/",
    ".devdata/", ".kaidata/", "releases/", "apps/web/dist/",
    "apps/desktop/src-tauri/target/", "apps/desktop/src-tauri/gen/",
)
SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{30,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]


def git(*args: str) -> str:
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True)


def main() -> int:
    try:
        tracked = git("ls-files", "-z").split("\0")
    except subprocess.CalledProcessError as e:
        print("not a git repository or git failed:", e)
        return 1
    tracked = [t for t in tracked if t]
    bad_tracked = [t for t in tracked if t.startswith(EXCLUDED_PREFIXES) or "/node_modules/" in t or t.startswith(".venv/")]
    problems = []
    if bad_tracked:
        problems.append("files that must not be tracked:\n  " + "\n  ".join(bad_tracked[:20]))

    secret_hits = []
    for t in tracked:
        p = ROOT / t
        if not p.is_file() or p.stat().st_size > 2_000_000:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for pat in SECRET_PATTERNS:
            m = pat.search(text)
            if m and "tests" not in t and "SECURITY.md" not in t:
                secret_hits.append(f"{t}: {pat.pattern[:25]}…")
    if secret_hits:
        problems.append("possible secrets in tracked files:\n  " + "\n  ".join(secret_hits[:20]))

    if problems:
        print("RELEASE BLOCKED:\n" + "\n".join(problems))
        return 1

    out_dir = ROOT / "releases"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"KAI-v{VERSION}-source.zip"
    prefix = f"KAI-{VERSION}/"
    files = [t for t in tracked if not t.startswith(EXCLUDED_PREFIXES)]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for t in files:
            zf.write(ROOT / t, prefix + t)
    print(f"Release archive written: {out} ({len(files)} files, {out.stat().st_size / 1e6:.2f} MB)")
    print("Blocked patterns: none found in tracked files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
