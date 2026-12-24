"""Optional native computer-use tool (approval-gated) with blocklists and limits.

Disabled by default. Works on Windows via a small ctypes/Pillow backend; tests
and other environments can inject a backend. Missing desktop returns a clear error.
"""
from __future__ import annotations

import asyncio
import base64
import json
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from kai_core.tools import Tool, ToolContext
from kai_core.types import ToolResult

DEFAULT_COMPUTER_USE: dict[str, Any] = {
    "enabled": False,
    "max_width": 1920,
    "max_height": 1080,
    "max_actions": 5,
    "max_seconds": 60.0,
    "blocked_keys": ["alt+f4", "win+r", "ctrl+alt+del", "alt+tab", "win+l"],
    "blocked_regions": [],
    "blocked_text": [],
    "save_screenshots": True,
}


class ComputerBackendError(RuntimeError):
    pass


class WindowsBackend:
    """Thin Windows backend using Pillow for screenshots and ctypes for input."""

    def screenshot(self) -> tuple[bytes, int, int]:
        try:
            from PIL import ImageGrab  # type: ignore
        except Exception:
            raise ComputerBackendError("screenshot backend unavailable: Pillow is not installed")
        try:
            img = ImageGrab.grab()
            import io
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return buf.getvalue(), int(img.width), int(img.height)
        except Exception as exc:
            raise ComputerBackendError(f"desktop screenshot unavailable ({type(exc).__name__})") from None

    def _require_windows(self) -> None:
        import sys
        if sys.platform != "win32":
            raise ComputerBackendError("computer input backend is only available on Windows desktop")
        try:
            import ctypes  # noqa: F401
        except Exception:
            raise ComputerBackendError("Windows input API unavailable") from None

    def click(self, x: int, y: int, button: str = "left") -> None:
        self._require_windows()
        import ctypes
        user32 = ctypes.windll.user32
        if not user32.SetCursorPos(int(x), int(y)):
            raise ComputerBackendError("could not move cursor")
        down, up = (0x0002, 0x0004) if button == "left" else (0x0008, 0x0010)
        user32.mouse_event(down, 0, 0, 0, 0)
        user32.mouse_event(up, 0, 0, 0, 0)

    def type_text(self, text: str) -> None:
        self._require_windows()
        import ctypes
        user32 = ctypes.windll.user32
        for ch in str(text):
            code = ord(ch)
            user32.keybd_event(0, code, 0x0004, 0)
            user32.keybd_event(0, code, 0x0004 | 0x0002, 0)

    def key(self, combo: str) -> None:
        self._require_windows()
        import ctypes
        user32 = ctypes.windll.user32
        vk = {"ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B, "enter": 0x0D, "esc": 0x1B,
              "tab": 0x09, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "up": 0x26, "down": 0x28,
              "left": 0x25, "right": 0x27}
        parts = [p.strip().lower() for p in str(combo).split("+") if p.strip()]
        if not parts:
            raise ComputerBackendError("empty key combo")
        codes = []
        for p in parts:
            if p in vk:
                codes.append(vk[p])
            elif len(p) == 1:
                codes.append(ord(p.upper()))
            elif p.startswith("f") and p[1:].isdigit() and 1 <= int(p[1:]) <= 12:
                codes.append(0x6F + int(p[1:]))
            else:
                raise ComputerBackendError(f"unsupported key '{p[:20]}'")
        for c in codes:
            user32.keybd_event(c, 0, 0, 0)
        for c in reversed(codes):
            user32.keybd_event(c, 0, 0x0002, 0)


class ComputerUseTool(Tool):
    name = "computer_use"
    description = "Optional native desktop control (screenshot/click/type/key); requires explicit approval."
    permission = "dangerous"
    timeout = 60.0
    parameters = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["screenshot", "click", "type", "key"]},
            "actions": {"type": "array", "items": {"type": "object"}},
            "x": {"type": "integer"}, "y": {"type": "integer"},
            "button": {"type": "string", "enum": ["left", "right"]},
            "text": {"type": "string"}, "key": {"type": "string"},
        },
        "additionalProperties": False,
    }

    def __init__(self, settings_getter: Any = None, data_dir: str | Path | None = None,
                 backend: Any = None) -> None:
        self._settings_getter = settings_getter
        self._data_dir = Path(data_dir) if data_dir is not None else None
        self._backend = backend

    def _cfg(self) -> dict[str, Any]:
        try:
            settings = self._settings_getter() if callable(self._settings_getter) else {}
        except Exception:
            settings = {}
        raw = settings.get("computer_use") if isinstance(settings, dict) and isinstance(settings.get("computer_use"), dict) else {}
        cfg = dict(DEFAULT_COMPUTER_USE)
        cfg.update({k: v for k, v in raw.items() if k in cfg})
        return cfg

    def _backend_obj(self, cfg: dict[str, Any]) -> Any:
        if self._backend is not None:
            return self._backend
        import sys
        if sys.platform != "win32":
            raise ComputerBackendError("desktop control is not available on this platform")
        return WindowsBackend()

    def _check_blocked(self, cfg: dict[str, Any], action: dict[str, Any], width: int, height: int) -> str | None:
        if action.get("action") == "key":
            combo = "+".join(p.strip().lower() for p in str(action.get("key") or "").split("+") if p.strip())
            blocked = ["+".join(p.strip().lower() for p in str(k).split("+") if p.strip())
                       for k in (cfg.get("blocked_keys") or [])]
            if not combo or combo in blocked:
                return f"key combination '{combo[:40]}' is blocked"
            if len(combo) > 40:
                return "key combination is too long"
        if action.get("action") == "type":
            text = str(action.get("text") or "")
            if len(text) > 4000:
                return "text is too long (max 4000 characters)"
            low = text.lower()
            for pat in cfg.get("blocked_text") or []:
                if isinstance(pat, str) and pat and pat.lower() in low:
                    return "text contains a blocked phrase"
        if action.get("action") == "click":
            try:
                x, y = int(action.get("x")), int(action.get("y"))
            except (TypeError, ValueError):
                return "click x and y must be integers"
            if x < 0 or y < 0 or x >= int(cfg.get("max_width") or 1920) or y >= int(cfg.get("max_height") or 1080):
                return "click coordinates are outside the allowed screen bounds"
            for region in cfg.get("blocked_regions") or []:
                if isinstance(region, (list, tuple)) and len(region) == 4:
                    try:
                        rx, ry, rw, rh = (int(v) for v in region)
                    except Exception:
                        continue
                    if rx <= x < rx + rw and ry <= y < ry + rh:
                        return "click is inside a blocked region"
            if width and height and (x >= width or y >= height):
                return "click is outside the current screen size"
        return None

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        cfg = self._cfg()
        if not bool(cfg.get("enabled", False)):
            return ToolResult(ok=False, error="computer use is disabled in settings (computer_use.enabled=false); enable it explicitly first",
                              metadata={"code": "computer_use_disabled"})
        backend = None
        try:
            backend = self._backend_obj(cfg)
        except ComputerBackendError as exc:
            return ToolResult(ok=False, error=str(exc))
        raw_actions: list[dict[str, Any]] = []
        if isinstance(args.get("actions"), list):
            raw_actions = [a for a in args["actions"] if isinstance(a, dict)]
        elif args.get("action"):
            raw_actions = [args]
        if not raw_actions:
            return ToolResult(ok=False, error="action or actions is required")
        max_actions = max(1, min(int(cfg.get("max_actions") or 5), 20))
        if len(raw_actions) > max_actions:
            return ToolResult(ok=False, error=f"too many actions ({len(raw_actions)}); max_actions={max_actions}")
        max_w, max_h = int(cfg.get("max_width") or 1920), int(cfg.get("max_height") or 1080)
        if not (1 <= max_w <= 8192 and 1 <= max_h <= 8192):
            return ToolResult(ok=False, error="invalid computer_use max_width/max_height")
        max_seconds = max(1.0, min(float(cfg.get("max_seconds") or 60.0), 300.0))

        async def _run() -> ToolResult:
            results: list[dict[str, Any]] = []
            current_w = current_h = 0
            for action in raw_actions:
                kind = str(action.get("action") or "").strip().lower()
                if kind not in ("screenshot", "click", "type", "key"):
                    return ToolResult(ok=False, error="unsupported computer action")
                blocked = self._check_blocked(cfg, action, current_w, current_h)
                if blocked:
                    return ToolResult(ok=False, error=blocked, metadata={"code": "computer_blocked"})
                try:
                    if kind == "screenshot":
                        data, w, h = await asyncio.to_thread(backend.screenshot)
                        if not isinstance(data, (bytes, bytearray)) or not data:
                            return ToolResult(ok=False, error="screenshot backend returned no image")
                        if w > max_w or h > max_h:
                            return ToolResult(ok=False, error=f"screenshot dimensions {w}x{h} exceed limits {max_w}x{max_h}")
                        if len(data) > 10 * 1024 * 1024:
                            return ToolResult(ok=False, error="screenshot is too large (max 10 MB)")
                        current_w, current_h = int(w), int(h)
                        item: dict[str, Any] = {"action": "screenshot", "width": int(w), "height": int(h), "bytes": len(data)}
                        if bool(cfg.get("save_screenshots", True)):
                            base = (self._data_dir if self._data_dir is not None else Path(ctx.workspace) / ".kai-media") / "media"
                            base.mkdir(parents=True, exist_ok=True)
                            target = base / f"screen-{int(time.time())}-{uuid.uuid4().hex[:8]}.png"
                            target.write_bytes(bytes(data))
                            item["path"] = str(target)
                            item["relative_path"] = f"media/{target.name}"
                            memory = getattr(ctx, "memory", None)
                            if memory is not None and getattr(ctx, "session_id", "") and hasattr(memory, "add_session_preview"):
                                try:
                                    pinfo = memory.add_session_preview(
                                        ctx.session_id, target.name, url="", title="desktop screenshot",
                                        kind="screenshot")
                                    item["preview_id"] = pinfo.get("id")
                                    for pruned in pinfo.get("pruned") or []:
                                        if isinstance(pruned, str) and pruned.startswith("screen-") and ".." not in pruned and "/" not in pruned and "\\" not in pruned:
                                            pth = base / pruned
                                            if pth.is_file() and not pth.is_symlink():
                                                try:
                                                    pth.unlink()
                                                except Exception:
                                                    pass
                                except Exception:
                                    pass
                        results.append(item)
                    elif kind == "click":
                        x, y = int(action.get("x")), int(action.get("y"))
                        button = str(action.get("button") or "left").lower()
                        if button not in ("left", "right"):
                            return ToolResult(ok=False, error="button must be left or right")
                        await asyncio.to_thread(backend.click, x, y, button)
                        results.append({"action": "click", "x": x, "y": y, "button": button})
                    elif kind == "type":
                        text = str(action.get("text") or "")
                        await asyncio.to_thread(backend.type_text, text)
                        results.append({"action": "type", "chars": len(text)})
                    elif kind == "key":
                        combo = str(action.get("key") or "")
                        await asyncio.to_thread(backend.key, combo)
                        results.append({"action": "key", "key": combo})
                except ComputerBackendError as exc:
                    return ToolResult(ok=False, error=str(exc))
                except FileNotFoundError:
                    return ToolResult(ok=False, error="desktop environment is unavailable")
                except Exception as exc:
                    return ToolResult(ok=False, error=f"computer action failed ({type(exc).__name__})")
            payload = {"ok": True, "results": results}
            return ToolResult(ok=True, output=json.dumps(payload, ensure_ascii=False),
                              metadata={"actions": results, "count": len(results)})

        try:
            return await asyncio.wait_for(_run(), timeout=max_seconds)
        except asyncio.TimeoutError:
            return ToolResult(ok=False, error=f"computer action timed out after {max_seconds:.0f}s")


__all__ = ["ComputerUseTool", "WindowsBackend", "ComputerBackendError", "DEFAULT_COMPUTER_USE"]
