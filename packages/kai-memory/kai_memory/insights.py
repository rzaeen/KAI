"""Usage/cost/tool analytics computed from real SQLite ledgers."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

ALLOWED_DAYS = (7, 30, 90)
MAX_DAYS = 90


def _day_key(ts: float) -> str:
    return datetime.fromtimestamp(float(ts), timezone.utc).strftime("%Y-%m-%d")


def compute_insights(store: Any, days: Any = 7, *, now: float | None = None) -> dict[str, Any]:
    if isinstance(days, bool):
        raise ValueError("days must be 7, 30 or 90")
    try:
        days_value = int(days)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("days must be 7, 30 or 90") from None
    if days_value not in ALLOWED_DAYS:
        raise ValueError("days must be 7, 30 or 90")
    end = float(now if now is not None else time.time())
    start = end - days_value * 86400.0
    conn = getattr(store, "_conn", None)
    lock = getattr(store, "_lock", None)
    if conn is None:
        return {
            "days": days_value,
            "totals": {"runs": 0, "tokens": 0, "prompt_tokens": 0, "completion_tokens": 0,
                       "known_cost_usd": 0.0, "unknown_cost_runs": 0},
            "by_day": [], "by_model": [], "by_tool": [],
        }

    def fetch() -> list[Any]:
        return conn.execute(
            """SELECT provider, model, prompt_tokens, completion_tokens, total_tokens,
                      cost_usd, cost_known, created_at
               FROM run_costs WHERE created_at >= ? AND created_at <= ? ORDER BY created_at ASC""",
            (start, end),
        ).fetchall()

    if lock is not None:
        with lock:
            rows = fetch()
    else:
        rows = fetch()
    totals = {
        "runs": 0, "tokens": 0, "prompt_tokens": 0, "completion_tokens": 0,
        "known_cost_usd": 0.0, "unknown_cost_runs": 0,
    }
    days_bucket: dict[str, dict[str, Any]] = {}
    model_bucket: dict[str, dict[str, Any]] = {}
    for row in rows:
        data = dict(row) if not isinstance(row, dict) else row
        prompt = int(data.get("prompt_tokens") or 0)
        completion = int(data.get("completion_tokens") or 0)
        tokens = int(data.get("total_tokens") or 0) or (prompt + completion)
        known = bool(data.get("cost_known"))
        cost_val = data.get("cost_usd")
        try:
            amount = float(cost_val) if known and cost_val is not None else 0.0
        except (TypeError, ValueError):
            amount = 0.0
        if amount < 0:
            amount = 0.0
        totals["runs"] += 1
        totals["tokens"] += tokens
        totals["prompt_tokens"] += prompt
        totals["completion_tokens"] += completion
        if known and cost_val is not None:
            totals["known_cost_usd"] += amount
        else:
            totals["unknown_cost_runs"] += 1
        ts = float(data.get("created_at") or 0.0)
        day = _day_key(ts)
        day_item = days_bucket.setdefault(day, {"date": day, "runs": 0, "tokens": 0, "cost_usd": 0.0})
        day_item["runs"] += 1
        day_item["tokens"] += tokens
        if known and cost_val is not None:
            day_item["cost_usd"] += amount
        model_name = str(data.get("model") or "").strip()
        if not model_name:
            model_name = str(data.get("provider") or "").strip() or "unknown"
        model_item = model_bucket.setdefault(model_name, {"model": model_name, "runs": 0, "tokens": 0, "cost_usd": 0.0})
        model_item["runs"] += 1
        model_item["tokens"] += tokens
        if known and cost_val is not None:
            model_item["cost_usd"] += amount
    totals["known_cost_usd"] = round(totals["known_cost_usd"], 10)
    by_day = []
    for day in sorted(days_bucket):
        item = dict(days_bucket[day])
        item["cost_usd"] = round(float(item["cost_usd"]), 10)
        by_day.append(item)
    by_model = []
    for name in sorted(model_bucket, key=lambda key: (-model_bucket[key]["runs"], key)):
        item = dict(model_bucket[name])
        item["cost_usd"] = round(float(item["cost_usd"]), 10)
        by_model.append(item)
    try:
        by_tool = store.tool_usage_summary(since=start)
    except Exception:
        by_tool = []
    return {
        "days": days_value,
        "totals": totals,
        "by_day": by_day,
        "by_model": by_model,
        "by_tool": by_tool,
    }


__all__ = ["ALLOWED_DAYS", "compute_insights"]
