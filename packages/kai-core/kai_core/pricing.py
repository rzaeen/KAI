"""Priced cost telemetry for model usage (KAI-native, deterministic).

Prices are configured in ``settings["model_prices"]`` as USD per one million
tokens::

    {
      "provider:model": {"input": 3.0, "output": 15.0},
      "model": {"input": 0.5, "output": 1.5}
    }

Matching prefers the exact ``provider:model`` key and then falls back to the
bare model key. Missing prices or a run without token usage produce an unknown
cost (``amount_usd`` is ``None`` and ``known`` is ``False``), never a
misleading zero.
"""
from __future__ import annotations

import math
from typing import Any

MAX_PRICE_KEYS = 200
MAX_PRICE_KEY_LENGTH = 200
TOKENS_PER_MILLION = 1_000_000.0


def _valid_price_key(key: Any) -> str | None:
    if not isinstance(key, str):
        return None
    value = key.strip()
    if not value or len(value) > MAX_PRICE_KEY_LENGTH:
        return None
    if value != key.strip():
        # Surrounding whitespace is accepted only by trimming; control chars are not.
        pass
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return None
    return value


def _valid_price(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    amount = float(value)
    if not math.isfinite(amount) or amount < 0:
        return None
    return amount


def validate_model_prices(value: Any) -> dict[str, dict[str, float]] | None:
    """Validate and normalise a complete ``model_prices`` mapping.

    Returns ``None`` when the value is not a valid mapping so callers can keep
    their current setting. Negative, non-finite or non-numeric prices, empty or
    unreasonable keys, and entries missing ``input``/``output`` make the whole
    patch invalid. Extra keys inside an entry are ignored.
    """
    if not isinstance(value, dict):
        return None
    if len(value) > MAX_PRICE_KEYS:
        return None
    normalized: dict[str, dict[str, float]] = {}
    for raw_key, raw_price in value.items():
        key = _valid_price_key(raw_key)
        if key is None:
            return None
        if not isinstance(raw_price, dict):
            return None
        if "input" not in raw_price or "output" not in raw_price:
            return None
        input_price = _valid_price(raw_price.get("input"))
        output_price = _valid_price(raw_price.get("output"))
        if input_price is None or output_price is None:
            return None
        normalized[key] = {"input": input_price, "output": output_price}
    return normalized


def _token_count(value: Any) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(float(value)) or value < 0:
        return None
    return value


def estimate_cost(
    model_prices: Any,
    provider: str | None,
    model: str | None,
    prompt_tokens: Any = 0,
    completion_tokens: Any = 0,
) -> dict[str, Any]:
    """Estimate the USD cost of one run from actual usage.

    Returns ``{"amount_usd": float | None, "known": bool}``. The provider+model
    key wins over a bare model key. No matching price, invalid price entries or
    zero/missing token usage yield ``amount_usd=None, known=False``.
    """
    unknown = {"amount_usd": None, "known": False}
    prices = validate_model_prices(model_prices)
    if not prices:
        return unknown
    prompt = _token_count(prompt_tokens)
    completion = _token_count(completion_tokens)
    if prompt is None or completion is None:
        return unknown
    if prompt == 0 and completion == 0:
        return unknown
    provider_text = str(provider or "").strip()
    model_text = str(model or "").strip()
    if not model_text and not provider_text:
        return unknown
    entry = None
    if provider_text and model_text:
        entry = prices.get(f"{provider_text}:{model_text}")
    if entry is None and model_text:
        entry = prices.get(model_text)
    if entry is None:
        return unknown
    amount = (float(prompt) * entry["input"] + float(completion) * entry["output"]) / TOKENS_PER_MILLION
    if not math.isfinite(amount):
        return unknown
    return {"amount_usd": round(amount, 10), "known": True}


__all__ = [
    "MAX_PRICE_KEYS", "MAX_PRICE_KEY_LENGTH", "TOKENS_PER_MILLION",
    "validate_model_prices", "estimate_cost",
]
