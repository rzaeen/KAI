"""Integration tests for routing settings, preview endpoint, preview CLI and auth."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from kai_api.cli import main
from kai_api.container import AppContainer
from kai_gateway import create_app
from tests.conftest import ScriptedProvider


def test_settings_api_exposes_routing_and_persists_values(container):
    with TestClient(create_app(container)) as client:
        st = client.get("/api/settings").json()["settings"]
        assert st["routing_enabled"] is False
        assert st["routing_chains"] == {
            "chat": [], "research": [], "code": [], "tools-heavy": [], "summarize": [],
        }
        r = client.put("/api/settings", json={
            "routing_enabled": True,
            "routing_chains": {"code": ["fake:fake-2", "alt:m2"], "summarize": ["fake:sum"]},
        })
        assert r.status_code == 200
        s = r.json()["settings"]
        assert s["routing_enabled"] is True
        assert s["routing_chains"]["code"] == ["fake:fake-2", "alt:m2"]
        assert s["routing_chains"]["summarize"] == ["fake:sum"]
        assert s["routing_chains"]["chat"] == []
        disk = json.loads((container.data_dir / "settings.json").read_text(encoding="utf-8"))
        assert disk["routing_enabled"] is True and disk["routing_chains"]["code"] == ["fake:fake-2", "alt:m2"]

        # invalid chain structure is ignored safely (keep previous) and does not 500
        bad = client.put("/api/settings", json={"routing_chains": {"code": ["broken-entry"]}})
        assert bad.status_code == 200
        assert bad.json()["settings"]["routing_chains"]["code"] == ["fake:fake-2", "alt:m2"]
        assert client.put("/api/settings", json={"routing_chains": ["not", "a", "dict"]}).status_code in (400, 422)
        assert client.get("/api/settings").json()["settings"]["routing_chains"]["code"] == ["fake:fake-2", "alt:m2"]

    c2 = AppContainer(data_dir=container.data_dir, workspace=container.workspace, start_scheduler=False)
    try:
        assert c2.settings["routing_enabled"] is True
        assert c2.settings["routing_chains"]["summarize"] == ["fake:sum"]
    finally:
        c2.bots.close()
        c2.memory.close()
        c2.scheduler_store.close()


def test_route_preview_endpoint_enabled_disabled_and_available_chains(container):
    with TestClient(create_app(container)) as client:
        disabled = client.post("/api/route/preview", json={"text": "write a python function"}).json()
        assert disabled["task_class"] == "code" and disabled["enabled"] is False
        assert disabled["provider"] == "fake" and disabled["model"] == "fake-1"
        assert disabled["chain"] == [] and disabled["reason"]

        client.put("/api/settings", json={
            "routing_enabled": True,
            "routing_chains": {
                "code": ["ghost:model", "fake:fake-2"],
                "research": ["fake:research-model"],
                "chat": [],
            },
        })
        code = client.post("/api/route/preview", json={"text": "اكتب دالة بايثون"}).json()
        assert code["task_class"] == "code" and code["enabled"] is True
        assert code["provider"] == "fake" and code["model"] == "fake-2"
        assert code["chain"] == ["ghost:model", "fake:fake-2"]

        research = client.post("/api/route/preview", json={"text": "ابحث عن مصادر موثوقة"}).json()
        assert research["task_class"] == "research"
        assert research["provider"] == "fake" and research["model"] == "research-model"
        assert research["chain"] == ["fake:research-model"]

        # empty chain stays on the current model
        chat = client.post("/api/route/preview", json={"text": "مرحبا كيف حالك"}).json()
        assert chat["task_class"] == "chat"
        assert chat["provider"] == "fake" and chat["model"] == "fake-1"
        assert chat["chain"] == []

        # unavailable-only chain stays on the current model
        client.put("/api/settings", json={"routing_chains": {"code": ["ghost:only"]}})
        unavailable = client.post("/api/route/preview", json={"text": "write a python function"}).json()
        assert unavailable["provider"] == "fake" and unavailable["model"] == "fake-1"
        assert unavailable["chain"] == ["ghost:only"]

        # preview never saves or mutates settings
        before = (container.data_dir / "settings.json").read_text(encoding="utf-8")
        client.post("/api/route/preview", json={"text": "summarize this"})
        assert (container.data_dir / "settings.json").read_text(encoding="utf-8") == before


def test_route_preview_requires_auth_and_nonempty_text(container):
    with TestClient(create_app(container, token="route-token")) as client:
        assert client.post("/api/route/preview", json={"text": "hello"}).status_code == 401
        ok = client.post("/api/route/preview", json={"text": "hello"},
                         headers={"Authorization": "Bearer route-token"})
        assert ok.status_code == 200 and ok.json()["task_class"] == "chat"
        assert client.post("/api/route/preview", json={"text": ""},
                           headers={"Authorization": "Bearer route-token"}).status_code == 422


def test_cli_route_preview_json_and_human(tmp_path, capsys):
    data = str(tmp_path / "data")
    ws = str(tmp_path / "ws")
    base = ["--data-dir", data, "--workspace", ws]

    assert main(base + ["route", "preview", "اكتب دالة بايثون", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["task_class"] == "code" and out["enabled"] is False
    assert out["provider"] == "ollama" and isinstance(out["chain"], list)
    assert out["reason"]

    # enable routing + chain, then preview via CLI again
    settings_dir = tmp_path / "data"
    c = AppContainer(data_dir=settings_dir, workspace=tmp_path / "ws", start_scheduler=False)
    try:
        c.update_settings({"routing_enabled": True, "routing_chains": {
            "code": ["fake:fake-2"],
        }})
    finally:
        c.bots.close()
        c.memory.close()
        c.scheduler_store.close()

    assert main(base + ["route", "preview", "write python code", "--json"]) == 0
    enabled = json.loads(capsys.readouterr().out)
    assert enabled["task_class"] == "code" and enabled["enabled"] is True
    assert enabled["chain"] == ["fake:fake-2"]

    assert main(base + ["route", "preview", "summarize this", "--json"]) == 0
    summarized = json.loads(capsys.readouterr().out)
    assert summarized["task_class"] == "summarize" and summarized["enabled"] is True
    assert summarized["chain"] == []

    assert main(base + ["route", "preview", "لخص التقرير"]) == 0
    human = capsys.readouterr().out
    assert "task_class: summarize" in human and "enabled: true" in human
    assert "chain:" in human

    assert main(base + ["route", "preview", "   "]) == 2
    assert "text is required" in capsys.readouterr().err
