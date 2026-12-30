"""Missing BirdNET-Go source/mic names stay blank and hidden in the UI."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from birdnet_go_display.birdnet_client import normalize_detection
from birdnet_go_display.config import load_config, with_overrides
from birdnet_go_display.engine import DisplayEngine
from birdnet_go_display.models import Detection, utcnow


def _live_engine(isolated_env: Path) -> DisplayEngine:
    config = with_overrides(load_config(), demo_mode=False, data_dir=isolated_env)
    return DisplayEngine(config)


def _detection(*, source: str, detection_id: str = "live-1") -> Detection:
    return Detection(
        id=detection_id,
        common_name="Evening Grosbeak",
        scientific_name="Hesperiphona vespertina",
        confidence=0.94,
        timestamp=utcnow() - timedelta(minutes=2),
        source=source,
    )


def test_missing_source_fields_normalize_to_blank() -> None:
    detection = normalize_detection(
        {
            "id": 11,
            "scientificName": "Hesperiphona vespertina",
            "commonName": "Evening Grosbeak",
            "confidence": 0.93,
            "timestamp": "2026-12-30T12:00:00Z",
        }
    )
    assert detection.source == ""


def test_unknown_source_literal_and_empty_values_are_blank() -> None:
    for payload in (
        {"source": ""},
        {"source": None},
        {"source": "Unknown source"},
        {"mic": ""},
        {"node": None},
    ):
        raw = {
            "id": 12,
            "scientificName": "Acanthis flammea",
            "commonName": "Redpoll",
            "confidence": 0.9,
            "timestamp": "2026-12-30T12:00:00Z",
            **payload,
        }
        assert normalize_detection(raw).source == ""


def test_populated_source_mic_or_node_is_kept() -> None:
    assert normalize_detection({"id": 1, "source": "Garden mic"}).source == "Garden mic"
    assert normalize_detection({"id": 2, "mic": "Porch stream"}).source == "Porch stream"
    assert normalize_detection({"id": 3, "node": "Remote cabin"}).source == "Remote cabin"


def test_blank_source_is_omitted_from_display_api(isolated_env: Path) -> None:
    engine = _live_engine(isolated_env)
    engine.ingest([_detection(source="")])
    card = engine.snapshot()["recent"][0]
    assert card["source"] == ""
    assert card["source_label"] == ""
    assert "Unknown source" not in str(card)


def test_populated_source_still_renders_in_display_api(isolated_env: Path) -> None:
    engine = _live_engine(isolated_env)
    engine.ingest([_detection(source="Garden mic")])
    card = engine.snapshot()["recent"][0]
    assert card["source"] == "Garden mic"
    assert card["source_label"] == "Garden mic"


def test_default_source_name_fills_blank_source(isolated_env: Path) -> None:
    config = with_overrides(
        load_config(),
        demo_mode=False,
        data_dir=isolated_env,
        default_source_name="Kitchen window",
    )
    engine = DisplayEngine(config)
    engine.ingest([_detection(source="")])
    card = engine.snapshot()["recent"][0]
    assert card["source"] == ""
    assert card["source_label"] == "Kitchen window"


def test_blank_default_source_name_keeps_source_hidden(isolated_env: Path) -> None:
    engine = _live_engine(isolated_env)
    engine.ingest([_detection(source="")])
    card = engine.snapshot()["recent"][0]
    assert card["source_label"] == ""


def test_display_js_hides_blank_and_unknown_source(client: TestClient) -> None:
    script = client.get("/static/js/display.js").text
    assert "visibleSource" in script
    assert 'text.toLowerCase() === "unknown source"' in script
    assert 'source ? " · " + escapeHtml(source)' in script
    assert 'overlaySource ? overlaySource + " · "' in script
    assert "escapeHtml(card.source_label)" not in script
    assert 'card.source_label + " · Conf "' not in script
    snapshot = client.get("/api/display").json()
    assert snapshot["recent"]
    assert snapshot["recent"][0]["source_label"] == "Garden mic"
    assert "Unknown source" not in str(snapshot)
