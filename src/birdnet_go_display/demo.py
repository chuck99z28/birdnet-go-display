"""Fictional demo detections for previewing the UI without BirdNET-Go."""

from __future__ import annotations

from datetime import timedelta

from birdnet_go_display.models import Detection, utcnow

# Entirely fictional sample rows. No real recordings, places, or people.
_DEMO_SPECIES: tuple[tuple[str, str, str, float, str, int], ...] = (
    ("Great Horned Owl", "Bubo virginianus", "GHOW", 0.89, "Garden mic", 12),
    ("Northern Saw-whet Owl", "Aegolius acadicus", "NSWO", 0.95, "Garden mic", 171),
    ("Eastern Screech-Owl", "Megascops asio", "EASO", 0.77, "Porch stream", 22),
    ("American Goldfinch", "Spinus tristis", "AMGO", 0.93, "Garden mic", 30),
    ("Ring-necked Pheasant", "Phasianus colchicus", "RPHE", 0.65, "Porch stream", 30),
    ("Pileated Woodpecker", "Dryocopus pileatus", "PIWO", 0.99, "Garden mic", 36),
    ("Northern Flicker", "Colaptes auratus", "NOFL", 0.99, "Garden mic", 43),
    ("White-throated Sparrow", "Zonotrichia albicollis", "WTSP", 0.90, "Porch stream", 48),
    ("Grasshopper Sparrow", "Ammodramus savannarum", "GRSP", 0.80, "Garden mic", 50),
    ("Red-headed Woodpecker", "Melanerpes erythrocephalus", "RHWO", 0.62, "Porch stream", 54),
    ("Spring Peeper", "Pseudacris crucifer", "SPPE", 0.78, "Garden mic", 120),
    ("Bald Eagle", "Haliaeetus leucocephalus", "BAEA", 0.84, "Porch stream", 180),
    ("Fox Sparrow", "Passerella iliaca", "FOSP", 0.81, "Garden mic", 240),
    ("Dickcissel", "Spiza americana", "DICK", 0.74, "Porch stream", 300),
    ("Black-capped Chickadee", "Poecile atricapillus", "BCCH", 0.91, "Garden mic", 8),
)


def demo_detections(*, now=None) -> list[Detection]:
    """Return a stable set of fictional detections with fresh relative times."""
    current = now or utcnow()
    detections: list[Detection] = []
    for index, (common, scientific, code, confidence, source, minutes_ago) in enumerate(
        _DEMO_SPECIES, start=1
    ):
        stamp = current - timedelta(minutes=minutes_ago if index > 1 else 0, seconds=20)
        if index == 1:
            stamp = current - timedelta(seconds=25)
        detections.append(
            Detection(
                id=f"demo-{index}",
                common_name=common,
                scientific_name=scientific,
                confidence=confidence,
                timestamp=stamp,
                source=source,
                clip_path=f"/api/demo/clip/{index}",
                spectrogram_path=f"/api/demo/spectrogram/{index}",
                species_code=code,
                call_type="Alarm" if scientific == "Bubo virginianus" else "Song",
                demo=True,
            )
        )
    return detections


def demo_species_history() -> dict[str, dict[str, str | int]]:
    """First-seen / all-time counts used to mark New and Rare demo cards."""
    return {
        "Bubo virginianus": {"first_seen": "2026-12-30", "all_time": 4, "prior": ""},
        "Aegolius acadicus": {"first_seen": "2026-11-02", "all_time": 18, "prior": "2026-11-02"},
        "Megascops asio": {"first_seen": "2026-10-12", "all_time": 31, "prior": "2026-12-29"},
        "Spinus tristis": {"first_seen": "2026-04-18", "all_time": 121, "prior": "2026-12-29"},
        "Phasianus colchicus": {"first_seen": "2026-09-01", "all_time": 9, "prior": "2026-12-20"},
        "Dryocopus pileatus": {"first_seen": "2026-05-11", "all_time": 44, "prior": "2026-12-28"},
        "Colaptes auratus": {"first_seen": "2026-06-03", "all_time": 52, "prior": "2026-12-29"},
        "Zonotrichia albicollis": {
            "first_seen": "2026-10-22",
            "all_time": 67,
            "prior": "2026-12-29",
        },
        "Ammodramus savannarum": {
            "first_seen": "2026-07-14",
            "all_time": 15,
            "prior": "2026-12-21",
        },
        "Melanerpes erythrocephalus": {
            "first_seen": "2026-03-09",
            "all_time": 28,
            "prior": "2026-05-01",
        },
        "Pseudacris crucifer": {"first_seen": "2026-12-30", "all_time": 2, "prior": ""},
        "Haliaeetus leucocephalus": {
            "first_seen": "2025-11-14",
            "all_time": 6,
            "prior": "2026-04-02",
        },
        "Passerella iliaca": {"first_seen": "2026-12-30", "all_time": 1, "prior": ""},
        "Spiza americana": {"first_seen": "2026-08-19", "all_time": 3, "prior": "2026-08-19"},
        "Poecile atricapillus": {
            "first_seen": "2026-01-07",
            "all_time": 210,
            "prior": "2026-12-29",
        },
    }
