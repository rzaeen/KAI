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
import re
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

from .base import ChannelConfigError, ChannelNotFoundError
from .pairing import PairingError, PairingStore
from .store import MAX_BOTS, TOKEN_RE, ChannelConfigStore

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
        # Additional registered bots (the legacy top-level config is bot "default").
        self._extra_tasks: dict[str, asyncio.Task[Any]] = {}
        self._extra_bridges: dict[str, TelegramBridge] = {}
        self._extra_clients: dict[str, TelegramClient] = {}
        self._extra_bot_info: dict[str, dict[str, Any]] = {}
        self._extra_errors: dict[str, str] = {}
        self._pairing_store: PairingStore | None = None

    @property
    def pairing(self) -> PairingStore:
        if self._pairing_store is None:
            self._pairing_store = PairingStore(Path(self.data_dir) / "pairing.db")
        return self._pairing_store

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
    def any_enabled(self) -> bool:
        cfg, _ = self._config()
        if cfg.get("enabled") and cfg.get("token"):
            return True
        return any(bool(b.get("enabled") and b.get("token")) for b in cfg.get("bots") or [])

    @property
    def running(self) -> bool:
        return bool(self._running and self._task is not None and not self._task.done())

    def _extra_running(self, bot_id: str) -> bool:
        task = self._extra_tasks.get(bot_id)
        return bool(task is not None and not task.done())

    def _public_bot(self, entry: dict[str, Any], *, is_default: bool,
                    running_override: bool | None = None) -> dict[str, Any]:
        bot_id = str(entry.get("id") or ("default" if is_default else ""))
        token = str(entry.get("token") or "")
        info = self._bot_info if is_default else self._extra_bot_info.get(bot_id, {})
        if running_override is not None:
            running = bool(running_override)
        else:
            running = self.running if is_default else self._extra_running(bot_id)
        if is_default:
            last_error = self._last_error
            if not last_error:
                _, errors = self._config()
                last_error = errors[0] if errors else ""
        else:
            last_error = self._extra_errors.get(bot_id, "")
        profile = str(entry.get("bot_profile_id") or "").strip() or None
        prefix = str(entry.get("session_prefix") or ("telegram" if is_default else f"telegram-{bot_id}"))
        last4 = token[-4:] if len(token) >= 4 else (token if token else "")
        return {
            "id": bot_id,
            "name": str(entry.get("name") or ("Default" if is_default else bot_id)),
            "is_default": bool(is_default),
            "configured": bool(token),
            "token_set": bool(token),
            "last4": last4,
            "token_last4": last4,
            "enabled": bool(entry.get("enabled") and token),
            "configured_enabled": bool(entry.get("enabled", False)),
            "running": bool(running),
            "allowed_users": list(entry.get("allowed_users") or []),
            "allowed_chats": list(entry.get("allowed_chats") or []),
            "allowlist_empty": not (entry.get("allowed_users") or entry.get("allowed_chats")),
            "poll_timeout": float(entry.get("poll_timeout", 30.0)),
            "approval_timeout": float(entry.get("approval_timeout", 300.0)),
            "bot_profile_id": profile,
            "bot_id": profile,
            "session_prefix": prefix,
            "session": prefix,
            "bot_username": info.get("username") or None,
            "bot_name": info.get("first_name") or None,
            "telegram_bot_id": info.get("id"),
            "last_error": last_error or None,
        }

    def list_bots(self) -> list[dict[str, Any]]:
        return [self._public_bot(self.store.get_default_bot(), is_default=True)] + [
            self._public_bot(entry, is_default=False) for entry in self.store.list_extra_bots()
        ]

    def bot_status(self, bot_id: str) -> dict[str, Any] | None:
        entry = self.store.get_bot(bot_id)
        if entry is None:
            return None
        return self._public_bot(entry, is_default=(bot_id == "default"))

    # -- unauthorized attempts / pairing -----------------------------------
    def _on_pair(self, user_id: int, chat_id: int) -> None:
        try:
            self.store.add_allow(user_id=user_id, chat_id=chat_id)
        except Exception:
            pass
        self._clear_pending(user_id=user_id, chat_id=chat_id)

    def issue_pairing(self, user_id: int, chat_id: int | None = None,
                      ttl_seconds: int = 600) -> dict[str, Any]:
        return self.pairing.issue(user_id, chat_id, platform="telegram", ttl_seconds=ttl_seconds)

    def list_pairings(self, include_inactive: bool = False) -> list[dict[str, Any]]:
        return self.pairing.list_codes(platform="telegram", include_inactive=include_inactive)

    def revoke_pairing(self, code_id: int) -> bool:
        return self.pairing.revoke(code_id)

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
            "last4": (str(cfg.get("token") or "")[-4:] if len(str(cfg.get("token") or "")) >= 4 else str(cfg.get("token") or "")),
            "token_last4": (str(cfg.get("token") or "")[-4:] if len(str(cfg.get("token") or "")) >= 4 else str(cfg.get("token") or "")),
            "configured_enabled": configured_enabled,
            "bot_profile_id": str(cfg.get("bot_profile_id") or "") or None,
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
                bot_username=str(self._bot_info.get("username") or ""),
                telegram_bot_id=self._bot_info.get("id") if isinstance(self._bot_info.get("id"), int) else None,
                bot_profile_id=str(cfg.get("bot_profile_id") or "") or None,
            )
            bridge = TelegramBridge(
                self.container,
                telegram_cfg,
                client=client,
                state_path=self.data_dir / STATE_FILENAME,
                on_unauthorized=self._on_unauthorized,
                bot_profile_id=str(cfg.get("bot_profile_id") or "") or None,
                bot_key="default",
                session_prefix="telegram",
                pairing=self.pairing,
                on_pair=self._on_pair,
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

    async def _run_extra_bot(self, bot_id: str, entry: dict[str, Any]) -> None:
        token = str(entry.get("token") or "")
        client: TelegramClient | None = None
        bridge: TelegramBridge | None = None
        try:
            if not token or not TOKEN_RE.match(token):
                self._extra_errors[bot_id] = "Telegram token is not configured"
                return
            self._extra_errors.pop(bot_id, None)
            client = self._make_client(token)
            self._extra_clients[bot_id] = client
            info: dict[str, Any] = {}
            try:
                me = await asyncio.wait_for(client.get_me(), timeout=15.0)
                if isinstance(me, dict) and me.get("id") is not None:
                    info = {
                        "username": str(me.get("username") or ""),
                        "first_name": str(me.get("first_name") or ""),
                        "id": me.get("id"),
                    }
                    self._extra_bot_info[bot_id] = info
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._extra_errors[bot_id] = self._sanitize_error(exc, token)
                if isinstance(exc, TelegramError) and getattr(exc, "code", None) in (401, 403, 404):
                    return
            bot_profile_id = str(entry.get("bot_profile_id") or "") or None
            session_prefix = str(entry.get("session_prefix") or f"telegram-{bot_id}")
            telegram_cfg = TelegramConfig(
                token=token,
                allowed_users=frozenset(entry.get("allowed_users") or []),
                allowed_chats=frozenset(entry.get("allowed_chats") or []),
                poll_timeout=float(entry.get("poll_timeout", 30.0)),
                approval_timeout=float(entry.get("approval_timeout", 300.0)),
                bot_username=str(info.get("username") or ""),
                telegram_bot_id=info.get("id") if isinstance(info.get("id"), int) else None,
                bot_profile_id=bot_profile_id,
            )

            def _on_extra_unauthorized(item: dict[str, Any], *, _bot_id: str = bot_id) -> None:
                if isinstance(item, dict):
                    self._on_unauthorized({**item, "bot_id": _bot_id})

            state_path = self.data_dir / f"telegram_state_{bot_id}.json"
            bridge = TelegramBridge(
                self.container,
                telegram_cfg,
                client=client,
                state_path=state_path,
                on_unauthorized=_on_extra_unauthorized,
                bot_profile_id=bot_profile_id,
                bot_key=bot_id,
                session_prefix=session_prefix,
                pairing=self.pairing,
                on_pair=self._on_pair,
            )
            self._extra_bridges[bot_id] = bridge
            logger.info(
                "telegram bot '%s' starting: allowed_users=%d allowed_chats=%d",
                bot_id, len(telegram_cfg.allowed_users), len(telegram_cfg.allowed_chats),
            )
            await bridge.run()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._extra_errors[bot_id] = self._sanitize_error(exc, token)
            logger.error("telegram bot '%s' stopped with error (%s)", bot_id, self._extra_errors[bot_id][:200])
        finally:
            if bridge is not None:
                with suppress(Exception):
                    await bridge.close()
            elif client is not None:
                with suppress(Exception):
                    await client.close()
            self._extra_bridges.pop(bot_id, None)
            self._extra_clients.pop(bot_id, None)
            if self._extra_tasks.get(bot_id) is asyncio.current_task():
                self._extra_tasks.pop(bot_id, None)

    async def _start_extra_inner(self, bot_id: str, entry: dict[str, Any]) -> bool:
        token = str(entry.get("token") or "")
        if not token:
            self._extra_errors[bot_id] = "Telegram token is not configured"
            return False
        if not TOKEN_RE.match(token):
            self._extra_errors[bot_id] = "Telegram bot token format is invalid"
            return False
        if self._extra_running(bot_id):
            return True
        self._extra_errors.pop(bot_id, None)
        task = asyncio.create_task(self._run_extra_bot(bot_id, dict(entry)),
                                   name=f"kai-telegram-{bot_id}")
        self._extra_tasks[bot_id] = task
        return True

    async def _start_extras_inner(self) -> None:
        for entry in self.store.list_extra_bots():
            if entry.get("enabled") and entry.get("token"):
                with suppress(Exception):
                    await self._start_extra_inner(str(entry.get("id") or ""), entry)

    async def _stop_extra(self, bot_id: str) -> None:
        task = self._extra_tasks.get(bot_id)
        bridge = self._extra_bridges.get(bot_id)
        client = self._extra_clients.get(bot_id)
        if bridge is not None:
            with suppress(Exception):
                bridge.request_stop()
        if task is not None and not task.done():
            task.cancel()
            try:
                await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), timeout=5.0)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                pass
        elif client is not None and bridge is None:
            with suppress(Exception):
                await client.close()
        if self._extra_tasks.get(bot_id) is task:
            self._extra_tasks.pop(bot_id, None)
        self._extra_bridges.pop(bot_id, None)
        self._extra_clients.pop(bot_id, None)

    async def _stop_extras_inner(self) -> None:
        for bot_id in list(self._extra_tasks):
            with suppress(Exception):
                await self._stop_extra(bot_id)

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
            await self._start_extras_inner()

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
            await self._stop_extras_inner()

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

    # -- multi-bot management (REST/CLI) -----------------------------------
    def _next_bot_id(self, name: str, existing: set[str]) -> str:
        base = re.sub(r"[^a-z0-9._-]+", "-", str(name or "").strip().lower()).strip("-._")
        if not base or not re.match(r"^[a-z0-9]", base):
            base = "bot"
        base = base[:26]
        if base and base != "default" and base not in existing:
            return base
        for index in range(2, 100):
            candidate = f"{base[:24]}-{index}"
            if candidate != "default" and candidate not in existing:
                return candidate
        candidate = f"bot-{asyncio.get_running_loop().time():.0f}"
        while candidate in existing:
            candidate += "x"
        return candidate[:32]

    async def create_bot(self, data: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(data, dict):
            raise ChannelConfigError("bot data must be an object")
        raw = dict(data)
        if "bot_id" in raw and "bot_profile_id" not in raw:
            raw["bot_profile_id"] = raw.pop("bot_id")
        else:
            raw.pop("bot_id", None)
        if "bot_profile" in raw and "bot_profile_id" not in raw:
            raw["bot_profile_id"] = raw.pop("bot_profile")
        else:
            raw.pop("bot_profile", None)
        if "session" in raw and "session_prefix" not in raw:
            raw["session_prefix"] = raw.pop("session")
        else:
            raw.pop("session", None)
        if not raw.get("id"):
            existing = {"default"} | {str(b.get("id")) for b in self.store.list_extra_bots()}
            raw["id"] = self._next_bot_id(str(raw.get("name") or ""), existing)
        async with self._lock_for_loop():
            entry = self.store.add_bot(raw)
            if entry.get("enabled") and entry.get("token"):
                await self._start_extra_inner(str(entry["id"]), entry)
            return self._public_bot(entry, is_default=False)

    async def update_bot(self, bot_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, dict):
            raise ChannelConfigError("bot patch must be an object")
        entry = self.store.get_bot(bot_id)
        if entry is None:
            raise ChannelNotFoundError(f"bot '{bot_id}' not found")
        patch = dict(patch)
        if "bot_id" in patch:
            if "bot_profile_id" not in patch and patch["bot_id"] is not None:
                patch["bot_profile_id"] = patch["bot_id"]
            patch.pop("bot_id", None)
        if "bot_profile" in patch:
            if "bot_profile_id" not in patch and patch["bot_profile"] is not None:
                patch["bot_profile_id"] = patch["bot_profile"]
            patch.pop("bot_profile", None)
        if "session" in patch:
            if "session_prefix" not in patch and patch["session"] is not None:
                patch["session_prefix"] = patch["session"]
            patch.pop("session", None)
        if bot_id == "default":
            top_patch: dict[str, Any] = {}
            for key in ("token", "allowed_users", "allowed_chats", "enabled",
                        "poll_timeout", "approval_timeout", "bot_profile_id"):
                if key in patch and patch[key] is not None:
                    top_patch[key] = patch[key]
            if top_patch:
                await self.update_config(top_patch)
            return self.bot_status("default") or self._public_bot(self.store.get_default_bot(), is_default=True)
        async with self._lock_for_loop():
            entry = self.store.get_bot(bot_id)
            if entry is None:
                raise ChannelNotFoundError(f"bot '{bot_id}' not found")
            before_token = str(entry.get("token") or "")
            updated = self.store.update_bot(bot_id, patch)
            await self._stop_extra(bot_id)
            if str(updated.get("token") or "") != before_token:
                self._extra_bot_info.pop(bot_id, None)
            self._extra_errors.pop(bot_id, None)
            if updated.get("enabled") and updated.get("token"):
                await self._start_extra_inner(bot_id, updated)
            return self._public_bot(updated, is_default=False)

    async def delete_bot(self, bot_id: str) -> dict[str, Any]:
        async with self._lock_for_loop():
            entry = self.store.get_bot(bot_id)
            if entry is None:
                raise ChannelNotFoundError(f"bot '{bot_id}' not found")
            if bot_id == "default":
                await self._stop_inner()
                cleared = self.store.clear_token()
                self._bot_info = {}
                self._pending.clear()
                self._last_error = ""
                public = self._public_bot(self.store.get_default_bot(), is_default=True, running_override=False)
                return {"deleted": True, "bot": public}
            before = self._public_bot(entry, is_default=False, running_override=True)
            await self._stop_extra(bot_id)
            deleted = self.store.delete_bot(bot_id)
            self._extra_bot_info.pop(bot_id, None)
            self._extra_errors.pop(bot_id, None)
            before["running"] = False
            return {"deleted": bool(deleted), "bot": before}

    async def test_bot(self, bot_id: str, token: str | None = None) -> dict[str, Any]:
        entry = self.store.get_bot(bot_id)
        if entry is None:
            raise ChannelNotFoundError(f"bot '{bot_id}' not found")
        saved_token = str(entry.get("token") or "")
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
            bot_uid = me.get("id")
            result.update({
                "ok": True, "bot_username": username or None,
                "bot_name": first_name or None, "bot_id": bot_uid, "error": None,
            })
            if credential == saved_token:
                info = {"username": username, "first_name": first_name, "id": bot_uid}
                if bot_id == "default":
                    self._bot_info = info
                else:
                    self._extra_bot_info[bot_id] = info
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
