"""Local plugin registry: validated manifests, enable/disable state, never auto-exec.

Plugins live in ``<data_dir>/plugins/<id>/manifest.json``. KAI validates the
manifest strictly and only stores an enabled flag; enabling a plugin never
imports or executes its code automatically.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path
from typing import Any

PLUGIN_SCHEMA = "kai.plugin.v1"
MAX_MANIFEST_BYTES = 64 * 1024
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,40}$")
_VERSION_RE = re.compile(r"^[0-9]+(?:\.[0-9]+){1,3}(?:[-+][0-9A-Za-z.-]{1,24})?$")
ALLOWED_KEYS = {
    "schema", "id", "name", "version", "description", "author", "homepage",
    "license", "entrypoint", "permissions", "tools", "skills",
}
ALLOWED_PERMISSIONS = {
    "files.read", "files.write", "network", "terminal", "tools", "skills", "channels",
    "read", "write", "execute", "http", "env",
}


class PluginError(ValueError):
    """Safe plugin error; never includes file contents."""


class PluginNotFound(PluginError):
    pass


def _safe_relative(value: str) -> bool:
    if not value or value.startswith(("/", "\\")) or ":" in value or "\x00" in value:
        return False
    parts = re.split(r"[\\/]", value)
    return all(p not in ("", ".", "..") for p in parts)


class PluginManager:
    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir)
        self.root = self.data_dir / "plugins"
        self.state_path = self.data_dir / "plugins_state.json"

    # -- state --------------------------------------------------------------
    def _load_state(self) -> dict[str, bool]:
        try:
            if not self.state_path.is_file() or self.state_path.stat().st_size > MAX_MANIFEST_BYTES:
                return {}
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        raw = data.get("enabled") if isinstance(data, dict) else {}
        if not isinstance(raw, dict):
            return {}
        return {str(k): bool(v) for k, v in raw.items() if isinstance(k, str) and bool(v)}

    def _save_state(self, state: dict[str, bool]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "enabled": {k: True for k in sorted(state) if state[k]}}
        tmp = self.state_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except Exception:
            pass
        os.replace(tmp, self.state_path)

    # -- discovery ----------------------------------------------------------
    def _read_manifest(self, plugin_dir: Path) -> dict[str, Any]:
        errors: list[str] = []
        plugin_id = plugin_dir.name
        if plugin_dir.is_symlink() or not plugin_dir.is_dir():
            return {"id": plugin_id, "valid": False, "errors": ["plugin folder is not a safe directory"],
                    "enabled": False, "name": plugin_id, "version": "", "description": "",
                    "permissions": [], "entrypoint": None, "tools": [], "skills": [],
                    "last_error": "plugin folder is not a safe directory"}
        manifest = plugin_dir / "manifest.json"
        if not manifest.exists() and (plugin_dir / "plugin.json").is_file() and not (plugin_dir / "plugin.json").is_symlink():
            manifest = plugin_dir / "plugin.json"
        if manifest.is_symlink() or not manifest.is_file():
            errors.append("manifest.json is missing")
            return self._invalid(plugin_id, errors)
        try:
            if manifest.stat().st_size > MAX_MANIFEST_BYTES:
                return self._invalid(plugin_id, ["manifest.json is too large"])
            raw = json.loads(manifest.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return self._invalid(plugin_id, ["manifest.json is not valid JSON"])
        except OSError as exc:
            return self._invalid(plugin_id, [f"cannot read manifest ({type(exc).__name__})"])
        if not isinstance(raw, dict):
            return self._invalid(plugin_id, ["manifest must be a JSON object"])
        unknown = sorted(set(raw) - ALLOWED_KEYS)
        if unknown:
            errors.append("unknown manifest field(s): " + ", ".join(unknown[:5]))
        schema = raw.get("schema", PLUGIN_SCHEMA)
        if schema != PLUGIN_SCHEMA:
            errors.append("unsupported manifest schema")
        mid = raw.get("id")
        if not isinstance(mid, str) or not _ID_RE.match(mid):
            errors.append("invalid plugin id")
        elif mid != plugin_id:
            errors.append("manifest id does not match folder name")
        name = raw.get("name")
        if not isinstance(name, str) or not (1 <= len(name.strip()) <= 80):
            errors.append("name is required (1..80 characters)")
            name = plugin_id
        else:
            name = name.strip()
        version = raw.get("version")
        if not isinstance(version, str) or not _VERSION_RE.match(version.strip()):
            errors.append("version must look like 1.0.0")
            version = str(version or "")
        else:
            version = version.strip()
        description = raw.get("description", "")
        if not isinstance(description, str) or len(description) > 500:
            errors.append("description must be a string up to 500 characters")
            description = ""
        for field in ("author", "homepage", "license"):
            if field in raw and (not isinstance(raw[field], str) or len(raw[field]) > 200):
                errors.append(f"{field} must be a string up to 200 characters")
        permissions = raw.get("permissions", [])
        if not isinstance(permissions, list) or any(not isinstance(p, str) for p in permissions):
            errors.append("permissions must be a list of strings")
            permissions = []
        else:
            perms = []
            for p in permissions:
                if p not in ALLOWED_PERMISSIONS:
                    errors.append(f"unsupported permission: {p[:40]}")
                elif p not in perms:
                    perms.append(p)
            permissions = perms
        entrypoint = raw.get("entrypoint")
        if entrypoint is not None:
            if not isinstance(entrypoint, str) or not _safe_relative(entrypoint):
                errors.append("entrypoint must be a safe relative path inside the plugin folder")
                entrypoint = None
            else:
                target = plugin_dir / entrypoint
                try:
                    resolved = target.resolve()
                    resolved.relative_to(plugin_dir.resolve())
                    if target.is_symlink():
                        errors.append("entrypoint must not be a symlink")
                        entrypoint = None
                    elif target.exists() and not target.is_file():
                        errors.append("entrypoint must be a file inside the plugin folder")
                        entrypoint = None
                except Exception:
                    errors.append("entrypoint escapes the plugin folder")
                    entrypoint = None
        for field in ("tools", "skills"):
            val = raw.get(field, [])
            if not isinstance(val, list) or any(not isinstance(x, str) or len(x) > 80 for x in val):
                errors.append(f"{field} must be a list of short strings")
        plugin = {
            "id": plugin_id,
            "name": name,
            "version": version,
            "description": description,
            "author": str(raw.get("author") or ""),
            "homepage": str(raw.get("homepage") or ""),
            "license": str(raw.get("license") or ""),
            "entrypoint": entrypoint,
            "permissions": permissions,
            "tools": list(raw.get("tools") or []) if isinstance(raw.get("tools"), list) else [],
            "skills": list(raw.get("skills") or []) if isinstance(raw.get("skills"), list) else [],
            "valid": not errors,
            "errors": errors,
        }
        plugin["enabled"] = bool(errors == [] and self._load_state().get(plugin_id, False))
        plugin["last_error"] = "; ".join(errors) if errors else None
        return plugin

    def _invalid(self, plugin_id: str, errors: list[str]) -> dict[str, Any]:
        return {
            "id": plugin_id, "name": plugin_id, "version": "", "description": "",
            "author": "", "homepage": "", "license": "", "entrypoint": None,
            "permissions": [], "tools": [], "skills": [],
            "valid": False, "errors": list(errors), "enabled": False,
            "last_error": "; ".join(errors) if errors else None,
        }

    def list_plugins(self) -> list[dict[str, Any]]:
        state = self._load_state()
        items: list[dict[str, Any]] = []
        if self.root.is_dir() and not self.root.is_symlink():
            try:
                children = sorted(self.root.iterdir(), key=lambda p: p.name)
            except OSError:
                children = []
            for child in children:
                if child.name.startswith(".") or child.name == "__pycache__":
                    continue
                if not _ID_RE.match(child.name):
                    continue
                try:
                    info = self._read_manifest(child)
                except Exception:
                    info = self._invalid(child.name, ["plugin manifest could not be read safely"])
                if info.get("valid"):
                    info["enabled"] = bool(state.get(child.name, False))
                items.append(info)
        return items

    def get_plugin(self, plugin_id: str) -> dict[str, Any] | None:
        if not isinstance(plugin_id, str) or not _ID_RE.match(plugin_id):
            return None
        for item in self.list_plugins():
            if item.get("id") == plugin_id:
                return item
        return None

    def set_enabled(self, plugin_id: str, enabled: bool) -> dict[str, Any]:
        info = self.get_plugin(plugin_id)
        if info is None:
            raise PluginNotFound("plugin not found")
        if not info.get("valid"):
            raise PluginError("plugin manifest is invalid: " + "; ".join(info.get("errors") or ["invalid"]))
        state = self._load_state()
        if enabled:
            state[plugin_id] = True
        else:
            state.pop(plugin_id, None)
        self._save_state(state)
        info["enabled"] = bool(enabled)
        return info


MAX_INSTALL_FILES = 200
MAX_INSTALL_FILE_BYTES = 5 * 1024 * 1024
MAX_INSTALL_TOTAL_BYTES = 20 * 1024 * 1024


def _copy_safe_tree(src: Path, dest: Path, *, max_files: int = MAX_INSTALL_FILES,
                    max_file: int = MAX_INSTALL_FILE_BYTES, max_total: int = MAX_INSTALL_TOTAL_BYTES) -> int:
    """Copy a local folder rejecting symlinks and enforcing size/count limits."""
    if src.is_symlink() or not src.is_dir():
        raise PluginError("plugin source must be a regular folder")
    files = 0
    total = 0
    dest.mkdir(parents=True, exist_ok=True)
    for dirpath, dirnames, filenames in os.walk(src, topdown=True, followlinks=False):
        current = Path(dirpath)
        for d in list(dirnames):
            p = current / d
            if p.is_symlink():
                raise PluginError("plugin source contains a symlink")
            rel = p.relative_to(src)
            (dest / rel).mkdir(parents=True, exist_ok=True)
        for fname in filenames:
            path = current / fname
            if path.is_symlink() or not path.is_file():
                raise PluginError("plugin source contains a non-regular file or symlink")
            files += 1
            if files > max_files:
                raise PluginError("plugin source has too many files")
            size = path.stat().st_size
            if size > max_file:
                raise PluginError("plugin file is too large")
            total += size
            if total > max_total:
                raise PluginError("plugin source is too large")
            rel = path.relative_to(src)
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    return files


def _extract_safe_zip(zip_path: Path, dest: Path, *, max_files: int = MAX_INSTALL_FILES,
                      max_file: int = MAX_INSTALL_FILE_BYTES, max_total: int = MAX_INSTALL_TOTAL_BYTES) -> int:
    if zip_path.is_symlink() or not zip_path.is_file():
        raise PluginError("plugin archive must be a regular file")
    if zip_path.suffix.lower() != ".zip":
        raise PluginError("only .zip archives or folders are supported")
    if zip_path.stat().st_size > MAX_INSTALL_TOTAL_BYTES:
        raise PluginError("plugin archive is too large")
    try:
        zf = zipfile.ZipFile(zip_path, "r")
    except Exception:
        raise PluginError("invalid plugin archive") from None
    files = 0
    total = 0
    dest.mkdir(parents=True, exist_ok=True)
    with zf:
        infos = zf.infolist()
        if len(infos) > max_files * 2:
            raise PluginError("plugin archive has too many entries")
        for info in infos:
            raw_name = str(info.filename or "").replace("\\", "/")
            if not raw_name or raw_name.startswith("/") or raw_name.startswith("~"):
                raise PluginError("plugin archive contains an unsafe path")
            parts = [p for p in raw_name.split("/") if p not in ("", ".")]
            if any(p == ".." for p in parts) or any(":" in p for p in parts) or "\x00" in raw_name:
                raise PluginError("plugin archive contains path traversal")
            mode = (info.external_attr >> 16) & 0o177777
            if stat.S_ISLNK(mode):
                raise PluginError("plugin archive contains a symlink")
            if info.is_dir() or raw_name.endswith("/"):
                (dest.joinpath(*parts)).mkdir(parents=True, exist_ok=True)
                continue
            files += 1
            if files > max_files:
                raise PluginError("plugin archive has too many files")
            if info.file_size > max_file:
                raise PluginError("plugin file is too large")
            total += info.file_size
            if total > max_total:
                raise PluginError("plugin archive is too large")
            target = dest.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                with zf.open(info, "r") as src_f, open(target, "wb") as out_f:
                    while True:
                        chunk = src_f.read(65536)
                        if not chunk:
                            break
                        out_f.write(chunk)
            except PluginError:
                raise
            except Exception:
                raise PluginError("could not extract plugin archive safely") from None
    return files


def _find_manifest_root(extracted: Path) -> Path:
    if (extracted / "manifest.json").is_file() or (extracted / "plugin.json").is_file():
        return extracted
    children = [c for c in extracted.iterdir() if not c.name.startswith(".") and c.is_dir() and not c.is_symlink()]
    if len(children) == 1 and ((children[0] / "manifest.json").is_file() or (children[0] / "plugin.json").is_file()):
        return children[0]
    raise PluginError("plugin archive has no manifest.json at its root")


def _install_plugin(self: PluginManager, source: str | Path, *, overwrite: bool = False) -> dict[str, Any]:
    src = Path(str(source or "")).expanduser()
    if not src.exists():
        raise PluginNotFound("plugin source not found")
    self.root.mkdir(parents=True, exist_ok=True)
    if self.root.is_symlink():
        raise PluginError("plugins directory is not safe")
    tmp_parent = self.root.parent
    stage = Path(tempfile.mkdtemp(prefix=".kai-plugin-install-", dir=str(tmp_parent)))
    backup: Path | None = None
    try:
        raw_dir = stage / "extracted"
        raw_dir.mkdir()
        if src.is_dir():
            _copy_safe_tree(src, raw_dir)
        elif src.suffix.lower() == ".zip":
            _extract_safe_zip(src, raw_dir)
        else:
            raise PluginError("plugin source must be a folder or .zip archive")
        plugin_root = _find_manifest_root(raw_dir)
        # Read raw manifest id for directory placement before full validation.
        manifest = plugin_root / "manifest.json"
        if not manifest.is_file() and not manifest.is_symlink():
            manifest = plugin_root / "plugin.json"
        if manifest.is_symlink() or not manifest.is_file():
            raise PluginError("plugin manifest is missing")
        if manifest.stat().st_size > MAX_MANIFEST_BYTES:
            raise PluginError("plugin manifest is too large")
        try:
            raw = json.loads(manifest.read_text(encoding="utf-8"))
        except Exception:
            raise PluginError("plugin manifest is not valid JSON") from None
        plugin_id = raw.get("id") if isinstance(raw, dict) else None
        if not isinstance(plugin_id, str) or not _ID_RE.match(plugin_id.strip()):
            raise PluginError("invalid plugin id")
        plugin_id = plugin_id.strip()
        placed = stage / plugin_id
        if plugin_root.resolve() == raw_dir.resolve():
            # Move contents without the wrapper directory.
            placed.mkdir()
            for child in list(raw_dir.iterdir()):
                os.replace(child, placed / child.name)
        else:
            os.replace(plugin_root, placed)
        info = self._read_manifest(placed)
        if not info.get("valid"):
            raise PluginError("plugin manifest is invalid: " + "; ".join(info.get("errors") or ["invalid"]))
        target = self.root / plugin_id
        if target.exists() or target.is_symlink():
            if not overwrite:
                raise PluginError("plugin is already installed (use overwrite=true)")
            backup = self.root.parent / f".kai-plugin-backup-{plugin_id}-{os.getpid()}"
            if backup.exists():
                shutil.rmtree(backup, ignore_errors=True)
            os.replace(target, backup)
        try:
            os.replace(placed, target)
        except Exception:
            if backup is not None and backup.exists() and not target.exists():
                with suppress(Exception):
                    os.replace(backup, target)
            raise PluginError("could not install plugin atomically") from None
        if backup is not None:
            shutil.rmtree(backup, ignore_errors=True)
        state = self._load_state()
        if not overwrite:
            state.pop(plugin_id, None)
            self._save_state(state)
        info = self._read_manifest(target)
        info["enabled"] = bool(info.get("valid") and self._load_state().get(plugin_id, False))
        info["installed"] = True
        return info
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        if backup is not None and backup.exists():
            # If target was installed, remove stale backup; if target missing restore.
            target = self.root / (raw.get("id") if isinstance(locals().get("raw"), dict) else "")
            if target.exists():
                shutil.rmtree(backup, ignore_errors=True)


def _uninstall_plugin(self: PluginManager, plugin_id: str) -> bool:
    if not isinstance(plugin_id, str) or not _ID_RE.match(plugin_id):
        raise PluginNotFound("plugin not found")
    target = self.root / plugin_id
    if target.is_symlink():
        raise PluginError("plugin folder is not safe to remove")
    if not target.exists():
        raise PluginNotFound("plugin not found")
    if not target.is_dir():
        raise PluginError("plugin folder is not a directory")
    try:
        target.resolve().relative_to(self.root.resolve())
    except Exception:
        raise PluginError("plugin folder escapes plugins directory")
    shutil.rmtree(target)
    state = self._load_state()
    if plugin_id in state:
        state.pop(plugin_id, None)
        self._save_state(state)
    return True


from contextlib import suppress  # noqa: E402
PluginManager.install = _install_plugin  # type: ignore[attr-defined]
PluginManager.uninstall = _uninstall_plugin  # type: ignore[attr-defined]
