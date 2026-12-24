"""Long-polling Telegram bridge for KAI.

One independent KAI session per Telegram chat, stored in the same memory database
as the web/CLI chats. Only allowlisted users/chats are served; tool approvals are
requested with inline buttons and are bound to the user who started the turn.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
import uuid
from collections import OrderedDict, deque
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .client import TelegramClient, TelegramError, TelegramFatalError
from .config import TelegramConfig
from .security import redact_text, sanitize_display_text, sanitize_display_value, split_message, utf16_len

logger = logging.getLogger("kai_telegram")

MAX_TELEGRAM_TEXT = 4096
APPROVAL_TEXT_LIMIT = 3800
STATE_FILENAME = "telegram_state.json"
DEDUP_TTL_SECONDS = 600.0
MAX_DEDUP_ENTRIES = 2048
GROUP_CHAT_TYPES = {"group", "supergroup"}
DEFAULT_RATE_LIMIT = 20
DEFAULT_RATE_WINDOW = 60.0


@dataclass
class PendingApproval:
    approval_id: str
    chat_id: int
    message_id: int | None
    user_id: int
    future: "asyncio.Future[bool]"


class TelegramBridge:
    def __init__(
        self,
        container: Any,
        config: TelegramConfig,
        *,
        client: TelegramClient | None = None,
        state_path: str | Path | None = None,
        on_unauthorized: Callable[[dict[str, Any]], None] | None = None,
        bot_profile_id: str | None = None,
        bot_key: str = "",
        session_prefix: str | None = None,
        bot_username: str | None = None,
        telegram_bot_id: int | None = None,
        pairing: Any = None,
        on_pair: Callable[[int, int], None] | None = None,
    ) -> None:
        self.container = container
        self.config = config
        self.client = client if client is not None else TelegramClient(config.token)
        self.on_unauthorized = on_unauthorized
        data_dir = getattr(container, "data_dir", None)
        base_dir = Path(data_dir) if data_dir else Path.cwd()
        self.state_path = Path(state_path) if state_path is not None else base_dir / STATE_FILENAME
        self._workspace = str(getattr(container, "workspace", "") or "")
        self._data_dir = str(data_dir or base_dir)
        self._home = str(Path.home())
        self._offset: int | None = None
        self._sessions: dict[str, str] = {}
        self._pending: dict[str, PendingApproval] = {}
        self._tasks: set[asyncio.Task[Any]] = set()
        self._chat_locks: dict[int, asyncio.Lock] = {}
        self._stop = asyncio.Event()
        self._closed = False
        # Multi-bot identity, session namespace and group/rate controls.
        self._bot_profile_id = bot_profile_id if bot_profile_id is not None else config.bot_profile_id
        self._bot_key = str(bot_key or "").strip()
        if session_prefix is not None:
            self._session_prefix = str(session_prefix).strip() or "telegram"
        elif self._bot_key and self._bot_key != "default":
            self._session_prefix = f"telegram-{self._bot_key}"
        else:
            self._session_prefix = "telegram"
        self._bot_username = str(bot_username if bot_username is not None else (config.bot_username or "")).strip().lstrip("@")
        raw_bot_id = telegram_bot_id if telegram_bot_id is not None else config.telegram_bot_id
        self._telegram_bot_id = raw_bot_id if isinstance(raw_bot_id, int) and not isinstance(raw_bot_id, bool) else None
        self.pairing = pairing
        self.on_pair = on_pair
        self._paired_users: set[int] = set()
        self._paired_chats: set[int] = set()
        self._seen_messages: "OrderedDict[tuple[int, int], float]" = OrderedDict()
        self._rate_events: dict[tuple[int, int], "deque[float]"] = {}
        try:
            rl = int(config.rate_limit)
        except (TypeError, ValueError):
            rl = DEFAULT_RATE_LIMIT
        self._rate_limit = rl if rl > 0 else DEFAULT_RATE_LIMIT
        try:
            rw = float(config.rate_window)
        except (TypeError, ValueError):
            rw = DEFAULT_RATE_WINDOW
        self._rate_window = rw if rw >= 1.0 else DEFAULT_RATE_WINDOW
        self._load_state()

    # -- sanitising ---------------------------------------------------------
    def _sanitize(self, text: str) -> str:
        return sanitize_display_text(
            text,
            secret=self.config.token,
            workspace=self._workspace,
            data_dir=self._data_dir,
            home=self._home,
        )

    def _sanitize_value(self, value: Any) -> Any:
        return sanitize_display_value(
            value,
            secret=self.config.token,
            workspace=self._workspace,
            data_dir=self._data_dir,
            home=self._home,
        )

    # -- persistent state (offset + chat -> session map) --------------------
    def _load_state(self) -> None:
        if not self.state_path.exists():
            return
        try:
            raw = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            logger.warning("telegram: ignored unreadable state file (%s)", type(exc).__name__)
            return
        if not isinstance(raw, dict):
            logger.warning("telegram: ignored state file with unexpected shape")
            return
        offset = raw.get("offset")
        if isinstance(offset, int) and not isinstance(offset, bool) and offset >= 0:
            self._offset = offset
        sessions = raw.get("sessions")
        if isinstance(sessions, dict):
            for key, value in sessions.items():
                if isinstance(key, str) and isinstance(value, str) and value:
                    self._sessions[key] = value

    def _save_state(self) -> None:
        payload = {"offset": self._offset, "sessions": self._sessions}
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.state_path)
        except OSError as exc:
            logger.warning("telegram: could not save state (%s)", type(exc).__name__)

    @property
    def offset(self) -> int | None:
        return self._offset

    @staticmethod
    def _state_key(chat_id: int, thread_id: int | None = None) -> str:
        return f"{chat_id}:{thread_id}" if thread_id is not None else str(chat_id)

    def _base_session_id(self, chat_id: int, thread_id: int | None = None) -> str:
        base = f"{self._session_prefix}-{chat_id}"
        if thread_id is not None:
            base = f"{base}-t{thread_id}"
        return base

    def session_for(self, chat_id: int, thread_id: int | None = None) -> str:
        key = self._state_key(chat_id, thread_id)
        session = self._sessions.get(key)
        if not session:
            session = self._base_session_id(chat_id, thread_id)
            self._sessions[key] = session
            self._save_state()
        return session

    def start_new_session(self, chat_id: int, thread_id: int | None = None) -> str:
        """Rotate this chat/topic to a fresh KAI session; old messages stay in history."""
        session = f"{self._base_session_id(chat_id, thread_id)}-{uuid.uuid4().hex[:8]}"
        self._sessions[self._state_key(chat_id, thread_id)] = session
        self._save_state()
        return session

    def _chat_lock(self, chat_id: int) -> asyncio.Lock:
        lock = self._chat_locks.get(chat_id)
        if lock is None:
            lock = asyncio.Lock()
            self._chat_locks[chat_id] = lock
        return lock

    # -- group rules, dedup and rate limiting --------------------------------
    def _group_rules_active(self) -> bool:
        return bool(self._bot_username or self._telegram_bot_id is not None)

    def _is_bot_sender(self, sender: dict[str, Any]) -> bool:
        if sender.get("is_bot") is True:
            return True
        sid = sender.get("id")
        if self._telegram_bot_id is not None and sid == self._telegram_bot_id:
            return True
        uname = self._bot_username.lower()
        suser = str(sender.get("username") or "").lstrip("@").lower()
        return bool(uname and suser and suser == uname)

    def _is_duplicate_message(self, chat_id: int, message_id: int | None) -> bool:
        if not isinstance(message_id, int) or isinstance(message_id, bool):
            return False
        now = time.monotonic()
        cutoff = now - DEDUP_TTL_SECONDS
        while self._seen_messages and (len(self._seen_messages) >= MAX_DEDUP_ENTRIES or
                                       next(iter(self._seen_messages.values())) < cutoff):
            self._seen_messages.popitem(last=False)
        key = (chat_id, message_id)
        if key in self._seen_messages:
            return True
        self._seen_messages[key] = now
        return False

    def _rate_allowed(self, chat_id: int, user_id: int) -> bool:
        now = time.monotonic()
        cutoff = now - self._rate_window
        key = (chat_id, user_id)
        queue = self._rate_events.get(key)
        if queue is None:
            queue = deque()
            self._rate_events[key] = queue
        while queue and queue[0] <= cutoff:
            queue.popleft()
        if len(queue) >= self._rate_limit:
            return False
        queue.append(now)
        if len(self._rate_events) > 1024:
            for k in [k for k, q in self._rate_events.items() if not q or q[-1] <= cutoff][:512]:
                self._rate_events.pop(k, None)
        return True

    @staticmethod
    def _utf16_slice(text: str, offset: Any, length: Any) -> str:
        if not isinstance(offset, int) or not isinstance(length, int) or isinstance(offset, bool) or isinstance(length, bool):
            return ""
        if offset < 0 or length <= 0:
            return ""
        try:
            raw = text.encode("utf-16-le")
            return raw[offset * 2:(offset + length) * 2].decode("utf-16-le", errors="ignore")
        except Exception:
            return ""

    def _mentioned(self, message: dict[str, Any], text: str) -> bool:
        uname = self._bot_username.lower()
        entities = []
        for key in ("entities", "caption_entities"):
            value = message.get(key)
            if isinstance(value, list):
                entities.extend(e for e in value if isinstance(e, dict))
        for entity in entities:
            etype = entity.get("type")
            if etype == "text_mention":
                user = entity.get("user") if isinstance(entity.get("user"), dict) else {}
                if self._telegram_bot_id is not None and user.get("id") == self._telegram_bot_id:
                    return True
                if uname and str(user.get("username") or "").lstrip("@").lower() == uname:
                    return True
            elif etype == "mention":
                sliced = self._utf16_slice(text, entity.get("offset"), entity.get("length"))
                if uname and sliced.lstrip("@").lower() == uname:
                    return True
                if not uname and sliced.startswith("@"):
                    return True
        if uname and re.search(rf"(?<![\w@])@{re.escape(uname)}(?![\w])", text or "", flags=re.IGNORECASE):
            return True
        return False

    def _is_reply_to_bot(self, message: dict[str, Any]) -> bool:
        reply = message.get("reply_to_message")
        if not isinstance(reply, dict):
            return False
        sender = reply.get("from")
        if not isinstance(sender, dict):
            return False
        if self._is_bot_sender(sender):
            return True
        if self._telegram_bot_id is not None and sender.get("id") == self._telegram_bot_id:
            return True
        uname = self._bot_username.lower()
        if uname and str(sender.get("username") or "").lstrip("@").lower() == uname:
            return True
        if not self._group_rules_active() and sender.get("is_bot") is True:
            return True
        return False

    def _strip_bot_mention(self, text: str) -> str:
        uname = self._bot_username
        if not uname:
            return text
        cleaned = re.sub(rf"(?<![\w@])@{re.escape(uname)}(?![\w])", "", text, flags=re.IGNORECASE)
        cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
        return cleaned.strip()

    def _command_for_other_bot(self, text: str) -> bool:
        if not text.startswith("/"):
            return False
        head = text.split(None, 1)[0]
        target = head[1:].split("@", 1)[1].strip().lower() if "@" in head[1:] else ""
        uname = self._bot_username.lower()
        return bool(target and uname and target != uname)

    # -- allowlist ----------------------------------------------------------
    def _notify_unauthorized(self, kind: str, user_id: Any, chat_id: Any, sender: Any) -> None:
        """Report an unauthorized attempt to an optional owner callback (ids only, no content)."""
        if not callable(self.on_unauthorized):
            return
        if not isinstance(user_id, int) or isinstance(user_id, bool):
            return
        if not isinstance(chat_id, int) or isinstance(chat_id, bool):
            return
        info = sender if isinstance(sender, dict) else {}
        entry = {
            "kind": kind,
            "user_id": user_id,
            "chat_id": chat_id,
            "username": str(info.get("username") or "")[:64],
            "first_name": str(info.get("first_name") or "")[:128],
            "last_name": str(info.get("last_name") or "")[:128],
            "seen_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        try:
            self.on_unauthorized(entry)
        except Exception as exc:
            logger.warning("telegram: on_unauthorized callback failed (%s)", type(exc).__name__)

    def is_authorized(self, user_id: Any, chat_id: Any) -> bool:
        if not isinstance(user_id, int) or isinstance(user_id, bool):
            return False
        if not isinstance(chat_id, int) or isinstance(chat_id, bool):
            return False
        return (user_id in self.config.allowed_users or chat_id in self.config.allowed_chats
                or user_id in self._paired_users or chat_id in self._paired_chats)

    # -- polling ------------------------------------------------------------
    def _dispatch(self, update: dict[str, Any]) -> None:
        task = asyncio.create_task(self._safe_handle(update))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _safe_handle(self, update: dict[str, Any]) -> None:
        try:
            await self.handle_update(update)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # never let one bad update stop polling
            logger.error(
                "telegram: update handling failed (%s: %s)",
                type(exc).__name__,
                self._sanitize(str(exc))[:300],
            )

    async def poll_once(self) -> int:
        updates = await self.client.get_updates(offset=self._offset, timeout=self.config.poll_timeout)
        max_id: int | None = None
        dispatched = 0
        for update in updates:
            if not isinstance(update, dict):
                continue
            update_id = update.get("update_id")
            if isinstance(update_id, int) and not isinstance(update_id, bool):
                if self._offset is not None and update_id < self._offset:
                    continue
                if max_id is None or update_id > max_id:
                    max_id = update_id
            self._dispatch(update)
            dispatched += 1
        if max_id is not None:
            self._offset = max_id + 1
            self._save_state()
        return dispatched

    async def wait_idle(self) -> None:
        while True:
            pending = list(self._tasks)
            if not pending:
                return
            await asyncio.gather(*pending, return_exceptions=True)

    async def run(self, *, once: bool = False) -> None:
        try:
            if once:
                try:
                    await self.poll_once()
                except TelegramError as exc:
                    if exc.code in (401, 403, 404):
                        raise TelegramFatalError(exc.message, code=exc.code) from None
                    raise
                await self.wait_idle()
                return
            backoff = 0.0
            while not self._stop.is_set():
                try:
                    count = await self.poll_once()
                    backoff = 0.0
                    if count == 0:
                        await self._sleep(0.05)
                except asyncio.CancelledError:
                    raise
                except TelegramError as exc:
                    if exc.code in (401, 403, 404):
                        raise TelegramFatalError(exc.message, code=exc.code) from None
                    backoff = min(15.0, backoff * 2 if backoff else 1.0)
                    logger.warning("telegram: polling failed (%s); retrying in %.1fs", exc.message[:200], backoff)
                    await self._sleep(backoff)
                except Exception as exc:
                    logger.error("telegram: unexpected polling error (%s)", type(exc).__name__)
                    await self._sleep(1.0)
        finally:
            await self.close()

    async def _sleep(self, delay: float) -> None:
        with suppress(asyncio.TimeoutError):
            await asyncio.wait_for(self._stop.wait(), timeout=delay)

    def request_stop(self) -> None:
        self._stop.set()

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._stop.set()
        for task in list(self._tasks):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)
        self._tasks.clear()
        for entry in list(self._pending.values()):
            if not entry.future.done():
                entry.future.cancel()
        self._pending.clear()
        await self.client.close()

    # -- update handling ----------------------------------------------------
    async def handle_update(self, update: dict[str, Any]) -> None:
        if not isinstance(update, dict):
            return
        if "callback_query" in update:
            await self._handle_callback(update.get("callback_query") or {})
            return
        message = update.get("message") or update.get("edited_message")
        if not isinstance(message, dict):
            return
        chat = message.get("chat") or {}
        sender = message.get("from") or {}
        chat_id = chat.get("id") if isinstance(chat, dict) else None
        user_id = sender.get("id") if isinstance(sender, dict) else None
        if not isinstance(chat_id, int) or isinstance(chat_id, bool) or not isinstance(user_id, int) or isinstance(user_id, bool):
            return
        if not isinstance(sender, dict):
            sender = {}
        # Never answer other bots or our own messages (loop prevention).
        if self._is_bot_sender(sender):
            return
        message_id = message.get("message_id")
        if self._is_duplicate_message(chat_id, message_id if isinstance(message_id, int) else None):
            return
        chat_type = str(chat.get("type") or "").lower() if isinstance(chat, dict) else ""
        is_group = chat_type in GROUP_CHAT_TYPES or (not chat_type and chat_id < 0)
        raw_thread = message.get("message_thread_id")
        thread_id = raw_thread if isinstance(raw_thread, int) and not isinstance(raw_thread, bool) else None
        reply_id = message_id if is_group and isinstance(message_id, int) and not isinstance(message_id, bool) else None
        if not self.is_authorized(user_id, chat_id):
            raw_pair_text = message.get("text")
            if (isinstance(raw_pair_text, str) and raw_pair_text.strip().lower().startswith("/pair")
                    and self.pairing is not None and isinstance(chat_id, int) and chat_id > 0):
                ok, _info = self.pairing.redeem(raw_pair_text, user_id, chat_id=chat_id, platform="telegram")
                if ok:
                    self._paired_users.add(user_id)
                    self._paired_chats.add(chat_id)
                    if self.on_pair is not None:
                        try:
                            self.on_pair(user_id, chat_id)
                        except Exception as exc:
                            logger.warning("telegram: on_pair callback failed (%s)", type(exc).__name__)
                    await self._send_safe(chat_id, "تم ربط المحادثة بنجاح ✓", thread_id=thread_id,
                                          reply_to_message_id=reply_id)
                    return
                await self._send_safe(chat_id, "رمز الربط غير صالح أو منتهي.", thread_id=thread_id,
                                      reply_to_message_id=reply_id)
                return
            # ignore silently; log only ids (never message content) so the owner can
            # find their numeric chat id when setting up the allowlist
            logger.info("telegram: ignored message from unauthorized user=%s chat=%s", user_id, chat_id)
            self._notify_unauthorized("message", user_id, chat_id, sender)
            if (self.pairing is not None and str(chat_type).lower() not in GROUP_CHAT_TYPES
                    and isinstance(chat_id, int) and chat_id > 0 and isinstance(user_id, int) and user_id > 0):
                try:
                    self.pairing.issue(user_id, chat_id, platform="telegram")
                except Exception:
                    pass
            return
        text = message.get("text")
        media_obj = None
        media_kind = ""
        for _kind in ("voice", "audio", "video_note"):
            candidate = message.get(_kind)
            if isinstance(candidate, dict):
                media_obj, media_kind = candidate, _kind
                break
        if (not isinstance(text, str) or not text.strip()) and media_obj is not None:
            if is_group:
                if self._group_rules_active() and not self._is_reply_to_bot(message):
                    return
            if not self._rate_allowed(chat_id, user_id):
                return
            await self._handle_audio_message(chat_id, user_id, media_obj, media_kind,
                                             thread_id=thread_id, reply_to_message_id=reply_id)
            return
        if not isinstance(text, str) or not text.strip():
            if is_group:
                if self._group_rules_active() and not (self._mentioned(message, "") or self._is_reply_to_bot(message)):
                    return
            if not self._rate_allowed(chat_id, user_id):
                return
            await self._send_safe(chat_id, "أرسل رسالة نصية فقط حاليًا.", thread_id=thread_id,
                                  reply_to_message_id=reply_id)
            return
        text = text.strip()
        if is_group:
            if self._command_for_other_bot(text):
                return
            is_command = text.startswith("/")
            if not is_command and self._group_rules_active():
                mentioned = self._mentioned(message, text)
                replied = self._is_reply_to_bot(message)
                if not (mentioned or replied):
                    return
                text = self._strip_bot_mention(text)
                if not text:
                    if not self._rate_allowed(chat_id, user_id):
                        return
                    await self._send_safe(chat_id, "نعم؟", thread_id=thread_id, reply_to_message_id=reply_id)
                    return
        if not self._rate_allowed(chat_id, user_id):
            return
        if text.startswith("/"):
            await self._handle_command(chat_id, user_id, text, thread_id=thread_id,
                                       reply_to_message_id=reply_id)
            return
        async with self._chat_lock(chat_id):
            await self._handle_chat_message(chat_id, user_id, text, thread_id=thread_id,
                                            reply_to_message_id=reply_id)

    async def _handle_audio_message(self, chat_id: int, user_id: int, media: dict[str, Any], kind: str, *,
                                    thread_id: int | None = None,
                                    reply_to_message_id: int | None = None) -> None:
        settings = getattr(self.container, "settings", {}) or {}
        try:
            from kai_tools.media import stt_configured, transcribe_audio_bytes
        except Exception:
            stt_configured = lambda s: False  # type: ignore
            transcribe_audio_bytes = None  # type: ignore
        if not stt_configured(settings):
            await self._send_safe(
                chat_id,
                "نسخ الرسائل الصوتية غير مفعّل: اضبط media_providers.stt (base_url وapi_key) أولاً · "
                "Voice transcription is not configured (media_providers.stt base_url/api_key).",
                thread_id=thread_id, reply_to_message_id=reply_to_message_id,
            )
            return
        file_id = media.get("file_id")
        if not isinstance(file_id, str) or not file_id.strip():
            await self._send_safe(chat_id, "تعذر قراءة الملف الصوتي (معرّف الملف مفقود). · Missing audio file id.",
                                  thread_id=thread_id, reply_to_message_id=reply_to_message_id)
            return
        declared = media.get("file_size")
        if isinstance(declared, int) and declared > 20 * 1024 * 1024:
            await self._send_safe(chat_id, "الملف الصوتي أكبر من الحد المسموح (20MB). · Audio file is too large (max 20MB).",
                                  thread_id=thread_id, reply_to_message_id=reply_to_message_id)
            return
        try:
            raw, fname = await self.client.download_file(file_id, max_bytes=20 * 1024 * 1024)
        except Exception as exc:
            msg = self._sanitize(getattr(exc, "message", None) or str(exc) or "download failed")[:160]
            await self._send_safe(chat_id, f"تعذر تنزيل الملف الصوتي: {msg} · Could not download audio.",
                                  thread_id=thread_id, reply_to_message_id=reply_to_message_id)
            return
        mime = str(media.get("mime_type") or ("audio/ogg" if kind == "voice" else "audio/mpeg"))
        try:
            if transcribe_audio_bytes is not None:
                result = await transcribe_audio_bytes(settings, raw, filename=fname or f"{kind}.ogg",
                                                      mime=mime)
            else:
                result = {"ok": False, "error": "stt tool unavailable", "text": ""}
        except Exception as exc:
            result = {"ok": False, "error": type(exc).__name__, "text": ""}
        if not result.get("ok"):
            err = self._sanitize(str(result.get("error") or "transcription failed"))[:160]
            await self._send_safe(chat_id, f"تعذر نسخ الرسالة الصوتية: {err} · Voice transcription failed.",
                                  thread_id=thread_id, reply_to_message_id=reply_to_message_id)
            return
        transcript = str(result.get("text") or "").strip()
        if not transcript:
            await self._send_safe(chat_id, "لم يُنتج النسخ الصوتي أي نص. · Transcription returned no text.",
                                  thread_id=thread_id, reply_to_message_id=reply_to_message_id)
            return
        text = f"[رسالة صوتية منسوخة · voice transcript]\n{transcript}"
        await self._handle_chat_message(chat_id, user_id, text, thread_id=thread_id,
                                        reply_to_message_id=reply_to_message_id)

    async def _handle_command(self, chat_id: int, user_id: int, text: str, *,
                              thread_id: int | None = None,
                              reply_to_message_id: int | None = None) -> None:
        head = text.split(None, 1)[0]
        command = head[1:].split("@", 1)[0].lower()
        if command == "start":
            await self._send_safe(
                chat_id,
                "👋 مرحبًا بك في KAI على تلغرام.\n"
                f"معرّف هذه المحادثة: {chat_id}\n"
                "أرسل رسالتك مباشرة وسأعمل عليها على جهازك. أي عملية كتابة أو تشغيل أو حذف "
                "ستظهر لك كطلب موافقة بأزرار «موافقة» و«رفض» قبل تنفيذها.\n\n"
                "الأوامر: /new لمحادثة جديدة، /help للمساعدة.",
                thread_id=thread_id, reply_to_message_id=reply_to_message_id,
            )
        elif command == "help":
            await self._send_safe(
                chat_id,
                "مساعدة KAI:\n"
                "/start — الترحيب ومعرّف المحادثة\n"
                "/new — بدء محادثة جديدة (السابقة تبقى محفوظة في سجل KAI)\n"
                "/help — هذه المساعدة\n\n"
                "أرسل أي نص لبدء العمل. العمليات الحساسة تتطلب موافقتك الصريحة من حسابك عبر الأزرار.",
                thread_id=thread_id, reply_to_message_id=reply_to_message_id,
            )
        elif command == "new":
            async with self._chat_lock(chat_id):
                self.start_new_session(chat_id, thread_id)
            await self._send_safe(chat_id, "بدأنا محادثة جديدة. اكتب رسالتك وسأبدأ من سياق نظيف.",
                                  thread_id=thread_id, reply_to_message_id=reply_to_message_id)
        else:
            await self._send_safe(chat_id, "أمر غير معروف. اكتب /help لعرض الأوامر المتاحة.",
                                  thread_id=thread_id, reply_to_message_id=reply_to_message_id)

    async def _handle_chat_message(self, chat_id: int, user_id: int, text: str, *,
                                   thread_id: int | None = None,
                                   reply_to_message_id: int | None = None) -> None:
        session_id = self.session_for(chat_id, thread_id)
        tokens: list[str] = []
        content = ""
        errors: list[str] = []
        cancelled = False

        async def approval_cb(req: Any) -> bool:
            return await self._request_approval(
                chat_id, user_id, req, thread_id=thread_id,
                reply_to_message_id=reply_to_message_id,
            )

        effective_bot_id = self._bot_profile_id
        if effective_bot_id:
            bots = getattr(self.container, "bots", None)
            if bots is not None:
                try:
                    bots.resolve_bot(effective_bot_id)
                except Exception:
                    # Linked KAI bot disappeared: fall back to the default bot.
                    effective_bot_id = None
        chat_kwargs: dict[str, Any] = {
            "approval_callback": approval_cb,
            "agent_mode": True,
            "auto_approve": set(),  # explicit Telegram approval for every write/execute/dangerous action
        }
        if effective_bot_id:
            chat_kwargs["bot_id"] = effective_bot_id
        try:
            async for event in self.container.run_chat(session_id, text, **chat_kwargs):
                kind = event.get("type")
                if kind == "token":
                    tokens.append(str(event.get("text") or ""))
                elif kind == "done":
                    content = str(event.get("content") or "".join(tokens))
                elif kind == "error":
                    errors.append(str(event.get("message") or event.get("code") or "error"))
                elif kind == "cancelled":
                    cancelled = True
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error(
                "telegram: turn failed (%s: %s)", type(exc).__name__, self._sanitize(str(exc))[:300]
            )
            await self._send_safe(chat_id, "حدث خطأ أثناء تنفيذ الطلب. حاول مرة أخرى.",
                                  thread_id=thread_id, reply_to_message_id=reply_to_message_id)
            return

        if not content:
            if errors:
                logger.warning("telegram: turn finished with errors (%s)", self._sanitize("; ".join(errors))[:300])
                content = "تعذر إكمال الطلب حاليًا. حاول مرة أخرى."
            elif cancelled:
                content = "أُلغيت العملية."
            else:
                content = "تم."
        await self._send_long(chat_id, self._sanitize(content), thread_id=thread_id,
                              reply_to_message_id=reply_to_message_id)

    # -- approvals ----------------------------------------------------------
    def _build_approval_message(self, req: Any, approval_id: str) -> tuple[str, dict[str, Any]]:
        arguments = getattr(req, "arguments", None)
        if not isinstance(arguments, dict):
            arguments = {}
        safe_args = self._sanitize_value(arguments)
        try:
            args_json = json.dumps(safe_args, ensure_ascii=False, indent=2)
        except Exception:
            args_json = str(safe_args)
        if len(args_json) > 1600:
            args_json = args_json[:1600] + "\n…"
        tool = self._sanitize(str(getattr(req, "tool", "tool") or "tool"))[:80]
        level = self._sanitize(str(getattr(req, "level", "") or ""))[:40]
        # Build the summary from the already-sanitised arguments; the engine's raw
        # summary includes unredacted values (e.g. api_key=...).
        summary_parts: list[str] = []
        for key, value in safe_args.items():
            rendered = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            if len(rendered) > 160:
                rendered = rendered[:157] + "..."
            summary_parts.append(f"{key}={rendered}")
        if summary_parts:
            summary = f"{tool}(" + ", ".join(summary_parts) + ")"
        else:
            summary = self._sanitize(str(getattr(req, "summary", "") or ""))
        if len(summary) > 600:
            summary = summary[:600] + "…"
        text = (
            "🔐 طلب موافقة على إجراء\n\n"
            f"الأداة: {tool}\n"
            f"المستوى: {level}\n"
            f"الوصف: {summary}\n\n"
            f"المعاملات:\n{args_json}\n\n"
            f"اضغط «موافقة» للتنفيذ أو «رفض» للإلغاء. تنتهي المهلة بعد {int(self.config.approval_timeout)} ثانية "
            "وتُعدّ انتهاءً للمهلة رفضًا."
        )
        if utf16_len(text) > APPROVAL_TEXT_LIMIT:
            text = text[: APPROVAL_TEXT_LIMIT - 20].rstrip() + "\n…"
        keyboard = {
            "inline_keyboard": [[
                {"text": "✅ موافقة", "callback_data": f"apr:ok:{approval_id}"},
                {"text": "❌ رفض", "callback_data": f"apr:no:{approval_id}"},
            ]]
        }
        return text, keyboard

    async def _finalize_approval_message(self, entry: PendingApproval, status_text: str) -> None:
        if not isinstance(entry.message_id, int):
            return
        try:
            await self.client.edit_message_text(
                entry.chat_id,
                entry.message_id,
                self._sanitize(status_text),
                reply_markup={"inline_keyboard": []},
            )
        except Exception as exc:
            logger.warning("telegram: could not update approval message (%s)", type(exc).__name__)

    async def _request_approval(self, chat_id: int, user_id: int, req: Any, *,
                                thread_id: int | None = None,
                                reply_to_message_id: int | None = None) -> bool:
        approval_id = uuid.uuid4().hex[:12]
        text, keyboard = self._build_approval_message(req, approval_id)
        extra: dict[str, Any] = {}
        if thread_id is not None:
            extra["message_thread_id"] = thread_id
        if reply_to_message_id is not None:
            extra["reply_to_message_id"] = reply_to_message_id
        try:
            sent = await self.client.send_message(chat_id, text, reply_markup=keyboard, **extra)
        except Exception as exc:
            logger.error("telegram: could not send approval request (%s)", type(exc).__name__)
            return False
        message_id = sent.get("message_id") if isinstance(sent, dict) else None
        loop = asyncio.get_running_loop()
        future: "asyncio.Future[bool]" = loop.create_future()
        entry = PendingApproval(
            approval_id=approval_id,
            chat_id=chat_id,
            message_id=message_id if isinstance(message_id, int) else None,
            user_id=user_id,
            future=future,
        )
        self._pending[approval_id] = entry
        status_text = "❌ تم رفض الطلب."
        try:
            try:
                approved = bool(await asyncio.wait_for(future, timeout=self.config.approval_timeout))
            except asyncio.TimeoutError:
                approved = False
                status_text = "⏰ انتهت المهلة — تم رفض الطلب."
            except asyncio.CancelledError:
                with suppress(BaseException):
                    await asyncio.shield(self._finalize_approval_message(entry, "⚠️ أُلغي الطلب."))
                raise
            else:
                status_text = "✅ تمت الموافقة على الطلب." if approved else "❌ تم رفض الطلب."
            await self._finalize_approval_message(entry, status_text)
            return approved
        finally:
            self._pending.pop(approval_id, None)
            if not future.done():
                future.cancel()

    async def _answer_callback(self, callback_query_id: Any, text: str) -> None:
        if not callback_query_id:
            return
        try:
            await self.client.answer_callback_query(str(callback_query_id), text=text)
        except Exception as exc:
            logger.warning("telegram: answerCallbackQuery failed (%s)", type(exc).__name__)

    async def _handle_callback(self, cq: dict[str, Any]) -> None:
        if not isinstance(cq, dict):
            return
        cq_id = cq.get("id")
        data = cq.get("data")
        sender = cq.get("from") or {}
        user_id = sender.get("id") if isinstance(sender, dict) else None
        message = cq.get("message") or {}
        chat = message.get("chat") if isinstance(message, dict) else {}
        chat_id = chat.get("id") if isinstance(chat, dict) else None

        if not self.is_authorized(user_id, chat_id):
            logger.info("telegram: ignored callback from unauthorized user=%s chat=%s", user_id, chat_id)
            self._notify_unauthorized("callback", user_id, chat_id, sender)
            await self._answer_callback(cq_id, "غير مصرح لك")
            return
        if not isinstance(data, str):
            await self._answer_callback(cq_id, "طلب غير معروف")
            return
        parts = data.split(":")
        if len(parts) != 3 or parts[0] != "apr" or parts[1] not in ("ok", "no"):
            await self._answer_callback(cq_id, "طلب غير معروف")
            return
        approval_id = parts[2]
        entry = self._pending.get(approval_id)
        if entry is None:
            await self._answer_callback(cq_id, "انتهت مهلة الطلب أو لم يعد صالحًا")
            return
        if entry.user_id != user_id:
            await self._answer_callback(cq_id, "غير مصرح لك")
            return
        if entry.future.done():
            await self._answer_callback(cq_id, "تم البت في الطلب مسبقًا")
            return
        approved = parts[1] == "ok"
        entry.future.set_result(approved)
        await self._answer_callback(cq_id, "تمت الموافقة" if approved else "تم الرفض")

    # -- sending ------------------------------------------------------------
    async def _send_safe(self, chat_id: int, text: str, *, thread_id: int | None = None,
                         reply_to_message_id: int | None = None) -> None:
        try:
            await self._send_long(chat_id, text, thread_id=thread_id,
                                  reply_to_message_id=reply_to_message_id)
        except Exception as exc:
            logger.warning("telegram: sendMessage failed (%s)", type(exc).__name__)

    async def _send_long(self, chat_id: int, text: str, *, thread_id: int | None = None,
                         reply_to_message_id: int | None = None) -> None:
        safe = self._sanitize(text)
        for index, chunk in enumerate(split_message(safe, MAX_TELEGRAM_TEXT)):
            extra: dict[str, Any] = {}
            if thread_id is not None:
                extra["message_thread_id"] = thread_id
            if index == 0 and reply_to_message_id is not None:
                extra["reply_to_message_id"] = reply_to_message_id
            await self.client.send_message(chat_id, chunk, **extra)


async def run_bridge(
    container: Any,
    config: TelegramConfig,
    *,
    client: TelegramClient | None = None,
    state_path: str | Path | None = None,
    once: bool = False,
    on_unauthorized: Callable[[dict[str, Any]], None] | None = None,
) -> None:
    """Create and run the Telegram bridge until stopped (or one poll when ``once``)."""
    bridge = TelegramBridge(
        container, config, client=client, state_path=state_path, on_unauthorized=on_unauthorized,
    )
    logger.info(
        "telegram bridge starting: allowed_users=%d allowed_chats=%d",
        len(config.allowed_users), len(config.allowed_chats),
    )
    if config.allowlist_empty:
        logger.warning(
            "telegram allowlist is empty: every message will be ignored until you add "
            "--allow-user / --allow-chat or KAI_TELEGRAM_ALLOWED_USERS / KAI_TELEGRAM_ALLOWED_CHATS"
        )
    try:
        await bridge.run(once=once)
    finally:
        await bridge.close()
