"""Session export/import for KAI (schema ``kai.session.v1``).

Export never changes stored user/assistant content; tool_calls are re-sanitised
with KAI's secret redaction before leaving the store. Markdown uses dynamic
backtick fences so message content cannot break out of a code block.

Import is strict and always creates a brand-new session id; payload session
ids, paths and extra fields are ignored and can never overwrite another
session.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from .store import (
    MemoryValidationError,
    redact_secrets,
    redact_tool_arguments,
)

SESSION_SCHEMA = "kai.session.v1"
MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_IMPORT_TITLE = 200
MAX_IMPORT_MESSAGES = 5000
MAX_IMPORT_CONTENT = 200_000
MAX_IMPORT_TOOL_CALLS = 100
MAX_IMPORT_TOOL_NAME = 100
MAX_IMPORT_TOOL_ID = 200
MAX_IMPORT_ARGUMENT_CHARS = 100_000

_ALLOWED_ROLES = ("user", "assistant", "tool")
_ROLE_LABELS = {
    "user": "المستخدم (user)",
    "assistant": "المساعد (assistant)",
    "tool": "الأداة (tool)",
}


def sanitize_tool_calls(raw: Any) -> list[dict[str, Any]]:
    """Parse stored JSON tool_calls and sanitise arguments/ids before export."""
    if raw in (None, ""):
        return []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            return []
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        args = item.get("arguments")
        if not isinstance(args, dict):
            args = {}
        out.append({
            "id": redact_secrets(str(item.get("id") or "")),
            "name": str(item.get("name") or ""),
            "arguments": redact_tool_arguments(args),
        })
    return out


def _fence_for(text: str) -> str:
    longest = 0
    for match in re.finditer(r"`+", text or ""):
        longest = max(longest, len(match.group(0)))
    return "`" * max(3, longest + 1)


def _md_time(ts: Any) -> str:
    try:
        value = float(ts)
    except (TypeError, ValueError):
        return str(ts or "")
    return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _session_export_dict(store: Any, session_id: str, *, now: float | None = None) -> dict[str, Any] | None:
    session = store.get_session(session_id)
    if not session:
        return None
    with store._lock:  # same package; read a consistent ordered snapshot
        rows = store._conn.execute(
            """SELECT role, content, tool_calls, tool_call_id, name, created_at
               FROM messages WHERE session_id=? ORDER BY id ASC""",
            (session_id,),
        ).fetchall()
    messages: list[dict[str, Any]] = []
    for row in rows:
        role = str(row["role"] or "")
        if role == "system":
            continue
        item: dict[str, Any] = {
            "role": role,
            "content": str(row["content"] or ""),
            "created_at": float(row["created_at"] or 0.0),
        }
        if row["name"]:
            item["name"] = str(row["name"])
        if row["tool_call_id"]:
            item["tool_call_id"] = str(row["tool_call_id"])
        calls = sanitize_tool_calls(row["tool_calls"])
        if calls:
            item["tool_calls"] = calls
        messages.append(item)
    return {
        "schema": SESSION_SCHEMA,
        "exported_at": float(now if now is not None else time.time()),
        "session": {
            "id": str(session["id"]),
            "title": str(session["title"] or ""),
            "created_at": float(session["created_at"] or 0.0),
            "updated_at": float(session["updated_at"] or 0.0),
        },
        "messages": messages,
    }


def _markdown_export(data: dict[str, Any]) -> str:
    session = data["session"]
    title = re.sub(r"\s+", " ", str(session.get("title") or "")).strip() or "Chat"
    lines: list[str] = [
        f"# {title}",
        "",
        f"- **Session ID:** `{session.get('id', '')}`",
        f"- **Created:** {_md_time(session.get('created_at'))}",
        f"- **Updated:** {_md_time(session.get('updated_at'))}",
        f"- **Exported:** {_md_time(data.get('exported_at'))}",
        "",
    ]
    for message in data.get("messages") or []:
        role = str(message.get("role") or "")
        label = _ROLE_LABELS.get(role, role or "message")
        heading = f"## {label}"
        name = message.get("name")
        if name:
            heading += f" — `{name}`"
        lines.extend([heading, ""])
        content = str(message.get("content") or "")
        if content:
            fence = _fence_for(content)
            lines.extend([f"{fence}text", content, fence, ""])
        calls = message.get("tool_calls")
        if calls:
            payload = json.dumps(calls, ensure_ascii=False, indent=2)
            fence = _fence_for(payload)
            lines.extend(["**Tool calls:**", f"{fence}json", payload, fence, ""])
        call_id = message.get("tool_call_id")
        if call_id:
            lines.extend([f"Tool call id: `{call_id}`", ""])
    lines.append("---")
    lines.append("")
    return "\n".join(lines)


def export_session_for_store(store: Any, session_id: str, fmt: str = "markdown", *,
                             format: str | None = None, now: float | None = None) -> dict[str, Any] | str | None:
    chosen = (format if format is not None else fmt) or "markdown"
    key = str(chosen).strip().lower()
    if key == "md":
        key = "markdown"
    if key not in ("markdown", "json"):
        raise MemoryValidationError("format must be markdown or json")
    data = _session_export_dict(store, str(session_id), now=now)
    if data is None:
        return None
    if key == "json":
        return data
    return _markdown_export(data)


def _validated_tool_calls(raw: Any, index: int) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise MemoryValidationError(f"message {index}: tool_calls must be a list")
    if len(raw) > MAX_IMPORT_TOOL_CALLS:
        raise MemoryValidationError(f"message {index}: too many tool_calls (max {MAX_IMPORT_TOOL_CALLS})")
    out: list[dict[str, Any]] = []
    for j, item in enumerate(raw):
        if not isinstance(item, dict):
            raise MemoryValidationError(f"message {index}: tool_calls[{j}] must be an object")
        call_id = item.get("id")
        if not isinstance(call_id, str):
            raise MemoryValidationError(f"message {index}: tool_calls[{j}].id must be a string")
        if len(call_id) > MAX_IMPORT_TOOL_ID:
            raise MemoryValidationError(f"message {index}: tool_calls[{j}].id is too long")
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            raise MemoryValidationError(f"message {index}: tool_calls[{j}].name must be a non-empty string")
        if len(name) > MAX_IMPORT_TOOL_NAME:
            raise MemoryValidationError(f"message {index}: tool_calls[{j}].name is too long")
        args = item.get("arguments", {})
        if not isinstance(args, dict):
            raise MemoryValidationError(f"message {index}: tool_calls[{j}].arguments must be an object")
        try:
            encoded = json.dumps(args, ensure_ascii=False)
        except (TypeError, ValueError):
            raise MemoryValidationError(f"message {index}: tool_calls[{j}].arguments is not JSON-serializable") from None
        if len(encoded) > MAX_IMPORT_ARGUMENT_CHARS:
            raise MemoryValidationError(f"message {index}: tool_calls[{j}].arguments is too large")
        out.append({"id": call_id, "name": name.strip(), "arguments": json.loads(encoded)})
    return out


def validate_import_payload(payload: Any) -> dict[str, Any]:
    """Validate an exported session payload and return normalised title/messages."""
    if not isinstance(payload, dict):
        raise MemoryValidationError("import payload must be a JSON object")
    # Optional {data: <export>} wrapper.
    if "schema" not in payload and isinstance(payload.get("data"), dict):
        payload = payload["data"]
    if not isinstance(payload, dict):
        raise MemoryValidationError("import payload must be a JSON object")
    schema = payload.get("schema")
    if schema != SESSION_SCHEMA:
        raise MemoryValidationError(f"unsupported schema: expected '{SESSION_SCHEMA}'")

    session_meta = payload.get("session")
    if session_meta is not None and not isinstance(session_meta, dict):
        raise MemoryValidationError("session must be an object")
    raw_title = session_meta.get("title") if isinstance(session_meta, dict) else payload.get("title")
    if raw_title is None:
        title = "Imported chat"
    elif not isinstance(raw_title, str):
        raise MemoryValidationError("title must be a string")
    else:
        title = raw_title.strip() or "Imported chat"
        if len(title) > MAX_IMPORT_TITLE:
            raise MemoryValidationError(f"title is too long (max {MAX_IMPORT_TITLE} characters)")

    raw_messages = payload.get("messages")
    if not isinstance(raw_messages, list):
        raise MemoryValidationError("messages must be a list")
    if len(raw_messages) > MAX_IMPORT_MESSAGES:
        raise MemoryValidationError(f"too many messages (max {MAX_IMPORT_MESSAGES})")
    messages: list[dict[str, Any]] = []
    for i, raw in enumerate(raw_messages):
        if not isinstance(raw, dict):
            raise MemoryValidationError(f"message {i} must be an object")
        role = raw.get("role")
        if role not in _ALLOWED_ROLES:
            raise MemoryValidationError(f"message {i}: role must be user, assistant or tool")
        content = raw.get("content")
        if not isinstance(content, str):
            raise MemoryValidationError(f"message {i}: content must be a string")
        if len(content) > MAX_IMPORT_CONTENT:
            raise MemoryValidationError(f"message {i}: content is too long (max {MAX_IMPORT_CONTENT} characters)")
        name = raw.get("name")
        if name is not None:
            if not isinstance(name, str):
                raise MemoryValidationError(f"message {i}: name must be a string")
            name = name.strip()
            if len(name) > MAX_IMPORT_TOOL_NAME:
                raise MemoryValidationError(f"message {i}: name is too long")
            if not name:
                name = None
        tool_call_id = raw.get("tool_call_id")
        if tool_call_id is not None:
            if not isinstance(tool_call_id, str):
                raise MemoryValidationError(f"message {i}: tool_call_id must be a string")
            if len(tool_call_id) > MAX_IMPORT_TOOL_ID:
                raise MemoryValidationError(f"message {i}: tool_call_id is too long")
            if not tool_call_id:
                tool_call_id = None
        calls = _validated_tool_calls(raw.get("tool_calls"), i)
        messages.append({
            "role": role,
            "content": content,
            "name": name,
            "tool_call_id": tool_call_id,
            "tool_calls": calls,
        })
    return {"title": title, "messages": messages}


def import_session_for_store(store: Any, payload: Any, *, source: str = "import") -> dict[str, Any]:
    validated = validate_import_payload(payload)
    # Always generate a fresh id; never accept session ids/paths from the payload.
    for _ in range(20):
        sid = uuid.uuid4().hex[:16]
        if store.get_session(sid) is None:
            break
    store.ensure_session(sid, validated["title"], source=source)
    from kai_core.types import Message, ToolCall

    for item in validated["messages"]:
        message = Message(
            role=item["role"],
            content=item["content"],
            tool_calls=[ToolCall(id=c["id"], name=c["name"], arguments=c["arguments"])
                        for c in item["tool_calls"]],
            tool_call_id=item["tool_call_id"],
            name=item["name"],
        )
        store.add_message(sid, message)
    return {"session": store.get_session(sid), "imported_messages": len(validated["messages"])}


def export_session(store: Any, session_id: str, fmt: str = "markdown", *,
                   format: str | None = None) -> dict[str, Any] | str | None:
    return export_session_for_store(store, session_id, fmt, format=format)


def import_session(store: Any, payload: Any, *, source: str = "import") -> dict[str, Any]:
    return import_session_for_store(store, payload, source=source)


__all__ = [
    "SESSION_SCHEMA", "MAX_IMPORT_BYTES", "MAX_IMPORT_TITLE", "MAX_IMPORT_MESSAGES",
    "MAX_IMPORT_CONTENT", "MAX_IMPORT_TOOL_CALLS", "sanitize_tool_calls",
    "validate_import_payload", "export_session_for_store", "import_session_for_store",
    "export_session", "import_session",
]
