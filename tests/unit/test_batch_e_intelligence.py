"""Wave E tests: Arabic normalization, local embeddings/hybrid, conflicts, reflect, graph, blocks,
instincts, skill curator/rollback and local bench."""
from __future__ import annotations

import asyncio, json, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kai_api.bench import run_bench, suite_public
from kai_api.container import AppContainer
from kai_api.curator import propose_skill_improvement, rollback_skill
from kai_api.memory_intel import extract_graph, extract_instincts, reflect_memories
from kai_core import AgentLoop, ContextManager, ModelRouter, PermissionEngine
from kai_core.types import ModelResponse, ResponseDone, TextDelta
from kai_gateway import create_app
from kai_memory import MemoryStore
from kai_memory.arabic import normalize_arabic
from tests.conftest import ScriptedProvider


def _close(c):
    for obj in (getattr(c, "plans", None), getattr(c, "bots", None), getattr(c, "memory", None),
                getattr(c, "scheduler_store", None), getattr(c, "terminals", None)):
        try:
            if obj is not None and hasattr(obj, "shutdown"):
                pass
            elif obj is not None:
                obj.close()
        except Exception:
            pass


class _Emb(BaseHTTPRequestHandler):
    calls = 0
    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        data = json.loads(self.rfile.read(n) or b"{}")
        txt = str(data.get("input") or data.get("prompt") or "")
        _Emb.calls += 1
        vec = [1.0, 0.0, 0.0] if ("نبتون" in txt or "space" in txt.lower()) else ([0.0, 1.0, 0.0] if "قهوه" in normalize_arabic(txt) else [0.2, 0.2, 0.1])
        body = json.dumps({"embeddings": [vec]} if self.path.endswith("/api/embed") else {"embedding": vec}).encode()
        self.send_response(200); self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass


def test_arabic_normalization_fts_and_hybrid_conflicts(tmp_path):
    assert normalize_arabic("  أَهْلاً بِكُمْ يَا عَزيزِي  ") == normalize_arabic("اهلا بكم يا عزيزي")
    assert normalize_arabic("مَدْرَسَةٌ") == "مدرسه"
    srv = HTTPServer(("127.0.0.1", 0), _Emb)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    store = MemoryStore(tmp_path / "mem.db")
    try:
        store.configure_memory_settings({"memory_embedding_model": "nomic-embed-text", "memory_hybrid_search": True,
                                         "memory_vector_weight": 0.55, "memory_conflict_threshold": 0.8,
                                         "memory_embedding_base_url": base})
        m1 = store.add_memory_smart("نبتون كوكب أزرق بعيد")
        assert m1["action"] == "created" and m1["embedding_stored"] is True
        # exact duplicate rejected cleanly (no new row)
        dup = store.add_memory_smart("نبتون كوكب ازرق بعيد")
        assert dup["action"] == "duplicate" and dup["memory_id"] == m1["memory_id"]
        assert len(store.list_memories()) == 1
        # semantic conflict creates review + conflict, old stays
        m2 = store.add_memory_smart("space planet blue far away")
        assert m2["action"] == "conflict" and m2["conflict"]["kind"] in ("supersede", "merge")
        assert len(store.list_memories()) == 2
        conflicts = store.list_memory_conflicts("pending")
        assert len(conflicts) == 1 and conflicts[0]["review_id"]
        reviews = store.list_reviews(decision="deferred")
        assert any(r["id"] == conflicts[0]["review_id"] for r in reviews)
        # hybrid search finds semantic match even without shared keywords
        res = store.search_memories("space", limit=5)
        assert res and res[0]["score"] > 0 and "scores" in res[0] and res[0]["match_type"] in ("hybrid", "vector", "keyword")
        pack = store.build_recall_pack("space", token_budget=600, record_usage=False)
        assert pack["search_mode"] in ("hybrid", "keyword") and pack["items"]
        assert all("scores" in i for i in pack["items"] if i.get("id") != "summary")
        # resolve merge keeps old traceable + lineage
        merged = store.resolve_memory_conflict(conflicts[0]["id"], "merge", merged_content="نبتون كوكب أزرق بعيد")
        assert merged["action"] == "merge" and merged["lineage"]
        assert store.get_memory(m1["memory_id"]) is not None
        assert store.list_memory_conflicts("pending") == []
        # status/backfill
        st = store.memory_embedding_status()
        assert st["embedded"] >= 2 and st["model"] == "nomic-embed-text"
        bf = store.backfill_memory_embeddings(limit=10)
        assert bf["failed"] == 0
        # fallback FTS when Ollama unavailable
        store.configure_memory_settings({"memory_embedding_model": "nomic-embed-text", "memory_embedding_base_url": "http://127.0.0.1:9"})
        fb = store.search_memories("نبتون", limit=5)
        assert fb and "نبتون" in fb[0]["content"]
        # Arabic normalized search
        ar = store.search_memories("كوكب", limit=5)
        assert ar
    finally:
        store.close(); srv.shutdown(); srv.server_close()


class RawProv(ScriptedProvider):
    async def stream(self, messages, **kwargs):
        self.calls.append({"messages": list(messages), **kwargs})
        item = self.script.pop(0) if self.script else ModelResponse(content="(none)")
        for i in range(0, len(item.content or ""), 12):
            yield TextDelta(text=(item.content or "")[i:i + 12])
            await asyncio.sleep(0)
        yield ResponseDone(message=item)


@pytest.mark.asyncio
async def test_reflect_instincts_extract_graph_temporal_blocks_and_curator(tmp_path):
    c = AppContainer(tmp_path / "data", tmp_path / "ws", start_scheduler=False, start_channels=False, recover_state=False)
    try:
        prov = RawProv([
            # reflect
            ModelResponse(content=json.dumps([
                {"content": "المستخدم يفضل الاختبارات السريعة", "kind": "preference", "tags": ["اختبار"], "evidence": "ملخص"},
                {"content": "token: sk-abcdefghijklmnopqrstuvwx", "kind": "fact"},
            ])),
            # instincts extraction
            ModelResponse(content=json.dumps([{"text": "افحص الملفات قبل التعديل", "tags": ["python", "ملفات"], "confidence": 0.8, "evidence": ["receipt"]}])),
            # graph extraction
            ModelResponse(content=json.dumps({"entities": [{"name": "KAI", "kind": "project"}, {"name": "نبتون", "kind": "project"}],
                                              "relations": [{"source": "KAI", "target": "نبتون", "relation_type": "uses", "valid_from": 100, "valid_to": 200}]})),
            # curator proposal
            ModelResponse(content=json.dumps({"description": "وصف محدث", "instructions": "خطوة 1: افحص\nخطوة 2: نفذ\nخطوة 3: تحقق ثم أنهِ."})),
        ])
        c.router.register("fake", prov); c.router.set_active("fake", "fake-1")
        c.settings["active_provider"] = "fake"; c.settings["active_model"] = "fake-1"
        c.memory.ensure_session("s-ref")
        c.memory.add_message("s-ref", __import__("kai_core").Message(role="user", content="حديث عن الاختبارات"))
        c.memory.add_memory("ذاكرة قديمة للاختبارات")
        # reflect disabled by default
        with pytest.raises(ValueError):
            await reflect_memories(c)
        c.update_settings({"memory_reflect_enabled": True, "memory_reflect_limit": 5})
        ref = await reflect_memories(c)
        assert ref["ok"] and len(ref["created"]) == 1 and ref["skipped"] == 1
        assert all(r["decision"] == "deferred" for r in ref["created"])
        assert "sk-abcdefghijklmnopqrstuvwx" not in json.dumps(ref)
        # instincts extraction pending only
        c.memory.record_turn_evidence = None
        c.memory.create_turn_receipt("sub-e", "s-ref", 1, user_text="مهمة ناجحة", run_id="r1")
        c.memory.update_turn_receipt("sub-e", 1, status="succeeded", tools=[{"name": "file_manager", "ok": True}])
        inst_res = await extract_instincts(c)
        assert inst_res["count"] == 1 and inst_res["created"][0]["status"] == "pending"
        inst = inst_res["created"][0]
        # pending instinct not matched; active matched by tag only
        assert c.memory.match_instincts("اكتب python") == []
        assert c.memory.review_instinct(inst["id"], "active")["status"] == "active"
        assert c.memory.match_instincts("اكتب python") and not c.memory.match_instincts("موضوع طبخ")
        # graph extraction + temporal validity
        with pytest.raises(ValueError):
            await extract_graph(c, text="KAI uses نبتون")
        c.update_settings({"memory_graph_enabled": True})
        g = await extract_graph(c, memory_id=c.memory.list_memories()[0]["id"])
        assert g["entity_count"] == 2 and g["relation_count"] == 1
        assert c.memory.get_memory_graph("KAI", valid_at=150)["relations"]
        assert c.memory.get_memory_graph("KAI", valid_at=250)["relations"] == []
        assert c.memory.get_memory_graph("KAI", valid_at=50)["relations"] == []
        # memory blocks CRUD + AgentLoop injection
        c.update_settings({"memory_blocks_enabled": True, "instincts_enabled": True, "instincts_max_tokens": 200})
        c.memory.create_memory_block("project", "سياق المشروع", "المشروع اسمه نبتون")
        with pytest.raises(ValueError):
            c.memory.create_memory_block("project", "x", "sk-abcdefghijklmnopqrstuvwx")
        with pytest.raises(ValueError):
            c.memory.create_memory_block("project", "x", "a" * 2001)
        # AgentLoop injects matching instinct only + blocks
        c.router.register("fake", ScriptedProvider([ModelResponse(content="ok"), ModelResponse(content="ok2")]))
        c.settings["active_model"] = "fake-1"
        loop = c.make_loop()
        ev1 = [e async for e in loop.run("s-inj", "اكتب python", model_ref="fake:fake-1")]
        loop2 = c.make_loop()
        ev2 = [e async for e in loop2.run("s-inj2", "موضوع طبخ", model_ref="fake:fake-1")]
        calls = c.router.provider("fake").calls
        sys1 = calls[0]["messages"][0].content if calls else ""
        # system prompt carries memory block/instincts via provider system separately
        system1 = calls[0].get("system") or ""
        system2 = calls[-1].get("system") or ""
        assert "المشروع اسمه نبتون" in system1 and "افحص الملفات قبل التعديل" in system1
        assert "افحص الملفات قبل التعديل" not in system2
        # curator propose (pending, no change) then approve applies + backup + rollback
        c.router.register("fake", ScriptedProvider([ModelResponse(content=json.dumps({
            "description": "وصف محدث", "instructions": "خطوة 1: افحص\nخطوة 2: نفذ\nخطوة 3: تحقق ثم أنهِ."}))]))
        skill = c.skills.create("curator-probe", "وصف قديم", "خطوة قديمة طويلة بما يكفي للتحقق من الصياغة.", overwrite=True)
        path = Path(skill.path) / "SKILL.md"
        before = path.read_text(encoding="utf-8")
        proposal = await propose_skill_improvement(c, "curator-probe")
        assert proposal["draft"]["status"] == "pending" and "خطوة 1" in proposal["diff"]
        assert path.read_text(encoding="utf-8") == before  # never auto-modified
        with TestClient(create_app(c)) as client:
            dec = client.post(f"/api/skills/drafts/{proposal['draft']['id']}/approve", json={"reason": "مراجعة"})
            assert dec.status_code == 200 and dec.json()["activation"]["ok"] is True
            assert "خطوة 1" in path.read_text(encoding="utf-8")
            assert client.get("/api/skills/curator-probe/versions").json()["versions"]
            rb = client.post("/api/skills/curator-probe/rollback")
            assert rb.status_code == 200 and "خطوة قديمة" in path.read_text(encoding="utf-8")
    finally:
        _close(c)


def test_rest_memory_blocks_instincts_conflicts_bench_and_reflect(container):
    with TestClient(create_app(container)) as client:
        st = client.get("/api/settings").json()["settings"]
        assert st["memory_hybrid_search"] is True and st["memory_embedding_model"]
        assert st["memory_reflect_enabled"] is False and st["instincts_enabled"] is False
        # blocks CRUD
        b = client.post("/api/memory-blocks", json={"kind": "user", "title": "المستخدم", "content": "يحب القهوة السادة"})
        assert b.status_code == 200 and b.json()["block"]["kind"] == "user"
        bid = b.json()["block"]["id"]
        assert client.patch(f"/api/memory-blocks/{bid}", json={"content": "يحب الشاي"}).json()["block"]["content"] == "يحب الشاي"
        assert len(client.get("/api/memory-blocks").json()["blocks"]) == 1
        assert client.delete(f"/api/memory-blocks/{bid}").json()["deleted"] is True
        # instincts CRUD/review
        i = client.post("/api/instincts", json={"text": "اختبر دائماً", "tags": ["اختبار"]})
        assert i.status_code == 200 and i.json()["instinct"]["status"] == "pending"
        iid = i.json()["instinct"]["id"]
        assert client.get("/api/instincts?status=pending").json()["instincts"]
        assert client.post(f"/api/instincts/{iid}/review", json={"decision": "active"}).json()["instinct"]["status"] == "active"
        assert client.patch(f"/api/instincts/{iid}", json={"text": "اختبر قبل الإنهاء"}).status_code == 200
        assert client.delete(f"/api/instincts/{iid}").json()["deleted"] is True
        # conflict resolve via API
        m1 = client.post("/api/memories", json={"content": "ذكرى أصلية"}).json()
        assert m1["action"] == "created"
        dup = client.post("/api/memories", json={"content": "ذكرى أصلية"}).json()
        assert dup["deduplicated"] is True and dup["memory"]["id"] == m1["memory"]["id"]
        assert client.get("/api/memories/conflicts").status_code == 200
        # reflect disabled clear error
        assert client.post("/api/memories/reflect", json={}).status_code == 400
        # graph manual CRUD + query
        e1 = client.post("/api/memories/graph/entities", json={"name": "KAI", "kind": "project"}).json()["entity"]
        rel = client.post("/api/memories/graph/relations", json={"source": "KAI", "target": "نبتون", "relation_type": "uses",
                                                                 "valid_from": 10, "valid_to": 20})
        assert rel.status_code == 200
        assert client.get("/api/memories/graph?query=KAI&valid_at=15").json()["relations"]
        assert client.get("/api/memories/graph?query=KAI&valid_at=25").json()["relations"] == []
        assert client.get("/api/memories/graph/entities").json()["entities"]
        # bench suites + mock run + comparison + runs
        suites = client.get("/api/bench/suites").json()["suites"]
        assert suites and {"reasoning", "tool_use", "memory", "arabic", "security"} <= set(suites[0]["categories"])
        r1 = client.post("/api/bench/run", json={"suite": "local", "mock": True})
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["ok"] and d1["score"] >= 0.8 and d1["total"] == 5 and d1["comparison"] is None
        r2 = client.post("/api/bench/run", json={"suite": "local", "mock": True, "limit": 3}).json()
        assert r2["total"] == 3 and r2["comparison"] and r2["comparison"]["previous_run_id"] == d1["run_id"]
        assert client.get("/api/bench/runs").json()["runs"]
        assert client.post("/api/bench/run", json={"suite": "nope"}).status_code == 400
