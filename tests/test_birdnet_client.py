"""BirdNET-Go client normalization and mocked HTTP responses."""

from __future__ import annotations

import httpx

from birdnet_go_display.birdnet_client import BirdNetGoClient, normalize_detection


def test_normalize_detection_reads_birdnet_fields() -> None:
    detection = normalize_detection(
        {
            "id": 42,
            "scientificName": "Strix varia",
            "commonName": "Barred Owl",
            "confidence": 0.91,
            "timestamp": "2026-12-30T04:15:00Z",
            "source": "Garden mic",
            "speciesCode": "BDOW",
        }
    )
    assert detection.id == "42"
    assert detection.common_name == "Barred Owl"
    assert detection.source == "Garden mic"
    assert detection.clip_path.endswith("/42")


def test_normalize_detection_without_source_is_blank() -> None:
    detection = normalize_detection(
        {
            "id": 8,
            "scientificName": "Acanthis flammea",
            "commonName": "Redpoll",
            "confidence": 0.87,
            "timestamp": "2026-12-30T04:15:00Z",
        }
    )
    assert detection.source == ""


def test_recent_detections_uses_mocked_transport() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/detections/recent"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 7,
                        "commonName": "Black-capped Chickadee",
                        "scientificName": "Poecile atricapillus",
                        "confidence": 0.88,
                        "timestamp": "2026-12-30T12:00:00Z",
                        "source": "Porch stream",
                    }
                ],
            )
        return httpx.Response(404, json={"error": "missing"})

    client = BirdNetGoClient(
        "http://birdnet-go.local:8080",
        transport=httpx.MockTransport(handler),
    )
    try:
        detections = client.recent_detections()
    finally:
        client.close()
    assert len(detections) == 1
    assert detections[0].scientific_name == "Poecile atricapillus"


def test_connection_probe_accepts_health() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/api/v2/health"):
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(404)

    client = BirdNetGoClient(
        "http://birdnet-go.local:8080",
        transport=httpx.MockTransport(handler),
    )
    try:
        result = client.test_connection()
    finally:
        client.close()
    assert result["ok"] is True
