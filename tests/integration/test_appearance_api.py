"""API tests for appearance settings (GET/PUT, validation, persistence in settings.json)."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from kai_api.container import AppContainer
from kai_gateway import create_app


def test_appearance_settings_api_get_put_and_persist(container):
    with TestClient(create_app(container)) as client:
        st = client.get("/api/settings").json()["settings"]
        assert st["theme"] == "dark" and st["accent"] == "cyan"
        assert st["font_scale"] == "medium" and st["sidebar_density"] == "comfortable"
        assert st["reduce_motion"] is False

        r = client.put("/api/settings", json={
            "theme": "system", "accent": "emerald", "font_scale": "small",
            "sidebar_density": "compact", "reduce_motion": True,
        })
        assert r.status_code == 200
        s = r.json()["settings"]
        assert s["theme"] == "system" and s["accent"] == "emerald"
        assert s["font_scale"] == "small" and s["sidebar_density"] == "compact"
        assert s["reduce_motion"] is True
        disk = json.loads((container.data_dir / "settings.json").read_text(encoding="utf-8"))
        assert disk["theme"] == "system" and disk["accent"] == "emerald"
        assert disk["font_scale"] == "small" and disk["sidebar_density"] == "compact"
        assert disk["reduce_motion"] is True

        # invalid string values are ignored safely (no 500, current values preserved)
        r = client.put("/api/settings", json={
            "theme": "neon", "accent": "pink", "font_scale": "huge",
            "sidebar_density": "roomy",
        })
        assert r.status_code == 200
        s2 = r.json()["settings"]
        assert s2["theme"] == "system" and s2["accent"] == "emerald"
        assert s2["font_scale"] == "small" and s2["sidebar_density"] == "compact"
        assert s2["reduce_motion"] is True
        # an invalid typed boolean is rejected by the API schema without altering settings
        bad_bool = client.put("/api/settings", json={"reduce_motion": ["not", "a", "bool"]})
        assert bad_bool.status_code in (400, 422)
        assert client.get("/api/settings").json()["settings"]["reduce_motion"] is True
        assert client.put("/api/settings", json={"reduce_motion": False}).json()["settings"]["reduce_motion"] is False
        assert client.put("/api/settings", json={"theme": "light"}).json()["settings"]["theme"] == "light"
        assert client.get("/api/settings").json()["settings"]["theme"] == "light"

    # values survive a fresh container on the same data dir
    c2 = AppContainer(data_dir=container.data_dir, workspace=container.workspace, start_scheduler=False)
    try:
        assert c2.settings["theme"] == "light" and c2.settings["accent"] == "emerald"
        assert c2.settings["font_scale"] == "small" and c2.settings["sidebar_density"] == "compact"
        assert c2.settings["reduce_motion"] is False
    finally:
        c2.bots.close()
        c2.memory.close()
        c2.scheduler_store.close()
