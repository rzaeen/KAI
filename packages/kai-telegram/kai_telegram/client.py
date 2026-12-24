"""Minimal async Telegram Bot API client (long polling, no webhooks)."""
from __future__ import annotations

import logging
from typing import Any

import httpx

from .security import TokenLogFilter, redact_text

logger = logging.getLogger("kai_telegram")


class TelegramError(Exception):
    """Sanitised Telegram API or transport error (never contains the bot token)."""

    def __init__(self, message: str, *, code: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class TelegramFatalError(TelegramError):
    """Configuration-level failure such as an invalid/revoked bot token."""


class TelegramClient:
    """Tiny Bot API client; the token lives only in the request URL path.

    * No method logs the URL or token.
    * ``httpx``/``httpcore`` loggers get a redacting filter while the client is open,
      because httpx logs full request URLs at INFO level by default.
    * Transport errors are re-raised as :class:`TelegramError` with the token removed.
    """

    def __init__(
        self,
        token: str,
        *,
        base_url: str = "https://api.telegram.org",
        client: httpx.AsyncClient | None = None,
        timeout: float = 40.0,
    ) -> None:
        if not token:
            raise ValueError("telegram token is required")
        self._token = token
        self._base = base_url.rstrip("/")
        self._client = client if client is not None else httpx.AsyncClient(timeout=timeout)
        self._closed = False
        self._filters: list[tuple[logging.Logger, TokenLogFilter]] = []
        for name in ("httpx", "httpcore", "kai_telegram"):
            target = logging.getLogger(name)
            flt = TokenLogFilter(token)
            target.addFilter(flt)
            self._filters.append((target, flt))

    def __repr__(self) -> str:
        return "TelegramClient(token='[REDACTED]')"

    async def download_file(self, file_id: str, *, max_bytes: int = 20 * 1024 * 1024) -> tuple[bytes, str]:
        """Resolve a Telegram file id and download its bytes with a hard size limit."""
        if not isinstance(file_id, str) or not file_id.strip():
            raise TelegramError("invalid file id")
        info = await self._call("getFile", {"file_id": file_id.strip()})
        if not isinstance(info, dict) or not info.get("file_path"):
            raise TelegramError("Telegram returned no file path")
        file_path = str(info.get("file_path") or "").lstrip("/")
        if not file_path or ".." in file_path.split("/") or any(ord(c) < 32 for c in file_path):
            raise TelegramError("Telegram returned an unsafe file path")
        declared = info.get("file_size")
        if isinstance(declared, int) and declared > max_bytes:
            raise TelegramError(f"file is too large (max {max_bytes // (1024 * 1024)} MB)")
        url = f"{self._base}/file/bot{self._token}/{file_path}"
        try:
            async with self._client.stream("GET", url) as resp:
                if resp.status_code >= 400:
                    raise TelegramError(f"Telegram file download failed (HTTP {resp.status_code})", code=resp.status_code)
                chunks = bytearray()
                async for chunk in resp.aiter_bytes():
                    chunks.extend(chunk)
                    if len(chunks) > max_bytes:
                        raise TelegramError(f"file is too large (max {max_bytes // (1024 * 1024)} MB)")
                return bytes(chunks), file_path.rsplit("/", 1)[-1]
        except TelegramError:
            raise
        except Exception as exc:
            raise TelegramError(f"Telegram file download failed ({type(exc).__name__})") from None

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for target, flt in self._filters:
            try:
                target.removeFilter(flt)
            except Exception:
                pass
        self._filters.clear()
        try:
            await self._client.aclose()
        except Exception:
            pass

    async def _call(self, method: str, payload: dict[str, Any] | None = None, *,
                    timeout: float | None = None) -> Any:
        url = f"{self._base}/bot{self._token}/{method}"
        try:
            response = await self._client.post(url, json=payload or {}, timeout=timeout)
        except TelegramError:
            raise
        except httpx.HTTPError as exc:
            raise TelegramError(
                f"Telegram request failed ({method}): {redact_text(str(exc), self._token)}",
                code=None,
            ) from None
        except Exception as exc:  # never include raw exception text (may embed the URL/token)
            raise TelegramError(
                f"Telegram request failed ({method}): {redact_text(type(exc).__name__, self._token)}",
                code=None,
            ) from None
        try:
            data = response.json()
        except ValueError:
            raise TelegramError(
                f"Telegram API returned a non-JSON response for {method} (HTTP {response.status_code})",
                code=response.status_code,
            ) from None
        if not isinstance(data, dict) or not data.get("ok"):
            code: int | None = response.status_code
            description = ""
            if isinstance(data, dict):
                raw_code = data.get("error_code")
                if isinstance(raw_code, int):
                    code = raw_code
                description = str(data.get("description") or "")
            description = redact_text(description, self._token)[:300]
            raise TelegramError(
                f"Telegram API error in {method} ({code}): {description}".strip(),
                code=code,
            )
        return data.get("result")

    async def get_me(self) -> dict[str, Any]:
        result = await self._call("getMe")
        return result if isinstance(result, dict) else {}

    async def get_updates(self, *, offset: int | None = None, timeout: float = 30.0,
                          allowed_updates: list[str] | None = None) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {"timeout": max(0, int(timeout))}
        if offset is not None:
            payload["offset"] = int(offset)
        payload["allowed_updates"] = allowed_updates or ["message", "callback_query"]
        result = await self._call("getUpdates", payload, timeout=float(timeout) + 15.0)
        if not isinstance(result, list):
            return []
        return [u for u in result if isinstance(u, dict)]

    async def send_message(self, chat_id: int, text: str, *,
                           reply_markup: dict[str, Any] | None = None,
                           message_thread_id: int | None = None,
                           reply_to_message_id: int | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"chat_id": int(chat_id), "text": text}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        if isinstance(message_thread_id, int) and not isinstance(message_thread_id, bool):
            payload["message_thread_id"] = int(message_thread_id)
        if isinstance(reply_to_message_id, int) and not isinstance(reply_to_message_id, bool):
            payload["reply_to_message_id"] = int(reply_to_message_id)
            payload["allow_sending_without_reply"] = True
        result = await self._call("sendMessage", payload)
        return result if isinstance(result, dict) else {}

    async def edit_message_text(self, chat_id: int, message_id: int, text: str, *,
                                reply_markup: dict[str, Any] | None = None) -> Any:
        payload: dict[str, Any] = {"chat_id": int(chat_id), "message_id": int(message_id), "text": text}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return await self._call("editMessageText", payload)

    async def answer_callback_query(self, callback_query_id: str, *, text: str | None = None,
                                    show_alert: bool = False) -> Any:
        payload: dict[str, Any] = {"callback_query_id": str(callback_query_id)}
        if text:
            payload["text"] = text
        if show_alert:
            payload["show_alert"] = True
        return await self._call("answerCallbackQuery", payload)
