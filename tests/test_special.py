"""Pinned first-ever / rare cards, per-species clear, and display HTML."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from birdnet_go_display.config import load_config, with_overrides
from birdnet_go_display.engine import DisplayEngine, map_species_summary
from birdnet_go_display.models import Detection, utcnow


def _detection(index: int, scientific: str, *, minutes_ago: int) -> Detection:
    return Detection(
        id=f"live-{index}",
        common_name=scientific.split()[-1],
        scientific_name=scientific,
        confidence=0.91,
        timestamp=utcnow() - timedelta(minutes=minutes_ago),
        source="Garden mic",
    )


def _engine_with_specials(isolated_env: Path) -> DisplayEngine:
    config = with_overrides(load_config(), demo_mode=False, data_dir=isolated_env)
    engine = DisplayEngine(config)
    today = utcnow().date().isoformat()
    engine.ingest(
        [
            _detection(1, "Spinus tristis", minutes_ago=2),
            _detection(2, "Haliaeetus leucocephalus", minutes_ago=8),
            _detection(3, "Bubo virginianus", minutes_ago=4),
            _detection(4, "Poecile atricapillus", minutes_ago=12),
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
            {
                "scientific_name": "Poecile atricapillus",
                "count": 40,
                "first_heard": "2025-01-07T12:00:00Z",
                "last_heard": f"{today}T08:00:00Z",
            },
        ],
        today=today,
    )
    return engine


def test_pinned_specials_lead_the_main_grid_without_duplicates(isolated_env: Path) -> None:
    engine = _engine_with_specials(isolated_env)
    snapshot = engine.snapshot()
    names = [card["scientific_name"] for card in snapshot["recent"]]
    assert names[:2] == ["Bubo virginianus", "Haliaeetus leucocephalus"]
    assert names[2:] == ["Spinus tristis", "Poecile atricapillus"]
    assert names.count("Bubo virginianus") == 1
    assert names.count("Haliaeetus leucocephalus") == 1
    assert snapshot["recent"][0]["is_new"] is True
    assert snapshot["recent"][1]["is_rare"] is True
    assert snapshot["recent"][0]["highlight"] == "special"
    assert snapshot["recent"][1]["highlight"] == "special"


def test_single_species_clear_unpins_only_that_card(isolated_env: Path) -> None:
    engine = _engine_with_specials(isolated_env)
    engine.clear_special("Bubo virginianus")
    snapshot = engine.snapshot()
    names = [card["scientific_name"] for card in snapshot["recent"]]
    assert names[0] == "Haliaeetus leucocephalus"
    assert snapshot["recent"][0]["is_rare"] is True
    owl = next(card for card in snapshot["recent"] if card["scientific_name"] == "Bubo virginianus")
    assert owl["is_new"] is False
    assert owl["is_rare"] is False
    assert names.index("Bubo virginianus") > 0
    remaining = [
        card["scientific_name"]
        for card in snapshot["recent"]
        if card["is_new"] or card["is_rare"]
    ]
    assert remaining == ["Haliaeetus leucocephalus"]


def test_clear_endpoint_unpins_one_species_and_keeps_others(
    live_client: TestClient,
) -> None:
    engine = live_client.app.state.engine
    today = utcnow().date().isoformat()
    engine.ingest(
        [
            _detection(1, "Spinus tristis", minutes_ago=2),
            _detection(2, "Haliaeetus leucocephalus", minutes_ago=8),
            _detection(3, "Bubo virginianus", minutes_ago=4),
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

    cleared = live_client.post(
        "/api/special/clear", json={"scientific_name": "Bubo virginianus"}
    )
    assert cleared.status_code == 200
    snapshot = cleared.json()["snapshot"]
    names = [card["scientific_name"] for card in snapshot["recent"]]
    assert names[0] == "Haliaeetus leucocephalus"
    owl = next(card for card in snapshot["recent"] if card["scientific_name"] == "Bubo virginianus")
    assert owl["is_new"] is False
    eagle = next(
        card for card in snapshot["recent"] if card["scientific_name"] == "Haliaeetus leucocephalus"
    )
    assert eagle["is_rare"] is True

    path_cleared = live_client.post("/api/special/clear/Haliaeetus leucocephalus")
    assert path_cleared.status_code == 200
    after = path_cleared.json()["snapshot"]
    assert all(not (card["is_new"] or card["is_rare"]) for card in after["recent"])


def test_clear_all_without_species_still_works(live_client: TestClient) -> None:
    engine = live_client.app.state.engine
    today = utcnow().date().isoformat()
    engine.ingest(
        [
            _detection(1, "Haliaeetus leucocephalus", minutes_ago=8),
            _detection(2, "Bubo virginianus", minutes_ago=4),
        ]
    )
    engine.species_history = map_species_summary(
        [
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
    response = live_client.post("/api/special/clear", json={})
    assert response.status_code == 200
    snapshot = response.json()["snapshot"]
    assert all(not (card["is_new"] or card["is_rare"]) for card in snapshot["recent"])


def test_display_html_has_no_reserved_special_section(client: TestClient) -> None:
    body = client.get("/").text
    assert "special-section" not in body
    assert "special-grid" not in body
    assert 'id="clear-special"' not in body
    assert "Special · First-ever / Rare" not in body
    assert "No first-time or rare visitors right now." not in body
    snapshot = client.get("/api/display").json()
    pinned = [card for card in snapshot["recent"] if card["is_new"] or card["is_rare"]]
    assert pinned
    names = [card["scientific_name"] for card in snapshot["recent"]]
    assert len(names) == len(set(names))
