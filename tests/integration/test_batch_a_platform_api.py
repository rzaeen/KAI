"""Batch A REST integration: settings, providers/status, plugins, importers, insights, leases, pairing."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kai_core import PermissionEngine, Tool, ToolResult
from kai_gateway import create_app


class WriteProbe(Tool):
    name = "probe_write"
    description = "write"
    permission = "write"

    async def execute(self, args, ctx):
        return ToolResult(ok=True, output="ok")


def test_settings_api_new_features_validation_and_masking(container):
    with TestClient(create_app(container)) as client:
        st = client.get("/api/settings").json()["settings"]
        assert st["context_compression"] is True
        assert st["context_compression_ratio"] == 0.5
        assert st["context_keep_recent"] == 6
        assert st["model_fallback"] == []
        assert st["learning_loop_enabled"] is False
        assert st["user_profile_provider"]["enabled"] is False
        r = client.put("/api/settings", json={
            "context_compression": True, "context_compression_ratio": 0.6, "context_keep_recent": 7,
            "model_fallback": ["fake:fake-2", "alt:m"], "terminal_backend": "ssh",
            "subagent_profiles": {"fast": {"provider": "fake", "model": "fake-2", "max_steps": 3}},
            "user_profile_provider": {"enabled": True, "base_url": "https://p.example.test",
                                      "api_key": "secret-user-profile-key-9999", "user_id": "me"},
        })
        assert r.status_code == 200
        s = r.json()["settings"]
        assert s["context_compression_ratio"] == 0.6 and s["context_keep_recent"] == 7
        assert s["model_fallback"] == ["fake:fake-2", "alt:m"] and s["terminal_backend"] == "ssh"
        assert s["subagent_profiles"]["fast"]["max_steps"] == 3
        assert s["user_profile_provider"]["api_key"] == "[REDACTED]"
        assert "secret-user-profile-key-9999" not in r.text
        got = client.get("/api/settings")
        assert "secret-user-profile-key-9999" not in got.text
        assert got.json()["settings"]["user_profile_provider"]["api_key"] == "[REDACTED]"
        # invalid values ignored safely
        r2 = client.put("/api/settings", json={
            "context_compression_ratio": 0.9, "context_keep_recent": 1,
            "model_fallback": ["p:m", "q:n", "r:o", "s:p", "t:q", "u:r"],
            "subagent_profiles": {"bad name!": {}}, "terminal_backend": "magic",
        })
        assert r2.status_code == 200
        s2 = r2.json()["settings"]
        assert s2["context_compression_ratio"] == 0.6 and s2["context_keep_recent"] == 7
        assert s2["model_fallback"] == ["fake:fake-2", "alt:m"]
        assert s2["subagent_profiles"]["fast"]["max_steps"] == 3 and s2["terminal_backend"] == "ssh"
        # typed schema rejects impossible boolean type without mutation
        bad = client.put("/api/settings", json={"context_compression": ["no"]})
        assert bad.status_code in (400, 422)
        assert client.get("/api/settings").json()["settings"]["context_compression"] is True
        up = client.get("/api/user-profile").json()
        assert up["enabled"] is True and up["api_key_set"] is True and "secret-user-profile" not in json.dumps(up)


def test_providers_status_and_multi_key_endpoints_never_leak_keys(container):
    secret1 = "sk-status-secret-one-1111"
    secret2 = "sk-status-secret-two-2222"
    secret3 = "sk-status-secret-three-3333"
    with TestClient(create_app(container)) as client:
        r = client.post("/api/providers", json={
            "id": "rot-prov", "kind": "custom", "label": "Rot",
            "base_url": "https://api.example.test/v1", "api_keys": [secret1, secret2], "models": ["m"],
        })
        assert r.status_code == 200
        assert r.json()["provider"]["key_count"] == 2
        assert secret1 not in r.text and secret2 not in r.text
        status = client.get("/api/providers/status")
        assert status.status_code == 200
        body = status.json()
        assert list(body) == ["providers"]
        item = next(p for p in body["providers"] if p["id"] == "rot-prov")
        assert item == {"id": "rot-prov", "configured": True, "key_count": 2, "last4": ["1111", "2222"]}
        assert secret1 not in status.text and secret2 not in status.text
        add = client.post("/api/providers/rot-prov/keys", json={"key": secret3})
        assert add.status_code == 200
        assert add.json()["provider"]["key_count"] == 3
        assert secret3 not in add.text
        assert any(p["id"] == "rot-prov" and p["key_count"] == 3 and p["last4"][-1] == "3333"
                   for p in add.json()["status"]["providers"])
        rm = client.delete("/api/providers/rot-prov/keys/1")
        assert rm.status_code == 200
        assert rm.json()["provider"]["last4"] == ["1111", "3333"]
        assert client.post("/api/providers/nope/keys", json={"key": "x"}).status_code == 404
        assert client.delete("/api/providers/rot-prov/keys/99").status_code == 400
        assert client.post("/api/providers/rot-prov/keys", json={"key": ""}).status_code == 400
        # legacy api_key request still works and masks
        legacy = client.post("/api/providers", json={
            "id": "legacy-prov", "kind": "custom", "base_url": "https://api.example.test/v1",
            "api_key": "sk-legacy-secret-abcd",
        })
        assert legacy.status_code == 200 and legacy.json()["provider"]["last4"] == ["abcd"]
        assert "sk-legacy-secret-abcd" not in legacy.text


def test_plugins_manifest_validation_enable_disable_and_no_execution(container):
    plugins = container.data_dir / "plugins"
    good = plugins / "sample-plugin"
    good.mkdir(parents=True)
    marker = container.data_dir / "plugin-executed.marker"
    (good / "main.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('ran')\n", encoding="utf-8")
    (good / "manifest.json").write_text(json.dumps({
        "schema": "kai.plugin.v1", "id": "sample-plugin", "name": "Sample Plugin",
        "version": "1.2.3", "description": "plugin for tests", "entrypoint": "main.py",
        "permissions": ["files.read", "tools"],
    }), encoding="utf-8")
    bad = plugins / "bad-plugin"
    bad.mkdir()
    (bad / "manifest.json").write_text(json.dumps({
        "id": "bad-plugin", "name": "Bad", "version": "1.0.0", "permissions": ["root"],
    }), encoding="utf-8")
    traversal = plugins / "traversal-plugin"
    traversal.mkdir()
    (traversal / "manifest.json").write_text(json.dumps({
        "id": "traversal-plugin", "name": "Trav", "version": "1.0.0", "entrypoint": "../evil.py",
    }), encoding="utf-8")
    with TestClient(create_app(container)) as client:
        listing = client.get("/api/plugins")
        assert listing.status_code == 200
        by_id = {p["id"]: p for p in listing.json()["plugins"]}
        assert by_id["sample-plugin"]["valid"] is True and by_id["sample-plugin"]["enabled"] is False
        assert by_id["bad-plugin"]["valid"] is False and any("permission" in e for e in by_id["bad-plugin"]["errors"])
        assert by_id["traversal-plugin"]["valid"] is False
        assert not marker.exists()
        en = client.post("/api/plugins/sample-plugin/enable")
        assert en.status_code == 200 and en.json()["plugin"]["enabled"] is True
        assert not marker.exists()  # enabling never imports/executes plugin code
        state = json.loads((container.data_dir / "plugins_state.json").read_text(encoding="utf-8"))
        assert state["enabled"].get("sample-plugin") is True
        assert client.post("/api/plugins/bad-plugin/enable").status_code == 400
        assert client.post("/api/plugins/traversal-plugin/enable").status_code == 400
        assert client.post("/api/plugins/missing/enable").status_code == 404
        dis = client.post("/api/plugins/sample-plugin/disable")
        assert dis.status_code == 200 and dis.json()["plugin"]["enabled"] is False
        assert json.loads((container.data_dir / "plugins_state.json").read_text(encoding="utf-8"))["enabled"] == {}
        assert client.post("/api/plugins/sample-plugin/enable").status_code == 200
    # enabled state persists for a fresh manager
    from kai_api.plugins import PluginManager
    fresh = PluginManager(container.data_dir).get_plugin("sample-plugin")
    assert fresh is not None and fresh["enabled"] is True


def test_importers_preview_apply_no_key_stealing_and_confirm_required(container):
    root = container.data_dir / "imports" / "openclaw"
    (root / "skills" / "imported-skill").mkdir(parents=True)
    secret = "sk-import-secret-abcdefghijklmnopqrstuvwx"
    (root / "MEMORY.md").write_text(
        "المستخدم يفضل الاختبارات السريعة.\nAPI_KEY=" + secret + "\nمعلومة ثانية مفيدة.\n", encoding="utf-8")
    (root / "credentials.json").write_text(json.dumps({"api_key": secret, "token": "nope"}), encoding="utf-8")
    (root / "skills" / "imported-skill" / "SKILL.md").write_text(
        "---\nname: imported-skill\ndescription: مهارة مستوردة للاختبار\nversion: 1.0.0\n---\n"
        "اتبع الخطوات الموثقة بعناية وتأكد من النتيجة قبل الإنهاء.\n", encoding="utf-8")
    with TestClient(create_app(container)) as client:
        sources = client.get("/api/import/sources").json()["sources"]
        assert {s["id"] for s in sources} >= {"openclaw", "claude", "codex", "cursor"}
        assert next(s for s in sources if s["id"] == "openclaw")["available"] is True
        preview = client.post("/api/import/preview", json={"source": "openclaw"})
        assert preview.status_code == 200
        pdata = preview.json()
        assert pdata["counts"]["memories"] >= 1 and pdata["counts"]["skills"] == 1
        assert secret not in preview.text and "credentials.json" not in json.dumps(pdata)
        assert pdata["warnings"]
        # preview is read-only
        assert container.memory.list_memories() == []
        assert container.skills.get("imported-skill") is None
        no_confirm = client.post("/api/import/apply", json={"source": "openclaw"})
        assert no_confirm.status_code == 400
        assert container.memory.list_memories() == [] and container.skills.get("imported-skill") is None
        applied = client.post("/api/import/apply", json={"source": "openclaw", "confirm": True})
        assert applied.status_code == 200
        adata = applied.json()
        assert set(adata) == {"imported", "skipped", "warnings"}
        assert adata["imported"] >= 2 and isinstance(adata["skipped"], int)
        assert secret not in applied.text
        memories = container.memory.list_memories()
        assert memories and secret not in json.dumps(memories)
        assert any("الاختبارات السريعة" in m["content"] for m in memories)
        assert container.skills.get("imported-skill") is not None
        # second apply is deduplicated
        again = client.post("/api/import/apply", json={"source": "openclaw", "confirm": True}).json()
        assert again["imported"] == 0 and again["skipped"] >= 2
        assert client.post("/api/import/preview", json={"source": "unknown"}).status_code == 400
        assert client.post("/api/import/apply", json={"source": "unknown", "confirm": True}).status_code == 400


def test_insights_exact_shape_values_and_validation(container):
    now = time.time()
    with container.memory._lock:
        rows = [
            ("fake", "model-a", 100, 20, 120, 0.03, 1, now - 3600),
            ("fake", "model-b", 50, 10, 60, 0.0, 0, now - 7200),
            ("fake", "model-a", 10, 5, 15, 0.01, 1, now - 40 * 86400),
        ]
        for r in rows:
            container.memory._conn.execute(
                """INSERT INTO run_costs(provider, model, prompt_tokens, completion_tokens, total_tokens,
                                         cost_usd, cost_known, created_at)
                   VALUES (?,?,?,?,?,?,?,?)""", r)
        container.memory._conn.commit()
    container.memory.record_tool_call("s1", "terminal", True, created_at=now - 100)
    container.memory.record_tool_call("s1", "terminal", True, created_at=now - 50)
    container.memory.record_tool_call("s1", "file_manager", True, created_at=now - 10)
    with TestClient(create_app(container)) as client:
        r = client.get("/api/insights?days=7")
        assert r.status_code == 200
        data = r.json()
        assert set(data) == {"days", "totals", "by_day", "by_model", "by_tool"}
        assert data["days"] == 7
        assert set(data["totals"]) == {"runs", "tokens", "prompt_tokens", "completion_tokens",
                                       "known_cost_usd", "unknown_cost_runs"}
        assert data["totals"]["runs"] == 2 and data["totals"]["tokens"] == 180
        assert data["totals"]["prompt_tokens"] == 150 and data["totals"]["completion_tokens"] == 30
        assert round(data["totals"]["known_cost_usd"], 4) == 0.03
        assert data["totals"]["unknown_cost_runs"] == 1
        assert data["by_day"] and set(data["by_day"][0]) == {"date", "runs", "tokens", "cost_usd"}
        assert sum(d["runs"] for d in data["by_day"]) == 2
        assert set(data["by_model"][0]) == {"model", "runs", "tokens", "cost_usd"}
        models = {m["model"]: m for m in data["by_model"]}
        assert models["model-a"]["runs"] == 1 and models["model-b"]["runs"] == 1
        tools = {t["tool"]: t["calls"] for t in data["by_tool"]}
        assert tools == {"terminal": 2, "file_manager": 1}
        r30 = client.get("/api/insights?days=30").json()
        assert r30["days"] == 30 and r30["totals"]["runs"] == 2
        r90 = client.get("/api/insights?days=90").json()
        assert r90["days"] == 90 and r90["totals"]["runs"] == 3
        assert client.get("/api/insights?days=14").status_code == 400
        assert client.get("/api/insights?days=abc").status_code == 400


@pytest.mark.asyncio
async def test_approval_leases_api_and_permission_engine_revocation(container):
    with TestClient(create_app(container)) as client:
        r = client.post("/api/approval-leases", json={
            "tool": "probe_write", "session_id": "lease-sess", "level": "write", "ttl_seconds": 60,
            "reason": "temporary test",
        })
        assert r.status_code == 200
        lease = r.json()["lease"]
        lease_id = lease["id"]
        assert lease["active"] is True and lease["tool"] == "probe_write"
        listed = client.get("/api/approval-leases").json()["leases"]
        assert any(x["id"] == lease_id for x in listed)
        engine = PermissionEngine(workspace=str(container.workspace), lease_store=container.approval_leases)
        tool = WriteProbe()
        decision = await engine.check(tool, {}, session_id="lease-sess")
        assert decision.allowed is True and decision.reason == "lease"
        other = await engine.check(tool, {}, session_id="other-sess")
        assert other.allowed is False
        assert client.post("/api/approval-leases", json={"level": "dangerous", "ttl_seconds": 60}).status_code == 400
        assert client.post("/api/approval-leases", json={"ttl_seconds": 0}).status_code == 400
        rev = client.delete(f"/api/approval-leases/{lease_id}")
        assert rev.status_code == 200 and rev.json()["revoked"] is True
        denied = await engine.check(tool, {}, session_id="lease-sess")
        assert denied.allowed is False
        assert client.delete(f"/api/approval-leases/{lease_id}").status_code == 200
        assert client.delete("/api/approval-leases/999999").status_code == 404
        # wildcard tool lease then revoke-all
        r2 = client.post("/api/leases", json={"tool": "*", "level": "write", "ttl_seconds": 60, "session_id": "*"})
        assert r2.status_code == 200
        assert (await engine.check(tool, {}, session_id="any")).allowed is True
        rev_all = client.post("/api/leases/revoke-all")
        assert rev_all.status_code == 200 and rev_all.json()["revoked"] >= 1
        assert (await engine.check(tool, {}, session_id="any")).allowed is False


def test_dm_pairing_api_hashed_single_use_and_safe_defaults(container):
    with TestClient(create_app(container)) as client:
        assert client.get("/api/pairing").json()["codes"] == []
        issued = client.post("/api/pairing", json={"user_id": 777, "chat_id": 778, "ttl_seconds": 300})
        assert issued.status_code == 200
        data = issued.json()
        code = data["code"]
        assert len(code) == 8 and data["user_id"] == 777
        listed = client.get("/api/pairing")
        assert listed.status_code == 200 and '"code":' not in listed.text
        assert code not in listed.text
        # code is bound to the user and single-use
        assert client.post("/api/pairing/redeem", json={"code": code, "user_id": 999, "chat_id": 998}).status_code == 400
        ok = client.post("/api/pairing/redeem", json={"code": code, "user_id": 777, "chat_id": 778})
        assert ok.status_code == 200 and ok.json()["ok"] is True
        assert client.post("/api/pairing/redeem", json={"code": code, "user_id": 777, "chat_id": 778}).status_code == 400
        second = client.post("/api/pairing", json={"user_id": 888, "ttl_seconds": 300}).json()
        assert client.delete(f"/api/pairing/{second['id']}").status_code == 200
        assert client.post("/api/pairing/redeem", json={"code": second["code"], "user_id": 888}).status_code == 400
        assert client.post("/api/pairing", json={"user_id": True}).status_code in (400, 422)
        # raw pairing store never persists plaintext code
        raw = (container.data_dir / "pairing.db").read_bytes()
        assert code.encode() not in raw and second["code"].encode() not in raw


def test_learning_review_queue_api_never_auto_activates(container):
    review = container.memory.propose_memory("درس مقترح", kind="lesson", scope="session", session_id="s1",
                                             reason="auto learning proposal")
    draft = container.memory.propose_skill_draft("draft-skill", kind="new", description="d",
                                                 instructions="# Draft\n\nDo the thing.", tags="learning-loop")
    with TestClient(create_app(container)) as client:
        status = client.get("/api/learning/status").json()
        assert status["pending_memory_reviews"] == 1 and status["pending_skill_drafts"] == 1
        drafts = client.get("/api/learning/drafts?status=pending").json()["drafts"]
        assert len(drafts) == 1 and drafts[0]["status"] == "pending"
        assert container.memory.list_memories() == [] and container.skills.get("draft-skill") is None
        decided = client.post(f"/api/skills/drafts/{draft['id']}/approve")
        assert decided.status_code == 200 and decided.json()["draft"]["status"] == "approved"
        # explicit approval creates the reviewed skill; nothing was auto-activated before it
        assert decided.json()["activation"]["ok"] is True
        assert container.skills.get("draft-skill") is not None
        draft2 = container.memory.propose_skill_draft("refused-skill", kind="new", description="d",
                                                      instructions="# Refused\n\nDo not install this.")
        ref2 = client.post(f"/api/learning/drafts/{draft2['id']}/refuse")
        assert ref2.status_code == 200 and ref2.json()["draft"]["status"] == "refused"
        assert container.skills.get("refused-skill") is None
        refused = client.post(f"/api/learning/drafts/{draft['id']}/refuse")
        assert refused.status_code in (400, 409)  # already decided
