"""Real webhook/polling adapters for Discord, Slack, WhatsApp Cloud, Signal,
Email (IMAP/SMTP) and Home Assistant (REST) on the unified channel layer."""
from __future__ import annotations

import asyncio
import email
import hashlib
import hmac
import imaplib
import json
import os
import re
import smtplib
import ssl
import time
import uuid
from collections import OrderedDict, deque
from contextlib import suppress
from email.message import EmailMessage
from email.utils import parseaddr
from pathlib import Path
from typing import Any, Callable

import httpx

from .base import ChannelConfigError, ChannelError
from .config_secure import SecureConfigStore
from .store import ChannelConfigStore

EMAIL_RE = re.compile(r"^[^@\s]{1,120}@[^@\s]{1,200}$")
DISCORD_ID_RE = r"^[0-9]{1,30}$"
PHONE_RE = r"^\+?[0-9][0-9 _-]{4,24}$"
SLACK_ID_RE = r"^[A-Za-z0-9_-]{1,64}$"
ENTITY_RE = r"^[A-Za-z0-9_.-]{1,160}$"
SERVICE_RE = re.compile(r"^[a-z0-9_]{1,64}\.[a-z0-9_]{1,64}$")


def _last4(v: str) -> str:
    return v[-4:] if len(v) >= 8 else ("••••" if v else "")


class ExtraChannelAdapter:
    id = "channel"
    name = "Channel"
    description = ""
    available = True
    secret_fields: set[str] = set()
    defaults: dict[str, Any] = {}
    field_specs: dict[str, tuple[str, Any]] = {}
    validators: dict[str, Callable[[Any], Any]] = {}
    reply_limit = 4000

    def __init__(self, container: Any, data_dir: str | Path, *, client_factory: Any = None) -> None:
        self.container = container
        self.data_dir = Path(data_dir)
        self.store = SecureConfigStore(
            self.data_dir, self.id, self.defaults, secret_fields=self.secret_fields,
            field_specs=self.field_specs, validators=self.validators,
        )
        self._client_factory = client_factory
        self._task: asyncio.Task[Any] | None = None
        self._stop = asyncio.Event()
        self._running = False
        self._last_error = ""
        self._errors: list[str] = []
        self._pending: list[dict[str, Any]] = []
        self._seen: "OrderedDict[str, float]" = OrderedDict()
        self._rate_events: dict[str, deque[float]] = {}
        self._state_path = self.data_dir / f"{self.id}_state.json"
        self._state: dict[str, Any] = self._load_state()
        self._cfg_cache, self._errors = self.store.load()

    # -- basic config helpers ----------------------------------------------
    def _cfg(self) -> dict[str, Any]:
        cfg, errors = self.store.load()
        self._cfg_cache, self._errors = cfg, errors
        return cfg

    def _configured(self, cfg: dict[str, Any]) -> bool:
        return False

    @property
    def configured(self) -> bool:
        return bool(self._configured(self._cfg()))

    @property
    def enabled(self) -> bool:
        cfg = self._cfg()
        return bool(cfg.get("enabled") and self._configured(cfg))

    @property
    def any_enabled(self) -> bool:
        return bool(self.enabled)

    @property
    def running(self) -> bool:
        return bool(self._running and self._task is not None and not self._task.done())

    @property
    def token_set(self) -> bool:
        cfg = self._cfg()
        return any(bool(str(cfg.get(k) or "")) for k in self.secret_fields)

    def _public(self, cfg: dict[str, Any]) -> dict[str, Any]:
        pub = self.store.public(cfg)
        pub.update({
            "id": self.id, "name": self.name, "description": self.description, "available": True,
            "configured": bool(self._configured(cfg)),
            "enabled": bool(cfg.get("enabled") and self._configured(cfg)),
            "configured_enabled": bool(cfg.get("enabled", False)),
            "running": self.running, "last_error": self._last_error or None,
            "errors": list(self._errors), "pending_requests": list(self._pending[-20:]),
        })
        return pub

    def status(self) -> dict[str, Any]:
        return self._public(self._cfg())

    async def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, dict):
            raise ChannelConfigError("config patch must be an object")
        was_running = self.running
        if was_running:
            await self.stop()
        cfg, errors = self.store.update(patch)
        self._cfg_cache, self._errors = cfg, errors
        self._last_error = ""
        if cfg.get("enabled") and self._configured(cfg):
            await self.start()
        return self.status()

    async def delete(self) -> dict[str, Any]:
        if self.running:
            await self.stop()
        self.store.delete()
        self._cfg_cache, self._errors = self.store.load()
        self._last_error = ""
        self._state = {}
        self._save_state()
        return self.status()

    async def allow(self, *, user_id: int | None = None, chat_id: int | None = None) -> dict[str, Any]:
        cfg = self._cfg()
        value = str(chat_id if chat_id is not None else user_id)
        if not value:
            raise ChannelConfigError("user_id or chat_id is required")
        field = getattr(self, "allow_field", "")
        if not field:
            raise ChannelConfigError("this channel has no allowlist field")
        items = list(cfg.get(field) or [])
        if value not in items:
            items.append(value)
        cfg, errors = self.store.update({field: items})
        self._cfg_cache, self._errors = cfg, errors
        return self.status()

    def _reset_runtime(self) -> None:
        self._stop = asyncio.Event()
        self._running = False

    async def start(self) -> None:
        cfg = self._cfg()
        if not (cfg.get("enabled") and self._configured(cfg)):
            return
        if self.running:
            return
        self._reset_runtime()
        self._running = True
        if self._uses_polling():
            self._task = asyncio.create_task(self._poll_loop())

    async def stop(self) -> None:
        self._stop.set()
        task = self._task
        self._task = None
        if task is not None and task is not asyncio.current_task():
            task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await task
        self._running = False

    def _uses_polling(self) -> bool:
        return True

    async def _poll_loop(self) -> None:
        try:
            while not self._stop.is_set():
                cfg = self._cfg()
                interval = float(cfg.get("poll_interval") or 30.0)
                try:
                    await asyncio.wait_for(self._stop.wait(), timeout=max(0.05, interval))
                    break
                except asyncio.TimeoutError:
                    pass
                if not (self._cfg().get("enabled") and self._configured(self._cfg())):
                    break
                try:
                    await self.poll_once()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self._last_error = self._safe_error(exc)
        except asyncio.CancelledError:
            raise
        finally:
            if self._task is asyncio.current_task():
                self._task = None
                self._running = False

    async def poll_once(self) -> int:
        return 0

    # -- state / dedupe / rate limit ---------------------------------------
    def _load_state(self) -> dict[str, Any]:
        try:
            if self._state_path.is_file() and not self._state_path.is_symlink():
                data = json.loads(self._state_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
        return {}

    def _save_state(self) -> None:
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            tmp = self._state_path.with_name(self._state_path.name + ".tmp")
            tmp.write_text(json.dumps(self._state, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self._state_path)
        except Exception:
            pass

    def _is_duplicate(self, key: str) -> bool:
        now = time.time()
        if key in self._seen:
            return True
        self._seen[key] = now
        while len(self._seen) > 2048:
            self._seen.popitem(last=False)
        return False

    def _rate_allowed(self, key: str, cfg: dict[str, Any]) -> bool:
        limit = int(cfg.get("rate_limit") or 20)
        window = float(cfg.get("rate_window") or 60.0)
        q = self._rate_events.setdefault(str(key), deque())
        now = time.time()
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True

    def _secrets(self, cfg: dict[str, Any] | None = None) -> list[str]:
        cfg = cfg if cfg is not None else self._cfg()
        return [str(cfg.get(k) or "") for k in self.secret_fields if str(cfg.get(k) or "")]

    def _safe_error(self, exc: BaseException, cfg: dict[str, Any] | None = None) -> str:
        text = getattr(exc, "message", None) or str(exc) or type(exc).__name__
        for secret in self._secrets(cfg):
            if secret:
                text = text.replace(secret, "[REDACTED]")
        return " ".join(str(text).split())[:300] or type(exc).__name__

    def _http_client(self, timeout: float = 15.0) -> httpx.AsyncClient:
        if self._client_factory is not None:
            made = self._client_factory(timeout=timeout)
            if made is not None:
                return made
        return httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=8.0), trust_env=False,
                                 follow_redirects=False)

    async def _request_json(self, method: str, url: str, *, headers: dict[str, str] | None = None,
                            json_body: Any = None, params: dict[str, Any] | None = None,
                            timeout: float = 15.0) -> tuple[int, Any]:
        cfg = self._cfg()
        client = self._http_client(timeout)
        own = bool(getattr(client, "_kai_owned", True))
        try:
            resp = await client.request(method, url, headers=headers or {}, json=json_body,
                                        params=params, timeout=timeout)
            try:
                data = resp.json()
            except Exception:
                data = {"raw": resp.text[:300]}
            return resp.status_code, data
        except httpx.TimeoutException:
            raise ChannelError("request timed out") from None
        except httpx.HTTPError as exc:
            raise ChannelError(f"network error ({type(exc).__name__})") from None
        finally:
            if self._client_factory is None:
                with suppress(Exception):
                    await client.aclose()

    def _error_from_response(self, status: int, data: Any, cfg: dict[str, Any]) -> str:
        detail = ""
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict):
                detail = str(err.get("message") or err.get("code") or "")
            elif isinstance(err, str):
                detail = err
            detail = detail or str(data.get("message") or data.get("description") or data.get("raw") or "")
        elif isinstance(data, str):
            detail = data
        for secret in self._secrets(cfg):
            if secret:
                detail = detail.replace(secret, "[REDACTED]")
        detail = " ".join(detail.split())[:200]
        return f"HTTP {status}" + (f": {detail}" if detail else "")

    async def test(self, token: str | None = None) -> dict[str, Any]:
        cfg = self._cfg()
        if not self._configured(cfg):
            return {"ok": False, "message": "channel is not configured", "error": "channel is not configured",
                    "latency_ms": None}
        started = time.monotonic()
        try:
            res = await self._test(cfg, token)
            res = dict(res or {})
            res.setdefault("ok", False)
            res.setdefault("latency_ms", int((time.monotonic() - started) * 1000))
            res.setdefault("message", "connected" if res.get("ok") else (res.get("error") or "connection failed"))
            res.setdefault("error", None if res.get("ok") else res.get("message"))
            return res
        except Exception as exc:
            msg = self._safe_error(exc, cfg)
            return {"ok": False, "message": msg, "error": msg, "latency_ms": None}

    async def _test(self, cfg: dict[str, Any], token: str | None) -> dict[str, Any]:
        return {"ok": False, "error": "connection test is not implemented"}

    async def send(self, to: str, text: str, **kwargs: Any) -> dict[str, Any]:
        cfg = self._cfg()
        if not self._configured(cfg):
            raise ChannelConfigError("channel is not configured")
        target = str(to or "").strip()
        body = str(text or "")
        if not target or not body:
            raise ChannelConfigError("recipient and text are required")
        if len(body) > self.reply_limit:
            body = body[: self.reply_limit]
        return await self._send(cfg, target, body, **kwargs)

    async def _send(self, cfg: dict[str, Any], to: str, text: str, **kwargs: Any) -> dict[str, Any]:
        raise ChannelError("sending is not implemented")

    # -- incoming routing / audio transcription -----------------------------
    def _allowed_sender(self, cfg: dict[str, Any], user_id: str, chat_id: str) -> bool:
        return False

    async def _transcribe_or_notify(self, cfg: dict[str, Any], chat_id: str, raw: bytes,
                                    filename: str, mime: str) -> tuple[bool, str, str]:
        """Return (ok, transcript, error). Sends a clear error to chat when STT is unavailable/fails."""
        try:
            from kai_tools.media import stt_configured, transcribe_audio_bytes
        except Exception:
            stt_configured, transcribe_audio_bytes = (lambda s: False), None  # type: ignore
        settings = getattr(self.container, "settings", {}) or {}
        if not stt_configured(settings):
            err = "voice transcription is not configured (media_providers.stt base_url/api_key)"
            try:
                await self.send(chat_id, "تعذر نسخ الرسالة الصوتية: " + err)
            except Exception:
                pass
            return False, "", err
        try:
            if transcribe_audio_bytes is None:
                raise RuntimeError("stt unavailable")
            result = await transcribe_audio_bytes(settings, raw, filename=filename, mime=mime)
        except Exception as exc:
            result = {"ok": False, "error": type(exc).__name__}
        if not result.get("ok"):
            err = str(result.get("error") or "transcription failed")[:160]
            try:
                await self.send(chat_id, "تعذر نسخ الرسالة الصوتية: " + err)
            except Exception:
                pass
            return False, "", err
        return True, str(result.get("text") or "").strip(), ""

    async def _handle_audio_bytes(self, chat_id: str, user_id: str, raw: bytes, filename: str,
                                  mime: str, *, meta: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = self._cfg()
        sender = str(user_id or "")
        chat = str(chat_id or "")
        if not self._allowed_sender(cfg, sender, chat):
            self._note_pending("message", sender, chat, meta or {})
            return {"ok": True, "ignored": True, "reason": "unauthorized"}
        if not self._rate_allowed(f"{chat}:{sender}", cfg):
            return {"ok": True, "ignored": True, "reason": "rate_limited"}
        ok, transcript, err = await self._transcribe_or_notify(cfg, chat, raw, filename, mime)
        if not ok:
            return {"ok": False, "ignored": False, "error": err}
        if not transcript:
            return {"ok": False, "ignored": False, "error": "empty transcript"}
        return await self._handle_incoming(chat, sender, "[رسالة صوتية منسوخة · voice transcript]\n" + transcript, meta=meta)

    async def _download_bytes(self, url: str, *, headers: dict[str, str] | None = None,
                              max_bytes: int = 20 * 1024 * 1024) -> bytes:
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            raise ChannelError("unsupported media URL")
        client = self._http_client(20.0)
        try:
            async with client.stream("GET", url, headers=headers or {}, timeout=20.0) as resp:
                if resp.status_code >= 400:
                    raise ChannelError(f"media download failed (HTTP {resp.status_code})")
                length = resp.headers.get("content-length")
                if length and str(length).isdigit() and int(length) > max_bytes:
                    raise ChannelError("media file is too large")
                out = bytearray()
                async for chunk in resp.aiter_bytes():
                    out.extend(chunk)
                    if len(out) > max_bytes:
                        raise ChannelError("media file is too large")
                return bytes(out)
        except ChannelError:
            raise
        except httpx.HTTPError as exc:
            raise ChannelError(f"media download network error ({type(exc).__name__})") from None
        finally:
            if self._client_factory is None:
                with suppress(Exception):
                    await client.aclose()

    async def _handle_incoming(self, chat_id: str, user_id: str, text: str,
                               *, meta: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = self._cfg()
        sender = str(user_id or "")
        chat = str(chat_id or "")
        if not self._allowed_sender(cfg, sender, chat):
            self._note_pending("message", sender, chat, meta or {})
            return {"ok": True, "ignored": True, "reason": "unauthorized"}
        if not self._rate_allowed(f"{chat}:{sender}", cfg):
            return {"ok": True, "ignored": True, "reason": "rate_limited"}
        clean = str(text or "").strip()
        if not clean:
            return {"ok": True, "ignored": True, "reason": "empty"}
        clean = clean[:8000]
        session_id = f"{self.id}-{chat}"
        profile = str(cfg.get("bot_profile_id") or "").strip() or None
        try:
            result = await self.container.chat_once(session_id, clean, bot_id=profile)
            reply = str((result or {}).get("content") or "").strip()
            sent = False
            if reply:
                try:
                    await self.send(chat, reply)
                    sent = True
                except Exception as exc:
                    self._last_error = self._safe_error(exc, cfg)
            return {"ok": True, "ignored": False, "replied": sent, "reply": reply}
        except Exception as exc:
            self._last_error = self._safe_error(exc, cfg)
            return {"ok": False, "ignored": False, "error": self._last_error}

    def _note_pending(self, kind: str, user_id: str, chat_id: str, meta: dict[str, Any]) -> None:
        item = {"kind": kind, "user_id": str(user_id)[:64], "chat_id": str(chat_id)[:64],
                "username": str(meta.get("username") or "")[:64],
                "seen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        self._pending = [p for p in self._pending if (p.get("user_id"), p.get("chat_id")) != (item["user_id"], item["chat_id"])]
        self._pending.append(item)
        self._pending = self._pending[-20:]


class DiscordAdapter(ExtraChannelAdapter):
    id = "discord"
    name = "Discord"
    description = "بوت Discord عبر REST API (إرسال واستقبال بالاستطلاع)."
    allow_field = "allowed_channels"
    reply_limit = 2000
    secret_fields = {"bot_token", "public_key"}
    defaults = {
        "bot_token": "", "public_key": "", "application_id": "",
        "api_base": "https://discord.com/api/v10", "allowed_channels": [], "allowed_users": [],
        "enabled": False, "bot_profile_id": "", "poll_interval": 30.0,
        "rate_limit": 20, "rate_window": 60.0,
    }
    field_specs = {
        "public_key": ("str", ""), "application_id": ("str", r"^[0-9]{5,30}$"),
        "api_base": ("url", "https"), "allowed_channels": ("str_list", DISCORD_ID_RE),
        "allowed_users": ("str_list", DISCORD_ID_RE), "bot_profile_id": ("str", r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"),
        "poll_interval": ("float", (1.0, 3600.0)), "rate_limit": ("int", (1, 1000)),
        "rate_window": ("float", (1.0, 3600.0)),
    }
    validators = {"enabled": lambda v: v if isinstance(v, bool) else (_ for _ in ()).throw(ChannelConfigError("must be a boolean"))}

    def _configured(self, cfg: dict[str, Any]) -> bool:
        return bool(cfg.get("bot_token"))

    def _allowed_sender(self, cfg: dict[str, Any], user_id: str, chat_id: str) -> bool:
        channels = list(cfg.get("allowed_channels") or [])
        users = list(cfg.get("allowed_users") or [])
        if not channels or chat_id not in channels:
            return False
        return (not users) or user_id in users

    def _headers(self, cfg: dict[str, Any]) -> dict[str, str]:
        return {"Authorization": f"Bot {cfg.get('bot_token')}", "Content-Type": "application/json",
                "User-Agent": "KAI/0.1"}

    async def _test(self, cfg: dict[str, Any], token: str | None) -> dict[str, Any]:
        if token and isinstance(token, str) and token.strip():
            cfg = {**cfg, "bot_token": token.strip()}
        status, data = await self._request_json("GET", f"{cfg['api_base']}/users/@me", headers=self._headers(cfg))
        if status >= 400 or not isinstance(data, dict) or not data.get("id"):
            return {"ok": False, "error": self._error_from_response(status, data, cfg)}
        return {"ok": True, "details": {"bot_username": data.get("username"), "bot_id": data.get("id")}}

    async def _send(self, cfg: dict[str, Any], to: str, text: str, **kwargs: Any) -> dict[str, Any]:
        if not re.match(DISCORD_ID_RE, to):
            raise ChannelConfigError("invalid Discord channel id")
        status, data = await self._request_json(
            "POST", f"{cfg['api_base']}/channels/{to}/messages", headers=self._headers(cfg),
            json_body={"content": text},
        )
        if status >= 400 or not isinstance(data, dict) or not data.get("id"):
            raise ChannelError(self._error_from_response(status, data, cfg))
        return {"ok": True, "message_id": data.get("id")}

    async def poll_once(self) -> int:
        cfg = self._cfg()
        if not self._configured(cfg):
            return 0
        handled = 0
        for channel_id in list(cfg.get("allowed_channels") or []):
            last = str((self._state.get("last_ids") or {}).get(channel_id) or "")
            params: dict[str, Any] = {"limit": 20}
            if last:
                params["after"] = last
            status, data = await self._request_json(
                "GET", f"{cfg['api_base']}/channels/{channel_id}/messages",
                headers=self._headers(cfg), params=params,
            )
            if status >= 400 or not isinstance(data, list):
                continue
            ordered = sorted((m for m in data if isinstance(m, dict) and m.get("id")),
                             key=lambda m: int(str(m.get("id"))) if str(m.get("id")).isdigit() else 0)
            for msg in ordered:
                msg_id = str(msg.get("id"))
                if last and msg_id.isdigit() and last.isdigit() and int(msg_id) <= int(last):
                    continue
                self._state.setdefault("last_ids", {})[channel_id] = msg_id
                author = msg.get("author") if isinstance(msg.get("author"), dict) else {}
                if author.get("bot") or str(author.get("id") or "") == str((self._state.get("bot_id") or "")):
                    continue
                if self._is_duplicate(f"discord:{msg_id}"):
                    continue
                text = str(msg.get("content") or "").strip()
                author_id = str(author.get("id") or "")
                if text:
                    await self._handle_incoming(channel_id, author_id, text,
                                                meta={"username": author.get("username")})
                    handled += 1
                    continue
                attachments = msg.get("attachments") if isinstance(msg.get("attachments"), list) else []
                audio = next((a for a in attachments if isinstance(a, dict) and (
                    str(a.get("content_type") or "").lower().startswith("audio/")
                    or re.search(r"\.(ogg|oga|mp3|wav|m4a|opus|flac|webm)$", str(a.get("filename") or ""), re.I)
                )), None)
                if audio is not None and audio.get("url"):
                    try:
                        raw = await self._download_bytes(str(audio["url"]), max_bytes=20 * 1024 * 1024)
                        res = await self._handle_audio_bytes(
                            channel_id, author_id, raw, str(audio.get("filename") or "voice.ogg"),
                            str(audio.get("content_type") or "audio/ogg"), meta={"username": author.get("username")},
                        )
                        handled += 1 if not res.get("ignored") else 0
                    except Exception as exc:
                        self._last_error = self._safe_error(exc)
            self._save_state()
        return handled


class SlackAdapter(ExtraChannelAdapter):
    id = "slack"
    name = "Slack"
    description = "Slack عبر Web API وWebhook موقّع (Events API)."
    allow_field = "allowed_channels"
    reply_limit = 3900
    secret_fields = {"bot_token", "signing_secret"}
    defaults = {
        "bot_token": "", "signing_secret": "", "api_base": "https://slack.com/api",
        "allowed_channels": [], "allowed_users": [], "enabled": False,
        "bot_profile_id": "", "poll_interval": 30.0, "rate_limit": 20, "rate_window": 60.0,
    }
    field_specs = {
        "api_base": ("url", "https"), "allowed_channels": ("str_list", SLACK_ID_RE),
        "allowed_users": ("str_list", SLACK_ID_RE), "bot_profile_id": ("str", r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"),
        "poll_interval": ("float", (1.0, 3600.0)), "rate_limit": ("int", (1, 1000)),
        "rate_window": ("float", (1.0, 3600.0)),
    }
    validators = {"enabled": lambda v: v if isinstance(v, bool) else (_ for _ in ()).throw(ChannelConfigError("must be a boolean"))}

    def _uses_polling(self) -> bool:
        return False

    def _configured(self, cfg: dict[str, Any]) -> bool:
        return bool(cfg.get("bot_token"))

    def _allowed_sender(self, cfg: dict[str, Any], user_id: str, chat_id: str) -> bool:
        channels = list(cfg.get("allowed_channels") or [])
        users = list(cfg.get("allowed_users") or [])
        if not channels or chat_id not in channels:
            return False
        return (not users) or user_id in users

    def _headers(self, cfg: dict[str, Any]) -> dict[str, str]:
        return {"Authorization": f"Bearer {cfg.get('bot_token')}", "Content-Type": "application/json",
                "User-Agent": "KAI/0.1"}

    async def _test(self, cfg: dict[str, Any], token: str | None) -> dict[str, Any]:
        if token and isinstance(token, str) and token.strip():
            cfg = {**cfg, "bot_token": token.strip()}
        status, data = await self._request_json(
            "POST", f"{cfg['api_base']}/auth.test", headers=self._headers(cfg), json_body={},
        )
        if status >= 400 or not isinstance(data, dict) or not data.get("ok"):
            return {"ok": False, "error": self._error_from_response(status, data, cfg) if status >= 400 else str((data or {}).get("error") or "auth.test failed")}
        return {"ok": True, "details": {"bot_username": data.get("user"), "team": data.get("team"), "bot_id": data.get("user_id")}}

    async def _send(self, cfg: dict[str, Any], to: str, text: str, **kwargs: Any) -> dict[str, Any]:
        if not re.match(SLACK_ID_RE, to):
            raise ChannelConfigError("invalid Slack channel id")
        status, data = await self._request_json(
            "POST", f"{cfg['api_base']}/chat.postMessage", headers=self._headers(cfg),
            json_body={"channel": to, "text": text},
        )
        if status >= 400 or not isinstance(data, dict) or not data.get("ok"):
            detail = (data or {}).get("error") if isinstance(data, dict) else None
            raise ChannelError(str(detail or self._error_from_response(status, data, cfg)))
        return {"ok": True, "message_id": data.get("ts")}

    def verify_webhook(self, headers: dict[str, str], raw_body: bytes) -> tuple[bool, str]:
        cfg = self._cfg()
        secret = str(cfg.get("signing_secret") or "")
        if not secret:
            return False, "signing_secret is not configured"
        low = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
        ts = low.get("x-slack-request-timestamp", "").strip()
        sig = low.get("x-slack-signature", "").strip()
        try:
            if abs(time.time() - int(ts)) > 300:
                return False, "stale timestamp"
        except (TypeError, ValueError):
            return False, "invalid timestamp"
        base = f"v0:{ts}:".encode("utf-8") + (raw_body or b"")
        expected = "v0=" + hmac.new(secret.encode("utf-8"), base, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, sig):
            return False, "invalid signature"
        return True, ""

    async def handle_webhook(self, headers: dict[str, str], raw_body: bytes) -> dict[str, Any]:
        ok, reason = self.verify_webhook(headers, raw_body)
        if not ok:
            raise ChannelError(f"webhook rejected: {reason}")
        try:
            payload = json.loads((raw_body or b"{}").decode("utf-8"))
        except Exception:
            raise ChannelConfigError("invalid webhook JSON") from None
        if not isinstance(payload, dict):
            raise ChannelConfigError("invalid webhook payload")
        if payload.get("type") == "url_verification":
            return {"ok": True, "challenge": str(payload.get("challenge") or "")}
        cfg = self._cfg()
        if not cfg.get("enabled"):
            return {"ok": True, "ignored": True, "reason": "disabled"}
        event = payload.get("event") if isinstance(payload.get("event"), dict) else {}
        if event.get("type") != "message" or event.get("bot_id") or event.get("subtype"):
            return {"ok": True, "ignored": True, "reason": "ignored_event"}
        text = str(event.get("text") or "").strip()
        channel = str(event.get("channel") or "")
        user = str(event.get("user") or "")
        if not text or not channel:
            return {"ok": True, "ignored": True, "reason": "empty"}
        if self._is_duplicate(f"slack:{event.get('ts') or uuid.uuid4().hex}"):
            return {"ok": True, "ignored": True, "reason": "duplicate"}
        return await self._handle_incoming(channel, user, text, meta={})


class WhatsAppAdapter(ExtraChannelAdapter):
    id = "whatsapp"
    name = "WhatsApp"
    description = "WhatsApp Cloud API (إرسال REST واستقبال webhook موقّع)."
    allow_field = "allowed_numbers"
    reply_limit = 4096
    secret_fields = {"access_token", "verify_token", "app_secret"}
    defaults = {
        "access_token": "", "verify_token": "", "app_secret": "", "phone_number_id": "",
        "api_base": "https://graph.facebook.com/v18.0", "allowed_numbers": [],
        "enabled": False, "bot_profile_id": "", "poll_interval": 30.0,
        "rate_limit": 20, "rate_window": 60.0,
    }
    field_specs = {
        "phone_number_id": ("str", r"^[0-9]{3,30}$"), "api_base": ("url", "https"),
        "allowed_numbers": ("str_list", PHONE_RE),
        "bot_profile_id": ("str", r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"),
        "poll_interval": ("float", (1.0, 3600.0)), "rate_limit": ("int", (1, 1000)),
        "rate_window": ("float", (1.0, 3600.0)),
    }
    validators = {"enabled": lambda v: v if isinstance(v, bool) else (_ for _ in ()).throw(ChannelConfigError("must be a boolean"))}

    def _uses_polling(self) -> bool:
        return False

    def _configured(self, cfg: dict[str, Any]) -> bool:
        return bool(cfg.get("access_token") and cfg.get("phone_number_id"))

    def _allowed_sender(self, cfg: dict[str, Any], user_id: str, chat_id: str) -> bool:
        numbers = list(cfg.get("allowed_numbers") or [])
        return bool(numbers) and user_id in numbers

    def _headers(self, cfg: dict[str, Any]) -> dict[str, str]:
        return {"Authorization": f"Bearer {cfg.get('access_token')}", "Content-Type": "application/json"}

    async def _test(self, cfg: dict[str, Any], token: str | None) -> dict[str, Any]:
        if token and isinstance(token, str) and token.strip():
            cfg = {**cfg, "access_token": token.strip()}
        status, data = await self._request_json(
            "GET", f"{cfg['api_base']}/{cfg['phone_number_id']}", headers=self._headers(cfg),
        )
        if status >= 400 or not isinstance(data, dict) or not data.get("id"):
            return {"ok": False, "error": self._error_from_response(status, data, cfg)}
        return {"ok": True, "details": {"phone_number_id": data.get("id"), "display_phone_number": data.get("display_phone_number")}}

    async def _send(self, cfg: dict[str, Any], to: str, text: str, **kwargs: Any) -> dict[str, Any]:
        if not re.match(PHONE_RE, to):
            raise ChannelConfigError("invalid WhatsApp number")
        status, data = await self._request_json(
            "POST", f"{cfg['api_base']}/{cfg['phone_number_id']}/messages", headers=self._headers(cfg),
            json_body={"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": text}},
        )
        if status >= 400 or not isinstance(data, dict):
            raise ChannelError(self._error_from_response(status, data, cfg))
        msg_id = None
        msgs = data.get("messages")
        if isinstance(msgs, list) and msgs and isinstance(msgs[0], dict):
            msg_id = msgs[0].get("id")
        return {"ok": True, "message_id": msg_id}

    def verify_webhook_query(self, params: dict[str, Any]) -> tuple[bool, str]:
        cfg = self._cfg()
        mode = str(params.get("hub.mode") or params.get("mode") or "")
        token = str(params.get("hub.verify_token") or params.get("verify_token") or "")
        challenge = str(params.get("hub.challenge") or params.get("challenge") or "")
        secret = str(cfg.get("verify_token") or "")
        if mode == "subscribe" and secret and hmac.compare_digest(token, secret) and challenge:
            return True, challenge
        return False, ""

    def verify_signature(self, headers: dict[str, str], raw_body: bytes) -> bool:
        cfg = self._cfg()
        secret = str(cfg.get("app_secret") or "")
        if not secret:
            return True  # app_secret optional; signature checked only when configured
        low = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
        sig = low.get("x-hub-signature-256", "")
        expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body or b"", hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, sig)

    async def handle_webhook(self, headers: dict[str, str], raw_body: bytes) -> dict[str, Any]:
        if not self.verify_signature(headers, raw_body):
            raise ChannelError("webhook signature rejected")
        try:
            payload = json.loads((raw_body or b"{}").decode("utf-8"))
        except Exception:
            raise ChannelConfigError("invalid webhook JSON") from None
        if not isinstance(payload, dict):
            raise ChannelConfigError("invalid webhook payload")
        cfg = self._cfg()
        if not cfg.get("enabled"):
            return {"ok": True, "ignored": True, "reason": "disabled"}
        handled = 0
        for entry in payload.get("entry") or []:
            if not isinstance(entry, dict):
                continue
            for change in entry.get("changes") or []:
                if not isinstance(change, dict):
                    continue
                value = change.get("value") if isinstance(change.get("value"), dict) else {}
                for msg in value.get("messages") or []:
                    if not isinstance(msg, dict):
                        continue
                    msg_type = str(msg.get("type") or "")
                    if msg_type not in ("text", "audio"):
                        continue
                    msg_id = str(msg.get("id") or uuid.uuid4().hex)
                    if self._is_duplicate(f"whatsapp:{msg_id}"):
                        continue
                    sender = str(msg.get("from") or "")
                    if msg_type == "text":
                        text = str((msg.get("text") or {}).get("body") or "").strip()
                        if not sender or not text:
                            continue
                        await self._handle_incoming(sender, sender, text, meta={})
                        handled += 1
                    else:
                        audio = msg.get("audio") if isinstance(msg.get("audio"), dict) else {}
                        media_id = str(audio.get("id") or "")
                        if not sender or not media_id:
                            continue
                        if not self._allowed_sender(cfg, sender, sender):
                            self._note_pending("message", sender, sender, {})
                            continue
                        try:
                            status, meta = await self._request_json(
                                "GET", f"{cfg['api_base']}/{media_id}", headers=self._headers(cfg))
                            if status >= 400 or not isinstance(meta, dict) or not meta.get("url"):
                                raise ChannelError("could not resolve WhatsApp audio media")
                            raw = await self._download_bytes(str(meta["url"]), headers=self._headers(cfg),
                                                             max_bytes=16 * 1024 * 1024)
                            await self._handle_audio_bytes(
                                sender, sender, raw, "voice.ogg",
                                str(audio.get("mime_type") or meta.get("mime_type") or "audio/ogg"), meta={})
                            handled += 1
                        except Exception as exc:
                            self._last_error = self._safe_error(exc, cfg)
                            with suppress(Exception):
                                await self.send(sender, "تعذر نسخ الرسالة الصوتية: media unavailable")
        return {"ok": True, "handled": handled}


class SignalAdapter(ExtraChannelAdapter):
    id = "signal"
    name = "Signal"
    description = "Signal عبر signal-cli محلي (JSON-RPC عبر subprocess بلا shell)."
    allow_field = "allowed_numbers"
    reply_limit = 4000
    secret_fields = {"account_number"}
    defaults = {
        "signal_cli_path": "signal-cli", "account_number": "", "allowed_numbers": [],
        "enabled": False, "bot_profile_id": "", "poll_interval": 30.0,
        "rpc_timeout": 10.0, "rate_limit": 20, "rate_window": 60.0,
    }
    field_specs = {
        "signal_cli_path": ("str", r"^[^\r\n\x00]{1,240}$"),
        "allowed_numbers": ("str_list", PHONE_RE),
        "bot_profile_id": ("str", r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"),
        "poll_interval": ("float", (1.0, 3600.0)), "rpc_timeout": ("float", (0.5, 120.0)),
        "rate_limit": ("int", (1, 1000)), "rate_window": ("float", (1.0, 3600.0)),
    }
    validators = {"enabled": lambda v: v if isinstance(v, bool) else (_ for _ in ()).throw(ChannelConfigError("must be a boolean"))}

    def _configured(self, cfg: dict[str, Any]) -> bool:
        return bool(cfg.get("account_number") and cfg.get("signal_cli_path"))

    def _allowed_sender(self, cfg: dict[str, Any], user_id: str, chat_id: str) -> bool:
        numbers = list(cfg.get("allowed_numbers") or [])
        return bool(numbers) and user_id in numbers

    async def _rpc(self, method: str, params: dict[str, Any] | None = None, cfg: dict[str, Any] | None = None) -> Any:
        cfg = cfg if cfg is not None else self._cfg()
        path = str(cfg.get("signal_cli_path") or "")
        account = str(cfg.get("account_number") or "")
        if not path or not account:
            raise ChannelConfigError("Signal account_number and signal_cli_path are required")
        if any(ch in path for ch in ("\n", "\r", "\x00")):
            raise ChannelConfigError("invalid signal_cli_path")
        timeout = float(cfg.get("rpc_timeout") or 10.0)
        req = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        try:
            proc = await asyncio.create_subprocess_exec(
                path, "-a", account, "jsonRpc",
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, env={k: v for k, v in os.environ.items()
                    if k in ("PATH", "SYSTEMROOT", "WINDIR", "HOME", "USERPROFILE", "LANG", "LC_ALL")},
            )
        except OSError as exc:
            raise ChannelError(f"cannot start signal-cli ({type(exc).__name__})") from None
        try:
            out, _err = await asyncio.wait_for(
                proc.communicate((json.dumps(req, ensure_ascii=False) + "\n").encode("utf-8")), timeout=timeout)
        except asyncio.TimeoutError:
            with suppress(Exception):
                proc.kill()
            raise ChannelError("signal-cli timed out") from None
        text = (out or b"").decode("utf-8", "replace").strip()
        if not text:
            raise ChannelError("signal-cli returned no response")
        line = next((ln for ln in text.splitlines() if ln.strip()), "")
        try:
            data = json.loads(line)
        except Exception:
            raise ChannelError("signal-cli returned invalid JSON") from None
        if not isinstance(data, dict):
            raise ChannelError("signal-cli returned invalid response")
        if data.get("error"):
            err = data["error"]
            msg = err.get("message") if isinstance(err, dict) else str(err)
            raise ChannelError(f"signal-cli error: {str(msg)[:200]}")
        return data.get("result")

    async def _test(self, cfg: dict[str, Any], token: str | None) -> dict[str, Any]:
        result = await self._rpc("version", {}, cfg)
        return {"ok": True, "details": {"version": str(result)[:120]}}

    async def _send(self, cfg: dict[str, Any], to: str, text: str, **kwargs: Any) -> dict[str, Any]:
        if not re.match(PHONE_RE, to):
            raise ChannelConfigError("invalid Signal number")
        await self._rpc("send", {"account": cfg.get("account_number"), "recipient": [to], "message": text}, cfg)
        return {"ok": True, "message_id": None}

    async def poll_once(self) -> int:
        cfg = self._cfg()
        if not self._configured(cfg):
            return 0
        result = await self._rpc("receive", {"account": cfg.get("account_number"), "timeout": 1}, cfg)
        messages = result if isinstance(result, list) else (result.get("messages") if isinstance(result, dict) else [])
        handled = 0
        for item in messages or []:
            if not isinstance(item, dict):
                continue
            envelope = item.get("envelope") if isinstance(item.get("envelope"), dict) else item
            source = str(envelope.get("source") or envelope.get("sourceNumber") or item.get("source") or "")
            data_msg = envelope.get("dataMessage") if isinstance(envelope.get("dataMessage"), dict) else item.get("dataMessage")
            if not isinstance(data_msg, dict):
                continue
            text = str(data_msg.get("message") or data_msg.get("text") or "").strip()
            ts = str(envelope.get("timestamp") or item.get("timestamp") or uuid.uuid4().hex)
            if not source or not text or self._is_duplicate(f"signal:{source}:{ts}"):
                continue
            await self._handle_incoming(source, source, text, meta={})
            handled += 1
        return handled


class EmailAdapter(ExtraChannelAdapter):
    id = "email"
    name = "Email"
    description = "البريد الإلكتروني عبر IMAP للاستقبال وSMTP للإرسال."
    allow_field = "allowed_senders"
    reply_limit = 10000
    secret_fields = {"imap_password", "smtp_password"}
    defaults = {
        "imap_host": "", "imap_port": 993, "imap_username": "", "imap_password": "",
        "imap_ssl": True, "smtp_host": "", "smtp_port": 587, "smtp_username": "",
        "smtp_password": "", "smtp_tls": "starttls", "from_address": "",
        "folder": "INBOX", "allowed_senders": [], "subject_prefix": "[KAI]",
        "enabled": False, "bot_profile_id": "", "poll_interval": 30.0,
        "rate_limit": 20, "rate_window": 60.0,
    }
    field_specs = {
        "imap_host": ("str", r"^[A-Za-z0-9.-]{1,200}$"), "imap_port": ("int", (1, 65535)),
        "imap_username": ("str", ""), "imap_ssl": ("bool", None),
        "smtp_host": ("str", r"^[A-Za-z0-9.-]{1,200}$"), "smtp_port": ("int", (1, 65535)),
        "smtp_username": ("str", ""), "smtp_tls": ("choice", {"none", "starttls", "ssl"}),
        "from_address": ("str", r"^[^@\s]{1,120}@[^@\s]{1,200}$"),
        "folder": ("str", r"^[A-Za-z0-9_.\[\]/-]{1,80}$"),
        "allowed_senders": ("str_list", r"^[^@\s]{1,120}@[^@\s]{1,200}$"),
        "subject_prefix": ("str", r"^[^\r\n]{0,60}$"),
        "bot_profile_id": ("str", r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"),
        "poll_interval": ("float", (1.0, 3600.0)), "rate_limit": ("int", (1, 1000)),
        "rate_window": ("float", (1.0, 3600.0)),
    }
    validators = {"enabled": lambda v: v if isinstance(v, bool) else (_ for _ in ()).throw(ChannelConfigError("must be a boolean"))}

    def _configured(self, cfg: dict[str, Any]) -> bool:
        return bool(cfg.get("smtp_host") and cfg.get("from_address"))

    def _allowed_sender(self, cfg: dict[str, Any], user_id: str, chat_id: str) -> bool:
        allowed = [a.lower() for a in (cfg.get("allowed_senders") or [])]
        return bool(allowed) and str(user_id or "").lower() in allowed

    def _smtp_connect(self, cfg: dict[str, Any]):
        host = str(cfg.get("smtp_host") or "")
        port = int(cfg.get("smtp_port") or 587)
        mode = str(cfg.get("smtp_tls") or "starttls")
        if mode == "ssl":
            smtp = smtplib.SMTP_SSL(host, port, timeout=10.0, context=ssl.create_default_context())
        else:
            smtp = smtplib.SMTP(host, port, timeout=10.0)
            smtp.ehlo()
            if mode == "starttls":
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
        user = str(cfg.get("smtp_username") or cfg.get("from_address") or "")
        password = str(cfg.get("smtp_password") or "")
        if user:
            smtp.login(user, password)
        return smtp

    def _imap_connect(self, cfg: dict[str, Any]):
        host = str(cfg.get("imap_host") or "")
        port = int(cfg.get("imap_port") or 993)
        if cfg.get("imap_ssl", True):
            imap = imaplib.IMAP4_SSL(host, port, ssl_context=ssl.create_default_context(), timeout=10.0)
        else:
            imap = imaplib.IMAP4(host, port, timeout=10.0)
        user = str(cfg.get("imap_username") or cfg.get("from_address") or "")
        password = str(cfg.get("imap_password") or "")
        if user:
            imap.login(user, password)
        return imap

    def _test_sync(self, cfg: dict[str, Any]) -> dict[str, Any]:
        smtp = self._smtp_connect(cfg)
        with suppress(Exception):
            smtp.noop()
            smtp.quit()
        if cfg.get("imap_host"):
            imap = self._imap_connect(cfg)
            try:
                status, _ = imap.select(str(cfg.get("folder") or "INBOX"), readonly=True)
                if str(status).upper() != "OK":
                    raise ChannelError("IMAP select failed")
            finally:
                with suppress(Exception):
                    imap.logout()
        return {"ok": True, "details": {}}

    async def _test(self, cfg: dict[str, Any], token: str | None) -> dict[str, Any]:
        return await asyncio.to_thread(self._test_sync, cfg)

    def _send_sync(self, cfg: dict[str, Any], to: str, text: str) -> dict[str, Any]:
        msg = EmailMessage()
        msg["From"] = str(cfg.get("from_address"))
        msg["To"] = to
        prefix = str(cfg.get("subject_prefix") or "[KAI]")
        msg["Subject"] = (prefix + " رد KAI").strip()[:200]
        msg["Message-ID"] = f"<{uuid.uuid4().hex}@kai.local>"
        msg.set_content(text)
        smtp = self._smtp_connect(cfg)
        try:
            smtp.send_message(msg)
        finally:
            with suppress(Exception):
                smtp.quit()
        return {"ok": True, "message_id": msg["Message-ID"]}

    async def _send(self, cfg: dict[str, Any], to: str, text: str, **kwargs: Any) -> dict[str, Any]:
        if not EMAIL_RE.match(to):
            raise ChannelConfigError("invalid email address")
        return await asyncio.to_thread(self._send_sync, cfg, to, text)

    def _fetch_sync(self, cfg: dict[str, Any]) -> list[dict[str, Any]]:
        if not cfg.get("imap_host"):
            return []
        imap = self._imap_connect(cfg)
        out: list[dict[str, Any]] = []
        try:
            status, _ = imap.select(str(cfg.get("folder") or "INBOX"), readonly=False)
            if str(status).upper() != "OK":
                raise ChannelError("IMAP select failed")
            status, data = imap.search(None, "UNSEEN")
            ids = (data[0] or b"").split() if data and data[0] is not None else []
            for uid in ids[-20:]:
                status, fetched = imap.fetch(uid, "(RFC822)")
                if str(status).upper() != "OK" or not fetched:
                    continue
                raw = next((part[1] for part in fetched if isinstance(part, tuple) and len(part) > 1), None)
                if not raw:
                    continue
                msg = email.message_from_bytes(raw)
                sender = parseaddr(msg.get("From", ""))[1].lower()
                subject = str(msg.get("Subject", ""))
                msg_id = str(msg.get("Message-ID") or uuid.uuid4().hex)
                body = ""
                if msg.is_multipart():
                    for part in msg.walk():
                        if part.get_content_type() == "text/plain":
                            try:
                                body = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
                            except Exception:
                                body = ""
                            break
                else:
                    try:
                        body = msg.get_payload(decode=True).decode(msg.get_content_charset() or "utf-8", "replace")
                    except Exception:
                        body = str(msg.get_payload() or "")
                body = re.sub(r"^>.*$", "", body, flags=re.M).strip()
                attachments = []
                for part in msg.walk():
                    if part.is_multipart():
                        continue
                    ctype = str(part.get_content_type() or "").lower()
                    fname = str(part.get_filename() or "")
                    if ctype.startswith("audio/") or re.search(r"\.(ogg|oga|mp3|wav|m4a|opus|flac|amr)$", fname, re.I):
                        try:
                            data = part.get_payload(decode=True) or b""
                            if data and len(data) <= 20 * 1024 * 1024:
                                attachments.append({"filename": fname or "voice.ogg", "mime": ctype or "audio/ogg", "data": data})
                        except Exception:
                            pass
                out.append({"sender": sender, "subject": subject, "body": body[:8000], "key": msg_id,
                            "attachments": attachments})
                with suppress(Exception):
                    imap.store(uid, "+FLAGS", "\\Seen")
        finally:
            with suppress(Exception):
                imap.logout()
        return out

    async def poll_once(self) -> int:
        cfg = self._cfg()
        if not self._configured(cfg):
            return 0
        messages = await asyncio.to_thread(self._fetch_sync, cfg)
        handled = 0
        for item in messages:
            key = f"email:{item['key']}"
            if self._is_duplicate(key):
                continue
            sender = str(item.get("sender") or "")
            if not self._allowed_sender(cfg, sender, sender):
                self._note_pending("message", sender, sender, {"username": item.get("subject", "")[:64]})
                continue
            subject = str(item.get("subject") or "")
            text = f"{subject}\n\n{item.get('body') or ''}".strip() if subject else str(item.get("body") or "")
            if text:
                await self._handle_incoming(sender, sender, text, meta={"username": subject[:64]})
                handled += 1
            for att in item.get("attachments") or []:
                await self._handle_audio_bytes(sender, sender, att["data"], att["filename"], att["mime"],
                                               meta={"username": subject[:64]})
                handled += 1
        return handled


class HomeAssistantAdapter(ExtraChannelAdapter):
    id = "homeassistant"
    name = "Home Assistant"
    description = "Home Assistant عبر REST API (خدمات الإشعارات واستقبال webhook)."
    allow_field = "allowed_entities"
    reply_limit = 4000
    secret_fields = {"token", "webhook_secret"}
    defaults = {
        "base_url": "", "token": "", "notify_service": "notify.persistent_notification",
        "reply_service": "", "webhook_secret": "", "allowed_entities": [],
        "enabled": False, "bot_profile_id": "", "poll_interval": 30.0,
        "rate_limit": 20, "rate_window": 60.0,
    }
    field_specs = {
        "base_url": ("url", ""), "notify_service": ("str", r"^[a-z0-9_]{1,64}\.[a-z0-9_]{1,64}$"),
        "reply_service": ("str", r"^[a-z0-9_]{1,64}\.[a-z0-9_]{1,64}$"),
        "allowed_entities": ("str_list", ENTITY_RE),
        "bot_profile_id": ("str", r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"),
        "poll_interval": ("float", (1.0, 3600.0)), "rate_limit": ("int", (1, 1000)),
        "rate_window": ("float", (1.0, 3600.0)),
    }
    validators = {"enabled": lambda v: v if isinstance(v, bool) else (_ for _ in ()).throw(ChannelConfigError("must be a boolean"))}

    def _configured(self, cfg: dict[str, Any]) -> bool:
        return bool(cfg.get("base_url") and cfg.get("token"))

    def _allowed_sender(self, cfg: dict[str, Any], user_id: str, chat_id: str) -> bool:
        allowed = list(cfg.get("allowed_entities") or [])
        return bool(allowed) and (user_id in allowed or chat_id in allowed)

    def _headers(self, cfg: dict[str, Any]) -> dict[str, str]:
        return {"Authorization": f"Bearer {cfg.get('token')}", "Content-Type": "application/json"}

    async def _test(self, cfg: dict[str, Any], token: str | None) -> dict[str, Any]:
        if token and isinstance(token, str) and token.strip():
            cfg = {**cfg, "token": token.strip()}
        status, data = await self._request_json("GET", f"{cfg['base_url']}/api/", headers=self._headers(cfg))
        if status >= 400:
            return {"ok": False, "error": self._error_from_response(status, data, cfg)}
        return {"ok": True, "details": {"message": str((data or {}).get("message") or "API running.")[:80] if isinstance(data, dict) else "API running."}}

    async def _call_service(self, cfg: dict[str, Any], service: str, payload: dict[str, Any]) -> Any:
        if not SERVICE_RE.match(str(service or "")):
            raise ChannelConfigError("invalid Home Assistant service (expected domain.service)")
        domain, name = str(service).split(".", 1)
        status, data = await self._request_json(
            "POST", f"{cfg['base_url']}/api/services/{domain}/{name}", headers=self._headers(cfg),
            json_body=payload,
        )
        if status >= 400:
            raise ChannelError(self._error_from_response(status, data, cfg))
        return data

    async def _send(self, cfg: dict[str, Any], to: str, text: str, **kwargs: Any) -> dict[str, Any]:
        service = str(kwargs.get("service") or cfg.get("notify_service") or "notify.persistent_notification")
        payload: dict[str, Any] = {"message": text}
        if to and to not in ("*", service):
            if re.match(ENTITY_RE, to):
                payload["entity_id"] = to
            else:
                payload["target"] = to
        data = await self._call_service(cfg, service, payload)
        return {"ok": True, "message_id": None, "result": data}

    def verify_webhook(self, secret: str | None, headers: dict[str, str] | None = None) -> bool:
        cfg = self._cfg()
        expected = str(cfg.get("webhook_secret") or "")
        if not expected:
            return False
        supplied = secret or ""
        if not supplied and headers:
            low = {str(k).lower(): str(v) for k, v in headers.items()}
            supplied = low.get("x-kai-webhook-secret", "")
        return hmac.compare_digest(str(supplied), expected)

    async def handle_webhook(self, payload: Any, *, secret: str | None = None,
                             headers: dict[str, str] | None = None) -> dict[str, Any]:
        if not self.verify_webhook(secret, headers):
            raise ChannelError("webhook secret rejected")
        if not isinstance(payload, dict):
            raise ChannelConfigError("invalid webhook payload")
        cfg = self._cfg()
        if not cfg.get("enabled"):
            return {"ok": True, "ignored": True, "reason": "disabled"}
        sender = str(payload.get("sender") or payload.get("entity_id") or payload.get("user") or "homeassistant")
        text = str(payload.get("message") or payload.get("text") or "").strip()
        if not text:
            return {"ok": True, "ignored": True, "reason": "empty"}
        result = await self._handle_incoming(sender, sender, text[:8000], meta={"username": sender[:64]})
        if result.get("reply") and cfg.get("reply_service"):
            try:
                await self._call_service(cfg, str(cfg["reply_service"]), {"message": result["reply"]})
            except Exception:
                pass
        return {"ok": bool(result.get("ok")), "ignored": bool(result.get("ignored")), "reply": result.get("reply")}

    async def poll_once(self) -> int:
        cfg = self._cfg()
        if not self._configured(cfg):
            return 0
        status, data = await self._request_json("GET", f"{cfg['base_url']}/api/states", headers=self._headers(cfg))
        if status >= 400 or not isinstance(data, list):
            return 0
        allowed = set(cfg.get("allowed_entities") or [])
        last = dict(self._state.get("states") or {})
        handled = 0
        for item in data:
            if not isinstance(item, dict):
                continue
            entity_id = str(item.get("entity_id") or "")
            if not allowed or entity_id not in allowed:
                continue
            changed = str(item.get("last_changed") or item.get("last_updated") or "")
            state = str(item.get("state") or "")
            if not changed or last.get(entity_id) == changed:
                continue
            last[entity_id] = changed
            attrs = item.get("attributes") if isinstance(item.get("attributes"), dict) else {}
            text = str(attrs.get("message") or attrs.get("friendly_name") or entity_id)
            text = f"{text}: {state}".strip()
            result = await self._handle_incoming(entity_id, entity_id, text, meta={"username": entity_id})
            if result.get("reply") and cfg.get("reply_service"):
                with suppress(Exception):
                    await self._call_service(cfg, str(cfg["reply_service"]), {"message": result["reply"]})
            handled += 1
        self._state["states"] = last
        self._save_state()
        return handled


EXTRA_ADAPTERS: dict[str, type[ExtraChannelAdapter]] = {
    "discord": DiscordAdapter, "slack": SlackAdapter, "whatsapp": WhatsAppAdapter,
    "signal": SignalAdapter, "email": EmailAdapter, "homeassistant": HomeAssistantAdapter,
}
