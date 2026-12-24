"""Interactive full-screen KAI TUI runtime and ``kai tui`` entry point.

Uses only the Python standard library for terminal input/rendering ergonomics
(ANSI alternate screen + raw key reader on POSIX, msvcrt on Windows) plus rich
for the actual screen. ``--snapshot`` renders a deterministic full screen
without entering the interactive loop or requiring a TTY.
"""
from __future__ import annotations

import argparse
import asyncio
import codecs
import os
import select
import shutil
import sys
import threading
import time
from contextlib import suppress
from typing import Any

from .cli_ui import print_error
from .tui_core import TuiController, format_tokens
from .tui_render import render_screen


# ── terminal primitives ──────────────────────────────────────────────────────
def _is_tty(stream: Any) -> bool:
    try:
        return bool(stream.isatty())
    except Exception:
        return False


def _tui_can_run_interactive() -> bool:
    if os.environ.get("KAI_NO_TUI"):
        return False
    if os.environ.get("TERM", "").lower() == "dumb":
        return False
    return _is_tty(sys.stdin) and _is_tty(sys.stdout)


class TerminalSession:
    """Raw full-screen terminal context with safe cleanup on Windows and POSIX."""

    def __init__(self) -> None:
        self._posix_saved: Any = None
        self._fd: int | None = None
        self._active = False
        self._win_in_mode: int | None = None
        self._win_out_mode: int | None = None

    def _write(self, data: str) -> None:
        try:
            sys.stdout.write(data)
            sys.stdout.flush()
        except Exception:
            pass

    def _enable_windows_vt(self) -> None:
        if os.name != "nt":
            return
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            out_handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            if kernel32.GetConsoleMode(out_handle, ctypes.byref(mode)):
                self._win_out_mode = int(mode.value)
                # ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
                kernel32.SetConsoleMode(out_handle, self._win_out_mode | 0x0004)
            in_handle = kernel32.GetStdHandle(-10)
            in_mode = ctypes.c_uint32()
            if kernel32.GetConsoleMode(in_handle, ctypes.byref(in_mode)):
                self._win_in_mode = int(in_mode.value)
                # Disable line input (0x2), echo (0x4) and processed input (0x1).
                kernel32.SetConsoleMode(in_handle, self._win_in_mode & ~(0x1 | 0x2 | 0x4))
        except Exception:
            pass

    def _restore_windows(self) -> None:
        if os.name != "nt":
            return
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            if self._win_out_mode is not None:
                kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), self._win_out_mode)
            if self._win_in_mode is not None:
                kernel32.SetConsoleMode(kernel32.GetStdHandle(-10), self._win_in_mode)
        except Exception:
            pass

    def enter(self) -> None:
        if self._active:
            return
        if os.name == "posix":
            try:
                import termios
                import tty
                self._fd = sys.stdin.fileno()
                self._posix_saved = termios.tcgetattr(self._fd)
                tty.setraw(self._fd)
            except Exception:
                self._posix_saved = None
        else:
            self._enable_windows_vt()
        # Alternate screen, hide hardware cursor (software cursor is rendered).
        self._write("\x1b[?1049h\x1b[?25l\x1b[2J\x1b[H")
        self._active = True

    def leave(self) -> None:
        if not self._active:
            return
        self._write("\x1b[?25h\x1b[?1049l")
        if os.name == "posix" and self._posix_saved is not None and self._fd is not None:
            try:
                import termios
                termios.tcsetattr(self._fd, termios.TCSADRAIN, self._posix_saved)
            except Exception:
                pass
        else:
            self._restore_windows()
        self._active = False


class KeyReader:
    """Normalized key reader thread: arrows, Enter, Esc, Ctrl+C, Tab, editing keys."""

    def __init__(self, loop: asyncio.AbstractEventLoop, queue: asyncio.Queue) -> None:
        self.loop = loop
        self.queue = queue
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="kai-tui-keyreader", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=0.3)

    def _emit(self, key: str) -> None:
        if self._stop.is_set():
            return
        try:
            self.loop.call_soon_threadsafe(self.queue.put_nowait, key)
        except Exception:
            pass

    def _run(self) -> None:
        try:
            if os.name == "nt":
                self._run_windows()
            else:
                self._run_posix()
        except Exception:
            pass

    def _run_windows(self) -> None:
        import msvcrt
        special = {
            "H": "up", "P": "down", "K": "left", "M": "right",
            "G": "home", "O": "end", "S": "delete",
            "I": "pageup", "Q": "pagedown",
        }
        while not self._stop.is_set():
            try:
                if not msvcrt.kbhit():
                    time.sleep(0.01)
                    continue
                ch = msvcrt.getwch()
            except KeyboardInterrupt:
                self._emit("ctrl-c")
                continue
            except Exception:
                time.sleep(0.02)
                continue
            if ch in ("\x00", "\xe0"):
                try:
                    second = msvcrt.getwch()
                except Exception:
                    second = ""
                key = special.get(second)
                if key:
                    self._emit(key)
                continue
            if ch == "\r":
                self._emit("enter")
            elif ch == "\n":
                self._emit("newline")
            elif ch == "\x1b":
                self._emit("esc")
            elif ch == "\x03":
                self._emit("ctrl-c")
            elif ch == "\t":
                self._emit("tab")
            elif ch in ("\x08", "\x7f"):
                self._emit("backspace")
            elif ch:
                self._emit(ch)

    def _read_posix_escape(self, fd: int) -> str:
        seq = b""
        deadline = time.monotonic() + 0.04
        while time.monotonic() < deadline:
            ready, _, _ = select.select([fd], [], [], 0.01)
            if not ready:
                if seq:
                    break
                continue
            try:
                chunk = os.read(fd, 1)
            except OSError:
                break
            if not chunk:
                break
            seq += chunk
            if len(seq) >= 8 or chunk.isalpha() or chunk in b"~":
                break
        text = seq.decode("utf-8", "ignore")
        mapping = {
            "[A": "up", "OA": "up", "[B": "down", "OB": "down",
            "[C": "right", "OC": "right", "[D": "left", "OD": "left",
            "[H": "home", "OH": "home", "[F": "end", "OF": "end",
            "[3~": "delete", "[5~": "pageup", "[6~": "pagedown",
            "[13;2u": "newline", "\r": "newline", "\n": "newline",
        }
        return mapping.get(text, "esc" if not text else "")

    def _run_posix(self) -> None:
        fd = sys.stdin.fileno()
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        while not self._stop.is_set():
            try:
                ready, _, _ = select.select([fd], [], [], 0.05)
            except Exception:
                time.sleep(0.05)
                continue
            if not ready:
                continue
            try:
                data = os.read(fd, 1)
            except OSError:
                break
            if not data:
                break
            byte = data[0]
            if byte == 0x1B:
                key = self._read_posix_escape(fd)
                if key:
                    self._emit(key)
                continue
            if byte == 0x03:
                self._emit("ctrl-c")
                continue
            if byte == 0x0A:
                self._emit("newline")
                continue
            if byte == 0x0D:
                self._emit("enter")
                continue
            if byte == 0x09:
                self._emit("tab")
                continue
            if byte in (0x7F, 0x08):
                self._emit("backspace")
                continue
            char = decoder.decode(data)
            if char:
                self._emit(char)


# ── snapshot helper ──────────────────────────────────────────────────────────
def _probe_ollama_safe(container: Any) -> dict[str, Any]:
    try:
        from .cli_commands import _probe_ollama
        return _probe_ollama(container.data_dir, timeout=0.6)
    except Exception as exc:
        return {"connected": None, "status": "unknown", "url": "", "models": [],
                "model_count": 0, "error": type(exc).__name__}


def _close_snapshot_container(container: Any) -> None:
    for name in ("plans", "bots", "memory", "scheduler_store"):
        obj = getattr(container, name, None)
        if obj is not None and hasattr(obj, "close"):
            try:
                obj.close()
            except Exception:
                pass


def _snapshot_render(args: argparse.Namespace, *, noninteractive_fallback: bool = False) -> int:
    from .container import AppContainer
    container = None
    try:
        container = AppContainer(
            getattr(args, "data_dir", None), getattr(args, "workspace", None),
            start_scheduler=False, start_channels=False, recover_state=False,
        )
        width = max(52, min(240, int(getattr(args, "width", 100) or 100)))
        height = max(14, min(80, int(getattr(args, "height", 32) or 32)))
        plain = bool(getattr(args, "plain", False)) or bool(getattr(args, "no_color", False))
        if os.environ.get("NO_COLOR") is not None:
            plain = True
        if noninteractive_fallback:
            plain = True
        ollama = _probe_ollama_safe(container)
        controller = TuiController(container, ollama=ollama)
        screen = str(getattr(args, "screen", "dashboard") or "dashboard").lower()
        if screen == "tools":
            controller.open_tools_selector()
            out = render_screen(controller, width=width, height=height, ansi=not plain, screen="tools")
        elif screen == "chat":
            controller.view = "chat"
            controller.messages = []
            out = render_screen(controller, width=width, height=height, ansi=not plain, screen="chat")
        else:
            out = render_screen(controller, width=width, height=height, ansi=not plain, screen="dashboard")
        sys.stdout.write(out)
        try:
            sys.stdout.flush()
        except Exception:
            pass
        return 0
    except Exception as exc:
        print_error(f"tui: snapshot failed ({type(exc).__name__})")
        return 1
    finally:
        if container is not None:
            _close_snapshot_container(container)


# ── interactive runtime ──────────────────────────────────────────────────────
class InteractiveTui:
    def __init__(self, container: Any, controller: TuiController) -> None:
        self.container = container
        self.controller = controller
        self.terminal = TerminalSession()
        self.queue: asyncio.Queue = asyncio.Queue()
        self.dirty = asyncio.Event()
        self.reader: KeyReader | None = None
        self._last_size: tuple[int, int] = (100, 32)
        self._update_task: asyncio.Task | None = None
        self._command_task: asyncio.Task | None = None

    def notify(self) -> None:
        self.dirty.set()

    def _size(self) -> tuple[int, int]:
        try:
            size = shutil.get_terminal_size((100, 32))
            width = max(52, min(240, int(size.columns or 100)))
            height = max(14, min(80, int(size.lines or 32)))
        except Exception:
            width, height = 100, 32
        self._last_size = (width, height)
        return width, height

    def draw(self) -> None:
        width, height = self._size()
        try:
            text = render_screen(self.controller, width=width, height=height, ansi=True)
        except Exception as exc:
            text = f"KAI TUI render error ({type(exc).__name__})\n"
        payload = text[:-1] if text.endswith("\n") else text
        # Home cursor, print full frame (no trailing newline to avoid scrolling).
        sys.stdout.write("\x1b[H" + payload + "\x1b[J")
        try:
            sys.stdout.flush()
        except Exception:
            pass

    async def _background_update_check(self) -> None:
        try:
            from .cli_commands import _compare_versions, fetch_latest_release
            from .container import KAI_VERSION
            release = await asyncio.to_thread(fetch_latest_release)
            tag = str(release.get("tag_name") or release.get("name") or "").strip()
            latest = tag.lstrip("v") if tag else ""
            if latest and (_compare_versions(KAI_VERSION, latest) or 0) < 0:
                self.controller.update_available = latest
                self.notify()
        except Exception:
            pass

    async def _command_task_runner(self, text: str) -> None:
        try:
            await self.controller.handle_command(text)
        except Exception as exc:
            message = getattr(exc, "message", None) or type(exc).__name__
            self.controller._add_system(f"خطأ · Error: {message}", error=True)
            self.controller.notice = f"خطأ · Error: {message}"
        finally:
            self.notify()

    def _handle_editor_key(self, key: str) -> None:
        controller = self.controller
        if key == "ctrl-c":
            if controller.running or controller.pending_approval is not None:
                controller.cancel_run()
            elif controller.pending_confirmation is not None:
                controller.resolve_confirmation(False)
            elif controller.input_buffer:
                controller.set_input("")
                controller.notice = "تم مسح الإدخال · Input cleared (للخروج اكتب /quit)"
            else:
                controller.notice = "للخروج اكتب /quit · Use /quit to exit"
            self.notify()
            return
        if key in ("esc", "escape"):
            if controller.running:
                controller.cancel_run()
            self.notify()
            return
        if key in ("up", "down"):
            if "\n" not in controller.input_buffer:
                controller.history_move(-1 if key == "up" else 1)
            self.notify()
            return
        if key == "left":
            controller.input_cursor = max(0, controller.input_cursor - 1)
            self.notify()
            return
        if key == "right":
            controller.input_cursor = min(len(controller.input_buffer), controller.input_cursor + 1)
            self.notify()
            return
        if key == "home":
            controller.input_cursor = 0
            self.notify()
            return
        if key == "end":
            controller.input_cursor = len(controller.input_buffer)
            self.notify()
            return
        if key == "backspace":
            if controller.input_cursor > 0:
                pos = controller.input_cursor
                controller.input_buffer = controller.input_buffer[: pos - 1] + controller.input_buffer[pos:]
                controller.input_cursor = pos - 1
            self.notify()
            return
        if key == "delete":
            pos = controller.input_cursor
            if pos < len(controller.input_buffer):
                controller.input_buffer = controller.input_buffer[:pos] + controller.input_buffer[pos + 1:]
            self.notify()
            return
        if key == "tab":
            controller.tab_complete()
            self.notify()
            return
        if key == "newline":
            if len(controller.input_buffer) < 8000:
                pos = controller.input_cursor
                controller.input_buffer = controller.input_buffer[:pos] + "\n" + controller.input_buffer[pos:]
                controller.input_cursor = pos + 1
            self.notify()
            return
        if key == "enter":
            if controller.running:
                text = controller.input_buffer.strip()
                if text.startswith("/"):
                    controller.set_input("")
                    self._command_task = asyncio.create_task(self._command_task_runner(text))
                else:
                    controller.notice = "عملية جارية · Running — استخدم /queue <prompt> أو /stop"
                self.notify()
                return
            kind, payload = controller.submit_input()
            if kind == "command":
                self._command_task = asyncio.create_task(self._command_task_runner(payload))
            elif kind == "message":
                task = controller.start_run(payload)
                if task is not None:
                    task.add_done_callback(lambda _t: self.notify())
            self.notify()
            return
        if key and (len(key) == 1 and (key >= " " or key not in ("\x00",))):
            if len(controller.input_buffer) < 8000:
                pos = controller.input_cursor
                controller.input_buffer = controller.input_buffer[:pos] + key + controller.input_buffer[pos:]
                controller.input_cursor = pos + len(key)
            self.notify()

    def handle_key(self, key: str) -> None:
        controller = self.controller
        if key == "ctrl-c" and controller.overlay in ("approval", "confirm"):
            if controller.pending_approval is not None:
                controller.resolve_approval(False)
            if controller.pending_confirmation is not None:
                controller.resolve_confirmation(False)
            if controller.running:
                controller.cancel_run()
            self.notify()
            return
        if controller.overlay == "approval":
            controller.handle_approval_key(key)
            self.notify()
            return
        if controller.overlay == "confirm":
            controller.handle_confirmation_key(key)
            self.notify()
            return
        if controller.selector is not None:
            controller.handle_selector_key(key)
            self.notify()
            return
        self._handle_editor_key(key)

    async def run(self) -> int:
        controller = self.controller
        controller.notify = self.notify
        loop = asyncio.get_running_loop()
        self.reader = KeyReader(loop, self.queue)
        self.terminal.enter()
        try:
            self.reader.start()
            # Optional non-blocking update check; never delays startup/rendering.
            if os.environ.get("KAI_TUI_UPDATE_CHECK", "1") != "0":
                self._update_task = asyncio.create_task(self._background_update_check())
            self.dirty.set()
            while not controller.should_quit:
                key_task = asyncio.create_task(self.queue.get())
                dirty_task = asyncio.create_task(self.dirty.wait())
                done, pending = await asyncio.wait(
                    {key_task, dirty_task}, return_when=asyncio.FIRST_COMPLETED
                )
                for task in pending:
                    task.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)
                needs_draw = False
                if dirty_task in done:
                    self.dirty.clear()
                    needs_draw = True
                if key_task in done:
                    key = key_task.result()
                    try:
                        self.handle_key(key)
                    except Exception as exc:
                        controller.notice = f"خطأ · Error ({type(exc).__name__})"
                    needs_draw = True
                if needs_draw:
                    # Coalesce rapid token updates while keeping input responsive.
                    await asyncio.sleep(0.008) if controller.running else asyncio.sleep(0)
                    self.dirty.clear()
                    self.draw()
        finally:
            if self._update_task is not None and not self._update_task.done():
                self._update_task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await self._update_task
            if self._command_task is not None and not self._command_task.done():
                with suppress(asyncio.CancelledError, Exception):
                    await asyncio.wait_for(self._command_task, timeout=1.0)
            if self.reader is not None:
                self.reader.stop()
            self.terminal.leave()
            with suppress(Exception):
                await controller.shutdown()
        return 0


async def _run_interactive_tui(args: argparse.Namespace) -> int:
    from .container import AppContainer
    container = None
    try:
        container = AppContainer(
            getattr(args, "data_dir", None), getattr(args, "workspace", None),
            start_scheduler=False, start_channels=False,
        )
        try:
            await container.startup()
        except Exception:
            pass
        ollama = await asyncio.to_thread(_probe_ollama_safe, container)
        controller = TuiController(container, ollama=ollama)
        app = InteractiveTui(container, controller)
        return await app.run()
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        print_error(f"tui: failed to start ({type(exc).__name__})")
        return 1
    finally:
        if container is not None:
            try:
                await container.shutdown()
            except Exception:
                pass


def cmd_tui(args: argparse.Namespace) -> int:
    """Run the full-screen KAI TUI or a snapshot preview."""
    snapshot = bool(getattr(args, "snapshot", False))
    if snapshot:
        return _snapshot_render(args)
    if not _tui_can_run_interactive():
        # Piped/non-TTY use stays safe and deterministic: render a plain snapshot.
        return _snapshot_render(args, noninteractive_fallback=True)
    try:
        return asyncio.run(_run_interactive_tui(args))
    except KeyboardInterrupt:
        return 0


__all__ = ["TerminalSession", "KeyReader", "InteractiveTui", "cmd_tui"]
