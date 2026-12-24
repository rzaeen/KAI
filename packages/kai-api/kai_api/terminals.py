"""Terminal session manager: local PTY/pipes + SSH (no shell), bounded and cleaned up."""

from __future__ import annotations

import asyncio
import os
import re
import shlex
import signal
import sys
import time
import uuid
from collections import deque
from contextlib import suppress
from pathlib import Path
from typing import Any, AsyncIterator

from kai_tools.builtin.terminal import scrubbed_env

MAX_SESSIONS = 8
MAX_OUTPUT_BYTES = 200_000
MAX_INPUT_CHARS = 4096
MIN_COLS, MAX_COLS = 20, 240
MIN_ROWS, MAX_ROWS = 5, 100
MAX_LIFETIME = 3600.0
IDLE_TIMEOUT = 1800.0
DEFAULT_ALLOWED_COMMANDS = ("bash", "sh", "zsh", "fish", "pwsh", "powershell", "powershell.exe",
                            "cmd", "cmd.exe", "python", "python3", "node")
_COMMAND_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SSH_FOLDER_RE = re.compile(r"^[^\x00-\x1f;|&$<>`(){}]{1,500}$")


class TerminalError(ValueError):
    pass


class TerminalNotFound(LookupError):
    pass


def parse_ssh_hosts(config_path: str | Path | None = None) -> list[dict[str, Any]]:
    path = Path(config_path).expanduser() if config_path else (Path.home() / ".ssh" / "config")
    hosts: list[dict[str, Any]] = []
    seen: set[str] = set()
    try:
        if not path.is_file() or path.is_symlink():
            return hosts
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return hosts
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2 or parts[0].lower() != "host":
            continue
        for alias in parts[1].split():
            if not alias or alias.startswith(("!", "*", "?")) or alias in seen:
                continue
            if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$", alias):
                continue
            seen.add(alias)
            hosts.append({"alias": alias})
    return hosts


class TerminalSession:
    def __init__(self, manager: "TerminalManager", *, device: str, kind: str, folder: str,
                 argv: list[str], title: str, cols: int = 100, rows: int = 30,
                 mode: str = "pipes") -> None:
        self.manager = manager
        self.id = uuid.uuid4().hex[:12]
        self.device = device
        self.kind = kind
        self.folder = folder
        self.argv = list(argv)
        self.title = title[:160] or "Terminal"
        self.cols = cols
        self.rows = rows
        self.mode = mode
        self.created_at = time.time()
        self.last_activity_at = self.created_at
        self.state = "running"
        self.exit_code: int | None = None
        self.proc: asyncio.subprocess.Process | None = None
        self._master_fd: int | None = None
        self._reader: asyncio.Task[Any] | None = None
        self._output = bytearray()
        self._subscribers: set[asyncio.Queue[str]] = set()
        self._closed = False
        self._write_lock = asyncio.Lock()

    @property
    def output(self) -> str:
        return bytes(self._output[-MAX_OUTPUT_BYTES:]).decode("utf-8", "replace")

    def status(self, *, detail: bool = False) -> dict[str, Any]:
        data = {
            "id": self.id, "device": self.device, "kind": self.kind, "folder": self.folder,
            "title": self.title, "state": self.state, "mode": self.mode, "command": self.argv[0] if self.argv else "",
            "created_at": self.created_at, "last_activity_at": self.last_activity_at,
            "cols": self.cols, "rows": self.rows,
        }
        if self.exit_code is not None:
            data["exit_code"] = self.exit_code
        if detail:
            data["output"] = self.output
        return data

    def _append(self, chunk: bytes) -> None:
        if not chunk:
            return
        self.last_activity_at = time.time()
        self._output.extend(chunk)
        if len(self._output) > MAX_OUTPUT_BYTES:
            del self._output[:-MAX_OUTPUT_BYTES]
        text = chunk.decode("utf-8", "replace")
        for q in list(self._subscribers):
            try:
                q.put_nowait(text)
            except asyncio.QueueFull:
                with suppress(Exception):
                    q.get_nowait()
                    q.put_nowait(text)

    async def start(self) -> None:
        self.proc = await self.manager._spawn(self)
        self._reader = asyncio.create_task(self._read_loop())

    async def _read_loop(self) -> None:
        try:
            if self._master_fd is not None:
                loop = asyncio.get_running_loop()
                read_fd = self._master_fd
                while True:
                    done = asyncio.Event()
                    data_box: list[bytes] = []

                    def _readable() -> None:
                        try:
                            data = os.read(read_fd, 4096)
                        except Exception:
                            data = b""
                        data_box.append(data)
                        done.set()

                    try:
                        loop.add_reader(read_fd, _readable)
                    except Exception:
                        break
                    try:
                        await done.wait()
                    finally:
                        with suppress(Exception):
                            loop.remove_reader(read_fd)
                    data = data_box[0] if data_box else b""
                    if not data:
                        break
                    self._append(data)
            elif self.proc is not None and self.proc.stdout is not None:
                while True:
                    chunk = await self.proc.stdout.read(4096)
                    if not chunk:
                        break
                    self._append(chunk)
        except asyncio.CancelledError:
            raise
        except Exception:
            pass
        finally:
            if self.state == "running":
                self.state = "exited"
            if self.proc is not None:
                try:
                    self.exit_code = self.proc.returncode if self.proc.returncode is not None else await self.proc.wait()
                except Exception:
                    self.exit_code = None
            self.last_activity_at = time.time()

    async def send(self, data: str) -> None:
        if self.state != "running" or self.proc is None:
            raise TerminalError("terminal session is not running")
        if not isinstance(data, str) or not data:
            raise TerminalError("input is required")
        if len(data) > MAX_INPUT_CHARS:
            raise TerminalError(f"input is too long (max {MAX_INPUT_CHARS} characters)")
        if "\x00" in data:
            raise TerminalError("input contains NUL")
        self.last_activity_at = time.time()
        async with self._write_lock:
            try:
                if self._master_fd is not None:
                    os.write(self._master_fd, data.encode("utf-8"))
                elif self.proc.stdin is not None:
                    self.proc.stdin.write(data.encode("utf-8"))
                    await self.proc.stdin.drain()
            except Exception:
                raise TerminalError("terminal write failed") from None

    def resize(self, cols: int, rows: int) -> None:
        if isinstance(cols, bool) or not isinstance(cols, int) or not (MIN_COLS <= cols <= MAX_COLS):
            raise TerminalError(f"cols must be between {MIN_COLS} and {MAX_COLS}")
        if isinstance(rows, bool) or not isinstance(rows, int) or not (MIN_ROWS <= rows <= MAX_ROWS):
            raise TerminalError(f"rows must be between {MIN_ROWS} and {MAX_ROWS}")
        old_cols, old_rows = self.cols, self.rows
        self.cols, self.rows = cols, rows
        if self._master_fd is not None and sys.platform != "win32":
            try:
                import fcntl, struct, termios
                fcntl.ioctl(self._master_fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
            except Exception:
                self.cols, self.rows = old_cols, old_rows
                raise TerminalError("terminal resize is not supported by this session") from None

    def subscribe(self) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=200)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[str]) -> None:
        self._subscribers.discard(q)

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.state = "closed"
        reader = self._reader
        self._reader = None
        if reader is not None and reader is not asyncio.current_task():
            reader.cancel()
        proc = self.proc
        if proc is not None and proc.returncode is None:
            with suppress(Exception):
                proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=1.5)
            except Exception:
                with suppress(Exception):
                    proc.kill()
                with suppress(Exception):
                    await asyncio.wait_for(proc.wait(), timeout=1.5)
        if reader is not None and reader is not asyncio.current_task():
            with suppress(asyncio.CancelledError, Exception):
                await asyncio.wait_for(reader, timeout=1.0)
        if self._master_fd is not None:
            with suppress(Exception):
                os.close(self._master_fd)
            self._master_fd = None
        self._subscribers.clear()


class TerminalManager:
    def __init__(self, container: Any) -> None:
        self.container = container
        self.sessions: dict[str, TerminalSession] = {}
        self._lock: asyncio.Lock | None = None
        self._lock_loop: asyncio.AbstractEventLoop | None = None
        self.max_sessions = MAX_SESSIONS

    def _get_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._lock is None or self._lock_loop is not loop:
            self._lock = asyncio.Lock()
            self._lock_loop = loop
        return self._lock

    @property
    def workspace(self) -> Path:
        return Path(str(getattr(self.container, "workspace", "."))).resolve()

    def _allowed_roots(self) -> list[Path]:
        roots = [self.workspace]
        settings = getattr(self.container, "settings", {}) or {}
        for item in settings.get("allowed_roots") or []:
            try:
                p = Path(str(item)).expanduser().resolve()
                if p.is_dir():
                    roots.append(p)
            except Exception:
                continue
        return roots

    def _allowed_commands(self) -> set[str]:
        settings = getattr(self.container, "settings", {}) or {}
        extra = settings.get("terminal_allowed_commands")
        names = set(DEFAULT_ALLOWED_COMMANDS)
        if isinstance(extra, list):
            for item in extra:
                if isinstance(item, str) and _COMMAND_RE.match(item.strip()):
                    names.add(item.strip())
        return names

    def _ssh_hosts(self) -> list[str]:
        return [h["alias"] for h in parse_ssh_hosts()]

    def _prune(self, now: float | None = None) -> None:
        ts = float(now if now is not None else time.time())
        expired: list[str] = []
        for sid, s in list(self.sessions.items()):
            if s._closed:
                expired.append(sid)
            elif ts - s.created_at > MAX_LIFETIME or (s.state == "running" and ts - s.last_activity_at > IDLE_TIMEOUT):
                expired.append(sid)
        for sid in expired:
            s = self.sessions.pop(sid, None)
            if s is not None:
                with suppress(Exception):
                    asyncio.ensure_future(s.close())

    def _validate_command(self, command: str | None) -> str | None:
        if command is None or not str(command).strip():
            return None
        text = str(command).strip()
        if not _COMMAND_RE.match(text) or "/" in text or "\\" in text:
            raise TerminalError("command must be a simple allowed program name")
        base = text.lower()
        if base not in self._allowed_commands():
            raise TerminalError("command is not in the terminal allowlist")
        return text

    def _validate_local_folder(self, folder: str | None) -> Path:
        if folder is None or not str(folder).strip():
            return self.workspace
        raw = Path(str(folder)).expanduser()
        target = raw if raw.is_absolute() else (self.workspace / raw)
        try:
            resolved = target.resolve(strict=True)
        except Exception:
            raise TerminalError("folder does not exist") from None
        if not resolved.is_dir():
            raise TerminalError("folder is not a directory")
        roots = self._allowed_roots()
        if not any(resolved == r or r in resolved.parents for r in roots):
            raise TerminalError("folder is outside the allowed workspace roots")
        return resolved

    def _validate_ssh_folder(self, folder: str | None) -> str:
        text = "~" if folder is None or not str(folder).strip() else str(folder).strip()
        if len(text) > 500 or not _SSH_FOLDER_RE.match(text) or "\n" in text or "\r" in text:
            raise TerminalError("invalid or unsafe remote folder")
        return text

    def _device(self, device: str) -> tuple[str, str | None]:
        text = str(device or "").strip()
        if text in ("", "local"):
            return "local", None
        if text.startswith("ssh:"):
            alias = text[4:].strip()
            if alias in self._ssh_hosts():
                return "ssh", alias
            raise TerminalError("unknown or unconfigured SSH host")
        raise TerminalError("unknown terminal device")

    async def _spawn(self, session: TerminalSession) -> asyncio.subprocess.Process:
        env = scrubbed_env()
        if session.kind == "local":
            argv = session.argv
            if sys.platform != "win32":
                try:
                    import pty
                    master, slave = pty.openpty()
                    try:
                        import fcntl, struct, termios
                        fcntl.ioctl(slave, termios.TIOCSWINSZ,
                                    struct.pack("HHHH", session.rows, session.cols, 0, 0))
                    except Exception:
                        pass
                    try:
                        proc = await asyncio.create_subprocess_exec(
                            *argv, cwd=session.folder, env=env, stdin=slave, stdout=slave, stderr=slave,
                            start_new_session=True,
                        )
                    finally:
                        with suppress(Exception):
                            os.close(slave)
                    os.set_blocking(master, False)
                    session._master_fd = master
                    session.mode = "pty"
                    return proc
                except Exception:
                    session.mode = "pipes"
            proc = await asyncio.create_subprocess_exec(
                *argv, cwd=session.folder, env=env, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                creationflags=0x08000000 if sys.platform == "win32" else 0,
            )
            session.mode = "pipes"
            return proc
        # SSH: argv list, no local shell, host key verification enforced.
        alias = session.argv[-1]
        ssh_bin = session.argv[1] if len(session.argv) > 3 else "ssh"
        remote_prog = session.argv[0] if (len(session.argv) > 3 and session.argv[2] == "--command") else "${SHELL:-sh}"
        remote_cmd = f"cd -- {shlex.quote(session.folder)} && exec {shlex.quote(remote_prog)}"
        argv = [ssh_bin, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", alias, remote_cmd]
        proc = await asyncio.create_subprocess_exec(
            *argv, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            creationflags=0x08000000 if sys.platform == "win32" else 0,
        )
        session.mode = "pipes"
        return proc

    def tree(self) -> dict[str, Any]:
        self._prune()
        local_folders: dict[str, list[dict[str, Any]]] = {str(self.workspace): []}
        ssh_folders: dict[str, dict[str, list[dict[str, Any]]]] = {
            alias: {"~": []} for alias in self._ssh_hosts()
        }
        for s in self.sessions.values():
            if s._closed:
                continue
            node = {"id": s.id, "title": s.title, "state": s.state, "created_at": s.created_at}
            if s.kind == "local":
                local_folders.setdefault(s.folder, []).append(node)
            else:
                alias = s.device[4:] if s.device.startswith("ssh:") else s.device
                ssh_folders.setdefault(alias, {"~": []}).setdefault(s.folder, []).append(node)
        devices: list[dict[str, Any]] = [{
            "id": "local", "name": "هذا الجهاز · This device", "kind": "local",
            "folders": [{"path": path, "sessions": items} for path, items in sorted(local_folders.items())],
        }]
        for alias in self._ssh_hosts():
            folders = ssh_folders.get(alias, {"~": []})
            devices.append({
                "id": f"ssh:{alias}", "name": alias, "kind": "ssh",
                "folders": [{"path": path, "sessions": items} for path, items in sorted(folders.items())],
            })
        return {"devices": devices}

    async def create(self, *, device: str = "local", folder: str | None = None,
                     command: str | None = None, cols: int = 100, rows: int = 30,
                     title: str | None = None) -> dict[str, Any]:
        async with self._get_lock():
            self._prune()
            active = [s for s in self.sessions.values() if not s._closed and s.state == "running"]
            if len(active) >= self.max_sessions:
                raise TerminalError(f"too many active terminal sessions (max {self.max_sessions})")
            kind, alias = self._device(device)
            simple_cmd = self._validate_command(command)
            if isinstance(cols, bool) or not isinstance(cols, int) or not (MIN_COLS <= cols <= MAX_COLS):
                raise TerminalError(f"cols must be between {MIN_COLS} and {MAX_COLS}")
            if isinstance(rows, bool) or not isinstance(rows, int) or not (MIN_ROWS <= rows <= MAX_ROWS):
                raise TerminalError(f"rows must be between {MIN_ROWS} and {MAX_ROWS}")
            if kind == "local":
                folder_path = self._validate_local_folder(folder)
                if simple_cmd:
                    argv = [simple_cmd, "-i"] if simple_cmd.lower() in ("python", "python3") else [simple_cmd]
                    cmd_title = f"{simple_cmd} — {folder_path.name}"
                else:
                    if sys.platform == "win32":
                        argv = [os.environ.get("COMSPEC") or "cmd.exe"]
                    else:
                        shell = os.environ.get("SHELL") or "/bin/sh"
                        argv = [shell if Path(shell).exists() else "/bin/sh"]
                    cmd_title = f"shell — {folder_path.name}"
                sess = TerminalSession(self, device="local", kind="local", folder=str(folder_path),
                                       argv=argv, title=title or cmd_title, cols=cols, rows=rows)
            else:
                remote_folder = self._validate_ssh_folder(folder)
                if simple_cmd:
                    argv = [simple_cmd, "ssh", "--command", alias]
                    cmd_title = f"{simple_cmd}@ {alias}"
                else:
                    argv = ["sh", "ssh", "--shell", alias]
                    cmd_title = f"ssh {alias}"
                sess = TerminalSession(self, device=f"ssh:{alias}", kind="ssh", folder=remote_folder,
                                       argv=argv, title=title or cmd_title, cols=cols, rows=rows)
            self.sessions[sess.id] = sess
            try:
                await sess.start()
            except FileNotFoundError:
                self.sessions.pop(sess.id, None)
                raise TerminalError("terminal program is not installed") from None
            except Exception as exc:
                self.sessions.pop(sess.id, None)
                raise TerminalError(f"could not start terminal ({type(exc).__name__})") from None
            return sess.status()

    def get_session(self, session_id: str) -> TerminalSession:
        self._prune()
        sess = self.sessions.get(str(session_id))
        if sess is None or sess._closed:
            raise TerminalNotFound("terminal session not found")
        return sess

    def get(self, session_id: str) -> dict[str, Any]:
        return self.get_session(session_id).status(detail=True)

    async def send_input(self, session_id: str, data: str) -> dict[str, Any]:
        sess = self.get_session(session_id)
        await sess.send(data)
        return {"ok": True, "id": sess.id, "state": sess.state}

    async def resize(self, session_id: str, cols: int, rows: int) -> dict[str, Any]:
        sess = self.get_session(session_id)
        sess.resize(cols, rows)
        return {"ok": True, "cols": sess.cols, "rows": sess.rows}

    async def delete(self, session_id: str) -> bool:
        sess = self.sessions.pop(str(session_id), None)
        if sess is None:
            raise TerminalNotFound("terminal session not found")
        await sess.close()
        return True

    async def shutdown(self) -> None:
        for sid in list(self.sessions):
            s = self.sessions.pop(sid, None)
            if s is not None:
                with suppress(Exception):
                    await s.close()

    async def stream_events(self, session_id: str) -> tuple[asyncio.Queue[str], str]:
        sess = self.get_session(session_id)
        snapshot = sess.output
        return sess.subscribe(), snapshot


__all__ = ["TerminalManager", "TerminalSession", "TerminalError", "TerminalNotFound",
           "parse_ssh_hosts", "MAX_SESSIONS", "MAX_OUTPUT_BYTES", "MAX_INPUT_CHARS"]
