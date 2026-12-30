"""Live species-summary history mapping and recent-card limits."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from birdnet_go_display.birdnet_client import BirdNetGoClient
from birdnet_go_display.config import load_config, with_overrides
from birdnet_go_display.engine import DisplayEngine, map_species_summary
from birdnet_go_display.models import Detection, utcnow


def _detection(index: int, scientific: str, *, hours_ago: int = 1) -> Detection:
    stamp = utcnow() - timedelta(hours=hours_ago)
    return Detection(
        id=f"live-{index}",
        common_name=scientific.split()[-1],
        scientific_name=scientific,
        confidence=0.91,
        timestamp=stamp,
        source="Garden mic",
    )


def test_map_species_summary_reads_birdnet_fields() -> None:
    mapped = map_species_summary(
        [
            {
                "scientific_name": "Strix varia",
                "common_name": "Barred Owl",
                "count": 42,
                "first_heard": "2025-01-02T06:15:00Z",
                "last_heard": "2026-06-01T21:00:00Z",
            }
        ],
        today="2026-12-30",
    )
    assert mapped["Strix varia"]["first_seen"] == "2025-01-02"
    assert mapped["Strix varia"]["all_time"] == 42
    assert mapped["Strix varia"]["last_seen"] == "2026-06-01"
    assert mapped["Strix varia"]["prior"] == "2026-06-01"


def test_map_species_summary_keeps_prior_visit_when_heard_today() -> None:
    previous = {
        "Strix varia": {
            "first_seen": "2025-01-02",
            "all_time": 41,
            "prior": "2026-06-01",
            "last_seen": "2026-06-01",
        }
    }
    mapped = map_species_summary(
        [
            {
                "scientificName": "Strix varia",
                "count": 42,
                "firstHeard": "2025-01-02T06:15:00Z",
                "lastHeard": "2026-12-30T08:00:00Z",
            }
        ],
        previous=previous,
        today="2026-12-30",
    )
    assert mapped["Strix varia"]["prior"] == "2026-06-01"
    assert mapped["Strix varia"]["last_seen"] == "2026-12-30"


def test_live_cards_without_summary_are_not_marked_new(isolated_env: Path) -> None:
    config = with_overrides(load_config(), demo_mode=False, data_dir=isolated_env)
    engine = DisplayEngine(config)
    engine.ingest([_detection(1, "Poecile atricapillus")])
    snapshot = engine.snapshot()
    assert snapshot["special"] == []
    assert len(snapshot["recent"]) == 1
    card = snapshot["recent"][0]
    assert card["is_new"] is False
    assert card["is_rare"] is False
    assert snapshot["title"] == "birdnet-go-display"


def test_live_cards_use_species_summary_for_new_and_rare(isolated_env: Path) -> None:
    config = with_overrides(load_config(), demo_mode=False, data_dir=isolated_env)
    engine = DisplayEngine(config)
    today = utcnow().date().isoformat()
    engine.ingest(
        [
            _detection(1, "Spinus tristis"),
            _detection(2, "Haliaeetus leucocephalus"),
            _detection(3, "Bubo virginianus"),
        ]
    )
    engine.species_history = map_species_summary(
        [
            {
                "scientific_name": "Spinus tristis",
                "count": 80,
                "first_heard": "2024-04-18T12:00:00Z",
                "last_heard": f"{today}T08:00:00Z",
            },
            {
                "scientific_name": "Haliaeetus leucocephalus",
                "count": 6,
                "first_heard": "2025-11-14T12:00:00Z",
                "last_heard": "2026-04-02T12:00:00Z",
            },
            {
                "scientific_name": "Bubo virginianus",
                "count": 1,
                "first_heard": f"{today}T07:00:00Z",
                "last_heard": f"{today}T07:00:00Z",
            },
        ],
        today=today,
    )
    snapshot = engine.snapshot()
    recent = {card["scientific_name"]: card for card in snapshot["recent"]}
    recent_names = [card["scientific_name"] for card in snapshot["recent"]]
    assert set(recent_names[:2]) == {"Bubo virginianus", "Haliaeetus leucocephalus"}
    assert recent["Bubo virginianus"]["is_new"] is True
    assert recent["Haliaeetus leucocephalus"]["is_rare"] is True
    assert recent_names.count("Bubo virginianus") == 1
    assert recent_names.count("Haliaeetus leucocephalus") == 1
    goldfinch = recent["Spinus tristis"]
    assert goldfinch["first_seen"] == "2024-04-18"
    assert goldfinch["all_time_count"] == 80
    assert goldfinch["is_new"] is False
    assert recent_names.index("Spinus tristis") > 1


def test_max_recent_cards_limits_snapshot(isolated_env: Path) -> None:
    config = with_overrides(
        load_config(), demo_mode=False, data_dir=isolated_env, max_recent_cards=3
    )
    engine = DisplayEngine(config)
    engine.ingest(
        [_detection(index, f"Genus species{index}", hours_ago=index) for index in range(1, 8)]
    )
    snapshot = engine.snapshot()
    assert snapshot["layout"]["max_recent_cards"] == 3
    assert len(snapshot["recent"]) == 3
    assert snapshot["special"] == []


def test_admin_max_recent_cards_saves_and_clamps(client: TestClient) -> None:
    initial = client.get("/api/admin/config")
    assert initial.json()["config"]["max_recent_cards"] == 20

    saved = client.post("/api/admin/config", json={"max_recent_cards": 12, "demo_mode": True})
    assert saved.status_code == 200
    assert saved.json()["config"]["max_recent_cards"] == 12
    assert load_config().max_recent_cards == 12
    assert client.get("/api/display").json()["layout"]["max_recent_cards"] == 12

    high = client.post("/api/admin/config", json={"max_recent_cards": 250, "demo_mode": True})
    assert high.json()["config"]["max_recent_cards"] == 100
    low = client.post("/api/admin/config", json={"max_recent_cards": 0, "demo_mode": True})
    assert low.json()["config"]["max_recent_cards"] == 1


def test_recent_detections_default_limit_is_500() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["limit"] = request.url.params.get("limit", "")
        return httpx.Response(200, json=[])

    client = BirdNetGoClient(
        "http://birdnet-go.local:8080",
        transport=httpx.MockTransport(handler),
    )
    try:
        client.recent_detections()
    finally:
        client.close()
    assert seen["limit"] == "500"
