"""Unit tests for session export/import (schema, markdown fences, validation, roundtrip)."""
from __future__ import annotations

import json
import re

import pytest

from kai_core import Message, ToolCall
from kai_memory import (
    SESSION_SCHEMA,
    MemoryValidationError,
    MemoryStore,
    export_session,
    import_session,
    sanitize_tool_calls,
    validate_import_payload,
)


@pytest.fixture
def store(tmp_path):
    s = MemoryStore(tmp_path / "mem.db")
    yield s
    s.close()


def make_session(store):
    store.ensure_session("s-export", "جلسة الاختبار")
    store.add_message("s-export", Message(role="system", content="SYSTEM_SECRET_INSTRUCTIONS"))
    store.add_message("s-export", Message(role="user", content="مرحبا ```code``` بالعالم"))
    store.add_message("s-export", Message(role="assistant", content="", tool_calls=[
        ToolCall(id="c1", name="http_request", arguments={
            "url": "https://example.test", "api_key": "sk-abcdefghijklmnopqrstuvwx",
            "nested": {"password": "hunter2secret", "ok": "visible"},
        }),
    ]))
    store.add_message("s-export", Message(role="tool", content="نتيجة الأداة", tool_call_id="c1", name="http_request"))
    store.add_message("s-export", Message(role="assistant", content="تمت المساعدة"))


# ---------------------------------------------------------------- export JSON / MD
def test_export_json_structure_filters_system_and_sanitizes_tool_calls(store):
    make_session(store)
    data = store.export_session("s-export", "json")
    assert data["schema"] == SESSION_SCHEMA == "kai.session.v1"
    assert isinstance(data["exported_at"], float) and data["exported_at"] > 0
    assert set(data) == {"schema", "exported_at", "session", "messages"}
    assert set(data["session"]) == {"id", "title", "created_at", "updated_at"}
    assert data["session"]["id"] == "s-export" and data["session"]["title"] == "جلسة الاختبار"
    assert [m["role"] for m in data["messages"]] == ["user", "assistant", "tool", "assistant"]
    assert all(m["role"] != "system" for m in data["messages"])
    assert "SYSTEM_SECRET_INSTRUCTIONS" not in json.dumps(data, ensure_ascii=False)

    # user/assistant content is unchanged
    assert data["messages"][0]["content"] == "مرحبا ```code``` بالعالم"
    assert data["messages"][3]["content"] == "تمت المساعدة"
    assert data["messages"][1]["content"] == ""
    # message fields
    for m in data["messages"]:
        assert set(("role", "content", "created_at")) <= set(m)
        assert isinstance(m["created_at"], float) and m["created_at"] > 0
    # tool call arguments are redacted; safe nested value remains
    calls = data["messages"][1]["tool_calls"]
    assert calls[0]["id"] == "c1" and calls[0]["name"] == "http_request"
    assert calls[0]["arguments"]["api_key"] == "[REDACTED]"
    assert calls[0]["arguments"]["nested"]["password"] == "[REDACTED]"
    assert calls[0]["arguments"]["nested"]["ok"] == "visible"
    assert "sk-abcdefghijklmnop" not in json.dumps(data, ensure_ascii=False)
    assert "hunter2secret" not in json.dumps(data, ensure_ascii=False)
    assert data["messages"][2]["tool_call_id"] == "c1" and data["messages"][2]["name"] == "http_request"
    # optional fields are absent when empty
    assert "tool_calls" not in data["messages"][0] and "name" not in data["messages"][0]

    # format alias and module wrapper work too
    assert store.export_session("s-export", format="json")["schema"] == SESSION_SCHEMA
    assert export_session(store, "s-export", "json")["session"]["id"] == "s-export"
    assert store.export_session("unknown-session") is None


def test_export_resanitizes_raw_tool_calls_even_if_db_was_tampered(store):
    store.ensure_session("raw", "خام")
    now = 1.0
    with store._lock:
        store._conn.execute(
            """INSERT INTO messages(session_id, role, content, tool_calls, tool_call_id, name, created_at)
               VALUES (?,?,?,?,?,?,?)""",
            ("raw", "assistant", "نص المساعد كما هو",
             json.dumps([{"id": "c9", "name": "terminal",
                          "arguments": {"token": "gh-secret-token-value", "command": "echo hi"}}]),
             None, None, now),
        )
        store._conn.commit()
    data = store.export_session("raw", "json")
    call = data["messages"][0]["tool_calls"][0]
    assert call["arguments"]["token"] == "[REDACTED]"
    assert call["arguments"]["command"] == "echo hi"
    assert data["messages"][0]["content"] == "نص المساعد كما هو"
    assert "gh-secret-token-value" not in json.dumps(data)
    assert sanitize_tool_calls("not-json") == []
    assert sanitize_tool_calls([{"id": "x", "name": "n", "arguments": {"password": "p"}}])[0]["arguments"]["password"] == "[REDACTED]"


def test_export_markdown_headers_and_safe_code_fences(store):
    make_session(store)
    md = store.export_session("s-export")
    assert isinstance(md, str)
    assert md.startswith("# جلسة الاختبار")
    assert "Session ID" in md and "s-export" in md
    assert "UTC" in md
    for label in ("المستخدم (user)", "المساعد (assistant)", "الأداة (tool)"):
        assert f"## {label}" in md
    assert "SYSTEM_SECRET_INSTRUCTIONS" not in md
    # message containing triple backticks is wrapped in a longer safe fence
    assert "````text\nمرحبا ```code``` بالعالم\n````" in md
    # tool call JSON is present but secrets are redacted
    assert "http_request" in md and "[REDACTED]" in md
    assert "sk-abcdefghijklmnop" not in md and "hunter2secret" not in md

    # long backtick runs get an even longer fence
    store.ensure_session("ticks", "Ticks")
    store.add_message("ticks", Message(role="user", content="a ````` b"))
    md2 = store.export_session("ticks", "md")
    assert "``````text\na ````` b\n``````" in md2


def test_export_invalid_format_raises(store):
    store.ensure_session("s", "s")
    with pytest.raises(ValueError):
        store.export_session("s", "xml")


# ---------------------------------------------------------------- import
def test_import_roundtrip_creates_new_session_and_preserves_order(store):
    make_session(store)
    exported = store.export_session("s-export", "json")
    original_before = store.export_session("s-export", "json")
    result = store.import_session(exported)
    assert result["imported_messages"] == 4
    new_session = result["session"]
    new_id = new_session["id"]
    assert new_id != "s-export" and re.fullmatch(r"[0-9a-f]{16}", new_id)
    assert new_session["title"] == "جلسة الاختبار" and new_session["source"] == "import"
    # original session untouched
    original_after = store.export_session("s-export", "json")
    assert original_after["messages"] == original_before["messages"]
    assert original_after["session"]["id"] == "s-export"
    # imported messages preserved in order/content/roles/tool_calls (system excluded)
    imported = store.export_session(new_id, "json")
    assert [m["role"] for m in imported["messages"]] == ["user", "assistant", "tool", "assistant"]
    assert imported["messages"][0]["content"] == exported["messages"][0]["content"]
    assert imported["messages"][1]["tool_calls"][0]["name"] == "http_request"
    assert imported["messages"][1]["tool_calls"][0]["arguments"]["api_key"] == "[REDACTED]"
    assert imported["messages"][2]["tool_call_id"] == "c1" and imported["messages"][2]["name"] == "http_request"
    assert imported["messages"][3]["content"] == "تمت المساعدة"

    # wrapper {data: export} is accepted and module helper works
    wrapped = import_session(store, {"data": exported})
    assert wrapped["imported_messages"] == 4
    assert wrapped["session"]["id"] != new_id and wrapped["session"]["id"] != "s-export"
    assert wrapped["session"]["source"] == "import"


def test_import_ignores_payload_session_id_and_paths(store):
    store.ensure_session("existing", "قديمة")
    store.add_message("existing", Message(role="user", content="لا تلمسني"))
    payload = {
        "schema": SESSION_SCHEMA,
        "session": {"id": "existing", "title": "محاولة استبدال", "path": "../etc/passwd"},
        "messages": [{"role": "user", "content": "رسالة جديدة", "session_id": "existing"}],
        "filename": "../../evil.md",
    }
    result = import_session(store, payload)
    assert result["session"]["id"] not in ("existing",)
    assert result["session"]["title"] == "محاولة استبدال"
    assert result["imported_messages"] == 1
    old_msgs = store.get_messages("existing")
    assert len(old_msgs) == 1 and old_msgs[0].content == "لا تلمسني"
    assert store.get_session("existing")["title"] == "قديمة"
    new_msgs = store.get_messages(result["session"]["id"])
    assert len(new_msgs) == 1 and new_msgs[0].content == "رسالة جديدة"


@pytest.mark.parametrize("payload,contains", [
    ("not-an-object", "JSON object"),
    ([], "JSON object"),
    ({}, "schema"),
    ({"schema": "kai.session.v2", "messages": []}, "schema"),
    ({"schema": SESSION_SCHEMA}, "messages"),
    ({"schema": SESSION_SCHEMA, "messages": "nope"}, "messages"),
    ({"schema": SESSION_SCHEMA, "session": "nope", "messages": []}, "session"),
    ({"schema": SESSION_SCHEMA, "session": {"title": "x" * 201}, "messages": []}, "title"),
    ({"schema": SESSION_SCHEMA, "messages": [{"role": "system", "content": "x"}]}, "role"),
    ({"schema": SESSION_SCHEMA, "messages": [{"role": "developer", "content": "x"}]}, "role"),
    ({"schema": SESSION_SCHEMA, "messages": [{"role": "user", "content": 123}]}, "content"),
    ({"schema": SESSION_SCHEMA, "messages": [{"role": "user", "content": "x" * 200001}]}, "content"),
    ({"schema": SESSION_SCHEMA, "messages": ["not-an-object"]}, "message 0"),
    ({"schema": SESSION_SCHEMA, "messages": [{"role": "user", "content": "x", "tool_calls": "bad"}]}, "tool_calls"),
    ({"schema": SESSION_SCHEMA, "messages": [{"role": "user", "content": "x", "tool_calls": [{"id": "1", "name": "t", "arguments": []}]}]}, "arguments"),
    ({"schema": SESSION_SCHEMA, "messages": [{"role": "user", "content": "x", "tool_calls": [{"id": 1, "name": "t", "arguments": {}}]}]}, "id"),
    ({"schema": SESSION_SCHEMA, "messages": [{"role": "user", "content": "x", "tool_calls": [{"id": "1", "name": "", "arguments": {}}]}]}, "name"),
    ({"schema": SESSION_SCHEMA, "messages": [{"role": "user", "content": "x", "name": 5}]}, "name"),
    ({"schema": SESSION_SCHEMA, "messages": [{"role": "user", "content": "x", "tool_call_id": 5}]}, "tool_call_id"),
])
def test_import_validation_rejects_bad_payloads(payload, contains):
    with pytest.raises(MemoryValidationError) as exc:
        validate_import_payload(payload)
    assert contains in str(exc.value)


def test_import_limits_message_count_and_accepts_valid_tool_calls_and_title_default():
    assert validate_import_payload({"schema": SESSION_SCHEMA, "messages": []}) == {
        "title": "Imported chat", "messages": [],
    }
    too_many = {"schema": SESSION_SCHEMA, "messages": [{"role": "user", "content": "x"}] * 5001}
    with pytest.raises(MemoryValidationError, match="too many"):
        validate_import_payload(too_many)
    ok = validate_import_payload({
        "schema": SESSION_SCHEMA,
        "session": {"title": "عنوان"},
        "messages": [{
            "role": "assistant", "content": "", "name": "helper", "tool_call_id": "t0",
            "tool_calls": [{"id": "c1", "name": "file_manager", "arguments": {"action": "read"}}],
        }],
    })
    assert ok["title"] == "عنوان"
    assert ok["messages"][0]["tool_calls"] == [{"id": "c1", "name": "file_manager", "arguments": {"action": "read"}}]
