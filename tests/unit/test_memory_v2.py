"""Memory v0.2: migration, reviews, scoped recall packs, budgets and usage."""
from __future__ import annotations

import json
import sqlite3
import time

import pytest

from kai_memory import (
    DEFAULT_RECALL_TOKENS,
    DEFAULT_PROPOSAL_REASON,
    MAX_RECALL_TOKENS,
    MIN_RECALL_TOKENS,
    MemoryReviewConflict,
    MemoryReviewNotFound,
    MemoryStore,
    MemoryValidationError,
    build_recall_pack,
    clamp_recall_tokens,
    estimate_recall_tokens,
)


@pytest.fixture
def store(tmp_path):
    s = MemoryStore(tmp_path / "mem.db")
    yield s
    s.close()


# ---------------------------------------------------------------- migration
def test_migrates_v01_memories_and_creates_review_table(tmp_path):
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT 'New chat',
                               created_at REAL NOT NULL, updated_at REAL NOT NULL);
        CREATE TABLE memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL DEFAULT 'fact',
            content TEXT NOT NULL,
            tags TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        );
        INSERT INTO memories(kind, content, tags, created_at, updated_at)
        VALUES ('preference', 'قديم القهوة السادة', 'drink', 10, 11);
    """)
    con.commit()
    con.close()

    m = MemoryStore(db)
    try:
        cols = {row[1] for row in m._conn.execute("PRAGMA table_info(memories)").fetchall()}
        assert {"scope", "reason", "project_path", "session_id", "last_used_at", "use_count"} <= cols
        old = m.get_memory(1)
        assert old["content"] == "قديم القهوة السادة" and old["kind"] == "preference"
        assert old["scope"] == "global" and old["reason"] == ""
        assert old["project_path"] == "" and old["session_id"] == ""
        assert old["last_used_at"] is None and old["use_count"] == 0
        review_cols = {row[1] for row in m._conn.execute("PRAGMA table_info(memory_reviews)").fetchall()}
        assert {"id", "candidate", "kind", "tags", "scope", "project_path", "session_id",
                "decision", "reason", "reviewer", "created_at", "decided_at"} <= review_cols
        # old memory remains searchable and new features work on the migrated DB
        assert m.search_memories("القهوة")
        new_id = m.add_memory("جديد", scope="global", reason="manual")
        assert m.get_memory(new_id)["scope"] == "global"
    finally:
        m.close()


# ---------------------------------------------------------------- reviews
def test_proposal_defaults_deferred_and_not_in_active_memory(store):
    review = store.propose_memory("المستخدم يفضل الردود المختصرة", kind="preference", tags="tone")
    assert review["decision"] == "deferred"
    assert review["reason"] == DEFAULT_PROPOSAL_REASON == "بانتظار المراجعة"
    assert review["candidate"] == "المستخدم يفضل الردود المختصرة"
    assert review["kind"] == "preference" and review["tags"] == "tone"
    assert review["scope"] == "global" and review["reviewer"] == ""
    assert review["created_at"] > 0 and review["decided_at"] is None
    assert store.list_memories() == []
    assert store.search_memories("المختصرة") == []
    # pending proposal never appears in recall results (not items, not discarded)
    pack = store.build_recall_pack("المختصرة")
    assert pack["items"] == [] and pack["discarded"] == []

    with_reason = store.propose_memory("معلومة عن المشروع", kind="fact", tags="dev",
                                       scope="project", reason="طلب المستخدم",
                                       project_path="/ws/a", session_id="s1")
    assert with_reason["reason"] == "طلب المستخدم"
    assert with_reason["scope"] == "project" and with_reason["project_path"] == "/ws/a"
    # empty/whitespace reason falls back to the default written reason
    assert store.propose_memory("معلومة ثانية", reason="   ")["reason"] == DEFAULT_PROPOSAL_REASON
    with pytest.raises(ValueError):
        store.propose_memory("password=supersecret123", kind="fact")
    with pytest.raises(ValueError):
        store.propose_memory("نص سليم", reason="token: abcdefghijklmnop")
    with pytest.raises(ValueError):
        store.propose_memory("نص سليم", scope="galaxy")


def test_admit_and_refuse_review_state_machine(store):
    proposal = store.propose_memory("يفضل المستخدم الوضع الداكن", kind="preference", tags="ui",
                                    scope="project", reason="طلب المستخدم",
                                    project_path="/ws/p", session_id="s-9")
    rid = proposal["id"]
    # empty reason is refused at every decision point
    for bad in ("", "   ", None):
        with pytest.raises(ValueError):
            store.admit_review(rid, bad)
        with pytest.raises(ValueError):
            store.refuse_review(rid, bad)
    assert store.list_reviews(decision="deferred")[0]["id"] == rid
    assert store.list_memories() == []

    review, memory = store.admit_review(rid, "وافق المستخدم على الحفظ", reviewer="admin")
    assert review["decision"] == "admitted"
    assert review["reason"] == "وافق المستخدم على الحفظ"
    assert review["reviewer"] == "admin" and review["decided_at"] is not None
    assert memory["content"] == "يفضل المستخدم الوضع الداكن"
    assert memory["kind"] == "preference" and memory["tags"] == "ui"
    assert memory["scope"] == "project" and memory["project_path"] == "/ws/p"
    assert memory["session_id"] == "s-9"
    assert memory["reason"] == "وافق المستخدم على الحفظ"
    assert memory["use_count"] == 0 and memory["last_used_at"] is None
    assert [m["id"] for m in store.list_memories()] == [memory["id"]]
    # non-deferred reviews cannot be decided again
    with pytest.raises(MemoryReviewConflict):
        store.admit_review(rid, "مرة ثانية")
    with pytest.raises(MemoryReviewConflict):
        store.refuse_review(rid, "رفض لاحق")

    # refusal stores the refusal and never adds a memory
    p2 = store.propose_memory("اقتراح مرفوض")
    rid2 = p2["id"]
    refused = store.refuse_review(rid2, "غير مفيد حالياً", reviewer="moderator")
    assert refused["decision"] == "refused"
    assert refused["reason"] == "غير مفيد حالياً" and refused["reviewer"] == "moderator"
    assert refused["decided_at"] is not None
    assert all(m["content"] != "اقتراح مرفوض" for m in store.list_memories())
    assert store.search_memories("مرفوض") == []
    with pytest.raises(MemoryReviewConflict):
        store.refuse_review(rid2, "مرة ثانية")
    with pytest.raises(MemoryReviewConflict):
        store.admit_review(rid2, "محاولة قبول")

    # unknown ids and invalid filters
    with pytest.raises(MemoryReviewNotFound):
        store.admit_review(9999, "سبب")
    with pytest.raises(MemoryReviewNotFound):
        store.refuse_review(9999, "سبب")
    assert [r["id"] for r in store.list_reviews(decision="admitted")] == [rid]
    assert [r["id"] for r in store.list_reviews(decision="refused")] == [rid2]
    assert [r["id"] for r in store.list_reviews(scope="project")] == [rid]
    assert len(store.list_reviews()) == 2
    with pytest.raises(ValueError):
        store.list_reviews(decision="maybe")
    with pytest.raises(ValueError):
        store.list_reviews(scope="bad")


# ---------------------------------------------------------------- recall pack
def test_recall_ranking_preference_then_newer(store):
    old_pref = store.add_memory("nebula تفضيل قديم", kind="preference", tags="p")
    mid_fact = store.add_memory("nebula حقيقة قديمة", kind="fact", tags="f")
    time.sleep(0.01)
    new_fact = store.add_memory("nebula حقيقة جديدة", kind="fact", tags="f")
    # force deterministic timestamps (older preference newer fact etc.)
    with store._lock:
        store._conn.execute("UPDATE memories SET updated_at=100 WHERE id=?", (old_pref,))
        store._conn.execute("UPDATE memories SET updated_at=200 WHERE id=?", (mid_fact,))
        store._conn.execute("UPDATE memories SET updated_at=300 WHERE id=?", (new_fact,))
        store._conn.commit()
    pack = store.build_recall_pack("nebula")
    ids = [i["id"] for i in pack["items"]]
    assert ids == [old_pref, new_fact, mid_fact]
    assert pack["items"][0]["kind"] == "preference"
    assert pack["items"][0]["score"] >= pack["items"][1]["score"] >= pack["items"][2]["score"]
    assert set(pack["items"][0]) == {"id", "content", "kind", "scope", "tags", "score"}


def test_recall_scope_isolation_and_discard_reasons(store):
    g = store.add_memory("nebula global", kind="fact", scope="global")
    p = store.add_memory("nebula project", kind="fact", scope="project", project_path="/ws/proj")
    s1 = store.add_memory("nebula session1", kind="fact", scope="session", session_id="s1")
    s2 = store.add_memory("عادي بلا تطابق", kind="fact", scope="global")

    full = store.build_recall_pack("nebula", workspace="/ws/proj/", session_id="s1")
    assert {i["id"] for i in full["items"]} == {g, p, s1}
    assert [d["reason"] for d in full["discarded"] if d["id"] == s2] == ["no_match"]
    assert set(full["discarded"][0]) == {"id", "content", "kind", "scope", "reason"}

    # project mismatch + session mismatch -> scope_mismatch, global still eligible
    mismatched = store.build_recall_pack("nebula", workspace="/ws/other", session_id="s2")
    assert [i["id"] for i in mismatched["items"]] == [g]
    by_id = {d["id"]: d["reason"] for d in mismatched["discarded"]}
    assert by_id[p] == "scope_mismatch" and by_id[s1] == "scope_mismatch"
    assert by_id[s2] == "no_match"

    # no context at all: project/session are mismatches, global is always eligible
    no_ctx = store.build_recall_pack("nebula")
    assert [i["id"] for i in no_ctx["items"]] == [g]
    assert {d["id"]: d["reason"] for d in no_ctx["discarded"]}[p] == "scope_mismatch"
    assert {d["id"]: d["reason"] for d in no_ctx["discarded"]}[s1] == "scope_mismatch"

    # explicit scope filter (used by preview) keeps only that scope
    only_project = store.build_recall_pack("nebula", scope="project")
    assert [i["id"] for i in only_project["items"]] == [p]
    assert {d["id"]: d["reason"] for d in only_project["discarded"]}[g] == "scope_mismatch"


def test_recall_duplicates_budget_limit_and_usage_tracking(store):
    # duplicate contents: highest-ranked (preference) is kept, second discarded duplicate
    pref = store.add_memory("nebula duplicate text", kind="preference", tags="a")
    fact = store.add_memory("Nebula   duplicate text", kind="fact", tags="b")
    short = store.add_memory("nebula short", kind="fact")
    long = store.add_memory("nebula " + ("كلمة " * 200), kind="fact")
    no_match = store.add_memory("unrelated memory", kind="fact")

    # budget clamp and token estimate
    assert clamp_recall_tokens(None) == DEFAULT_RECALL_TOKENS
    assert clamp_recall_tokens(1) == MIN_RECALL_TOKENS
    assert clamp_recall_tokens(99999) == MAX_RECALL_TOKENS
    assert clamp_recall_tokens("not-a-number") == DEFAULT_RECALL_TOKENS
    assert estimate_recall_tokens("nebula short") == len("nebula short") // 3 + 1

    pack = store.build_recall_pack("nebula", token_budget=100, limit=5)
    assert pack["budget"] == 100 and pack["used_tokens"] <= 100
    assert pack["used_tokens"] == sum(estimate_recall_tokens(i["content"]) for i in pack["items"])
    reasons = {d["id"]: d["reason"] for d in pack["discarded"]}
    assert reasons[fact] == "duplicate"
    assert reasons[long] == "token_budget"
    assert reasons[no_match] == "no_match"
    assert [i["id"] for i in pack["items"]] == [pref, short]

    # last_used_at / use_count only for used items
    for mid, expected_used in ((pref, True), (short, True), (fact, False), (long, False), (no_match, False)):
        row = store.get_memory(mid)
        assert row["use_count"] == (1 if expected_used else 0), mid
        assert (row["last_used_at"] is not None) is expected_used, mid
    # another recall increments used items again, discarded stay untouched
    store.build_recall_pack("nebula", token_budget=100, limit=5)
    assert store.get_memory(pref)["use_count"] == 2 and store.get_memory(short)["use_count"] == 2
    assert store.get_memory(fact)["use_count"] == 0 and store.get_memory(long)["use_count"] == 0

    # record_usage=False (preview) never touches usage counters
    store.build_recall_pack("nebula", token_budget=100, limit=5, record_usage=False)
    assert store.get_memory(pref)["use_count"] == 2 and store.get_memory(short)["use_count"] == 2

    # limit: extra eligible items are cut (and reported as token_budget)
    limited = store.build_recall_pack("nebula", token_budget=4000, limit=1, record_usage=False)
    assert len(limited["items"]) == 1 and limited["items"][0]["id"] == pref
    assert any(d["reason"] == "token_budget" for d in limited["discarded"] if d["id"] == short)

    # module-level helpers accept (store, query) and (query, store=...)
    a = build_recall_pack(store, "nebula", token_budget=4000, limit=2, record_usage=False)
    b = build_recall_pack("nebula", store=store, token_budget=4000, limit=2, record_usage=False)
    assert a["items"] == b["items"] and len(a["items"]) == 2

    # irrelevant query gives no items and explains every active memory as no_match
    none = store.build_recall_pack("zzzznotfound", record_usage=False)
    assert none["items"] == [] and none["used_tokens"] == 0
    assert all(d["reason"] == "no_match" for d in none["discarded"])
    assert len(none["discarded"]) == len(store.list_memories())
