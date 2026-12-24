"""Wave C REST/CLI integration: plugins, importers, RPC turn, provider catalog, update install."""
from __future__ import annotations

import json, zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kai_api.cli import main
from kai_gateway import create_app


def _plugin_src(tmp_path, pid="api-plug", name=None):
    d = tmp_path / "src" / pid; d.mkdir(parents=True, exist_ok=True)
    manifest = {"schema": "kai.plugin.v1", "id": pid, "name": name or f"API {pid}", "version": "1.0.0",
                "entrypoint": "main.py", "permissions": ["files.read"]}
    (d / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (d / "main.py").write_text("raise SystemExit('must not execute on install/enable')\n", encoding="utf-8")
    return d


def test_plugins_install_enable_disable_uninstall_rest(container, tmp_path):
    src = _plugin_src(tmp_path)
    with TestClient(create_app(container)) as client:
        r = client.post("/api/plugins/install", json={"path": str(src)})
        assert r.status_code == 200
        info = r.json()["plugin"]
        assert info["id"] == "api-plug" and info["enabled"] is False and info["valid"] is True
        assert client.post("/api/plugins/install", json={"path": str(src)}).status_code == 400
        assert client.post("/api/plugins/install", json={"path": str(tmp_path / "missing")}).status_code == 404
        assert client.post("/api/plugins/install", json={"path": ""}).status_code == 400
        # zip slip rejected
        bad = tmp_path / "slip.zip"
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("../../escape.txt", "x")
            zf.writestr("manifest.json", json.dumps({"id": "slip", "name": "S", "version": "1.0.0"}))
        assert client.post("/api/plugins/install", json={"path": str(bad)}).status_code == 400
        assert not (tmp_path / "escape.txt").exists()
        assert client.post("/api/plugins/api-plug/enable").json()["plugin"]["enabled"] is True
        assert client.post("/api/plugins/api-plug/disable").json()["plugin"]["enabled"] is False
        d = client.delete("/api/plugins/api-plug")
        assert d.status_code == 200 and d.json()["ok"] is True
        assert client.delete("/api/plugins/api-plug").status_code == 404
    # CLI plugins list/install/enable/uninstall JSON
    data = tmp_path / "cli-data"; data.mkdir()
    src2 = _plugin_src(tmp_path / "cli-src", "cli-plug")
    base = ["--data-dir", str(data), "--workspace", str(tmp_path / "ws")]
    rc = main(base + ["plugins", "install", str(src2), "--json"])
    assert rc == 0
    rc_list = main(base + ["plugins", "list", "--json"])
    assert rc_list == 0


def test_importers_api_settings_instructions_overwrite(container):
    root = container.data_dir / "imports" / "cursor"; root.mkdir(parents=True)
    (root / "settings.json").write_text(json.dumps({"theme": "light", "max_steps": 8,
        "api_key": "sk-cursor-secret-1234567890123456", "http_allow_private": True}), encoding="utf-8")
    (root / "AGENTS.md").write_text("قاعدة مستوردة من Cursor: اختبر قبل الإنهاء.\n", encoding="utf-8")
    (root / "MEMORY.md").write_text("ملاحظة ذاكرة.\n", encoding="utf-8")
    with TestClient(create_app(container)) as client:
        prev = client.post("/api/import/preview", json={"source": "cursor"})
        assert prev.status_code == 200
        pdata = prev.json()
        assert "sk-cursor-secret" not in prev.text
        assert pdata["counts"]["settings"] >= 1 and pdata["counts"]["instructions"] is True
        assert pdata["settings"]["theme"] == "light" and "api_key" not in pdata["settings"]
        assert client.post("/api/import/apply", json={"source": "cursor"}).status_code == 400
        assert not (container.workspace / "AGENTS.md").exists()
        applied = client.post("/api/import/apply", json={"source": "cursor", "confirm": True})
        assert applied.status_code == 200
        data = applied.json()
        assert set(data) == {"imported", "skipped", "warnings"}
        assert container.settings["theme"] == "light" and "sk-cursor-secret" not in applied.text
        agents = container.workspace / "AGENTS.md"
        assert agents.exists() and "قاعدة مستوردة" in agents.read_text(encoding="utf-8")
        # without overwrite existing AGENTS.md stays untouched
        old = "# old\n"
        agents.write_text(old, encoding="utf-8")
        (root / "AGENTS.md").write_text("جديد\n", encoding="utf-8")
        res = client.post("/api/import/apply", json={"source": "cursor", "confirm": True}).json()
        assert agents.read_text(encoding="utf-8") == old and any("overwrite" in w for w in res["warnings"])
        # overwrite=true creates .bak and replaces atomically
        res2 = client.post("/api/import/apply", json={"source": "cursor", "confirm": True, "overwrite": True})
        assert res2.status_code == 200
        assert (container.workspace / "AGENTS.md.bak").read_text(encoding="utf-8") == old
        assert "جديد" in agents.read_text(encoding="utf-8")
        assert not list(container.workspace.glob(".AGENTS.md*.tmp*"))


def test_rpc_turn_api_and_cli_standalone(container, tmp_path):
    (container.workspace / "note.txt").write_text("zero context data", encoding="utf-8")
    scripts = container.data_dir / "rpc_scripts"; scripts.mkdir(parents=True)
    (scripts / "read_rpc.py").write_text(
        'def run(arguments, call_tool):\n'
        '    r = call_tool("file_manager", {"action": "read", "path": "note.txt"})\n'
        '    return {"tool_result": r}\n', encoding="utf-8")
    (scripts / "write_rpc.py").write_text(
        'def run(arguments, call_tool):\n'
        '    return call_tool("file_manager", {"action": "write", "path": "written.txt", "content": "x"})\n', encoding="utf-8")
    with TestClient(create_app(container)) as client:
        r = client.post("/api/rpc/turn", json={"script": "read_rpc.py", "arguments": {}})
        assert r.status_code == 200
        data = r.json()
        assert data["ok"] is True and "zero context data" in data["result"]["tool_result"]["output"]
        assert data["tool_calls"] and data["tool_calls"][0]["tool"] == "file_manager"
        denied = client.post("/api/rpc/turn", json={"script": "write_rpc.py"}).json()
        assert denied["ok"] is True and denied["result"]["ok"] is False and "explicit execute" in denied["result"]["error"]
        assert not (container.workspace / "written.txt").exists()
        assert client.post("/api/rpc/turn", json={"script": "../evil.py"}).status_code == 400
        allowed = client.post("/api/rpc/turn", json={"script": "write_rpc.py", "allow_execute": True}).json()
        assert allowed["ok"] is True and allowed["result"]["ok"] is True
        assert (container.workspace / "written.txt").exists()
    # CLI standalone turn (read-only script)
    data_dir = tmp_path / "rpc-data"; ws = tmp_path / "rpc-ws"; ws.mkdir()
    (ws / "note.txt").write_text("cli zero context", encoding="utf-8")
    rscripts = data_dir / "rpc_scripts"; rscripts.mkdir(parents=True)
    (rscripts / "read_rpc.py").write_text(
        'def run(arguments, call_tool):\n'
        '    return call_tool("file_manager", {"action": "read", "path": "note.txt"})\n', encoding="utf-8")
    rc = main(["--data-dir", str(data_dir), "--workspace", str(ws), "rpc", "read_rpc.py", "--json"])
    assert rc == 0
    rc_bad = main(["--data-dir", str(data_dir), "--workspace", str(ws), "rpc", "read_rpc.py", "--args", "[]", "--json"])
    assert rc_bad == 2


def test_provider_catalog_api_and_preset_creation(container):
    with TestClient(create_app(container)) as client:
        r = client.get("/api/providers/catalog")
        assert r.status_code == 200
        items = {p["id"]: p for p in r.json()["providers"]}
        for pid in ("openai", "openrouter", "deepseek", "groq", "mistral", "xai", "together", "fireworks", "nous-portal", "ollama", "custom"):
            assert pid in items
            assert "api_key" not in json.dumps(items[pid])
        assert items["deepseek"]["base_url"] == "https://api.deepseek.com/v1"
        assert items["nous-portal"]["base_url"] == "" and items["nous-portal"]["configurable"] is True
        created = client.post("/api/providers", json={"id": "deepseek", "api_key": "sk-deepseek-api-secret-1234"})
        assert created.status_code == 200
        prov = created.json()["provider"]
        assert prov["base_url"] == "https://api.deepseek.com/v1" and prov["label"] == "DeepSeek"
        assert "sk-deepseek-api-secret" not in created.text
        cat = {p["id"]: p for p in client.get("/api/providers/catalog").json()["providers"]}
        assert cat["deepseek"]["has_key"] is True and "sk-deepseek" not in json.dumps(cat)
        # existing providers/status still works and includes deepseek count/last4 only
        status = client.get("/api/providers/status").json()
        ds = next(p for p in status["providers"] if p["id"] == "deepseek")
        assert ds["key_count"] == 1 and ds["last4"] == ["1234"] and "sk-deepseek" not in json.dumps(status)


def test_cli_update_install_requires_yes_and_controlled_install(container, tmp_path, monkeypatch, capsys):
    data = tmp_path / "upd-data"; ws = tmp_path / "upd-ws"; ws.mkdir()
    base = ["--data-dir", str(data), "--workspace", str(ws)]
    # without --yes refuses before any network call
    called = {"fetch": 0}
    def fake_fetch(repo, timeout=1.8):
        called["fetch"] += 1
        return {"tag_name": "v2.0.0", "html_url": "https://example.test", "published_at": "2026", "assets": []}
    monkeypatch.setattr("kai_api.cli_commands.fetch_latest_release", fake_fetch)
    rc = main(base + ["update", "--install", "--json"])
    assert rc == 2 and called["fetch"] == 0
    refused = json.loads(capsys.readouterr().out)
    assert refused["error"] == "confirmation_required" and not (data / "updates").exists()
    # controlled install with mocked release + installer
    def fake_install(release, update_dir, *, version, platform=None):
        p = Path(update_dir) / version; p.mkdir(parents=True, exist_ok=True)
        (p / "README.txt").write_text("installed", encoding="utf-8")
        return {"path": str(p), "asset": "kai-linux.zip", "bytes": 10, "checksum_verified": True, "sha256": "a" * 64}
    monkeypatch.setattr("kai_api.updater.install_release", fake_install)
    rc2 = main(base + ["update", "--install", "--yes", "--json"])
    assert rc2 == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True and payload["installed"] is True and payload["install_supported"] is True
    assert Path(payload["install_path"]).is_dir() and payload["checksum_verified"] is True
    # existing --check remains check-only and reports install_supported False
    rc3 = main(base + ["update", "--check", "--json"])
    assert rc3 == 0
    check = json.loads(capsys.readouterr().out)
    assert check["install_supported"] is False and check["checked"] is True


def test_ui_contract_skill_drafts_alias_and_reason_persisted(container):
    draft = container.memory.propose_skill_draft("ui-reason-skill", kind="new", description="d",
                                                 instructions="# Draft\n\nDo it carefully.")
    with TestClient(create_app(container)) as client:
        alias = client.get("/api/skills/drafts?status=pending")
        assert alias.status_code == 200
        ids = [d["id"] for d in alias.json()["drafts"]]
        assert draft["id"] in ids
        # generic skills/{name} must still work for real skill names and 404 otherwise
        assert client.get("/api/skills/not-a-real-skill").status_code == 404
        dec = client.post(f"/api/skills/drafts/{draft['id']}/approve", json={
            "reason": "مراجعة الواجهة: معتمد", "reviewer": "ui-user",
        })
        assert dec.status_code == 200
        d = dec.json()["draft"]
        assert d["status"] == "approved" and d["reason"] == "مراجعة الواجهة: معتمد" and d["reviewer"] == "ui-user"
        d2 = container.memory.propose_skill_draft("ui-reason-skill-2", kind="new", description="d",
                                                  instructions="# Draft 2\n\nSteps.")
        ref = client.post(f"/api/learning/drafts/{d2['id']}/refuse", json={"reason": "غير مناسب"})
        assert ref.status_code == 200 and ref.json()["draft"]["reason"] == "غير مناسب"
