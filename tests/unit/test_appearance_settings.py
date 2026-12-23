"""Appearance settings: defaults, validation, invalid-safe updates and persistence."""
from __future__ import annotations

import json

from kai_api.container import (
    ACCENTS,
    DEFAULT_SETTINGS,
    EDITABLE_SETTINGS,
    FONT_SCALES,
    SIDEBAR_DENSITIES,
    THEMES,
    AppContainer,
)


def close_container(c: AppContainer) -> None:
    try:
        c.bots.close()
    except Exception:
        pass
    try:
        c.memory.close()
    except Exception:
        pass
    try:
        c.scheduler_store.close()
    except Exception:
        pass


def test_appearance_defaults_and_editable_settings():
    assert THEMES == ("dark", "light", "system")
    assert ACCENTS == ("cyan", "azure", "emerald", "amber")
    assert FONT_SCALES == ("small", "medium", "large")
    assert SIDEBAR_DENSITIES == ("comfortable", "compact")
    assert DEFAULT_SETTINGS["theme"] == "dark"
    assert DEFAULT_SETTINGS["accent"] == "cyan"
    assert DEFAULT_SETTINGS["font_scale"] == "medium"
    assert DEFAULT_SETTINGS["sidebar_density"] == "comfortable"
    assert DEFAULT_SETTINGS["reduce_motion"] is False
    for key in ("theme", "accent", "font_scale", "sidebar_density", "reduce_motion"):
        assert key in EDITABLE_SETTINGS


def test_appearance_valid_values_persist_and_invalid_are_ignored(tmp_path):
    data = tmp_path / "data"
    ws = tmp_path / "ws"
    c = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        for key in ("theme", "accent", "font_scale", "sidebar_density", "reduce_motion"):
            assert c.settings[key] == DEFAULT_SETTINGS[key]
        updated = c.update_settings({
            "theme": "system", "accent": "amber", "font_scale": "large",
            "sidebar_density": "compact", "reduce_motion": True,
        })
        assert updated["theme"] == "system" and updated["accent"] == "amber"
        assert updated["font_scale"] == "large" and updated["sidebar_density"] == "compact"
        assert updated["reduce_motion"] is True
        saved = json.loads((data / "settings.json").read_text(encoding="utf-8"))
        assert saved["theme"] == "system" and saved["accent"] == "amber"
        assert saved["font_scale"] == "large" and saved["sidebar_density"] == "compact"
        assert saved["reduce_motion"] is True

        # invalid values are ignored (current settings stay intact)
        after_invalid = c.update_settings({
            "theme": "neon", "accent": "pink", "font_scale": "huge",
            "sidebar_density": "roomy", "reduce_motion": "maybe",
        })
        assert after_invalid["theme"] == "system" and after_invalid["accent"] == "amber"
        assert after_invalid["font_scale"] == "large" and after_invalid["sidebar_density"] == "compact"
        assert after_invalid["reduce_motion"] is True
        saved2 = json.loads((data / "settings.json").read_text(encoding="utf-8"))
        assert saved2["theme"] == "system" and saved2["reduce_motion"] is True

        # case/whitespace normalisation and string booleans are accepted
        normalized = c.update_settings({
            "theme": " Light ", "accent": "CYAN", "font_scale": "SMALL",
            "sidebar_density": " Compact ", "reduce_motion": "false",
        })
        assert normalized["theme"] == "light" and normalized["accent"] == "cyan"
        assert normalized["font_scale"] == "small" and normalized["sidebar_density"] == "compact"
        assert normalized["reduce_motion"] is False
        assert c.update_settings({"reduce_motion": "yes"})["reduce_motion"] is True
    finally:
        close_container(c)

    # new container loads the persisted appearance values
    c2 = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        assert c2.settings["theme"] == "light" and c2.settings["accent"] == "cyan"
        assert c2.settings["font_scale"] == "small" and c2.settings["sidebar_density"] == "compact"
        assert c2.settings["reduce_motion"] is True
    finally:
        close_container(c2)


def test_invalid_persisted_appearance_values_fall_back_safely(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "settings.json").write_text(json.dumps({
        "theme": "neon", "accent": "pink", "font_scale": "huge",
        "sidebar_density": "roomy", "reduce_motion": "maybe",
    }), encoding="utf-8")
    c = AppContainer(data_dir=data, workspace=tmp_path / "ws", start_scheduler=False)
    try:
        assert c.settings["theme"] == "dark"
        assert c.settings["accent"] == "cyan"
        assert c.settings["font_scale"] == "medium"
        assert c.settings["sidebar_density"] == "comfortable"
        assert c.settings["reduce_motion"] is False

        (data / "settings.json").write_text(json.dumps({
            "theme": "system", "accent": "azure", "font_scale": "large",
            "sidebar_density": "compact", "reduce_motion": True,
        }), encoding="utf-8")
    finally:
        close_container(c)
    c2 = AppContainer(data_dir=data, workspace=tmp_path / "ws", start_scheduler=False)
    try:
        assert c2.settings["theme"] == "system" and c2.settings["accent"] == "azure"
        assert c2.settings["font_scale"] == "large" and c2.settings["sidebar_density"] == "compact"
        assert c2.settings["reduce_motion"] is True
    finally:
        close_container(c2)
