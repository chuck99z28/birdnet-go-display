"""Admin config persistence and cache controls."""

from __future__ import annotations

from fastapi.testclient import TestClient

from birdnet_go_display.config import load_config


def test_admin_config_round_trip(client: TestClient) -> None:
    initial = client.get("/api/admin/config")
    assert initial.status_code == 200
    assert initial.json()["config"]["call_type_enabled"] is False
    assert initial.json()["config"]["match_song_to_call_type"] is True
    songs = initial.json()["songs"]
    assert "call_type_counts" in songs
    assert set(songs["call_type_counts"]) >= {"Song", "Call", "Alarm", "Flight Call", "untyped"}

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


def test_admin_secret_clear_flags(client: TestClient) -> None:
    saved = client.post(
        "/api/admin/config",
        json={
            "demo_mode": True,
            "birdnet_api_token": "example-token-not-real",
            "xenocanto_api_key": "example-key-not-real",
        },
    )
    assert saved.status_code == 200
    assert saved.json()["config"]["birdnet_api_token_set"] is True
    assert saved.json()["config"]["xenocanto_api_key_set"] is True
    kept = client.post("/api/admin/config", json={"demo_mode": True, "birdnet_api_token": ""})
    assert kept.json()["config"]["birdnet_api_token_set"] is True
    assert load_config().birdnet_api_token == "example-token-not-real"
    assert load_config().xenocanto_api_key == "example-key-not-real"

    cleared_token = client.post(
        "/api/admin/config",
        json={"demo_mode": True, "clear_birdnet_api_token": True},
    )
    assert cleared_token.status_code == 200
    assert cleared_token.json()["config"]["birdnet_api_token_set"] is False
    assert load_config().birdnet_api_token == ""
    assert load_config().xenocanto_api_key == "example-key-not-real"

    cleared_key = client.post(
        "/api/admin/config",
        json={"demo_mode": True, "clear_xenocanto_api_key": True},
    )
    assert cleared_key.status_code == 200
    assert cleared_key.json()["config"]["xenocanto_api_key_set"] is False
    assert load_config().xenocanto_api_key == ""


def test_admin_tile_size_saves_and_validates(client: TestClient) -> None:
    initial = client.get("/api/admin/config")
    assert initial.status_code == 200
    assert initial.json()["config"]["tile_size"] == "large"
    snapshot = client.get("/api/display").json()
    assert snapshot["layout"]["tile_size"] == "large"

    for size in ("small", "medium", "large"):
        saved = client.post("/api/admin/config", json={"tile_size": size, "demo_mode": True})
        assert saved.status_code == 200
        assert saved.json()["config"]["tile_size"] == size
        reloaded = load_config()
        assert reloaded.tile_size == size
        display = client.get("/api/display").json()
        assert display["layout"]["tile_size"] == size

    client.post("/api/admin/config", json={"tile_size": "small", "demo_mode": True})
    invalid = client.post("/api/admin/config", json={"tile_size": "huge", "demo_mode": True})
    assert invalid.status_code == 200
    assert invalid.json()["config"]["tile_size"] == "large"
    assert load_config().tile_size == "large"
    assert client.get("/api/display").json()["layout"]["tile_size"] == "large"
