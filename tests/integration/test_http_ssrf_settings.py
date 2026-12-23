"""Integration tests for http_allow_private setting in the gateway API."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from kai_gateway import create_app


def test_http_allow_private_api_get_put_and_immediate_effect(container):
    with TestClient(create_app(container)) as client:
        st = client.get("/api/settings").json()["settings"]
        assert st["http_allow_private"] is False
        assert container.tools.get("http_request").allow_private is False

        r = client.put("/api/settings", json={"http_allow_private": True})
        assert r.status_code == 200
        assert r.json()["settings"]["http_allow_private"] is True
        assert container.tools.get("http_request").allow_private is True
        disk = json.loads((container.data_dir / "settings.json").read_text(encoding="utf-8"))
        assert disk["http_allow_private"] is True

        # string booleans accepted safely by the model and stored correctly
        r2 = client.put("/api/settings", json={"http_allow_private": "false"})
        assert r2.status_code == 200 and r2.json()["settings"]["http_allow_private"] is False
        assert container.tools.get("http_request").allow_private is False
        r3 = client.put("/api/settings", json={"http_allow_private": "true"})
        assert r3.status_code == 200 and r3.json()["settings"]["http_allow_private"] is True
        assert container.tools.get("http_request").allow_private is True
        # invalid typed value rejected safely without changing current setting
        bad = client.put("/api/settings", json={"http_allow_private": {"not": "bool"}})
        assert bad.status_code in (400, 422)
        assert client.get("/api/settings").json()["settings"]["http_allow_private"] is True
        assert container.tools.get("http_request").allow_private is True
        assert client.put("/api/settings", json={"http_allow_private": False}).json()["settings"]["http_allow_private"] is False
        assert container.tools.get("http_request").allow_private is False
