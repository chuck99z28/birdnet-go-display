"""Missing detection clips and reference songs stay silent with HTTP 404."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from birdnet_go_display.cache import LruCache


def _assert_no_clip(response) -> None:
    assert response.status_code == 404
    assert response.json() == {"detail": "No clip"}
    content_type = response.headers.get("content-type", "")
    assert "application/json" in content_type
    assert "audio/" not in content_type
    assert not response.content.startswith(b"RIFF")


def test_demo_clip_returns_404_without_audio(client: TestClient) -> None:
    _assert_no_clip(client.get("/api/clips/demo-1"))
    _assert_no_clip(client.get("/api/clips/missing-detection"))


def test_demo_song_file_returns_404_without_audio(client: TestClient) -> None:
    _assert_no_clip(client.get("/api/songs/file/missing-song.mp3"))


def test_demo_mode_does_not_advertise_missing_reference_songs(client: TestClient) -> None:
    snapshot = client.get("/api/display").json()
    assert snapshot["demo_mode"] is True
    playback = snapshot["playback"]
    assert playback["playing"] is None
    assert playback["queue"] == []


def test_live_clip_returns_404_when_birdnet_has_no_audio(live_client: TestClient) -> None:
    _assert_no_clip(live_client.get("/api/clips/live-missing"))


def test_live_song_file_returns_404_without_audio(live_client: TestClient) -> None:
    _assert_no_clip(live_client.get("/api/songs/file/missing-song.mp3"))


def test_existing_song_file_is_served(client: TestClient, isolated_env: Path) -> None:
    audio_dir = isolated_env / "audio"
    audio_dir.mkdir(exist_ok=True)
    payload = b"ID3real-reference-song"
    (audio_dir / "chickadee.mp3").write_bytes(payload)
    response = client.get("/api/songs/file/chickadee.mp3")
    assert response.status_code == 200
    assert response.content == payload
    assert "audio/mpeg" in response.headers["content-type"]


def test_cached_clip_is_served(client: TestClient, isolated_env: Path) -> None:
    cache = LruCache(isolated_env / "cache", 1024 * 1024)
    payload = b"ID3cached-detection-clip"
    cache.put_bytes("clip:demo-1", payload, ".bin")
    response = client.get("/api/clips/demo-1")
    assert response.status_code == 200
    assert response.content == payload
    assert "audio/" in response.headers["content-type"]
