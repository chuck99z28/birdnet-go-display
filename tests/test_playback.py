"""Reference-song queue, cooldowns, gaps, and quiet hours."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from birdnet_go_display.playback import PlaybackScheduler
from birdnet_go_display.songs import SongClip


def _clip(name: str) -> SongClip:
    return SongClip(
        species=name,
        scientific_name=name,
        recordist="Demo Recordist",
        source="xeno-canto.org",
        source_id="XC000000",
        license="CC BY-NC-SA 4.0",
        url="https://example.invalid/clip",
        filename=f"{name}.mp3",
    )


def test_cooldown_blocks_repeat_enqueue() -> None:
    scheduler = PlaybackScheduler()
    now = datetime(2026, 12, 30, 15, 0, tzinfo=UTC)
    assert scheduler.enqueue(
        "Strix varia", "Barred Owl", max_queue=4, cooldown_seconds=120, now=now
    )
    scheduler.queue.clear()
    scheduler.last_played_species["Strix varia"] = now
    later = now + timedelta(seconds=30)
    assert (
        scheduler.enqueue(
            "Strix varia", "Barred Owl", max_queue=4, cooldown_seconds=120, now=later
        )
        is False
    )


def test_queue_respects_gap_and_quiet_hours() -> None:
    scheduler = PlaybackScheduler()
    noon = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
    scheduler.enqueue(
        "Poecile atricapillus", "Chickadee", max_queue=4, cooldown_seconds=10, now=noon
    )
    playing = scheduler.tick(
        gap_seconds=8,
        max_seconds=20,
        quiet_start="22:00",
        quiet_end="07:00",
        pick_clip=lambda _name, _call_type="": _clip("chickadee"),
        now=noon,
    )
    assert playing is not None
    scheduler._finish_current(noon + timedelta(seconds=20))
    scheduler.enqueue("Bubo virginianus", "Owl", max_queue=4, cooldown_seconds=10, now=noon)
    blocked = scheduler.tick(
        gap_seconds=8,
        max_seconds=20,
        quiet_start="22:00",
        quiet_end="07:00",
        pick_clip=lambda _name, _call_type="": _clip("owl"),
        now=noon + timedelta(seconds=23),
    )
    assert blocked is None
    night = datetime(2026, 12, 30, 23, 0, tzinfo=UTC)
    quiet = scheduler.tick(
        gap_seconds=8,
        max_seconds=20,
        quiet_start="22:00",
        quiet_end="07:00",
        pick_clip=lambda _name, _call_type="": _clip("owl"),
        now=night,
    )
    assert quiet is None
    assert scheduler.in_quiet_hours("22:00", "07:00", night) is True


def test_missing_clip_is_not_played() -> None:
    scheduler = PlaybackScheduler()
    noon = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
    scheduler.enqueue(
        "Bubo virginianus", "Great Horned Owl", max_queue=4, cooldown_seconds=10, now=noon
    )
    playing = scheduler.tick(
        gap_seconds=8,
        max_seconds=20,
        quiet_start="22:00",
        quiet_end="07:00",
        pick_clip=lambda _name, _call_type="": None,
        now=noon,
    )
    assert playing is None
    assert scheduler.current is None
    assert scheduler.snapshot()["playing"] is None


def test_drop_current_clears_missing_song() -> None:
    scheduler = PlaybackScheduler()
    noon = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
    scheduler.enqueue(
        "Poecile atricapillus", "Chickadee", max_queue=4, cooldown_seconds=10, now=noon
    )
    playing = scheduler.tick(
        gap_seconds=8,
        max_seconds=20,
        quiet_start="22:00",
        quiet_end="07:00",
        pick_clip=lambda _name, _call_type="": _clip("chickadee"),
        now=noon,
    )
    assert playing is not None
    scheduler.drop_current(noon)
    assert scheduler.current is None
    assert scheduler.snapshot()["playing"] is None
