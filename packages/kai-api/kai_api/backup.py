"""Safe backup and restore for KAI data (databases + JSON configs).

Design goals:
- Consistent SQLite snapshots (SQLite backup API), never raw WAL copies.
- Config secrets are excluded from the archive: Telegram tokens/providers are
  not copied and MCP server ``headers``/``env`` values are stripped.
- Every archived file has a SHA-256 checksum and size in ``manifest.json``.
- Restore verifies the whole archive and every database (integrity_check)
  before touching existing files, stages files in a temporary directory and
  rolls back if installing any file fails.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

BACKUP_SCHEMA = "kai.backup.v1"
MANIFEST_NAME = "manifest.json"
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_ARCHIVE_ENTRIES = 100
MAX_ENTRY_BYTES = 512 * 1024 * 1024
_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
_ALLOWED_FIXED = {"settings.json", "mcp.json"}
_WARNING = (
    "Archive contains KAI databases (conversations, memories, tasks, plans, goals) "
    "that may contain sensitive data; store it securely. Config secrets are excluded: "
    "Telegram tokens, provider API keys and MCP headers/env values must be re-entered after restore."
)
_EXCLUDED_NOTE = [
    "telegram.json (tokens are never copied)",
    "providers.json (provider API keys are never copied)",
    "mcp.json headers and env values (stripped)",
    "settings.json user profile provider API key (stripped)",
]


class BackupError(RuntimeError):
    """Safe backup/restore failure (message never includes file contents/secrets)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class RestoreConfirmationRequired(BackupError):
    """Caller must pass explicit confirmation (``--yes``)."""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _allowed_name(name: str) -> bool:
    if not _SAFE_NAME_RE.match(name):
        return False
    if name in _ALLOWED_FIXED:
        return True
    return name.endswith(".db") and "/" not in name and "\\" not in name and ".." not in name


def _sanitize_mcp(raw: bytes) -> bytes:
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        raise BackupError("mcp.json is not valid JSON") from None
    if not isinstance(data, dict):
        raise BackupError("mcp.json must contain a JSON object")
    servers = data.get("servers")
    if isinstance(servers, list):
        cleaned: list[Any] = []
        for item in servers:
            if isinstance(item, dict):
                copy = dict(item)
                copy.pop("headers", None)
                copy.pop("env", None)
                cleaned.append(copy)
            else:
                cleaned.append(item)
        data = dict(data)
        data["servers"] = cleaned
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")


def _validate_json_config(name: str, raw: bytes) -> bytes:
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except Exception:
        raise BackupError(f"{name} is not valid JSON") from None
    if not isinstance(parsed, dict):
        raise BackupError(f"{name} must contain a JSON object")
    return raw


def _sanitize_settings(raw: bytes) -> bytes:
    """Validate settings JSON and strip nested secret values (e.g. profile API key)."""
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except Exception:
        raise BackupError("settings.json is not valid JSON") from None
    if not isinstance(parsed, dict):
        raise BackupError("settings.json must contain a JSON object")
    def _strip_secrets(obj: Any) -> Any:
        secret_names = {"api_key", "token", "secret", "password", "passwd", "pwd",
                        "authorization", "cookie", "credentials", "credential"}
        if isinstance(obj, dict):
            out = {}
            for key, value in obj.items():
                low = str(key).lower()
                if low in secret_names or low.endswith(("_api_key", "_secret", "_token", "_password", "_passwd")):
                    out[key] = ""
                else:
                    out[key] = _strip_secrets(value)
            return out
        if isinstance(obj, list):
            return [_strip_secrets(item) for item in obj]
        return obj
    data = _strip_secrets(parsed)
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")


def _snapshot_database(src: Path, dest: Path) -> None:
    if not src.exists():
        return
    src_conn = None
    dst_conn = None
    try:
        src_conn = sqlite3.connect(str(src))
        dst_conn = sqlite3.connect(str(dest))
        src_conn.backup(dst_conn)
        dst_conn.commit()
        check = dst_conn.execute("PRAGMA integrity_check").fetchone()
        if not check or str(check[0]).lower() != "ok":
            raise BackupError(f"database snapshot failed integrity check: {src.name}")
    except BackupError:
        raise
    except Exception as exc:
        raise BackupError(f"cannot snapshot database {src.name}: {type(exc).__name__}") from None
    finally:
        if dst_conn is not None:
            try:
                dst_conn.close()
            except Exception:
                pass
        if src_conn is not None:
            try:
                src_conn.close()
            except Exception:
                pass


def inspect_backup(archive_path: str | Path) -> dict[str, Any]:
    """Validate archive structure/checksums and return its manifest summary.

    Does not modify any KAI data directory.
    """
    path = Path(archive_path).expanduser()
    if not path.exists() or not path.is_file():
        raise BackupError("backup archive not found")
    try:
        if not zipfile.is_zipfile(path):
            raise BackupError("not a valid backup archive (not a ZIP file)")
        with zipfile.ZipFile(path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ARCHIVE_ENTRIES:
                raise BackupError("backup archive has too many entries")
            names = [info.filename for info in infos]
            if len(names) != len(set(names)):
                raise BackupError("backup archive contains duplicate entries")
            for info in infos:
                if info.is_dir() or "/" in info.filename or "\\" in info.filename:
                    raise BackupError("backup archive contains an unsafe path")
                if info.flag_bits & 0x1:
                    raise BackupError("encrypted backup archives are not supported")
                mode = (info.external_attr >> 16) & 0xFFFF
                if mode and stat.S_ISLNK(mode):
                    raise BackupError("backup archive contains a symbolic link")
                if info.file_size > MAX_ENTRY_BYTES:
                    raise BackupError("backup archive entry is too large")
            if MANIFEST_NAME not in names:
                raise BackupError("backup archive is missing manifest.json")
            manifest_info = zf.getinfo(MANIFEST_NAME)
            if manifest_info.file_size > MAX_MANIFEST_BYTES:
                raise BackupError("backup manifest is too large")
            try:
                manifest = json.loads(zf.read(MANIFEST_NAME).decode("utf-8"))
            except Exception:
                raise BackupError("backup manifest is not valid JSON") from None
            if not isinstance(manifest, dict) or manifest.get("schema") != BACKUP_SCHEMA:
                raise BackupError("unsupported backup schema")
            files = manifest.get("files")
            if not isinstance(files, dict) or not files:
                raise BackupError("backup manifest has no files")
            if len(files) > MAX_ARCHIVE_ENTRIES:
                raise BackupError("backup manifest lists too many files")
            for name, meta in files.items():
                if not isinstance(name, str) or not _allowed_name(name):
                    raise BackupError("backup manifest contains an unsupported file name")
                if not isinstance(meta, dict):
                    raise BackupError("backup manifest file entry is invalid")
                sha = meta.get("sha256")
                size = meta.get("size")
                if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
                    raise BackupError("backup manifest checksum is invalid")
                if isinstance(size, bool) or not isinstance(size, int) or size < 0 or size > MAX_ENTRY_BYTES:
                    raise BackupError("backup manifest file size is invalid")
            expected = set(files) | {MANIFEST_NAME}
            if set(names) != expected:
                raise BackupError("backup archive entries do not match its manifest")
            # Stream-verify every declared file against its checksum and size.
            for name, meta in files.items():
                digest = hashlib.sha256()
                total = 0
                try:
                    with zf.open(name, "r") as src:
                        while True:
                            chunk = src.read(1024 * 1024)
                            if not chunk:
                                break
                            total += len(chunk)
                            if total > int(meta["size"]) or total > MAX_ENTRY_BYTES:
                                raise BackupError("backup archive entry is larger than declared")
                            digest.update(chunk)
                except BackupError:
                    raise
                except Exception as exc:
                    raise BackupError(f"cannot read backup entry ({type(exc).__name__})") from None
                if total != int(meta["size"]):
                    raise BackupError("backup archive entry size mismatch")
                if digest.hexdigest() != meta["sha256"]:
                    raise BackupError("backup archive entry checksum mismatch")
    except BackupError:
        raise
    except zipfile.BadZipFile:
        raise BackupError("corrupted backup archive") from None
    except Exception as exc:
        raise BackupError(f"cannot read backup archive ({type(exc).__name__})") from None
    return {
        "schema": BACKUP_SCHEMA,
        "created_at": manifest.get("created_at"),
        "files": {name: dict(meta) for name, meta in files.items()},
        "excluded": list(manifest.get("excluded") or []),
        "warning": str(manifest.get("warning") or _WARNING),
        "checksums": {name: str(meta["sha256"]) for name, meta in files.items()},
    }


def create_backup(data_dir: str | Path, archive_path: str | Path) -> dict[str, Any]:
    """Create a verified backup archive; returns a summary dict."""
    source_dir = Path(data_dir).expanduser()
    if not source_dir.exists() or not source_dir.is_dir():
        raise BackupError("KAI data directory does not exist")
    dest = Path(archive_path).expanduser()
    if dest.exists() and dest.is_dir():
        raise BackupError("backup destination is a directory")
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        raise BackupError(f"cannot create backup destination folder ({type(exc).__name__})") from None

    summary: dict[str, Any] = {"schema": BACKUP_SCHEMA, "created_at": time.time(), "files": {}}
    temp_zip: Path | None = None
    try:
        with tempfile.TemporaryDirectory(prefix="kai-backup-stage-") as tmp_name:
            stage = Path(tmp_name)
            files: dict[str, dict[str, Any]] = {}
            checksums: dict[str, str] = {}
            payloads: dict[str, bytes] = {}

            db_paths = sorted(p for p in source_dir.glob("*.db") if p.is_file())
            for db_path in db_paths:
                target = stage / db_path.name
                _snapshot_database(db_path, target)
                files[db_path.name] = {
                    "sha256": _sha256_file(target),
                    "size": target.stat().st_size,
                    "kind": "database",
                }
                checksums[db_path.name] = files[db_path.name]["sha256"]

            settings_path = source_dir / "settings.json"
            if settings_path.exists() and settings_path.is_file():
                raw = _sanitize_settings(settings_path.read_bytes())
            else:
                # Keep the backup self-contained even on a fresh data directory.
                from .container import DEFAULT_SETTINGS
                raw = json.dumps(DEFAULT_SETTINGS, ensure_ascii=False, indent=2).encode("utf-8")
            dest_file = stage / "settings.json"
            dest_file.write_bytes(raw)
            files["settings.json"] = {
                "sha256": _sha256_bytes(raw), "size": len(raw), "kind": "config",
            }
            checksums["settings.json"] = files["settings.json"]["sha256"]

            mcp_path = source_dir / "mcp.json"
            if mcp_path.exists() and mcp_path.is_file():
                raw = _sanitize_mcp(mcp_path.read_bytes())
            else:
                raw = json.dumps({"servers": []}, ensure_ascii=False, indent=2).encode("utf-8")
            dest_file = stage / "mcp.json"
            dest_file.write_bytes(raw)
            files["mcp.json"] = {
                "sha256": _sha256_bytes(raw), "size": len(raw), "kind": "config_sanitized",
            }
            checksums["mcp.json"] = files["mcp.json"]["sha256"]

            manifest = {
                "schema": BACKUP_SCHEMA,
                "version": 1,
                "created_at": summary["created_at"],
                "files": files,
                "checksums": checksums,
                "excluded": list(_EXCLUDED_NOTE),
                "warning": _WARNING,
            }
            manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")

            fd, tmp_name = tempfile.mkstemp(prefix=".kai-backup-", suffix=".tmp", dir=str(dest.parent))
            os.close(fd)
            temp_zip = Path(tmp_name)
            with zipfile.ZipFile(temp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(MANIFEST_NAME, manifest_bytes)
                for name in sorted(files):
                    zf.write(stage / name, arcname=name)
            # Verify our own archive before publishing it.
            inspect_backup(temp_zip)
            os.replace(temp_zip, dest)
            temp_zip = None
            summary["files"] = files
            summary["checksums"] = checksums
            summary["path"] = str(dest)
            summary["excluded"] = list(_EXCLUDED_NOTE)
            summary["warning"] = _WARNING
            return summary
    except BackupError:
        raise
    except Exception as exc:
        raise BackupError(f"backup failed ({type(exc).__name__})") from None
    finally:
        if temp_zip is not None:
            try:
                temp_zip.unlink(missing_ok=True)
            except Exception:
                pass


def _extract_and_validate(archive_path: Path, extract_dir: Path) -> tuple[dict[str, Any], dict[str, str]]:
    """Validate the archive and extract regular files into extract_dir."""
    manifest = inspect_backup(archive_path)
    files = manifest["files"]
    extracted: dict[str, Path] = {}
    try:
        with zipfile.ZipFile(archive_path, "r") as zf:
            for name, meta in files.items():
                dest = extract_dir / name
                digest = hashlib.sha256()
                total = 0
                try:
                    with zf.open(name, "r") as src, dest.open("wb") as dst:
                        while True:
                            chunk = src.read(1024 * 1024)
                            if not chunk:
                                break
                            total += len(chunk)
                            if total > int(meta["size"]) or total > MAX_ENTRY_BYTES:
                                raise BackupError("backup archive entry is larger than declared")
                            digest.update(chunk)
                            dst.write(chunk)
                except BackupError:
                    raise
                except KeyError:
                    raise BackupError("backup archive is missing a declared file") from None
                if total != int(meta["size"]):
                    raise BackupError("backup archive entry size mismatch")
                if digest.hexdigest() != meta["sha256"]:
                    raise BackupError("backup archive checksum mismatch")
                extracted[name] = dest
    except BackupError:
        raise
    except zipfile.BadZipFile:
        raise BackupError("corrupted backup archive") from None
    except Exception as exc:
        raise BackupError(f"cannot extract backup archive ({type(exc).__name__})") from None

    for name, path in extracted.items():
        if name.endswith(".db"):
            try:
                with path.open("rb") as handle:
                    header = handle.read(16)
                if header != b"SQLite format 3\x00":
                    raise BackupError(f"backup database is not SQLite: {name}")
                conn = sqlite3.connect(str(path))
                try:
                    row = conn.execute("PRAGMA integrity_check").fetchone()
                    if not row or str(row[0]).lower() != "ok":
                        raise BackupError(f"backup database failed integrity check: {name}")
                finally:
                    conn.close()
            except BackupError:
                raise
            except Exception as exc:
                raise BackupError(f"backup database is corrupted ({type(exc).__name__})") from None
        elif name in _ALLOWED_FIXED:
            try:
                parsed = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                raise BackupError(f"backup config is not valid JSON: {name}") from None
            if not isinstance(parsed, dict):
                raise BackupError(f"backup config must be a JSON object: {name}")
    return manifest, {name: str(path) for name, path in extracted.items()}


def restore_backup(data_dir: str | Path, archive_path: str | Path, *,
                   confirm: bool = False) -> dict[str, Any]:
    """Restore a verified backup archive atomically-ish with rollback on failure.

    Requires ``confirm=True`` (the CLI sets it with ``--yes``). Existing data is
    never modified before full validation succeeds; files are staged in a
    temporary folder and install failures roll back previously replaced files.
    """
    if not confirm:
        raise RestoreConfirmationRequired(
            "restore replaces databases and config files; pass --yes to confirm"
        )
    archive = Path(archive_path).expanduser()
    target_dir = Path(data_dir).expanduser()
    if target_dir.exists() and not target_dir.is_dir():
        raise BackupError("KAI data path is not a directory")

    with tempfile.TemporaryDirectory(prefix="kai-restore-verify-") as verify_name:
        verify_dir = Path(verify_name)
        manifest, extracted = _extract_and_validate(archive, verify_dir)
        files = manifest["files"]

        stage_dir: Path | None = None
        rollback_dir: Path | None = None
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            stage_dir = Path(tempfile.mkdtemp(prefix=".kai-restore-stage-", dir=str(target_dir)))
            rollback_dir = Path(tempfile.mkdtemp(prefix=".kai-restore-old-", dir=str(target_dir)))
        except Exception as exc:
            if stage_dir is not None:
                shutil.rmtree(stage_dir, ignore_errors=True)
            if rollback_dir is not None:
                shutil.rmtree(rollback_dir, ignore_errors=True)
            raise BackupError(f"cannot prepare restore folder ({type(exc).__name__})") from None

        staged: dict[str, Path] = {}
        try:
            for name in files:
                staged_path = stage_dir / name
                shutil.copy2(extracted[name], staged_path)
                staged[name] = staged_path

            installed: list[str] = []
            originals: dict[str, Path] = {}
            sidecars: dict[str, list[tuple[Path, Path]]] = {}
            try:
                for name in sorted(files, key=lambda n: (not n.endswith(".db"), n)):
                    target = target_dir / name
                    staged_path = staged[name]
                    orig = rollback_dir / name
                    if target.exists():
                        os.replace(target, orig)
                        originals[name] = orig
                    if name.endswith(".db"):
                        moved: list[tuple[Path, Path]] = []
                        for suffix in ("-wal", "-shm", "-journal"):
                            side = target.with_name(target.name + suffix)
                            if side.exists():
                                saved = rollback_dir / (name + suffix)
                                os.replace(side, saved)
                                moved.append((side, saved))
                        sidecars[name] = moved
                    os.replace(staged_path, target)
                    installed.append(name)
            except Exception as exc:
                # Roll back any files already replaced and restore sidecars.
                for name in reversed(installed):
                    target = target_dir / name
                    try:
                        if target.exists():
                            target.unlink()
                    except Exception:
                        pass
                    orig = originals.get(name)
                    if orig is not None and orig.exists():
                        try:
                            os.replace(orig, target)
                        except Exception:
                            pass
                    for side, saved in sidecars.get(name, []):
                        try:
                            if saved.exists():
                                os.replace(saved, side)
                        except Exception:
                            pass
                # For a failure exactly during move/install of current file.
                for name, orig in originals.items():
                    if name not in installed and orig.exists():
                        try:
                            os.replace(orig, target_dir / name)
                        except Exception:
                            pass
                for name, moved in sidecars.items():
                    if name not in installed:
                        for side, saved in moved:
                            try:
                                if saved.exists():
                                    os.replace(saved, side)
                            except Exception:
                                pass
                raise BackupError(f"restore failed while installing files ({type(exc).__name__}); previous data kept") from None
            finally:
                shutil.rmtree(stage_dir, ignore_errors=True)
                shutil.rmtree(rollback_dir, ignore_errors=True)

        except BackupError:
            shutil.rmtree(stage_dir, ignore_errors=True)
            shutil.rmtree(rollback_dir, ignore_errors=True)
            raise
        except Exception as exc:
            shutil.rmtree(stage_dir, ignore_errors=True)
            shutil.rmtree(rollback_dir, ignore_errors=True)
            raise BackupError(f"restore failed ({type(exc).__name__}); previous data kept") from None

    return {
        "restored": sorted(files),
        "files": sorted(files),
        "excluded": list(manifest.get("excluded") or []),
        "warning": str(manifest.get("warning") or _WARNING),
        "data_dir": str(target_dir),
    }


__all__ = [
    "BACKUP_SCHEMA", "MANIFEST_NAME", "BackupError", "RestoreConfirmationRequired",
    "create_backup", "restore_backup", "inspect_backup",
]


def preview_backup(data_dir: str | Path) -> dict[str, Any]:
    """Read-only inventory of what create_backup would include (no writes)."""
    source = Path(data_dir).expanduser()
    included: list[dict[str, Any]] = []
    warnings: list[str] = []
    total = 0
    for name, kind, sanitized in (
        ("kai.db", "database", False),
        ("plans.db", "database", False),
        ("scheduler.db", "database", False),
        ("tasks.db", "database", False),
        ("settings.json", "config", True),
        ("mcp.json", "config_sanitized", True),
    ):
        path = source / name
        exists = bool(path.exists() and path.is_file() and not path.is_symlink())
        size = int(path.stat().st_size) if exists else 0
        if exists:
            total += size
        if name == "tasks.db" and not exists:
            continue
        included.append({
            "name": name, "kind": kind, "exists": exists, "size": size,
            "sanitized": bool(sanitized),
            "will_be_created": bool(name in ("settings.json", "mcp.json") and not exists),
        })
    warnings.append(
        "Archive databases may contain sensitive conversations/memories; config secrets are excluded "
        "(Telegram tokens, provider API keys, MCP headers/env, user-profile API key)."
    )
    return {
        "schema": "kai.backup.preview.v1",
        "data_dir": str(source),
        "included": included,
        "excluded": list(_EXCLUDED_NOTE),
        "warnings": warnings,
        "total_bytes": total,
    }


__all__ = ["BACKUP_SCHEMA", "BackupError", "RestoreConfirmationRequired", "create_backup",
           "inspect_backup", "restore_backup", "preview_backup"]
