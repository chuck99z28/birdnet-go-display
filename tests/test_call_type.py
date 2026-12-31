"""Optional Call Type stays off by default and classifies with embeddings."""

from __future__ import annotations

import io
import wave
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from birdnet_go_display.call_type import (
    WINDOW_SAMPLES,
    CallTypeClassifier,
    extract_window,
    is_alarm_call,
    l2_normalize,
    match_call_type,
)
from birdnet_go_display.config import load_config, with_overrides
from birdnet_go_display.engine import DisplayEngine
from birdnet_go_display.models import Detection, utcnow


def _unit(index: int) -> np.ndarray:
    vector = np.zeros(1024, dtype=np.float32)
    vector[index] = 1.0
    return vector


def _wav_bytes(seconds: float = 3.0, freq: float = 2200.0) -> bytes:
    rate = 48_000
    frames = int(rate * seconds)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        samples = (
            12000 * np.sin(2 * np.pi * freq * np.arange(frames) / rate)
        ).astype(np.int16)
        handle.writeframes(samples.tobytes())
    return buffer.getvalue()


def test_call_type_off_by_default(client: TestClient) -> None:
    payload = client.get("/api/admin/config").json()
    assert payload["config"]["call_type_enabled"] is False
    assert payload["config"]["match_song_to_call_type"] is True
    assert payload["call_type"]["enabled"] is False
    snapshot = client.get("/api/display").json()
    cards = snapshot["recent"]
    assert cards
    assert all(card["is_alarm"] is False for card in cards)
    assert all(card["call_type"] == "" for card in cards)


def test_demo_mode_keeps_song_and_alarm_without_model(client: TestClient) -> None:
    saved = client.post(
        "/api/admin/config",
        json={"demo_mode": True, "call_type_enabled": True},
    )
    assert saved.status_code == 200
    snapshot = client.get("/api/display").json()
    cards = snapshot["recent"]
    owl = next(card for card in cards if card["scientific_name"] == "Bubo virginianus")
    assert owl["call_type"] == "Alarm"
    assert owl["is_alarm"] is True
    assert owl["highlight"] == "alarm"
    songs = [card for card in cards if card["scientific_name"] != "Bubo virginianus"]
    assert songs
    assert all(card["call_type"] == "Song" for card in songs)


def test_classifier_without_model_does_not_guess(tmp_path: Path) -> None:
    classifier = CallTypeClassifier(tmp_path / "models", tmp_path / "audio")
    status = classifier.ensure_ready(True)
    assert status["enabled"] is True
    assert classifier.classify("Bubo virginianus", "alarm call") == ""
    assert is_alarm_call("distress") is True
    disabled = classifier.status(False)
    assert disabled["ready"] is False
    classifier.stop()


def test_window_pads_short_audio_and_centers_on_offsets() -> None:
    short = np.ones(1000, dtype=np.float32)
    padded = extract_window(short)
    assert padded.shape == (WINDOW_SAMPLES,)
    assert float(padded[0]) == 1.0
    assert float(padded[-1]) == 0.0

    audio = np.zeros(WINDOW_SAMPLES * 3, dtype=np.float32)
    audio[WINDOW_SAMPLES : WINDOW_SAMPLES + 100] = 0.9
    centered = extract_window(audio, begin_time=3.0, end_time=3.2)
    assert centered.shape == (WINDOW_SAMPLES,)
    assert float(np.max(centered)) == pytest.approx(0.9)


def test_highest_rms_window_is_selected_without_offsets() -> None:
    audio = np.zeros(WINDOW_SAMPLES * 2, dtype=np.float32)
    audio[WINDOW_SAMPLES:] = 0.5
    window = extract_window(audio)
    assert float(np.mean(np.abs(window))) > 0.4


def test_cosine_knn_labels_and_abstains() -> None:
    refs = [
        ("Song", _unit(0)),
        ("Call", _unit(1)),
        ("Alarm", _unit(2)),
        ("Flight Call", _unit(3)),
    ]
    assert match_call_type(_unit(0), refs, min_similarity=0.45) == "Song"
    assert match_call_type(_unit(1), refs, min_similarity=0.45) == "Call"
    assert match_call_type(_unit(2), refs, min_similarity=0.45) == "Alarm"
    assert match_call_type(_unit(3), refs, min_similarity=0.45) == "Flight Call"
    weak = l2_normalize(_unit(0) * 0.2 + _unit(8))
    assert match_call_type(weak, refs, min_similarity=0.45) == ""
    tied = l2_normalize(_unit(0) + _unit(1))
    assert match_call_type(tied, refs, min_similarity=0.45, margin=0.04) == ""
    assert match_call_type(_unit(0), [], min_similarity=0.45) == ""


def test_index_save_and_load_round_trip(tmp_path: Path) -> None:
    classifier = CallTypeClassifier(tmp_path / "models", tmp_path / "audio")
    rows = [
        {"scientific_name": "Bubo virginianus", "call_type": "Alarm"},
        {"scientific_name": "Bubo virginianus", "call_type": "Song"},
    ]
    embeddings = np.vstack([_unit(2), _unit(0)])
    classifier.seed_index(rows, embeddings)
    restored = CallTypeClassifier(tmp_path / "models", tmp_path / "audio")
    restored.configure(enabled=True, min_similarity=0.45)
    assert restored.classify_embedding("Bubo virginianus", _unit(2)) == "Alarm"
    assert restored.classify_embedding("Bubo virginianus", _unit(0)) == "Song"
    assert restored.status(True)["species_indexed"] == 1
    assert restored.status(True)["reference_count"] == 2
    classifier.stop()
    restored.stop()


def test_alarm_classification_sets_is_alarm(isolated_env: Path) -> None:
    config = with_overrides(
        load_config(),
        demo_mode=False,
        data_dir=isolated_env,
        call_type_enabled=True,
        birdnet_url="http://birdnet-go.local:8080",
    )
    engine = DisplayEngine(config)
    engine.call_type.configure(
        enabled=True,
        demo_mode=False,
        min_similarity=0.45,
        fetch_clip=lambda _detection_id: b"unused",
    )
    engine.call_type.seed_index(
        [{"scientific_name": "Strix varia", "call_type": "Alarm"}],
        np.vstack([_unit(2)]),
    )
    engine.call_type._store_result("live-alarm", "Alarm")
    engine.ingest(
        [
            Detection(
                id="live-alarm",
                common_name="Barred Owl",
                scientific_name="Strix varia",
                confidence=0.93,
                timestamp=utcnow(),
                source="Garden mic",
            )
        ]
    )
    card = engine.snapshot()["recent"][0]
    assert card["call_type"] == "Alarm"
    assert card["is_alarm"] is True
    assert card["highlight"] == "alarm"
    engine.call_type.stop()


def test_background_queue_caches_by_detection_id(tmp_path: Path) -> None:
    fetches = {"count": 0}
    wav = _wav_bytes()

    def embed_fn(window: np.ndarray) -> np.ndarray:
        assert window.shape == (WINDOW_SAMPLES,)
        return _unit(2)

    def fetch_clip(detection_id: str) -> bytes:
        fetches["count"] += 1
        assert detection_id == "det-1"
        return wav

    classifier = CallTypeClassifier(
        tmp_path / "models",
        tmp_path / "audio",
        embed_fn=embed_fn,
        fetch_clip=fetch_clip,
    )
    classifier.configure(enabled=True, min_similarity=0.45)
    classifier.seed_index(
        [{"scientific_name": "Strix varia", "call_type": "Alarm"}],
        np.vstack([_unit(2)]),
    )
    classifier.start()
    classifier.enqueue(detection_id="det-1", scientific_name="Strix varia")
    classifier.enqueue(detection_id="det-1", scientific_name="Strix varia")
    classifier.wait_until_idle(timeout=8.0)
    assert classifier.cached("det-1") == "Alarm"
    classifier.enqueue(detection_id="det-1", scientific_name="Strix varia")
    classifier.wait_until_idle(timeout=2.0)
    assert fetches["count"] == 1
    classifier.stop()


def test_admin_status_and_rebuild_endpoint(client: TestClient) -> None:
    payload = client.get("/api/admin/config").json()
    status = payload["call_type"]
    assert "runtime_available" in status
    assert status["model_status"]
    assert "species_indexed" in status
    assert "reference_count" in status
    assert payload["config"]["call_type_min_confidence"] == 0.45
    rebuilt = client.post("/api/admin/call-type/rebuild")
    assert rebuilt.status_code == 200
    assert rebuilt.json()["ok"] is True
    enabled = client.post(
        "/api/admin/config",
        json={
            "demo_mode": True,
            "call_type_enabled": True,
            "call_type_min_confidence": 0.51,
            "call_type_model_url": "",
        },
    )
    assert enabled.status_code == 200
    assert enabled.json()["config"]["call_type_min_confidence"] == 0.51
    rebuilt_on = client.post("/api/admin/call-type/rebuild")
    assert rebuilt_on.status_code == 200
    assert rebuilt_on.json()["call_type"]["enabled"] is True


def test_low_confidence_config_is_clamped(isolated_env: Path) -> None:
    from birdnet_go_display.config import save_config

    config = load_config()
    updated = save_config(config, {"call_type_min_confidence": 0.05})
    assert updated.call_type_min_confidence == 0.20
    updated = save_config(updated, {"call_type_min_confidence": 1.4})
    assert updated.call_type_min_confidence == 0.90
