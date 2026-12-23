"""Routing settings: defaults, validation, persistence and deep-copy isolation."""
from __future__ import annotations

import json

from kai_api.container import (
    DEFAULT_SETTINGS,
    EDITABLE_SETTINGS,
    AppContainer,
)
from kai_core import TASK_CLASSES, default_routing_chains


def close_container(c: AppContainer) -> None:
    for fn in (lambda: c.bots.close(), lambda: c.memory.close(), lambda: c.scheduler_store.close()):
        try:
            fn()
        except Exception:
            pass


def test_routing_defaults_and_editable_settings():
    assert DEFAULT_SETTINGS["routing_enabled"] is False
    assert DEFAULT_SETTINGS["routing_chains"] == {c: [] for c in TASK_CLASSES}
    assert "routing_enabled" in EDITABLE_SETTINGS and "routing_chains" in EDITABLE_SETTINGS


def test_routing_settings_update_validation_and_persistence(tmp_path):
    data = tmp_path / "data"
    ws = tmp_path / "ws"
    c = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        assert c.settings["routing_enabled"] is False
        assert c.settings["routing_chains"] == default_routing_chains()
        assert c.task_router.classify("write a python function").task_class == "code"

        updated = c.update_settings({
            "routing_enabled": True,
            "routing_chains": {
                "code": ["fake:fake-2", "alt:code-model"],
                "chat": ["fake:chat-model"],
            },
        })
        assert updated["routing_enabled"] is True
        assert updated["routing_chains"]["code"] == ["fake:fake-2", "alt:code-model"]
        assert updated["routing_chains"]["chat"] == ["fake:chat-model"]
        assert updated["routing_chains"]["research"] == []
        saved = json.loads((data / "settings.json").read_text(encoding="utf-8"))
        assert saved["routing_enabled"] is True
        assert saved["routing_chains"]["code"] == ["fake:fake-2", "alt:code-model"]

        # partial valid update preserves the other classes
        updated2 = c.update_settings({"routing_chains": {"research": ["fake:research-model"]}})
        assert updated2["routing_chains"]["code"] == ["fake:fake-2", "alt:code-model"]
        assert updated2["routing_chains"]["research"] == ["fake:research-model"]

        # invalid chain formats/keys/values are ignored safely (current kept)
        before = json.loads(json.dumps(updated2["routing_chains"]))
        for bad in (
            {"code": ["not-a-provider-model"]},
            {"code": ["fake:"]},
            {":model": ["fake:m"]},
            {"unknown": ["fake:m"]},
            {"code": "fake:m"},
            ["fake:m"],
        ):
            res = c.update_settings({"routing_chains": bad})
            assert res["routing_chains"] == before, bad
        # invalid bool ignored safely
        assert c.update_settings({"routing_enabled": "maybe"})["routing_enabled"] is True
        # safe boolean strings accepted
        assert c.update_settings({"routing_enabled": "false"})["routing_enabled"] is False
        assert c.update_settings({"routing_enabled": "yes"})["routing_enabled"] is True
    finally:
        close_container(c)

    c2 = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        assert c2.settings["routing_enabled"] is True
        assert c2.settings["routing_chains"]["code"] == ["fake:fake-2", "alt:code-model"]
        assert c2.settings["routing_chains"]["research"] == ["fake:research-model"]
    finally:
        close_container(c2)


def test_invalid_persisted_routing_settings_fall_back_safely(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "settings.json").write_text(json.dumps({
        "routing_enabled": "not-a-bool",
        "routing_chains": {"code": ["bad entry"], "unknown": ["a:b"]},
        "theme": "dark",
    }), encoding="utf-8")
    c = AppContainer(data_dir=data, workspace=tmp_path / "ws", start_scheduler=False)
    try:
        assert c.settings["routing_enabled"] is False
        assert c.settings["routing_chains"] == default_routing_chains()
    finally:
        close_container(c)

    (data / "settings.json").write_text(json.dumps({
        "routing_enabled": True,
        "routing_chains": {"code": ["fake:fake-2"]},
    }), encoding="utf-8")
    c2 = AppContainer(data_dir=data, workspace=tmp_path / "ws", start_scheduler=False)
    try:
        assert c2.settings["routing_enabled"] is True
        assert c2.settings["routing_chains"]["code"] == ["fake:fake-2"]
        assert set(c2.settings["routing_chains"]) == set(TASK_CLASSES)
    finally:
        close_container(c2)


def test_default_routing_chains_are_not_shared_between_containers(tmp_path):
    a = AppContainer(data_dir=tmp_path / "a", workspace=tmp_path / "wa", start_scheduler=False)
    b = AppContainer(data_dir=tmp_path / "b", workspace=tmp_path / "wb", start_scheduler=False)
    try:
        a.settings["routing_chains"]["code"].append("fake:shared-test")
        assert b.settings["routing_chains"]["code"] == []
        assert DEFAULT_SETTINGS["routing_chains"]["code"] == []
    finally:
        close_container(a)
        close_container(b)
