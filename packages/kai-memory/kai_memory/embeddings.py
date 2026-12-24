"""Local Ollama embeddings (urllib only) and vector helpers; never raises."""
from __future__ import annotations

import json
import math
import struct
import time
import urllib.error
import urllib.request
from typing import Any

DEFAULT_BASE_URL = "http://127.0.0.1:11434"


def pack_vector(vec: list[float]) -> bytes:
    return struct.pack(f"<{len(vec)}f", *[float(x) for x in vec])


def unpack_vector(blob: bytes) -> list[float]:
    if not blob:
        return []
    n = len(blob) // 4
    return list(struct.unpack(f"<{n}f", blob[: n * 4]))


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        xf = float(x); yf = float(y)
        dot += xf * yf
        na += xf * xf
        nb += yf * yf
    if na <= 0 or nb <= 0:
        return 0.0
    value = dot / (math.sqrt(na) * math.sqrt(nb))
    return max(-1.0, min(1.0, value))


def embed_text(text: str, model: str, *, base_url: str = "", timeout: float = 0.4) -> list[float] | None:
    """Call local Ollama /api/embed (or legacy /api/embeddings); return None on any failure."""
    model = str(model or "").strip()
    content = str(text or "").strip()
    if not model or not content:
        return None
    base = (str(base_url or "").strip() or DEFAULT_BASE_URL).rstrip("/")
    if not base.startswith(("http://", "https://")):
        return None
    if any(host in base for host in ("127.0.0.1", "localhost", "0.0.0.0", "[::1]")):
        pass
    payloads = [
        ("/api/embed", {"model": model, "input": content}),
        ("/api/embeddings", {"model": model, "prompt": content}),
    ]
    for path, payload in payloads:
        req = urllib.request.Request(
            base + path, data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "KAI/0.1"}, method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=max(0.05, float(timeout))) as resp:
                if getattr(resp, "status", 200) >= 400:
                    continue
                data = json.loads(resp.read(512 * 1024).decode("utf-8", "replace"))
        except Exception:
            continue
        vec: Any = None
        if isinstance(data, dict):
            if isinstance(data.get("embeddings"), list) and data["embeddings"]:
                first = data["embeddings"][0]
                vec = first if isinstance(first, list) else None
            elif isinstance(data.get("embedding"), list):
                vec = data["embedding"]
        if isinstance(vec, list) and vec and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in vec):
            return [float(x) for x in vec[:8192]]
    return None


__all__ = ["DEFAULT_BASE_URL", "embed_text", "pack_vector", "unpack_vector", "cosine"]
