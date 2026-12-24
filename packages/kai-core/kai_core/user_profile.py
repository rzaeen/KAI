"""Optional HTTP user-profile provider (disabled by default, Honcho-style API)."""
from __future__ import annotations

import asyncio
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .feature_settings import validate_user_profile_provider


class UserProfileError(RuntimeError):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class UserProfileClient:
    """Minimal optional HTTP client: GET {base_url}/v1/profile?user_id=...

    Returns a short profile text or fails clearly. Secrets are only read from the
    configured API key/environment and are never returned or logged.
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        validated = validate_user_profile_provider(config) if config is not None else None
        self.config = validated or {
            "enabled": False, "base_url": "", "api_key": "",
            "api_key_env": "KAI_USER_PROFILE_API_KEY", "user_id": "default", "timeout": 5.0,
        }

    @property
    def enabled(self) -> bool:
        return bool(self.config.get("enabled")) and bool(self.config.get("base_url"))

    def _api_key(self) -> str:
        return str(self.config.get("api_key") or os.environ.get(str(self.config.get("api_key_env") or "")) or "")

    def fetch_profile(self, *, user_id: str | None = None) -> dict[str, Any]:
        if not self.config.get("enabled"):
            return {"ok": False, "error": "user profile provider is disabled", "profile": ""}
        base = str(self.config.get("base_url") or "").strip()
        if not base:
            return {"ok": False, "error": "user profile provider has no base_url configured", "profile": ""}
        if not base.startswith(("http://", "https://")):
            return {"ok": False, "error": "user profile provider base_url must be http(s)", "profile": ""}
        uid = str(user_id or self.config.get("user_id") or "default")
        url = base.rstrip("/") + "/v1/profile?" + urllib.parse.urlencode({"user_id": uid})
        headers = {"Accept": "application/json", "User-Agent": "KAI/0.1"}
        key = self._api_key()
        if key:
            headers["Authorization"] = f"Bearer {key}"
        timeout = float(self.config.get("timeout") or 5.0)
        try:
            req = urllib.request.Request(url, headers=headers, method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read(65536)
                status = getattr(resp, "status", 200)
            if status >= 400:
                return {"ok": False, "error": f"user profile provider HTTP {status}", "profile": ""}
            try:
                data = json.loads(raw.decode("utf-8", "replace"))
            except Exception:
                text = raw.decode("utf-8", "replace").strip()
                return {"ok": bool(text), "profile": text[:2000], "error": "" if text else "empty profile response"}
            profile = ""
            if isinstance(data, dict):
                for key_name in ("profile", "summary", "content", "text", "memory"):
                    value = data.get(key_name)
                    if isinstance(value, str) and value.strip():
                        profile = value.strip()
                        break
            elif isinstance(data, str):
                profile = data.strip()
            return {"ok": bool(profile), "profile": profile[:2000], "error": "" if profile else "profile response contained no text"}
        except urllib.error.HTTPError as exc:
            return {"ok": False, "error": f"user profile provider HTTP {exc.code}", "profile": ""}
        except Exception as exc:
            return {"ok": False, "error": f"user profile provider unavailable ({type(exc).__name__})", "profile": ""}

    async def fetch_profile_async(self, *, user_id: str | None = None) -> dict[str, Any]:
        return await asyncio.to_thread(self.fetch_profile, user_id=user_id)


__all__ = ["UserProfileClient", "UserProfileError"]
