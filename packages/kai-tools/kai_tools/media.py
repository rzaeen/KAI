"""OpenAI-compatible media tools: image generation, TTS and speech-to-text.

Configuration lives in ``settings.media_providers`` per capability (base_url,
api_key, model, mime/voice/size/timeout). Missing base_url or api_key returns a
clear error; secrets never appear in outputs/errors. Files are saved under
``<data_dir>/media`` with size limits.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import httpx

from kai_core.tools import Tool, ToolContext
from kai_core.types import ToolResult

MAX_MEDIA_BYTES = 20 * 1024 * 1024
MAX_AUDIO_INPUT_BYTES = 25 * 1024 * 1024
_ALLOWED_MIME = re.compile(r"^[a-z0-9.+-]{1,60}/[a-z0-9.+-]{1,60}$")
_EXT_FOR_MIME = {
    "image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif",
    "audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav",
    "audio/ogg": ".ogg", "audio/opus": ".opus", "audio/aac": ".aac", "audio/flac": ".flac",
    "audio/webm": ".webm", "video/webm": ".webm",
}
_DEFAULT_CAPS: dict[str, dict[str, Any]] = {
    "image": {"base_url": "", "api_key": "", "model": "gpt-image-1", "mime": "image/png",
              "size": "1024x1024", "timeout": 120.0},
    "tts": {"base_url": "", "api_key": "", "model": "tts-1", "mime": "audio/mpeg",
            "voice": "alloy", "timeout": 60.0},
    "stt": {"base_url": "", "api_key": "", "model": "whisper-1", "mime": "",
            "language": "", "timeout": 60.0},
}


def media_config(settings: Any, capability: str) -> dict[str, Any]:
    settings = settings if isinstance(settings, dict) else {}
    raw_all = settings.get("media_settings") if isinstance(settings.get("media_settings"), dict) else {}
    raw_all = settings.get("media_providers") if isinstance(settings.get("media_providers"), dict) else raw_all
    raw = raw_all.get(capability) if isinstance(raw_all, dict) else {}
    cfg = dict(_DEFAULT_CAPS.get(capability, {}))
    if isinstance(raw, dict):
        for key in cfg:
            if key in raw and raw[key] is not None:
                cfg[key] = raw[key]
    return cfg


def media_public(settings: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for cap in ("image", "tts", "stt"):
        cfg = media_config(settings, cap)
        key = str(cfg.get("api_key") or "")
        pub = {k: v for k, v in cfg.items() if k != "api_key"}
        pub["api_key_set"] = bool(key)
        pub["api_key_last4"] = (key[-4:] if len(key) >= 8 else ("••••" if key else ""))
        pub["configured"] = bool(cfg.get("base_url") and key)
        out[cap] = pub
    return out


def _redact(text: str, cfg: dict[str, Any]) -> str:
    key = str(cfg.get("api_key") or "")
    out = str(text or "")
    if key:
        out = out.replace(key, "[REDACTED]")
    return " ".join(out.split())[:300]


def _require_config(settings: Any, capability: str) -> tuple[dict[str, Any] | None, str]:
    cfg = media_config(settings, capability)
    try:
        timeout = float(cfg.get("timeout") or 60.0)
    except (TypeError, ValueError):
        timeout = 60.0
    cfg["timeout"] = max(1.0, min(timeout, 600.0))
    base = str(cfg.get("base_url") or "").strip().rstrip("/")
    if not base:
        return None, f"{capability} provider is not configured: missing base_url"
    if not base.startswith(("http://", "https://")):
        return None, f"{capability} provider base_url must be http(s)"
    api_key = str(cfg.get("api_key") or "").strip()
    if not api_key:
        return None, f"{capability} provider is not configured: missing api_key"
    cfg["base_url"] = base
    cfg["api_key"] = api_key
    model = str(cfg.get("model") or "").strip()
    if not model:
        return None, f"{capability} provider is not configured: missing model"
    cfg["model"] = model
    mime = str(cfg.get("mime") or "").strip().lower()
    if mime and not _ALLOWED_MIME.match(mime):
        return None, f"{capability} provider has an invalid mime value"
    cfg["mime"] = mime
    return cfg, ""


def _save_media(data_dir: str | Path, prefix: str, mime: str, data: bytes) -> dict[str, Any]:
    base = Path(data_dir) / "media"
    base.mkdir(parents=True, exist_ok=True)
    ext = _EXT_FOR_MIME.get(mime) or (mimetypes.guess_extension(mime) if mime else None) or ".bin"
    name = f"{prefix}-{int(time.time())}-{uuid.uuid4().hex[:8]}{ext}"
    target = base / name
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, target)
    try:
        os.chmod(target, 0o644)
    except Exception:
        pass
    return {"path": str(target), "relative_path": f"media/{name}", "name": name,
            "mime": mime or "application/octet-stream", "bytes": len(data)}


def _client(timeout: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10.0), trust_env=False,
                             follow_redirects=False)


class _MediaBase(Tool):
    permission = "execute"
    timeout = 120.0

    def __init__(self, settings_getter: Callable[[], Any] | None = None,
                 data_dir: str | Path | None = None, capability: str = "image") -> None:
        self._settings_getter = settings_getter
        self._data_dir = Path(data_dir) if data_dir is not None else None
        self._capability = capability

    def _settings(self) -> dict[str, Any]:
        try:
            value = self._settings_getter() if callable(self._settings_getter) else {}
            return value if isinstance(value, dict) else {}
        except Exception:
            return {}

    def _media_dir(self, ctx: ToolContext) -> Path:
        return self._data_dir if self._data_dir is not None else Path(ctx.workspace) / ".kai-media"


class GenerateImageTool(_MediaBase):
    name = "generate_image"
    description = "Generate an image via an OpenAI-compatible image endpoint and save it under data/media."
    parameters = {
        "type": "object",
        "properties": {
            "prompt": {"type": "string", "description": "Image prompt"},
            "size": {"type": "string", "description": "Optional size such as 1024x1024"},
        },
        "required": ["prompt"],
        "additionalProperties": False,
    }

    def __init__(self, settings_getter=None, data_dir=None):
        super().__init__(settings_getter, data_dir, "image")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            return ToolResult(ok=False, error="prompt is required")
        if len(prompt) > 4000:
            return ToolResult(ok=False, error="prompt is too long (max 4000 characters)")
        cfg, err = _require_config(self._settings(), "image")
        if cfg is None:
            return ToolResult(ok=False, error=err, metadata={"code": "media_not_configured"})
        size = str(args.get("size") or cfg.get("size") or "1024x1024").strip()
        if not re.match(r"^\d{2,5}x\d{2,5}$", size):
            return ToolResult(ok=False, error="invalid image size")
        payload = {"model": cfg["model"], "prompt": prompt, "size": size, "n": 1,
                   "response_format": "b64_json"}
        headers = {"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"}
        url = f"{cfg['base_url']}/images/generations"
        try:
            async with _client(float(cfg["timeout"])) as client:
                resp = await client.post(url, json=payload, headers=headers)
                if resp.status_code >= 400:
                    detail = resp.text[:200] if resp.text else ""
                    return ToolResult(ok=False, error=_redact(f"image provider error {resp.status_code}: {detail}", cfg))
                content_type = str(resp.headers.get("content-type") or "").lower()
                if content_type.startswith("image/"):
                    raw = resp.content
                    mime = content_type.split(";")[0].strip() or cfg.get("mime") or "image/png"
                else:
                    try:
                        data = resp.json()
                    except Exception:
                        return ToolResult(ok=False, error="image provider returned invalid JSON")
                    item = None
                    if isinstance(data, dict) and isinstance(data.get("data"), list) and data["data"]:
                        item = data["data"][0]
                    if not isinstance(item, dict):
                        return ToolResult(ok=False, error="image provider returned no image data")
                    b64 = item.get("b64_json") or item.get("base64")
                    if isinstance(b64, str) and b64.strip():
                        try:
                            raw = base64.b64decode(b64, validate=False)
                        except Exception:
                            return ToolResult(ok=False, error="image provider returned invalid base64")
                    else:
                        return ToolResult(ok=False, error="image provider returned no b64_json image data")
                    mime = str(cfg.get("mime") or "image/png")
        except httpx.TimeoutException:
            return ToolResult(ok=False, error="image provider timed out")
        except httpx.HTTPError as exc:
            return ToolResult(ok=False, error=_redact(f"image provider network error ({type(exc).__name__})", cfg))
        if not raw:
            return ToolResult(ok=False, error="image provider returned empty data")
        if len(raw) > MAX_MEDIA_BYTES:
            return ToolResult(ok=False, error="generated image is too large (max 20 MB)")
        saved = _save_media(self._media_dir(ctx), "image", mime, raw)
        return ToolResult(ok=True, output=json.dumps(saved, ensure_ascii=False), metadata=saved)


class TextToSpeechTool(_MediaBase):
    name = "text_to_speech"
    description = "Synthesize speech via an OpenAI-compatible audio endpoint and save it under data/media."
    parameters = {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "Text to speak"},
            "voice": {"type": "string", "description": "Optional voice name"},
        },
        "required": ["text"],
        "additionalProperties": False,
    }

    def __init__(self, settings_getter=None, data_dir=None):
        super().__init__(settings_getter, data_dir, "tts")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        text = str(args.get("text") or "").strip()
        if not text:
            return ToolResult(ok=False, error="text is required")
        if len(text) > 5000:
            return ToolResult(ok=False, error="text is too long (max 5000 characters)")
        cfg, err = _require_config(self._settings(), "tts")
        if cfg is None:
            return ToolResult(ok=False, error=err, metadata={"code": "media_not_configured"})
        mime = cfg.get("mime") or "audio/mpeg"
        fmt = (args.get("format") if isinstance(args.get("format"), str) else None) or _EXT_FOR_MIME.get(mime, ".mp3").lstrip(".")
        fmt = re.sub(r"[^a-z0-9]", "", str(fmt).lower())[:12] or "mp3"
        voice = str(args.get("voice") or cfg.get("voice") or "alloy").strip()[:60] or "alloy"
        payload = {"model": cfg["model"], "input": text, "voice": voice, "response_format": fmt}
        headers = {"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"}
        url = f"{cfg['base_url']}/audio/speech"
        try:
            async with _client(float(cfg["timeout"])) as client:
                resp = await client.post(url, json=payload, headers=headers)
                if resp.status_code >= 400:
                    return ToolResult(ok=False, error=_redact(f"tts provider error {resp.status_code}: {resp.text[:200]}", cfg))
                raw = resp.content
                content_type = str(resp.headers.get("content-type") or "").lower()
                if content_type.startswith("audio/"):
                    mime = content_type.split(";")[0].strip() or mime
                elif content_type.startswith("application/json"):
                    try:
                        data = resp.json()
                    except Exception:
                        return ToolResult(ok=False, error="tts provider returned invalid JSON")
                    b64 = data.get("audio") if isinstance(data, dict) else None
                    if isinstance(b64, str) and b64:
                        try:
                            raw = base64.b64decode(b64)
                        except Exception:
                            return ToolResult(ok=False, error="tts provider returned invalid base64")
                    elif not raw:
                        return ToolResult(ok=False, error="tts provider returned no audio data")
        except httpx.TimeoutException:
            return ToolResult(ok=False, error="tts provider timed out")
        except httpx.HTTPError as exc:
            return ToolResult(ok=False, error=_redact(f"tts provider network error ({type(exc).__name__})", cfg))
        if not raw:
            return ToolResult(ok=False, error="tts provider returned empty audio")
        if len(raw) > MAX_MEDIA_BYTES:
            return ToolResult(ok=False, error="generated audio is too large (max 20 MB)")
        saved = _save_media(self._media_dir(ctx), "tts", mime, raw)
        return ToolResult(ok=True, output=json.dumps(saved, ensure_ascii=False), metadata=saved)


class TranscribeAudioTool(_MediaBase):
    name = "transcribe_audio"
    description = "Transcribe an audio file via an OpenAI-compatible transcription endpoint."
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Audio file path (workspace-relative or under allowed roots)"},
            "language": {"type": "string", "description": "Optional ISO language hint"},
        },
        "required": ["path"],
        "additionalProperties": False,
    }

    def __init__(self, settings_getter=None, data_dir=None):
        super().__init__(settings_getter, data_dir, "stt")

    def _resolve_audio(self, raw_path: str, ctx: ToolContext) -> tuple[Path | None, str]:
        text = str(raw_path or "").strip()
        if not text:
            return None, "path is required"
        path = Path(text)
        root = Path(ctx.workspace).resolve()
        if not path.is_absolute():
            path = root / path
        if path.is_symlink():
            return None, "audio path must not be a symlink"
        try:
            resolved = path.resolve(strict=True)
        except Exception:
            return None, "audio file not found"
        if not resolved.is_file():
            return None, "audio path is not a file"
        allowed = [root] + [Path(p).resolve() for p in (ctx.allowed_roots or []) if str(p).strip()]
        if not any(resolved == base or base in resolved.parents for base in allowed):
            return None, "audio path is outside the workspace/allowed roots"
        if resolved.stat().st_size > MAX_AUDIO_INPUT_BYTES:
            return None, "audio file is too large (max 25 MB)"
        return resolved, ""

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        cfg, err = _require_config(self._settings(), "stt")
        if cfg is None:
            return ToolResult(ok=False, error=err, metadata={"code": "media_not_configured"})
        path, perr = self._resolve_audio(str(args.get("path") or ""), ctx)
        if path is None:
            return ToolResult(ok=False, error=perr)
        try:
            raw = path.read_bytes()
        except OSError:
            return ToolResult(ok=False, error="cannot read audio file")
        if not raw:
            return ToolResult(ok=False, error="audio file is empty")
        mime = str(cfg.get("mime") or "").strip() or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        language = str(args.get("language") or cfg.get("language") or "").strip()[:16]
        data = {"model": cfg["model"]}
        if language:
            data["language"] = language
        headers = {"Authorization": f"Bearer {cfg['api_key']}"}
        url = f"{cfg['base_url']}/audio/transcriptions"
        try:
            async with _client(float(cfg["timeout"])) as client:
                resp = await client.post(url, headers=headers, data=data,
                                         files={"file": (path.name, raw, mime)})
                if resp.status_code >= 400:
                    return ToolResult(ok=False, error=_redact(f"stt provider error {resp.status_code}: {resp.text[:200]}", cfg))
                try:
                    payload = resp.json()
                except Exception:
                    return ToolResult(ok=False, error="stt provider returned invalid JSON")
        except httpx.TimeoutException:
            return ToolResult(ok=False, error="stt provider timed out")
        except httpx.HTTPError as exc:
            return ToolResult(ok=False, error=_redact(f"stt provider network error ({type(exc).__name__})", cfg))
        text = str(payload.get("text") or "").strip() if isinstance(payload, dict) else ""
        if not text:
            return ToolResult(ok=False, error="stt provider returned empty transcript")
        return ToolResult(ok=True, output=text, metadata={"text": text, "model": cfg["model"], "mime": mime})


def stt_configured(settings: Any) -> bool:
    cfg, err = _require_config(settings, "stt")
    return cfg is not None and not err


async def transcribe_audio_bytes(settings: Any, raw: bytes, filename: str = "voice.ogg",
                                 mime: str = "audio/ogg", language: str = "") -> dict[str, Any]:
    """Transcribe raw audio bytes through the configured OpenAI-compatible STT endpoint."""
    cfg, err = _require_config(settings, "stt")
    if cfg is None:
        return {"ok": False, "error": err, "text": ""}
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        return {"ok": False, "error": "audio file is empty", "text": ""}
    if len(raw) > MAX_AUDIO_INPUT_BYTES:
        return {"ok": False, "error": "audio file is too large (max 25 MB)", "text": ""}
    safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", str(filename or "voice.ogg"))[:120] or "voice.ogg"
    mime = str(mime or cfg.get("mime") or mimetypes.guess_type(safe_name)[0] or "application/octet-stream")
    data = {"model": cfg["model"]}
    lang = str(language or cfg.get("language") or "").strip()[:16]
    if lang:
        data["language"] = lang
    headers = {"Authorization": f"Bearer {cfg['api_key']}"}
    try:
        async with _client(float(cfg["timeout"])) as client:
            resp = await client.post(f"{cfg['base_url']}/audio/transcriptions", headers=headers,
                                     data=data, files={"file": (safe_name, bytes(raw), mime)})
            if resp.status_code >= 400:
                return {"ok": False, "error": _redact(f"stt provider error {resp.status_code}: {resp.text[:200]}", cfg), "text": ""}
            try:
                payload = resp.json()
            except Exception:
                return {"ok": False, "error": "stt provider returned invalid JSON", "text": ""}
    except httpx.TimeoutException:
        return {"ok": False, "error": "stt provider timed out", "text": ""}
    except httpx.HTTPError as exc:
        return {"ok": False, "error": _redact(f"stt provider network error ({type(exc).__name__})", cfg), "text": ""}
    text = str(payload.get("text") or "").strip() if isinstance(payload, dict) else ""
    if not text:
        return {"ok": False, "error": "stt provider returned empty transcript", "text": ""}
    return {"ok": True, "text": text, "error": None}


_PREVIEW_EXT_BY_MIME = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}


def save_preview_bytes(ctx: Any, data_dir: str | Path, raw: bytes, *, prefix: str = "browser",
                       url: str = "", title: str = "", kind: str = "screenshot",
                       max_bytes: int = 10 * 1024 * 1024) -> dict[str, Any]:
    """Save a screenshot safely under data_dir/media and register it for ctx.session_id."""
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        raise ValueError("empty screenshot")
    data = bytes(raw)
    if len(data) > max_bytes:
        raise ValueError("screenshot is too large (max 10 MB)")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime, ext = "image/png", ".png"
    elif data.startswith(b"\xff\xd8\xff"):
        mime, ext = "image/jpeg", ".jpg"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        mime, ext = "image/webp", ".webp"
    elif data[:6] in (b"GIF87a", b"GIF89a"):
        mime, ext = "image/gif", ".gif"
    else:
        raise ValueError("unsupported screenshot format")
    base = Path(data_dir) / "media"
    base.mkdir(parents=True, exist_ok=True)
    filename = f"{prefix}-{int(time.time())}-{uuid.uuid4().hex[:8]}{ext}"
    target = base / filename
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, target)
    record: dict[str, Any] = {"path": str(target), "name": filename, "relative_path": f"media/{filename}",
                              "mime": mime, "bytes": len(data)}
    memory = getattr(ctx, "memory", None)
    session_id = str(getattr(ctx, "session_id", "") or "")
    if memory is not None and session_id and hasattr(memory, "add_session_preview"):
        try:
            info = memory.add_session_preview(session_id, filename, url=url, title=title, kind=kind)
            record["preview_id"] = info.get("id")
            for pruned in info.get("pruned") or []:
                if re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$", str(pruned)) and ".." not in str(pruned):
                    pth = base / str(pruned)
                    try:
                        if pth.is_file() and not pth.is_symlink():
                            pth.unlink()
                    except Exception:
                        pass
        except Exception:
            pass
    return record
