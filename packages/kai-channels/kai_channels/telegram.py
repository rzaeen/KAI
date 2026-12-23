"""Real Telegram channel adapter backed by the native long-polling bridge.

The adapter owns ``<data_dir>/telegram.json`` (atomic writes via
``ChannelConfigStore``), manages the bridge task lifecycle inside the running
API process, remembers bot identity from ``getMe``, and records a bounded list
of unauthorized access attempts for the owner to approve. The bot token is
never included in status, test results, errors or logs.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from pathlib import Path
from typing import Any, Callable

from kai_telegram import (
    TelegramBridge,
    TelegramClient,
    TelegramConfig,
    TelegramError,
    TelegramFatalError,
    redact_text,
    sanitize_display_text,
)

from .base import ChannelConfigError
from .store import TOKEN_RE, ChannelConfigStore

logger = logging.getLogger("kai_channels")

MAX_PENDING_REQUESTS = 20
STATE_FILENAME = "telegram_state.json"


class TelegramAdapter:
    id = "telegram"
    name = "Telegram"
    description = "بوت تلغرام أصلي عبر long polling مع قائمة سماح وموافقات بأزرار."

    available = True

    def __init__(
        self,
        container: Any,
        *,
        data_dir: str | Path | None = None,
        store: ChannelConfigStore | None = None,
        client_factory: Callable[[str], TelegramClient] | None = None,
    ) -> None:
        self.container = container
        base = Path(data_dir) if data_dir is not None else Path(getattr(container, "data_dir", "."))
        self.data_dir = base
        self.store = store or ChannelConfigStore(base)
        self.client_factory = client_factory
        self._task: asyncio.Task[Any] | None = None
        self._bridge: TelegramBridge | None = None
        self._running = False
        self._last_error = ""
        self._bot_info: dict[str, Any] = {}
        self._pending: list[dict[str, Any]] = []
        self._lock: asyncio.Lock | None = None
        self._lock_loop: asyncio.AbstractEventLoop | None = None

    # -- helpers ------------------------------------------------------------
    def _lock_for_loop(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._lock is None or self._lock_loop is not loop:
            self._lock = asyncio.Lock()
            self._lock_loop = loop
        return self._lock

    def _sanitize_error(self, exc: Exception, token: str = "") -> str:
        text = getattr(exc, "message", None) or str(exc) or type(exc).__name__
        return sanitize_display_text(
            redact_text(str(text), token),
            secret=token,
            workspace=str(getattr(self.container, "workspace", "") or ""),
            data_dir=str(self.data_dir),
            home=str(Path.home()),
        )[:300]

    def _make_client(self, token: str) -> TelegramClient:
        if self.client_factory is not None:
            return self.client_factory(token)
        return TelegramClient(token)

    def _config(self) -> tuple[dict[str, Any], list[str]]:
        return self.store.load()

    # -- state properties ---------------------------------------------------
    @property
    def configured(self) -> bool:
        cfg, _ = self._config()
        return bool(cfg.get("token"))

    @property
    def configured_enabled(self) -> bool:
        cfg, _ = self._config()
        return bool(cfg.get("enabled", False))

    @property
    def token_set(self) -> bool:
        return self.configured

    @property
    def enabled(self) -> bool:
        cfg, _ = self._config()
        return bool(cfg.get("enabled", False) and cfg.get("token"))

    @property
    def running(self) -> bool:
        return bool(self._running and self._task is not None and not self._task.done())

    # -- unauthorized attempts ---------------------------------------------
    def _on_unauthorized(self, entry: dict[str, Any]) -> None:
        if not isinstance(entry, dict):
            return
        item = {
            "kind": str(entry.get("kind") or "message"),
            "user_id": entry.get("user_id"),
            "chat_id": entry.get("chat_id"),
            "username": str(entry.get("username") or "")[:64],
            "first_name": str(entry.get("first_name") or "")[:128],
            "last_name": str(entry.get("last_name") or "")[:128],
            "seen_at": str(entry.get("seen_at") or ""),
        }
        key = (item["user_id"], item["chat_id"])
        self._pending = [p for p in self._pending if (p.get("user_id"), p.get("chat_id")) != key]
        self._pending.append(item)
        if len(self._pending) > MAX_PENDING_REQUESTS:
            self._pending = self._pending[-MAX_PENDING_REQUESTS:]

    def pending_requests(self) -> list[dict[str, Any]]:
        return [dict(p) for p in self._pending]

    def _clear_pending(self, user_id: int | None = None, chat_id: int | None = None) -> None:
        if user_id is None and chat_id is None:
            self._pending.clear()
            return
        def matches(p: dict[str, Any]) -> bool:
            return ((user_id is not None and p.get("user_id") == user_id)
                    or (chat_id is not None and p.get("chat_id") == chat_id))
        self._pending = [p for p in self._pending if not matches(p)]

    # -- status -------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        cfg, errors = self._config()
        token_set = bool(cfg.get("token"))
        configured_enabled = bool(cfg.get("enabled", False))
        enabled = bool(configured_enabled and token_set)
        last_error = self._last_error
        if not last_error and errors:
            last_error = errors[0]
        data: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "available": True,
            "configured": token_set,
            "enabled": enabled,
            "running": self.running,
            "token_set": token_set,
            "configured_enabled": configured_enabled,
            "bot_username": self._bot_info.get("username") or None,
            "bot_name": self._bot_info.get("first_name") or None,
            "bot_id": self._bot_info.get("id"),
            "allowed_users": list(cfg.get("allowed_users") or []),
            "allowed_chats": list(cfg.get("allowed_chats") or []),
            "allowlist_empty": not (cfg.get("allowed_users") or cfg.get("allowed_chats")),
            "pending_requests": self.pending_requests(),
            "last_error": last_error or None,
        }
        return data

    # -- lifecycle ----------------------------------------------------------
    async def _run_bridge(self, token: str, cfg: dict[str, Any]) -> None:
        client: TelegramClient | None = None
        try:
            client = self._make_client(token)
            try:
                me = await asyncio.wait_for(client.get_me(), timeout=15.0)
                if isinstance(me, dict) and me.get("id") is not None:
                    self._bot_info = {
                        "username": str(me.get("username") or ""),
                        "first_name": str(me.get("first_name") or ""),
                        "id": me.get("id"),
                    }
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._last_error = self._sanitize_error(exc, token)
                if isinstance(exc, TelegramError) and getattr(exc, "code", None) in (401, 403, 404):
                    return
            telegram_cfg = TelegramConfig(
                token=token,
                allowed_users=frozenset(cfg.get("allowed_users") or []),
                allowed_chats=frozenset(cfg.get("allowed_chats") or []),
                poll_timeout=float(cfg.get("poll_timeout", 30.0)),
                approval_timeout=float(cfg.get("approval_timeout", 300.0)),
            )
            bridge = TelegramBridge(
                self.container,
                telegram_cfg,
                client=client,
                state_path=self.data_dir / STATE_FILENAME,
                on_unauthorized=self._on_unauthorized,
            )
            self._bridge = bridge
            logger.info(
                "telegram channel starting: allowed_users=%d allowed_chats=%d",
                len(telegram_cfg.allowed_users), len(telegram_cfg.allowed_chats),
            )
            await bridge.run()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._last_error = self._sanitize_error(exc, token)
            logger.error("telegram channel stopped with error (%s)", self._last_error[:200])
        finally:
            if self._bridge is not None:
                with suppress(Exception):
                    await self._bridge.close()
            elif client is not None:
                with suppress(Exception):
                    await client.close()
            self._bridge = None
            self._running = False
            if self._task is asyncio.current_task():
                self._task = None

    async def _start_inner(self) -> bool:
        cfg, errors = self._config()
        token = str(cfg.get("token") or "")
        if not token:
            self._last_error = errors[0] if errors else "Telegram token is not configured"
            return False
        if not TOKEN_RE.match(token):
            self._last_error = "Telegram bot token format is invalid"
            return False
        if self.running:
            return True
        self._last_error = ""
        self._running = True
        self._task = asyncio.create_task(self._run_bridge(token, cfg))
        return True

    async def start(self) -> None:
        async with self._lock_for_loop():
            await self._start_inner()

    async def _stop_inner(self) -> None:
        task = self._task
        bridge = self._bridge
        if bridge is not None:
            with suppress(Exception):
                bridge.request_stop()
        if task is not None and not task.done():
            task.cancel()
            try:
                await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), timeout=5.0)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                pass
        self._running = False
        self._task = None
        self._bridge = None

    async def stop(self) -> None:
        async with self._lock_for_loop():
            await self._stop_inner()

    # -- configuration operations ------------------------------------------
    async def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        async with self._lock_for_loop():
            before, _ = self._config()
            cfg = self.store.update(patch or {})
            if str(before.get("token") or "") != str(cfg.get("token") or ""):
                self._bot_info = {}
                self._pending.clear()
            if self.running:
                await self._stop_inner()
            self._last_error = ""
            if cfg.get("enabled") and cfg.get("token"):
                await self._start_inner()
            return self.status()

    async def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        return await self.update_config(patch)

    async def test(self, token: str | None = None) -> dict[str, Any]:
        saved, _ = self._config()
        saved_token = str(saved.get("token") or "")
        credential = saved_token
        if isinstance(token, str) and token.strip():
            credential = token.strip()
        result = {"ok": False, "bot_username": None, "bot_name": None, "bot_id": None, "error": None}
        if not credential:
            result["error"] = "Telegram token is not configured"
            return result
        if not TOKEN_RE.match(credential):
            result["error"] = "Telegram bot token format is invalid"
            return result
        client: TelegramClient | None = None
        try:
            client = self._make_client(credential)
            me = await asyncio.wait_for(client.get_me(), timeout=15.0)
            if not isinstance(me, dict) or me.get("id") is None:
                result["error"] = "Telegram getMe returned an unexpected response"
                return result
            username = str(me.get("username") or "")
            first_name = str(me.get("first_name") or "")
            bot_id = me.get("id")
            result.update({
                "ok": True,
                "bot_username": username or None,
                "bot_name": first_name or None,
                "bot_id": bot_id,
                "error": None,
            })
            if credential == saved_token:
                self._bot_info = {"username": username, "first_name": first_name, "id": bot_id}
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            result["error"] = self._sanitize_error(exc, credential)
        finally:
            if client is not None:
                with suppress(Exception):
                    await client.close()
        return result

    async def allow(self, *, user_id: int | None = None, chat_id: int | None = None) -> dict[str, Any]:
        async with self._lock_for_loop():
            if user_id is None and chat_id is None:
                raise ChannelConfigError("user_id or chat_id is required")
            for value, label in ((user_id, "user_id"), (chat_id, "chat_id")):
                if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
                    raise ChannelConfigError(f"{label} must be an integer")
            self.store.add_allow(user_id=user_id, chat_id=chat_id)
            self._clear_pending(user_id=user_id, chat_id=chat_id)
            if self.running:
                await self._stop_inner()
            self._last_error = ""
            cfg, _ = self._config()
            if cfg.get("enabled") and cfg.get("token"):
                await self._start_inner()
            return self.status()

    async def delete(self) -> dict[str, Any]:
        async with self._lock_for_loop():
            await self._stop_inner()
            self.store.clear_token()
            self._bot_info = {}
            self._pending.clear()
            self._last_error = ""
            return self.status()
