"""Safe optional release updater: download bounded asset, verify optional checksum,
extract safely and install into <data_dir>/updates/<version> without executing code."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import tarfile
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any, Callable

import httpx

MAX_ASSET_BYTES = 200 * 1024 * 1024
MAX_EXTRACT_FILES = 2000
MAX_EXTRACT_TOTAL = 500 * 1024 * 1024
_SAFE_TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,40}$")
_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")


class UpdateError(RuntimeError):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _platform_names() -> tuple[str, ...]:
    import sys
    plat = sys.platform
    if plat.startswith("win"):
        return ("windows", "win32", "win")
    if plat == "darwin":
        return ("macos", "darwin", "apple", "osx")
    return ("linux", "manylinux")


def select_asset(release: dict[str, Any], *, platform: str | None = None) -> dict[str, Any]:
    assets = release.get("assets") if isinstance(release.get("assets"), list) else []
    names = (platform,) if platform else _platform_names()
    candidates = [a for a in assets if isinstance(a, dict) and isinstance(a.get("name"), str)
                  and a["name"].lower().endswith((".zip", ".tar.gz", ".tgz"))]
    if not candidates:
        # Allow a deterministic override for controlled mirrors/tests.
        url = os.environ.get("KAI_UPDATE_ASSET_URL", "").strip()
        if url:
            return {"name": os.environ.get("KAI_UPDATE_ASSET_NAME") or "kai-update.zip",
                    "browser_download_url": url, "size": None}
        raise UpdateError("release has no downloadable archive asset")
    for want in names:
        for item in candidates:
            low = item["name"].lower()
            if want in low and "sha256" not in low and "checksum" not in low:
                return item
    raise UpdateError("release has no compatible asset for this platform")


def _hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(url: str, dest: Path, *, stream_factory: Callable[..., Any] | None = None,
              max_bytes: int = MAX_ASSET_BYTES) -> int:
    if not isinstance(url, str) or not url.startswith(("https://", "http://")):
        raise UpdateError("invalid download URL")
    total = 0
    try:
        if stream_factory is None:
            ctx = httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(60.0, connect=10.0))
        else:
            ctx = stream_factory("GET", url)
        with ctx as resp:
            status = int(getattr(resp, "status_code", 0) or 0)
            if status >= 400 or status == 0:
                raise UpdateError(f"download failed (HTTP {status})")
            length = None
            try:
                length = int(resp.headers.get("content-length")) if resp.headers.get("content-length") else None
            except Exception:
                length = None
            if length is not None and length > max_bytes:
                raise UpdateError("release asset is too large")
            with dest.open("wb") as fh:
                for chunk in resp.iter_bytes():
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_bytes:
                        raise UpdateError("release asset is too large")
                    fh.write(chunk)
    except UpdateError:
        raise
    except httpx.TimeoutException:
        raise UpdateError("download timed out") from None
    except httpx.HTTPError as exc:
        raise UpdateError(f"download network error ({type(exc).__name__})") from None
    if total <= 0:
        raise UpdateError("downloaded asset is empty")
    return total


def _safe_extract(archive: Path, dest: Path) -> int:
    if archive.stat().st_size > MAX_EXTRACT_TOTAL:
        raise UpdateError("archive is too large")
    name = archive.name.lower()
    files = 0
    total = 0
    if name.endswith(".zip"):
        try:
            zf = zipfile.ZipFile(archive, "r")
        except Exception:
            raise UpdateError("invalid update archive") from None
        with zf:
            infos = zf.infolist()
            if len(infos) > MAX_EXTRACT_FILES:
                raise UpdateError("update archive has too many entries")
            for info in infos:
                raw = str(info.filename or "").replace("\\\\", "/")
                if not raw or raw.startswith("/") or raw.startswith("~"):
                    raise UpdateError("update archive contains an unsafe path")
                parts = [p for p in raw.split("/") if p not in ("", ".")]
                if any(p == ".." for p in parts) or any(":" in p for p in parts) or "\\x00" in raw:
                    raise UpdateError("update archive contains path traversal")
                mode = (info.external_attr >> 16) & 0o177777
                if (mode & 0o170000) == 0o120000:
                    raise UpdateError("update archive contains a symlink")
                if info.is_dir() or raw.endswith("/"):
                    (dest.joinpath(*parts)).mkdir(parents=True, exist_ok=True)
                    continue
                files += 1
                total += info.file_size
                if files > MAX_EXTRACT_FILES or total > MAX_EXTRACT_TOTAL:
                    raise UpdateError("update archive is too large")
                target = dest.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src_f, open(target, "wb") as out_f:
                    shutil.copyfileobj(src_f, out_f, 65536)
        return files
    if name.endswith((".tar.gz", ".tgz")):
        try:
            tf = tarfile.open(archive, mode="r:gz")
        except Exception:
            raise UpdateError("invalid update archive") from None
        with tf:
            members = tf.getmembers()
            if len(members) > MAX_EXTRACT_FILES:
                raise UpdateError("update archive has too many entries")
            for member in members:
                raw = str(member.name or "").replace("\\\\", "/")
                if not raw or raw.startswith("/") or raw.startswith("~"):
                    raise UpdateError("update archive contains an unsafe path")
                parts = [p for p in raw.split("/") if p not in ("", ".")]
                if any(p == ".." for p in parts) or any(":" in p for p in parts):
                    raise UpdateError("update archive contains path traversal")
                if member.issym() or member.islnk() or member.ischr() or member.isblk() or member.isfifo():
                    raise UpdateError("update archive contains an unsupported special file")
                if member.isdir():
                    (dest.joinpath(*parts)).mkdir(parents=True, exist_ok=True)
                    continue
                if not member.isfile():
                    continue
                files += 1
                total += int(member.size or 0)
                if files > MAX_EXTRACT_FILES or total > MAX_EXTRACT_TOTAL:
                    raise UpdateError("update archive is too large")
                target = dest.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                src_f = tf.extractfile(member)
                if src_f is None:
                    raise UpdateError("invalid update archive member")
                with src_f, open(target, "wb") as out_f:
                    shutil.copyfileobj(src_f, out_f, 65536)
        return files
    raise UpdateError("unsupported update archive format (expected .zip or .tar.gz)")


def _checksum_for_asset(release: dict[str, Any], asset_name: str) -> tuple[str | None, str | None]:
    """Return (checksum_url, expected_hex) if release publishes a checksum file."""
    assets = release.get("assets") if isinstance(release.get("assets"), list) else []
    low = asset_name.lower()
    for item in assets:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        name = item["name"]
        nlow = name.lower()
        if nlow in (f"{low}.sha256", f"{low}.sha256sum") and item.get("browser_download_url"):
            return str(item["browser_download_url"]), None
        if nlow in ("sha256sums", "sha256sums.txt", "checksums.txt", "checksums.sha256") and item.get("browser_download_url"):
            return str(item["browser_download_url"]), None
    return None, None


def _parse_checksum(text: str, asset_name: str) -> str | None:
    target = asset_name.lower()
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 2 and _HEX64.match(parts[0]):
            fname = parts[-1].lstrip("*").replace("\\\\", "/").rsplit("/", 1)[-1].lower()
            if fname == target:
                return parts[0].lower()
        if len(parts) == 1 and _HEX64.match(parts[0]) and target.endswith(".sha256"):
            return parts[0].lower()
    return None


def install_release(release: dict[str, Any], update_dir: str | Path, *, version: str,
                    expected_sha256: str | None = None, http_stream: Callable[..., Any] | None = None,
                    http_get: Callable[..., Any] | None = None,
                    platform: str | None = None) -> dict[str, Any]:
    tag = str(version or "").strip().lstrip("v")
    if not _SAFE_TAG_RE.match(tag):
        raise UpdateError("invalid version tag")
    try:
        asset = select_asset(release, platform=platform)
    except UpdateError:
        raise
    asset_name = str(asset.get("name") or "kai-update.zip")
    url = str(asset.get("browser_download_url") or "")
    base = Path(update_dir)
    base.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix=".kai-update-", dir=str(base)))
    try:
        safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", asset_name)[:120]
        if not safe_name.lower().endswith((".zip", ".tar.gz", ".tgz")):
            low_url = url.split("?", 1)[0].lower()
            if low_url.endswith(".tar.gz"):
                safe_name = f"{safe_name or 'asset'}.tar.gz"
            elif low_url.endswith(".tgz"):
                safe_name = f"{safe_name or 'asset'}.tgz"
            else:
                safe_name = f"{safe_name or 'asset'}.zip"
        download_path = tmp_dir / safe_name
        size = _download(url, download_path, stream_factory=http_stream)
        expected = expected_sha256
        checksum_source = "caller" if expected else ""
        if not expected:
            ck_url, _ = _checksum_for_asset(release, asset_name)
            if ck_url:
                getter = http_get or httpx.get
                try:
                    resp = getter(ck_url, follow_redirects=True, timeout=15.0)
                    if int(getattr(resp, "status_code", 0) or 0) >= 400:
                        raise UpdateError("checksum download failed")
                    expected = _parse_checksum(resp.text if hasattr(resp, "text") else str(resp.content), asset_name)
                    if not expected:
                        raise UpdateError("checksum file has no matching entry for asset")
                    checksum_source = "release"
                except UpdateError:
                    raise
                except Exception as exc:
                    raise UpdateError(f"checksum download failed ({type(exc).__name__})") from None
        if expected:
            if not _HEX64.match(str(expected)):
                raise UpdateError("invalid expected checksum format")
            actual = _hash_file(download_path)
            if actual.lower() != str(expected).lower():
                raise UpdateError("checksum mismatch; update aborted")
        extract_dir = tmp_dir / "extracted"
        extract_dir.mkdir()
        files = _safe_extract(download_path, extract_dir)
        if files <= 0:
            raise UpdateError("update archive is empty")
        target = base / tag
        backup = base / f".backup-{tag}"
        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
        if target.exists():
            os.replace(target, backup)
        try:
            os.replace(extract_dir, target)
        except Exception:
            if backup.exists() and not target.exists():
                os.replace(backup, target)
            raise UpdateError("could not install update atomically") from None
        shutil.rmtree(backup, ignore_errors=True)
        info = {
            "version": tag, "path": str(target), "asset": asset_name, "bytes": size,
            "checksum_verified": bool(expected), "checksum_source": checksum_source or None,
            "sha256": _hash_file(download_path), "files": files, "installed_at": time.time(),
            "restart_required": True,
        }
        pointer = base / "current.json"
        tmp_ptr = base / f".current.json.tmp-{os.getpid()}"
        tmp_ptr.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_ptr, pointer)
        return info
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
