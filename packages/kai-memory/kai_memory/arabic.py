"""Lightweight Arabic text normalization for KAI memory search."""
from __future__ import annotations

import re
import unicodedata

_TASHKEEL_RE = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
_TATWEEL = "\u0640"


def normalize_arabic(text: str) -> str:
    raw = unicodedata.normalize("NFKC", str(text or ""))
    out: list[str] = []
    for ch in raw:
        if ch == _TATWEEL or _TASHKEEL_RE.match(ch):
            continue
        if ch in ("أ", "إ", "آ", "ٱ", "ٲ", "ٳ", "ٵ"):
            out.append("ا")
        elif ch == "ة":
            out.append("ه")
        elif ch == "ى":
            out.append("ي")
        elif ch == "ؤ":
            out.append("و")
        elif ch == "ئ":
            out.append("ي")
        else:
            out.append(ch.lower())
    return " ".join("".join(out).split())


def normalize_for_fts(text: str) -> str:
    return normalize_arabic(text)


__all__ = ["normalize_arabic", "normalize_for_fts"]
