"""Webhook tokens and a small in-memory per-token rate limiter.

Tokens are generated from 32 random bytes (URL-safe, at least 32 characters) and
only their SHA-256 hash is stored in SQLite. Verification uses
``hmac.compare_digest`` over every stored hash so comparison time does not reveal
which task matched.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections import deque
from typing import Callable

WEBHOOK_TOKEN_BYTES = 32
WEBHOOK_TOKEN_MIN_LENGTH = 32
WEBHOOK_RATE_LIMIT = 30
WEBHOOK_RATE_WINDOW = 60.0
MAX_RATE_KEYS = 2048


def generate_webhook_token() -> str:
    """Return a random URL-safe secret (43 characters from 32 bytes)."""
    token = secrets.token_urlsafe(WEBHOOK_TOKEN_BYTES)
    while len(token) < WEBHOOK_TOKEN_MIN_LENGTH:  # defensive, practically never loop
        token = secrets.token_urlsafe(WEBHOOK_TOKEN_BYTES)
    return token


def hash_webhook_token(token: str) -> str:
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


def compare_webhook_hash(stored_hash: str, candidate_hash: str) -> bool:
    """Constant-time comparison of two hex digests (safe for malformed lengths)."""
    try:
        return bool(hmac.compare_digest(str(stored_hash or ""), str(candidate_hash or "")))
    except (TypeError, ValueError):
        return False


def webhook_last4(token: str) -> str:
    text = str(token or "")
    return text[-4:] if len(text) >= 4 else text


class WebhookRateLimiter:
    """Simple per-key sliding-window limiter (default 30 requests per minute)."""

    def __init__(self, *, limit: int = WEBHOOK_RATE_LIMIT, window: float = WEBHOOK_RATE_WINDOW,
                 clock: Callable[[], float] | None = None) -> None:
        self.limit = max(1, int(limit))
        self.window = max(1.0, float(window))
        self._clock = clock or time.monotonic
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> tuple[bool, float]:
        """Record a request if allowed. Returns (allowed, retry_after_seconds)."""
        now = float(self._clock())
        cutoff = now - self.window
        with self._lock:
            queue = self._events.get(key)
            if queue is None:
                queue = deque()
                self._events[key] = queue
            while queue and queue[0] <= cutoff:
                queue.popleft()
            if len(queue) >= self.limit:
                retry = max(0.0, (queue[0] + self.window) - now) if queue else self.window
                return False, retry
            queue.append(now)
            if len(self._events) > MAX_RATE_KEYS:
                stale = [k for k, q in self._events.items() if not q or q[-1] <= cutoff]
                for k in stale[: max(1, len(stale))]:
                    self._events.pop(k, None)
                while len(self._events) > MAX_RATE_KEYS:
                    self._events.pop(next(iter(self._events)), None)
            return True, 0.0

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._events.clear()
            else:
                self._events.pop(key, None)


__all__ = [
    "WEBHOOK_TOKEN_BYTES", "WEBHOOK_TOKEN_MIN_LENGTH", "WEBHOOK_RATE_LIMIT", "WEBHOOK_RATE_WINDOW",
    "generate_webhook_token", "hash_webhook_token", "compare_webhook_hash", "webhook_last4",
    "WebhookRateLimiter",
]
