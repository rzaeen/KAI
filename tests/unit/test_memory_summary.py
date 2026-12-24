"""Unit tests for the read-only memory summary aggregate."""
from __future__ import annotations

import pytest

from kai_memory import MemoryStore


@pytest.fixture
def store(tmp_path):
    s = MemoryStore(tmp_path / "mem.db")
    yield s
    s.close()


def test_memory_summary_counts_order_and_fields(store):
    # empty summary has fixed shape and zero fixed scopes
    empty = store.memory_summary()
    assert empty == {
        "total_active": 0, "pending_reviews": 0, "refused_reviews": 0,
        "by_kind": {}, "by_scope": {"global": 0, "project": 0, "session": 0},
        "most_used": [], "recently_used": [], "unused_count": 0,
    }

    p_global = store.add_memory("global pref", kind="preference", scope="global")
    p_global2 = store.add_memory("global pref 2", kind="preference", scope="global")
    f_project = store.add_memory("project fact", kind="fact", scope="project", project_path="/proj")
    f_session = store.add_memory("session fact", kind="fact", scope="session", session_id="s1")
    unused = store.add_memory("unused fact", kind="fact", scope="global")
    # usage counters set explicitly without touching unrelated fields
    with store._lock:
        store._conn.execute("UPDATE memories SET use_count=4, last_used_at=100 WHERE id=?", (p_global,))
        store._conn.execute("UPDATE memories SET use_count=4, last_used_at=300 WHERE id=?", (p_global2,))
        store._conn.execute("UPDATE memories SET use_count=2, last_used_at=200 WHERE id=?", (f_project,))
        store._conn.execute("UPDATE memories SET use_count=1, last_used_at=150 WHERE id=?", (f_session,))
        store._conn.commit()
    pending = store.propose_memory("pending proposal", kind="fact")
    refused = store.propose_memory("refused proposal", kind="fact")
    store.refuse_review(refused["id"], "not useful")
    admitted = store.propose_memory("admitted proposal", kind="preference")
    admitted_review, admitted_memory = store.admit_review(admitted["id"], "useful")
    # admitted adds one active preference
    summary = store.memory_summary()
    assert summary["total_active"] == 6
    assert summary["pending_reviews"] == 1 and summary["refused_reviews"] == 1
    assert summary["by_kind"] == {"preference": 3, "fact": 3}
    assert summary["by_scope"] == {"global": 4, "project": 1, "session": 1}
    assert [m["id"] for m in summary["most_used"]] == [p_global2, p_global, f_project, f_session]
    assert summary["most_used"][0] == {
        "id": p_global2, "content": "global pref 2", "kind": "preference",
        "scope": "global", "use_count": 4,
    }
    assert set(summary["most_used"][0]) == {"id", "content", "kind", "scope", "use_count"}
    assert [m["id"] for m in summary["recently_used"]] == [p_global2, f_project, f_session, p_global]
    assert set(summary["recently_used"][0]) == {"id", "content", "kind", "scope", "last_used_at"}
    assert summary["recently_used"][0]["last_used_at"] == 300
    assert summary["unused_count"] == 2  # unused fact + admitted preference never used
    assert pending["id"] and admitted_review["decision"] == "admitted" and admitted_memory["id"]

    # summary is read-only: usage counters and timestamps are unchanged
    before = {m["id"]: (m["use_count"], m["last_used_at"]) for m in store.list_memories()}
    store.memory_summary()
    after = {m["id"]: (m["use_count"], m["last_used_at"]) for m in store.list_memories()}
    assert before == after
    # top-5 cap for most_used/recently_used
    with store._lock:
        store._conn.execute("UPDATE memories SET use_count=9, last_used_at=? WHERE id=?", (400, p_global))
        store._conn.commit()
    cap = store.memory_summary()
    assert len(cap["most_used"]) == 4 and cap["most_used"][0]["id"] == p_global
