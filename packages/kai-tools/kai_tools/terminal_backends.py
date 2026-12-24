"""Terminal backend abstraction: local (default), Docker, SSH and command adapters.

All non-local backends spawn argv lists without a host shell; Docker/SSH options
are validated to reject option-injection and unsafe isolation settings.
"""
from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import Any

from kai_core.types import ToolResult

from .builtin.terminal import run_process

ALLOWED_BACKENDS = ("local", "docker", "ssh", "modal", "daytona", "vercel", "sandbox", "singularity", "plugin")
_IMAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:@-]{0,199}$")
_HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.:-]{0,253}$")
_USER_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_MEM_RE = re.compile(r"^[0-9]{1,6}[bkmgBKMG]?$")
_CPUS_RE = re.compile(r"^[0-9]{1,2}(\.[0-9]{1,2})?$")


def _safe_substitute(template: list[str], values: dict[str, str]) -> list[str]:
    return [str(part).format(**values) for part in template]


async def run_terminal_backend(command: str, cwd: Path, timeout: float, *,
                               settings: dict[str, Any], workspace: Path,
                               cancel_event: Any = None) -> ToolResult:
    cfg_all = settings.get("terminal_backends") if isinstance(settings.get("terminal_backends"), dict) else {}
    backend = str(settings.get("terminal_backend") or "local").strip().lower()
    if backend not in ALLOWED_BACKENDS:
        return ToolResult(ok=False, error=f"unsupported terminal backend '{backend}'")
    if backend == "local":
        return await run_process(command, cwd=str(cwd), timeout=timeout, shell=True, cancel_event=cancel_event)
    rel_cwd = ""
    try:
        rel_cwd = str(cwd.resolve().relative_to(workspace.resolve())).replace("\\", "/")
    except Exception:
        rel_cwd = ""
    try:
        if backend == "docker":
            cfg = cfg_all.get("docker") if isinstance(cfg_all.get("docker"), dict) else {}
            image = str(cfg.get("image") or "python:3.12-slim").strip()
            if not _IMAGE_RE.match(image) or image.startswith("-"):
                return ToolResult(ok=False, error="invalid docker image")
            network = str(cfg.get("network") or "none").strip().lower()
            if network not in ("none", "bridge"):
                return ToolResult(ok=False, error="docker network must be 'none' or 'bridge' (host/container networking is rejected)")
            memory = str(cfg.get("memory") or "512m").strip().lower()
            if not _MEM_RE.match(memory):
                return ToolResult(ok=False, error="invalid docker memory limit")
            cpus = str(cfg.get("cpus") or "1.0").strip()
            if not _CPUS_RE.match(cpus):
                return ToolResult(ok=False, error="invalid docker cpus limit")
            pids = cfg.get("pids_limit")
            if pids is not None and (isinstance(pids, bool) or not isinstance(pids, int) or not (16 <= pids <= 4096)):
                return ToolResult(ok=False, error="invalid docker pids_limit")
            binary = str(cfg.get("binary") or "docker").strip() or "docker"
            workdir = "/workspace" + (f"/{rel_cwd}" if rel_cwd and rel_cwd != "." else "")
            argv = [binary, "run", "--rm", "--network", network, "--memory", memory,
                    "--cpus", cpus, "--read-only" if bool(cfg.get("read_only", False)) else "--init"]
            if pids is not None:
                argv += ["--pids-limit", str(pids)]
            argv += ["-v", f"{workspace.resolve()}:/workspace:rw", "-w", workdir, image,
                     "sh", "-lc", command]
            try:
                return await run_process(argv, cwd=str(workspace), timeout=timeout, shell=False,
                                         cancel_event=cancel_event)
            except FileNotFoundError:
                return ToolResult(ok=False, error="docker CLI not found")
        if backend == "ssh":
            cfg = cfg_all.get("ssh") if isinstance(cfg_all.get("ssh"), dict) else {}
            host = str(cfg.get("host") or "").strip()
            if not host or not _HOST_RE.match(host):
                return ToolResult(ok=False, error="ssh backend is not configured (invalid or missing host)")
            user = str(cfg.get("user") or "").strip()
            if user and not _USER_RE.match(user):
                return ToolResult(ok=False, error="invalid ssh user")
            try:
                port = int(cfg.get("port") or 22)
            except (TypeError, ValueError):
                return ToolResult(ok=False, error="invalid ssh port")
            if not (1 <= port <= 65535):
                return ToolResult(ok=False, error="invalid ssh port")
            binary = str(cfg.get("binary") or "ssh").strip() or "ssh"
            target = f"{user}@{host}" if user else host
            remote_dir = str(cfg.get("remote_dir") or "").strip()
            if any(ord(c) < 32 for c in remote_dir) or len(remote_dir) > 400:
                return ToolResult(ok=False, error="invalid ssh remote_dir")
            remote_cwd = remote_dir or ("/workspace" + (f"/{rel_cwd}" if rel_cwd and rel_cwd != "." else ""))
            if rel_cwd and remote_dir:
                remote_cwd = remote_dir.rstrip("/") + "/" + rel_cwd
            remote_cmd = f"cd {shlex.quote(remote_cwd)} && {command}"
            argv = [binary, "-o", "BatchMode=yes"]
            strict = str(cfg.get("strict_host_key") if cfg.get("strict_host_key") is not None else "yes").lower()
            if strict in ("no", "false", "0"):
                return ToolResult(ok=False, error="ssh StrictHostKeyChecking=no is rejected")
            argv += ["-o", "StrictHostKeyChecking=yes"]
            known = str(cfg.get("known_hosts") or "").strip()
            if known:
                if any(ord(c) < 32 for c in known) or len(known) > 400:
                    return ToolResult(ok=False, error="invalid ssh known_hosts path")
                argv += ["-o", f"UserKnownHostsFile={known}"]
            key = str(cfg.get("key_path") or "").strip()
            if key:
                if any(ord(c) < 32 for c in key) or len(key) > 400 or not Path(key).expanduser().is_file():
                    return ToolResult(ok=False, error="ssh key_path is not a readable file")
                argv += ["-i", str(Path(key).expanduser()), "-o", "IdentitiesOnly=yes"]
            argv += ["-p", str(port), target, remote_cmd]
            try:
                return await run_process(argv, cwd=str(workspace), timeout=timeout, shell=False,
                                         cancel_event=cancel_event)
            except FileNotFoundError:
                return ToolResult(ok=False, error="ssh client not found")
        # command adapters (Modal/Daytona/Vercel/Sandbox/Singularity/plugin)
        commands = cfg_all.get("commands") if isinstance(cfg_all.get("commands"), dict) else {}
        template = commands.get(backend)
        if isinstance(template, str):
            if any(ord(c) < 32 for c in template) or not template.strip():
                return ToolResult(ok=False, error=f"terminal backend '{backend}' has an invalid command template")
            try:
                template = shlex.split(template)
            except ValueError:
                return ToolResult(ok=False, error=f"terminal backend '{backend}' has an invalid command template")
        if not template or not isinstance(template, list) or any(not isinstance(x, str) or not x for x in template):
            return ToolResult(ok=False, error=f"terminal backend '{backend}' is not configured (missing commands.{backend})")
        argv = _safe_substitute(template, {"command": command, "cwd": str(cwd), "workspace": str(workspace)})
        if not argv or not argv[0] or argv[0].startswith("-"):
            return ToolResult(ok=False, error=f"terminal backend '{backend}' has an invalid executable")
        try:
            return await run_process(argv, cwd=str(workspace), timeout=timeout, shell=False,
                                     cancel_event=cancel_event)
        except FileNotFoundError:
            return ToolResult(ok=False, error=f"terminal backend '{backend}' executable not found")
        except ValueError:
            return ToolResult(ok=False, error=f"terminal backend '{backend}' command template is invalid")
    except Exception as exc:
        return ToolResult(ok=False, error=f"terminal backend failed ({type(exc).__name__})")
