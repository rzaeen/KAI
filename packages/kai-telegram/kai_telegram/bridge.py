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
import uuid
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

    def session_for(self, chat_id: int) -> str:
        key = str(chat_id)
        session = self._sessions.get(key)
        if not session:
            session = f"telegram-{chat_id}"
            self._sessions[key] = session
            self._save_state()
        return session

    def start_new_session(self, chat_id: int) -> str:
        """Rotate this chat to a fresh KAI session; old messages stay in history."""
        session = f"telegram-{chat_id}-{uuid.uuid4().hex[:8]}"
        self._sessions[str(chat_id)] = session
        self._save_state()
        return session

    def _chat_lock(self, chat_id: int) -> asyncio.Lock:
        lock = self._chat_locks.get(chat_id)
        if lock is None:
            lock = asyncio.Lock()
            self._chat_locks[chat_id] = lock
        return lock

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
        return user_id in self.config.allowed_users or chat_id in self.config.allowed_chats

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
        if not isinstance(chat_id, int) or not isinstance(user_id, int):
            return
        if not self.is_authorized(user_id, chat_id):
            # ignore silently; log only ids (never message content) so the owner can
            # find their numeric chat id when setting up the allowlist
            logger.info("telegram: ignored message from unauthorized user=%s chat=%s", user_id, chat_id)
            self._notify_unauthorized("message", user_id, chat_id, sender)
            return
        text = message.get("text")
        if not isinstance(text, str) or not text.strip():
            await self._send_safe(chat_id, "أرسل رسالة نصية فقط حاليًا.")
            return
        text = text.strip()
        if text.startswith("/"):
            await self._handle_command(chat_id, user_id, text)
            return
        async with self._chat_lock(chat_id):
            await self._handle_chat_message(chat_id, user_id, text)

    async def _handle_command(self, chat_id: int, user_id: int, text: str) -> None:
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
            )
        elif command == "help":
            await self._send_safe(
                chat_id,
                "مساعدة KAI:\n"
                "/start — الترحيب ومعرّف المحادثة\n"
                "/new — بدء محادثة جديدة (السابقة تبقى محفوظة في سجل KAI)\n"
                "/help — هذه المساعدة\n\n"
                "أرسل أي نص لبدء العمل. العمليات الحساسة تتطلب موافقتك الصريحة من حسابك عبر الأزرار.",
            )
        elif command == "new":
            async with self._chat_lock(chat_id):
                self.start_new_session(chat_id)
            await self._send_safe(chat_id, "بدأنا محادثة جديدة. اكتب رسالتك وسأبدأ من سياق نظيف.")
        else:
            await self._send_safe(chat_id, "أمر غير معروف. اكتب /help لعرض الأوامر المتاحة.")

    async def _handle_chat_message(self, chat_id: int, user_id: int, text: str) -> None:
        session_id = self.session_for(chat_id)
        tokens: list[str] = []
        content = ""
        errors: list[str] = []
        cancelled = False

        async def approval_cb(req: Any) -> bool:
            return await self._request_approval(chat_id, user_id, req)

        try:
            async for event in self.container.run_chat(
                session_id,
                text,
                approval_callback=approval_cb,
                agent_mode=True,
                auto_approve=set(),  # explicit Telegram approval for every write/execute/dangerous action
            ):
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
            await self._send_safe(chat_id, "حدث خطأ أثناء تنفيذ الطلب. حاول مرة أخرى.")
            return

        if not content:
            if errors:
                logger.warning("telegram: turn finished with errors (%s)", self._sanitize("; ".join(errors))[:300])
                content = "تعذر إكمال الطلب حاليًا. حاول مرة أخرى."
            elif cancelled:
                content = "أُلغيت العملية."
            else:
                content = "تم."
        await self._send_long(chat_id, self._sanitize(content))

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

    async def _request_approval(self, chat_id: int, user_id: int, req: Any) -> bool:
        approval_id = uuid.uuid4().hex[:12]
        text, keyboard = self._build_approval_message(req, approval_id)
        try:
            sent = await self.client.send_message(chat_id, text, reply_markup=keyboard)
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
    async def _send_safe(self, chat_id: int, text: str) -> None:
        try:
            await self._send_long(chat_id, text)
        except Exception as exc:
            logger.warning("telegram: sendMessage failed (%s)", type(exc).__name__)

    async def _send_long(self, chat_id: int, text: str) -> None:
        safe = self._sanitize(text)
        for chunk in split_message(safe, MAX_TELEGRAM_TEXT):
            await self.client.send_message(chat_id, chunk)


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
