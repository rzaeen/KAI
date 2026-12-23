"""Memory store tests: persistence, Arabic + English FTS, secret protection."""
from __future__ import annotations

import pytest

from kai_core.types import Message, ToolCall
from kai_memory import MemoryStore, contains_secret, redact_secrets


@pytest.fixture
def store(tmp_path):
    s = MemoryStore(tmp_path / "mem.db")
    yield s
    s.close()


def test_sessions_and_messages_persist(tmp_path):
    s = MemoryStore(tmp_path / "mem.db")
    s.ensure_session("s1")
    s.add_message("s1", Message(role="user", content="مرحبا"))
    s.add_message("s1", Message(role="assistant", content="", tool_calls=[ToolCall(id="c1", name="file_manager", arguments={"action": "list"})]))
    s.add_message("s1", Message(role="tool", content="[DIR] docs", tool_call_id="c1", name="file_manager"))
    s.add_message("s1", Message(role="assistant", content="اهلا بك"))
    s.set_title_if_empty("s1", "ترحيب")
    s.add_message("s1", Message(role="user", content="رسالة ثانية"))
    s.close()

    s2 = MemoryStore(tmp_path / "mem.db")
    msgs = s2.get_messages("s1")
    assert [m.role for m in msgs] == ["user", "assistant", "tool", "assistant", "user"]
    assert msgs[1].tool_calls[0].name == "file_manager"
    assert msgs[2].tool_call_id == "c1"
    session = s2.get_session("s1")
    assert session["title"] == "ترحيب"
    sessions = s2.list_sessions()
    assert sessions[0]["message_count"] == 5 and sessions[0]["preview"] == "رسالة ثانية"
    s2.rename_session("s1", "اسم جديد")
    assert s2.get_session("s1")["title"] == "اسم جديد"
    s2.ensure_session("s2")
    s2.add_message("s2", Message(role="user", content="hello"))
    assert s2.stats()["sessions"] == 2
    assert s2.delete_session("s2") is True
    assert s2.get_messages("s2") == []
    s2.close()


def test_fts_search_arabic_and_english(store):
    store.ensure_session("s1")
    store.add_message("s1", Message(role="user", content="أحب القهوة السادة في الصباح"))
    store.ensure_session("s2")
    store.add_message("s2", Message(role="user", content="The deployment pipeline uses docker"))
    res = store.search_messages("القهوة")
    assert len(res) == 1 and res[0]["session_id"] == "s1"
    res_en = store.search_messages("docker")
    assert len(res_en) == 1 and res_en[0]["session_id"] == "s2"
    assert store.search_messages("docker", session_id="s1") == []
    assert store.search_messages("zzzznotthere") == []
    assert store.search_messages("'' OR 1=1 --") == []


def test_message_secrets_are_redacted_before_storage(store):
    store.ensure_session("s1")
    store.add_message("s1", Message(role="user", content="my key is sk-abcdefghijklmnopqrstuvwx and password=hunter2secret"))
    stored = store.get_messages("s1")[0].content
    assert "sk-abcdefghijklmnop" not in stored
    assert "hunter2secret" not in stored
    assert "[REDACTED]" in stored


def test_memory_crud_and_search(store):
    mid = store.add_memory("المستخدم يفضل الردود المختصرة", kind="preference", tags="lang,tone")
    mid2 = store.add_memory("Project uses pytest for testing", kind="fact", tags="dev")
    assert store.search_memories("المختصرة")
    assert [m["id"] for m in store.search_memories("pytest")] == [mid2]
    assert store.search_memories("pytest", kind="preference") == []
    upd = store.update_memory(mid, content="المستخدم يفضل الردود المختصرة بالعربية", tags="lang")
    assert upd["content"].endswith("بالعربية") and upd["tags"] == "lang"
    assert store.update_memory(9999, content="x") is None
    assert store.delete_memory(mid2) is True
    assert store.get_memory(mid2) is None
    assert len(store.list_memories()) == 1
    assert len(store.list_memories(kind="preference")) == 1


@pytest.mark.parametrize("secret", [
    "sk-abcdefghijklmnopqrstuvwx",
    "ghp_" + "a" * 30,
    "AKIAIOSFODNN7EXAMPLE",
    "password=hunter2secret",
    "api_key: abcd1234efgh5678",
    "Bearer abcdefghijklmnopqrstuvwxyz123456",
    "-----BEGIN RSA PRIVATE KEY-----",
])
def test_memory_refuses_secrets(store, secret):
    with pytest.raises(ValueError):
        store.add_memory(f"remember this: {secret}")
    assert store.list_memories() == []


def test_update_refuses_secret_and_summaries(store):
    mid = store.add_memory("safe note")
    with pytest.raises(ValueError):
        store.update_memory(mid, content="token: " + "x" * 30)
    with pytest.raises(ValueError):
        store.add_summary("s1", "password=supersecret99")
    sid = store.add_summary("s1", "ملخص الجلسة")
    assert store.list_summaries("s1")[0]["content"] == "ملخص الجلسة"
    assert store.delete_summary(sid) is True


def test_contains_secret_and_redact():
    assert contains_secret("hello sk-1234567890abcdef")
    assert not contains_secret("the token budget is 60000")  # no separator/value pattern
    assert redact_secrets("key sk-1234567890abcdef ok").count("[REDACTED]") == 1
