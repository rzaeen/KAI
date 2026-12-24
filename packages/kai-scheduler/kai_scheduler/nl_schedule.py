"""Natural-language schedule parsing via the active model with preview-only output.

The model returns strict JSON; KAI validates it without creating any task. The
caller must confirm the returned preview explicitly before creation.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any

from kai_core.errors import KaiError
from kai_core.types import Message, ResponseDone, TextDelta

from .store import compute_next, validate_schedule

SYSTEM_PROMPT = (
    "You convert a user's natural-language scheduling request into strict JSON for KAI. "
    "Return ONLY a JSON object with keys: name (short title), prompt (the task to run), "
    "schedule_type (one of: once, interval, cron), schedule_expr (ISO datetime for once, "
    "seconds or 'N seconds/minutes/hours/days' for interval, or a 5-field cron expression), "
    "explanation (short reason), optional delivery_channel, delivery_target, missed_policy "
    "(run_once or skip), missed_grace_seconds. Use current local time context if given. "
    "Never invent unsupported channels or times; if unclear, return an error field. "
    "Do not wrap in markdown."
)


def _extract_json(text: str) -> dict[str, Any] | None:
    raw = str(text or "").strip()
    if not raw:
        return None
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I)
    raw = re.sub(r"\s*```$", "", raw)
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        try:
            data = json.loads(raw[start:end + 1])
            if isinstance(data, dict):
                return data
        except Exception:
            return None
    return None


async def parse_natural_schedule(text: str, *, router: Any, model_ref: str | None = None,
                                 now: float | None = None, timeout: float = 20.0) -> dict[str, Any]:
    user_text = str(text or "").strip()
    if not user_text:
        return {"ok": False, "error": "schedule description is required"}
    if len(user_text) > 2000:
        return {"ok": False, "error": "schedule description is too long (max 2000 characters)"}
    ts = float(now if now is not None else time.time())
    context = f"Current unix time: {ts}; local time: {time.strftime('%Y-%m-%d %H:%M:%S %z', time.localtime(ts))}.\nRequest: {user_text}"
    try:
        provider_name, model = router.resolve(model_ref)
        provider = router.provider(provider_name)
    except KaiError as exc:
        return {"ok": False, "error": getattr(exc, "message", None) or str(exc) or "no model configured"}
    content = ""

    async def _call() -> str:
        out = ""
        async for ev in provider.stream([Message(role="user", content=context)], model=model,
                                        system=SYSTEM_PROMPT, temperature=0.1, max_tokens=600, tools=None):
            if isinstance(ev, TextDelta) and ev.text:
                out += ev.text
            elif isinstance(ev, ResponseDone) and getattr(ev.message, "content", None):
                out = str(ev.message.content)
        return out

    try:
        content = await asyncio.wait_for(_call(), timeout=max(1.0, timeout))
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        return {"ok": False, "error": f"schedule model call failed ({type(exc).__name__})"}
    data = _extract_json(content)
    if data is None:
        return {"ok": False, "error": "model did not return valid schedule JSON"}
    if data.get("error") and not data.get("schedule_type"):
        return {"ok": False, "error": str(data.get("error"))[:200]}
    name = str(data.get("name") or "Scheduled task").strip()[:200] or "Scheduled task"
    prompt = str(data.get("prompt") or "").strip()
    if not prompt:
        return {"ok": False, "error": "model schedule is missing the task prompt"}
    if len(prompt) > 20000:
        return {"ok": False, "error": "task prompt is too long"}
    stype = str(data.get("schedule_type") or "").strip().lower()
    if stype == "at":
        stype = "once"
    if stype not in ("once", "interval", "cron"):
        return {"ok": False, "error": "schedule_type must be once, interval or cron"}
    expr = str(data.get("schedule_expr") or "").strip()
    if not expr:
        return {"ok": False, "error": "schedule_expr is required"}
    err = validate_schedule(stype, expr)
    if err:
        return {"ok": False, "error": err}
    nxt = compute_next(stype, expr, after=ts)
    if nxt is None:
        return {"ok": False, "error": "schedule time must be in the future or a valid recurring expression"}
    channel = str(data.get("delivery_channel") or "").strip().lower()
    target = str(data.get("delivery_target") or "").strip()
    if channel and not re.match(r"^[a-z0-9_-]{1,32}$", channel):
        return {"ok": False, "error": "invalid delivery_channel"}
    if channel and not target:
        return {"ok": False, "error": "delivery_target is required with delivery_channel"}
    if len(target) > 200:
        return {"ok": False, "error": "delivery_target is too long"}
    missed_policy = str(data.get("missed_policy") or "run_once").strip().lower()
    if missed_policy not in ("run_once", "skip"):
        missed_policy = "run_once"
    try:
        grace = int(data.get("missed_grace_seconds") or 60)
    except (TypeError, ValueError):
        grace = 60
    grace = max(0, min(grace, 86400))
    notify = data.get("notify") if isinstance(data.get("notify"), bool) else True
    task = {
        "name": name, "prompt": prompt, "schedule_type": stype, "schedule_expr": expr,
        "next_run_at": nxt, "notify": notify, "delivery_channel": channel,
        "delivery_target": target, "missed_policy": missed_policy, "missed_grace_seconds": grace,
    }
    return {"ok": True, "task": task, "explanation": str(data.get("explanation") or "")[:500], "next_run_at": nxt}


__all__ = ["parse_natural_schedule", "SYSTEM_PROMPT"]
