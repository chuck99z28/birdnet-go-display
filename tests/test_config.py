"""Configuration defaults, file loading, HA options, and environment overrides."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from birdnet_go_display.config import DEFAULTS, load_config, save_config


def test_config_defaults_are_safe_and_blank(isolated_env: Path) -> None:
    config = load_config()
    assert config.birdnet_url == "http://birdnet-go.local:8080"
    assert config.xenocanto_api_key == ""
    assert config.birdnet_api_token == ""
    assert config.confidence_floor == DEFAULTS["confidence_floor"]
    assert config.new_window_hours == 12
    assert config.now_window_seconds == 90
    assert config.cache_max_mb == 300
    assert config.call_type_enabled is False
    assert config.call_type_min_confidence == 0.45
    assert config.call_type_model_url == ""
    assert config.match_song_to_call_type is True
    assert config.default_source_name == ""
    assert config.demo_mode is False
    assert config.display_title == "birdnet-go-display"
    assert config.port == 8090
    assert config.mic_friendly_names == {}
    assert config.data_dir == isolated_env
    public = config.public_dict()
    assert public["xenocanto_api_key"] == ""


def test_config_reads_data_json(isolated_env: Path) -> None:
    payload = {
        "birdnet_url": "http://birdnet-go.local:8080",
        "confidence_floor": 0.55,
        "cache_max_mb": 250,
        "call_type_enabled": False,
        "mic_friendly_names": {"usb-1": "Kitchen window"},
        "unknown_future_key": "ignored",
    }
    (isolated_env / "config.json").write_text(json.dumps(payload), encoding="utf-8")

    config = load_config()
    assert config.confidence_floor == 0.55
    assert config.cache_max_mb == 250
    assert config.mic_friendly_names == {"usb-1": "Kitchen window"}
    assert config.call_type_enabled is False


def test_ha_options_json_bootstraps_defaults(isolated_env: Path) -> None:
    (isolated_env / "options.json").write_text(
        json.dumps({"birdnet_url": "http://birdnet-go.local:8080", "demo_mode": True}),
        encoding="utf-8",
    )
    config = load_config()
    assert config.demo_mode is True


def test_environment_overrides_file_and_defaults(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (isolated_env / "config.json").write_text(
        json.dumps({"birdnet_url": "http://birdnet-go.local:8080", "volume": 0.2}),
        encoding="utf-8",
    )
    monkeypatch.setenv("BIRDNET_URL", "http://birdnet-go.local:8080")
    monkeypatch.setenv("VOLUME", "0.8")
    monkeypatch.setenv("CALL_TYPE_ENABLED", "true")
    monkeypatch.setenv("XENOCANTO_API_KEY", "example-key-not-real")

    config = load_config()
    assert config.volume == 0.8
    assert config.call_type_enabled is True
    assert config.xenocanto_api_key == "example-key-not-real"
    assert config.public_dict()["xenocanto_api_key"] == "set"


def test_save_config_persists_admin_updates(isolated_env: Path) -> None:
    config = load_config()
    updated = save_config(
        config,
        {
            "confidence_floor": 0.61,
            "mic_friendly_names": "garden=Garden mic\nporch=Porch stream",
            "xenocanto_api_key": "set",
        },
    )
    assert updated.confidence_floor == 0.61
    assert updated.mic_friendly_names == {"garden": "Garden mic", "porch": "Porch stream"}
    reloaded = load_config()
    assert reloaded.confidence_floor == 0.61


def test_missing_or_invalid_config_file_falls_back_to_defaults(
    isolated_env: Path,
) -> None:
    (isolated_env / "config.json").write_text("{not-json", encoding="utf-8")
    config = load_config()
    assert config.birdnet_url == DEFAULTS["birdnet_url"]
    assert config.quiet_hours_start == "22:00"
    assert config.layout_density == "comfortable"
    assert config.tile_size == "large"
    assert config.max_recent_cards == 20
