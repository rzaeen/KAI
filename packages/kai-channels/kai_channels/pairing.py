"""Per-user DM pairing codes for channel access (secure defaults).

A pairing code is a short-lived, single-use secret bound to one external user id.
Codes are stored hashed and compared in constant time; the plaintext is returned
once to the owner/API and never persisted in logs or responses after creation.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
DEFAULT_TTL_SECONDS = 600
MAX_TTL_SECONDS = 3600
MIN_TTL_SECONDS = 30
MAX_PENDING = 500
_CODE_RE = re.compile(r"^[A-Z0-9]{4,16}$")


class PairingError(ValueError):
    """Safe pairing error (never includes the code or secret)."""


def _hash_code(code: str, *, salt: str = "") -> str:
    raw = f"{salt}:{code}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class PairingStore:
    """SQLite-backed pairing codes; secrets are hashed and single-use."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pairing_codes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    platform TEXT NOT NULL DEFAULT 'telegram',
                    user_id INTEGER NOT NULL,
                    chat_id INTEGER,
                    code_hash TEXT NOT NULL,
                    salt TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    used_at REAL,
                    revoked_at REAL
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_pairing_user ON pairing_codes(platform, user_id)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_pairing_hash ON pairing_codes(code_hash)"
            )

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass

    def _now(self) -> float:
        return time.time()

    def _cleanup(self, now: float) -> None:
        # Keep table bounded: drop rows older than a day past expiry.
        cutoff = now - 86400.0
        try:
            with self._conn:
                self._conn.execute("DELETE FROM pairing_codes WHERE expires_at < ?", (cutoff,))
        except Exception:
            pass

    def issue(self, user_id: int, chat_id: int | None = None, *,
              platform: str = "telegram", ttl_seconds: int = DEFAULT_TTL_SECONDS) -> dict[str, Any]:
        if isinstance(user_id, bool) or not isinstance(user_id, int):
            raise PairingError("user_id must be an integer")
        if chat_id is not None and (isinstance(chat_id, bool) or not isinstance(chat_id, int)):
            raise PairingError("chat_id must be an integer")
        plat = str(platform or "telegram").strip().lower()[:32] or "telegram"
        if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int):
            raise PairingError("ttl_seconds must be an integer")
        ttl = max(MIN_TTL_SECONDS, min(MAX_TTL_SECONDS, ttl_seconds))
        now = self._now()
        self._cleanup(now)
        # Invalidate earlier unused codes for the same user (latest code wins).
        with self._conn:
            self._conn.execute(
                "UPDATE pairing_codes SET revoked_at = ? WHERE platform = ? AND user_id = ? "
                "AND used_at IS NULL AND revoked_at IS NULL",
                (now, plat, user_id),
            )
        count = self._conn.execute(
            "SELECT COUNT(*) FROM pairing_codes WHERE used_at IS NULL AND revoked_at IS NULL AND expires_at > ?",
            (now,),
        ).fetchone()[0]
        if int(count) >= MAX_PENDING:
            raise PairingError("too many pending pairing codes")
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        salt = secrets.token_hex(8)
        expires = now + float(ttl)
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO pairing_codes (platform, user_id, chat_id, code_hash, salt, created_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (plat, user_id, chat_id, _hash_code(code, salt=salt), salt, now, expires),
            )
            row_id = int(cur.lastrowid)
        # Plaintext returned only at issue time; never stored or logged.
        return {
            "id": row_id,
            "platform": plat,
            "user_id": user_id,
            "chat_id": chat_id,
            "code": code,
            "created_at": now,
            "expires_at": expires,
            "ttl_seconds": ttl,
        }

    def _public(self, row: Any) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "platform": row["platform"],
            "user_id": int(row["user_id"]),
            "chat_id": int(row["chat_id"]) if row["chat_id"] is not None else None,
            "created_at": float(row["created_at"]),
            "expires_at": float(row["expires_at"]),
            "expired": float(row["expires_at"]) <= self._now(),
            "used": row["used_at"] is not None,
            "revoked": row["revoked_at"] is not None,
        }

    def list_codes(self, *, platform: str | None = None, include_inactive: bool = False,
                   user_id: int | None = None) -> list[dict[str, Any]]:
        now = self._now()
        clauses = []
        params: list[Any] = []
        if platform:
            clauses.append("platform = ?")
            params.append(str(platform).lower())
        if user_id is not None:
            clauses.append("user_id = ?")
            params.append(int(user_id))
        if not include_inactive:
            clauses.append("used_at IS NULL AND revoked_at IS NULL AND expires_at > ?")
            params.append(now)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self._conn.execute(
            f"SELECT * FROM pairing_codes {where} ORDER BY created_at DESC LIMIT 200", params
        ).fetchall()
        return [self._public(r) for r in rows]

    def revoke(self, code_id: int) -> bool:
        now = self._now()
        with self._conn:
            cur = self._conn.execute(
                "UPDATE pairing_codes SET revoked_at = ? WHERE id = ? AND used_at IS NULL AND revoked_at IS NULL",
                (now, int(code_id)),
            )
        return cur.rowcount > 0

    def redeem(self, code: str, user_id: int, *, chat_id: int | None = None,
               platform: str = "telegram") -> tuple[bool, dict[str, Any]]:
        if not isinstance(code, str):
            return False, {"error": "invalid_code"}
        normalized = code.strip().upper()
        normalized = re.sub(r"^\s*/?pair\s+", "", normalized, flags=re.I)
        if not _CODE_RE.match(normalized):
            return False, {"error": "invalid_code"}
        if isinstance(user_id, bool) or not isinstance(user_id, int):
            return False, {"error": "invalid_user"}
        plat = str(platform or "telegram").strip().lower()[:32] or "telegram"
        now = self._now()
        rows = self._conn.execute(
            "SELECT * FROM pairing_codes WHERE platform = ? AND used_at IS NULL AND revoked_at IS NULL "
            "AND expires_at > ? ORDER BY created_at DESC LIMIT 200",
            (plat, now),
        ).fetchall()
        matched = None
        for row in rows:
            expected = str(row["code_hash"])
            candidate = _hash_code(normalized, salt=str(row["salt"]))
            if hmac.compare_digest(expected, candidate):
                matched = row
                break
        if matched is None:
            return False, {"error": "invalid_or_expired_code"}
        if int(matched["user_id"]) != int(user_id):
            return False, {"error": "code_not_for_user"}
        if matched["chat_id"] is not None and chat_id is not None and int(matched["chat_id"]) != int(chat_id):
            return False, {"error": "code_chat_mismatch"}
        with self._conn:
            cur = self._conn.execute(
                "UPDATE pairing_codes SET used_at = ?, chat_id = COALESCE(chat_id, ?) "
                "WHERE id = ? AND used_at IS NULL AND revoked_at IS NULL",
                (now, chat_id, int(matched["id"])),
            )
        if cur.rowcount != 1:
            return False, {"error": "invalid_or_expired_code"}
        return True, {
            "id": int(matched["id"]),
            "platform": plat,
            "user_id": int(user_id),
            "chat_id": int(chat_id) if chat_id is not None else (
                int(matched["chat_id"]) if matched["chat_id"] is not None else None
            ),
            "paired_at": now,
        }
