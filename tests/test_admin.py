"""Admin config persistence and cache controls."""

from __future__ import annotations

from fastapi.testclient import TestClient

from birdnet_go_display.config import load_config


def test_admin_config_round_trip(client: TestClient) -> None:
    initial = client.get("/api/admin/config")
    assert initial.status_code == 200
    assert initial.json()["config"]["call_type_enabled"] is False

    saved = client.post(
        "/api/admin/config",
        json={
            "confidence_floor": 0.66,
            "cache_max_mb": 280,
            "demo_mode": True,
            "mic_friendly_names": "Garden mic=Kitchen window",
        },
    )
    assert saved.status_code == 200
    reloaded = load_config()
    assert reloaded.confidence_floor == 0.66
    assert reloaded.cache_max_mb == 280
    assert reloaded.mic_friendly_names["Garden mic"] == "Kitchen window"


def test_admin_clear_cache(client: TestClient) -> None:
    response = client.post("/api/admin/cache/clear")
    assert response.status_code == 200
    assert response.json()["ok"] is True
