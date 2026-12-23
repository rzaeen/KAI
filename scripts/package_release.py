#!/usr/bin/env python3
"""Build a clean source archive for a KAI release from its git tag and run safety checks.

The archive is produced with `git archive <tag>` so it always matches the tested,
tagged commit — never uncommitted working-tree changes.
"""
from __future__ import annotations

import re
import subprocess
import sys
import zipfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = "0.1.0"
TAG = f"v{VERSION}"
FORBIDDEN_PREFIXES = (
    "research/hermes-agent/", "research/oh-my-hermes/",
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
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True, encoding="utf-8", errors="replace")


def main() -> int:
    ref = sys.argv[1] if len(sys.argv) > 1 else TAG
    try:
        files = [f for f in git("ls-tree", "-r", "--name-only", ref).splitlines() if f]
    except subprocess.CalledProcessError as e:
        print(f"cannot read ref '{ref}': {e}")
        return 1
    if not files:
        print(f"ref '{ref}' has no files")
        return 1

    problems: list[str] = []
    bad = [f for f in files if f.startswith(FORBIDDEN_PREFIXES) or "/node_modules/" in f or f.startswith(".venv/") or "/target/" in f]
    if bad:
        problems.append("forbidden files tracked in the release ref:\n  " + "\n  ".join(bad[:20]))

    secret_hits = []
    for f in files:
        if f.startswith("tests/") or f in ("SECURITY.md", "scripts/package_release.py"):
            continue
        if not f.lower().endswith((".py", ".ts", ".tsx", ".js", ".json", ".md", ".toml", ".yml", ".yaml", ".ps1", ".sh", ".rs", ".txt", ".example", ".css", ".html")):
            continue
        try:
            blob = subprocess.check_output(["git", "-C", str(ROOT), "show", f"{ref}:{f}"])
            text = blob.decode("utf-8", errors="ignore")
        except Exception:
            continue
        for pat in SECRET_PATTERNS:
            if pat.search(text):
                secret_hits.append(f"{f}: matches {pat.pattern[:24]}…")
    if secret_hits:
        problems.append("possible secrets in release files:\n  " + "\n  ".join(secret_hits[:20]))

    if problems:
        print("RELEASE BLOCKED:\n" + "\n".join(problems))
        return 1

    out_dir = ROOT / "releases"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"KAI-{TAG}-source.zip"
    commit = git("rev-parse", "--short", f"{ref}^{{commit}}").strip()
    with tempfile.TemporaryDirectory() as tmp:
        tmp_zip = Path(tmp) / "src.zip"
        subprocess.check_call([
            "git", "-C", str(ROOT), "archive", "--format=zip",
            f"--prefix=KAI-{VERSION}/", f"--output={tmp_zip}", ref,
        ])
        # validate archive contents and copy into place
        with zipfile.ZipFile(tmp_zip) as zf:
            names = zf.namelist()
            leaked = [n for n in names if any(p in n for p in ("hermes-agent/", "oh-my-hermes/", "node_modules/", ".devdata/", "/target/"))]
            if leaked:
                print("RELEASE BLOCKED: archive contains forbidden paths:\n  " + "\n  ".join(leaked[:20]))
                return 1
            bad_zip = zf.testzip()
            if bad_zip:
                print(f"RELEASE BLOCKED: corrupt zip entry {bad_zip}")
                return 1
            out.write_bytes(tmp_zip.read_bytes())
    print(f"Release archive written: {out}")
    print(f"  ref: {ref} (commit {commit})")
    print(f"  files: {len(files)} | archive size: {out.stat().st_size / 1e6:.2f} MB")
    print("  forbidden paths: none | secret patterns: none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
