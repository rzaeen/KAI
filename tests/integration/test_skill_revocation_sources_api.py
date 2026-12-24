"""Integration tests for source-aware skill revocation through the gateway API."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from kai_api.container import AppContainer
from kai_gateway import create_app
from kai_skills import DEFAULT_REVOCATION_FILENAME, SAFETY_NOTICE

SHA = "b" * 40


def write_skill(root: Path, name: str, *, source: str = "local") -> Path:
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(
        "---\n"
        f"name: {name}\nversion: 1.0.0\n"
        f"description: test skill {name}\n"
        "author: Tester\nlicense: MIT\ntools: []\n"
        f"source: {source}\n"
        "---\n\n"
        f"Follow safe instructions for {name} and verify every result carefully.\n",
        encoding="utf-8",
    )
    return d


def test_api_exposes_source_revocations_and_refuses_install_and_create(tmp_path):
    data = tmp_path / "data"; ws = tmp_path / "ws"; ws.mkdir()
    skills = data / "skills"
    write_skill(skills, "source-blocked", source="https://GitHub.com/Owner/Repo.git")
    write_skill(skills, "page-blocked", source="https://Owner.github.io/Project/")
    write_skill(skills, "locked-blocked")
    write_skill(skills, "safe-skill")
    (data / "skills_lock.json").write_text(json.dumps({
        "locked-blocked": {
            "source": "github", "identifier": "https://github.com/Owner/Other.git",
            "install_path": "locked-blocked",
        },
    }), encoding="utf-8")
    (data / DEFAULT_REVOCATION_FILENAME).write_text(json.dumps({"schema": 1, "revoked": [
        {"repos": ["owner/repo.git"], "reason": "Repository withdrawn",
         "revoked_at": "2026-12-24"},
        {"urls": ["https://github.com/owner/project"], "reason": "Project page withdrawn"},
        {"repos": ["owner/other"], "reason": "Locked source withdrawn"},
    ]}), encoding="utf-8")

    container = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        with TestClient(create_app(container)) as client:
            listing = client.get("/api/skills").json()
            names = [s["name"] for s in listing["skills"]]
            assert "safe-skill" in names
            assert not {"source-blocked", "page-blocked", "locked-blocked"} & set(names)
            assert listing["revocation_errors"] == []
            revoked = listing["revoked"]
            assert revoked[0]["repos"] == ["owner/repo"] and revoked[0]["name"] == ""
            assert revoked[1]["urls"] == ["https://github.com/owner/project"]
            for name, reason in (("source-blocked", "Repository withdrawn"),
                                 ("page-blocked", "Project page withdrawn"),
                                 ("locked-blocked", "Locked source withdrawn")):
                message = listing["errors"][name][0]
                assert reason in message and SAFETY_NOTICE in message

            catalog = client.get("/api/skills/catalog").json()
            by_name = {row["name"]: row for row in catalog["skills"]}
            for name in ("source-blocked", "page-blocked", "locked-blocked"):
                rows = [row for row in catalog["skills"] if row["name"] == name]
                assert len(rows) == 1 and rows[0]["revoked"] is True
            assert by_name["safe-skill"]["enabled"] is True
            assert catalog["disabled"] == []

            # source-matched GitHub install is refused before any download
            before_dirs = sorted(p.name for p in skills.iterdir())
            r = client.post("/api/skills/install", json={
                "source": "github", "identifier": f"Owner/Repo@{SHA}",
            })
            assert r.status_code == 400
            detail = r.json()["detail"]
            assert "revoked" in detail and "Repository withdrawn" in detail and SAFETY_NOTICE in detail
            assert sorted(p.name for p in skills.iterdir()) == before_dirs

            # ordinary local creation still works
            r = client.post("/api/skills", json={
                "name": "new-allowed-skill", "description": "d",
                "instructions": "Long enough instructions text for validation.",
                "source": "local",
            })
            assert r.status_code == 200

            (data / DEFAULT_REVOCATION_FILENAME).write_text(json.dumps({"schema": 1, "revoked": [
                {"urls": ["https://Example.COM/Team/Tool.git"], "reason": "Blocked source URL"},
            ]}), encoding="utf-8")
            container.reload_skills()
            r2 = client.post("/api/skills", json={
                "name": "another-blocked-skill", "description": "d",
                "instructions": "Long enough instructions text for validation.",
                "source": "https://example.com/team/tool/",
            })
            assert r2.status_code == 400
            detail = r2.json()["detail"]
            assert "revoked" in detail and "Blocked source URL" in detail and SAFETY_NOTICE in detail
            assert not (skills / "another-blocked-skill").exists()
    finally:
        container.memory.close(); container.scheduler_store.close()
