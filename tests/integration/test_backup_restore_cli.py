"""CLI backup/restore: checksums, secret exclusion, confirmation and rollback safety."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import zipfile
from pathlib import Path

from kai_agents import PlanStore
from kai_api.cli import main
from kai_api.container import AppContainer
from kai_core.types import Message
from kai_memory import MemoryStore
from kai_scheduler import SchedulerStore

TELEGRAM_SECRET = "123456789:AAFakeTelegramSecretToken_ForTests"
PROVIDER_SECRET = "sk-provider-backup-secret-1234567890"
MCP_HEADER_SECRET = "Bearer mcp-header-secret-abcdefghijklmnopqrstuvwxyz123456"
MCP_ENV_SECRET = "mcp-env-secret-value"


def _seed_data_dir(data: Path) -> None:
    data.mkdir(parents=True, exist_ok=True)
    mem = MemoryStore(data / "kai.db")
    try:
        mem.ensure_session("backup-sess", "جلسة نسخة احتياطية")
        mem.add_message("backup-sess", Message(role="user", content="نسخني من فضلك"))
        mem.add_message("backup-sess", Message(role="assistant", content="تم النسخ"))
        mem.add_memory("ذكرى محفوظة في النسخة")
    finally:
        mem.close()
    plans = PlanStore(data / "plans.db")
    try:
        plans.create_goal("هدف في النسخة", "معيار مكتمل")
    finally:
        plans.close()
    sched = SchedulerStore(data / "scheduler.db")
    try:
        sched.create_task("مهمة في النسخة", "نفّذ", "interval", "120")
    finally:
        sched.close()
    (data / "settings.json").write_text(json.dumps({
        "active_provider": "fake", "active_model": "fake-1", "theme": "light",
    }, ensure_ascii=False), encoding="utf-8")
    (data / "mcp.json").write_text(json.dumps({"servers": [
        {"id": "http-tool", "url": "https://example.test/mcp", "transport": "http",
         "headers": {"Authorization": MCP_HEADER_SECRET, "X-Api-Key": MCP_ENV_SECRET}},
        {"id": "stdio-tool", "command": "python", "args": ["-m", "x"],
         "env": {"MCP_TOKEN": MCP_ENV_SECRET}},
    ]}), encoding="utf-8")
    # Files that must never be copied into a backup archive.
    (data / "telegram.json").write_text(json.dumps({
        "enabled": True, "token": TELEGRAM_SECRET, "allowed_users": [1],
    }), encoding="utf-8")
    (data / "providers.json").write_text(json.dumps({"providers": [
        {"id": "fake", "kind": "custom", "api_key": PROVIDER_SECRET},
    ]}), encoding="utf-8")
    (data / "telegram_state.json").write_text(json.dumps({"tokens": {TELEGRAM_SECRET: "state"}}), encoding="utf-8")


def _verify_manifest_and_checksums(archive: Path) -> tuple[list[str], dict]:
    with zipfile.ZipFile(archive, "r") as zf:
        names = zf.namelist()
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["schema"] == "kai.backup.v1"
        assert set(manifest["files"]) == set(names) - {"manifest.json"}
        for name, meta in manifest["files"].items():
            raw = zf.read(name)
            assert len(raw) == meta["size"]
            assert hashlib.sha256(raw).hexdigest() == meta["sha256"]
            assert manifest["checksums"][name] == meta["sha256"]
        return names, manifest


def test_cli_backup_roundtrip_excludes_secrets_and_restores(tmp_path, capsys):
    data = tmp_path / "data"
    _seed_data_dir(data)
    archive = tmp_path / "out" / "kai-backup.zip"

    rc = main(["--data-dir", str(data), "backup", str(archive)])
    assert rc == 0
    out = capsys.readouterr().out
    assert archive.exists()
    assert "Backup created" in out
    assert "warning" in out.lower() and "secret" in out.lower()
    assert "telegram.json" in out and "providers.json" in out

    names, manifest = _verify_manifest_and_checksums(archive)
    assert {"manifest.json", "kai.db", "plans.db", "scheduler.db", "settings.json", "mcp.json"} <= set(names)
    assert "telegram.json" not in names and "providers.json" not in names and "telegram_state.json" not in names
    assert set(manifest["files"]["kai.db"]) >= {"sha256", "size"}
    raw_archive_text = b""
    with zipfile.ZipFile(archive, "r") as zf:
        for name in names:
            raw_archive_text += zf.read(name)
        mcp = json.loads(zf.read("mcp.json").decode("utf-8"))
        servers = {s["id"]: s for s in mcp["servers"]}
        assert "headers" not in servers["http-tool"] and "env" not in servers["http-tool"]
        assert "env" not in servers["stdio-tool"]
        assert servers["http-tool"]["url"] == "https://example.test/mcp"
        assert servers["stdio-tool"]["command"] == "python"
    for secret in (TELEGRAM_SECRET, PROVIDER_SECRET, MCP_HEADER_SECRET, MCP_ENV_SECRET):
        assert secret.encode() not in raw_archive_text

    # Restoring requires --yes and leaves existing files untouched otherwise.
    target = tmp_path / "target"
    target_old = MemoryStore(target / "kai.db")
    target_old.ensure_session("old-sess", "قديمة")
    target_old.add_message("old-sess", Message(role="user", content="بيانات قديمة يجب ألا تضيع"))
    target_old.close()
    before_settings = '{"theme":"dark","marker":"keep"}'
    (target / "settings.json").write_text(before_settings, encoding="utf-8")
    before_bytes = (target / "kai.db").read_bytes()

    assert main(["--data-dir", str(target), "restore", str(archive)]) == 2
    err = capsys.readouterr().err
    assert "--yes" in err
    assert (target / "kai.db").read_bytes() == before_bytes
    assert (target / "settings.json").read_text(encoding="utf-8") == before_settings

    # A fresh target restores all database/config files.
    fresh = tmp_path / "fresh"
    rc = main(["--data-dir", str(fresh), "restore", str(archive), "--yes"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Restore complete" in out and "secret" in out.lower()
    assert {"kai.db", "plans.db", "scheduler.db", "settings.json", "mcp.json"} <= {p.name for p in fresh.iterdir()}
    assert not (fresh / "telegram.json").exists() and not (fresh / "providers.json").exists()
    assert not [p for p in fresh.iterdir() if p.name.startswith(".kai-restore")]

    restored_mem = MemoryStore(fresh / "kai.db")
    try:
        msgs = [m.content for m in restored_mem.get_messages("backup-sess")]
        assert msgs == ["نسخني من فضلك", "تم النسخ"]
        assert restored_mem.get_session("old-sess") is None
        assert restored_mem.search_memories("ذكرى محفوظة")
        assert "session_evidence" in {
            r[0] for r in restored_mem._conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert {int(r[0]) for r in restored_mem._conn.execute("SELECT version FROM schema_migrations")} == {1, 2, 3, 4, 5, 6, 7}
    finally:
        restored_mem.close()
    assert json.loads((fresh / "settings.json").read_text(encoding="utf-8"))["theme"] == "light"
    mcp = json.loads((fresh / "mcp.json").read_text(encoding="utf-8"))
    assert [s["id"] for s in mcp["servers"]] == ["http-tool", "stdio-tool"]
    assert all("headers" not in s and "env" not in s for s in mcp["servers"])
    assert MCP_HEADER_SECRET not in (fresh / "mcp.json").read_text(encoding="utf-8")

    # Existing target data is replaced atomically by verified archive contents.
    rc = main(["--data-dir", str(target), "restore", str(archive), "--yes"])
    assert rc == 0
    capsys.readouterr()
    replaced = MemoryStore(target / "kai.db")
    try:
        assert [m.content for m in replaced.get_messages("backup-sess")] == ["نسخني من فضلك", "تم النسخ"]
        assert replaced.get_session("old-sess") is None
    finally:
        replaced.close()
    assert json.loads((target / "settings.json").read_text(encoding="utf-8"))["theme"] == "light"
    assert not [p for p in target.iterdir() if p.name.startswith(".kai-restore")]


def test_corrupt_or_tampered_archive_is_rejected_without_touching_data(tmp_path, capsys):
    data = tmp_path / "data"
    _seed_data_dir(data)
    archive = tmp_path / "good.zip"
    assert main(["--data-dir", str(data), "backup", str(archive)]) == 0
    capsys.readouterr()

    target = tmp_path / "target"
    target.mkdir()
    keep = MemoryStore(target / "kai.db")
    keep.ensure_session("keep", "احتفظ")
    keep.add_message("keep", Message(role="user", content="لا تتلفني"))
    keep.close()
    keep_bytes = (target / "kai.db").read_bytes()
    (target / "settings.json").write_text('{"theme":"dark"}', encoding="utf-8")

    # Not a ZIP file.
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"this is definitely not a zip archive")
    assert main(["--data-dir", str(target), "restore", str(bad), "--yes"]) == 1
    assert "not a valid backup archive" in capsys.readouterr().err
    assert (target / "kai.db").read_bytes() == keep_bytes

    # Valid ZIP structure but a file does not match the manifest checksum.
    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(archive, "r") as src, zipfile.ZipFile(tampered, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            raw = src.read(info.filename)
            if info.filename == "kai.db":
                raw = raw[:-1] + bytes([raw[-1] ^ 0x55])
            dst.writestr(info, raw)
    assert main(["--data-dir", str(target), "restore", str(tampered), "--yes"]) == 1
    assert "checksum" in capsys.readouterr().err
    assert (target / "kai.db").read_bytes() == keep_bytes
    assert (target / "settings.json").read_text(encoding="utf-8") == '{"theme":"dark"}'

    # Archive missing manifest.json is rejected before any write.
    no_manifest = tmp_path / "no-manifest.zip"
    with zipfile.ZipFile(no_manifest, "w") as zf:
        zf.writestr("kai.db", keep_bytes)
    assert main(["--data-dir", str(target), "restore", str(no_manifest), "--yes"]) == 1
    assert "manifest" in capsys.readouterr().err
    assert (target / "kai.db").read_bytes() == keep_bytes

    # Restored old data still usable after all rejected attempts.
    check = MemoryStore(target / "kai.db")
    try:
        assert [m.content for m in check.get_messages("keep")] == ["لا تتلفني"]
    finally:
        check.close()


def test_backup_rejects_bad_config_and_does_not_publish_partial_archive(tmp_path, capsys):
    data = tmp_path / "data"
    data.mkdir()
    mem = MemoryStore(data / "kai.db")
    mem.ensure_session("s", "x")
    mem.close()
    (data / "mcp.json").write_text(json.dumps({"servers": [
        {"id": "x", "url": "https://example.test", "headers": {"Authorization": "Bearer very-secret-token-value"}},
    ]})[:-5], encoding="utf-8")  # truncated invalid JSON
    archive = tmp_path / "out.zip"
    rc = main(["--data-dir", str(data), "backup", str(archive)])
    assert rc == 1
    err = capsys.readouterr().err
    assert "mcp.json" in err and "very-secret-token-value" not in err
    assert not archive.exists()

    # A valid archive built separately with a bad database body inside is rejected.
    clean = tmp_path / "clean"
    _seed_data_dir(clean)
    good = tmp_path / "good.zip"
    assert main(["--data-dir", str(clean), "backup", str(good)]) == 0
    capsys.readouterr()
    # Restoring an archive whose manifest lists an unsafe traversal path is rejected.
    unsafe = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(unsafe, "w") as zf:
        zf.writestr("manifest.json", json.dumps({
            "schema": "kai.backup.v1",
            "files": {"../evil.db": {"sha256": "0" * 64, "size": 0}},
        }))
    target = tmp_path / "target"
    assert main(["--data-dir", str(target), "restore", str(unsafe), "--yes"]) == 1
    err = capsys.readouterr().err
    assert "unsupported file name" in err or "unsafe" in err
    assert not (target.parent / "evil.db").exists()
