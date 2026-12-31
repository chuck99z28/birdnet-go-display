"""Reference-song playback queue with cooldowns, gaps, and quiet hours."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from typing import Any

from birdnet_go_display.models import utcnow
from birdnet_go_display.songs import SongClip, now_playing_label


@dataclass(slots=True)
class QueueItem:
    scientific_name: str
    common_name: str
    enqueued_at: datetime
    clip: SongClip | None = None
    detection_id: str = ""
    call_type: str = ""


class PlaybackScheduler:
    def __init__(self) -> None:
        self.queue: list[QueueItem] = []
        self.current: QueueItem | None = None
        self.current_started: datetime | None = None
        self.last_finished: datetime | None = None
        self.last_played_species: dict[str, datetime] = {}
        self.paused_for_clip = False

    def enqueue(
        self,
        scientific_name: str,
        common_name: str,
        *,
        max_queue: int,
        cooldown_seconds: int,
        now: datetime | None = None,
        detection_id: str = "",
        call_type: str = "",
    ) -> bool:
        current = now or utcnow()
        if any(item.scientific_name == scientific_name for item in self.queue):
            return False
        if self.current and self.current.scientific_name == scientific_name:
            return False
        last = self.last_played_species.get(scientific_name)
        if last and (current - last).total_seconds() < cooldown_seconds:
            return False
        if len(self.queue) >= max_queue:
            return False
        self.queue.append(
            QueueItem(
                scientific_name=scientific_name,
                common_name=common_name,
                enqueued_at=current,
                detection_id=str(detection_id or ""),
                call_type=str(call_type or ""),
            )
        )
        return True

    def expire(self, expiry_seconds: int, now: datetime | None = None) -> None:
        current = now or utcnow()
        self.queue = [
            item
            for item in self.queue
            if (current - item.enqueued_at).total_seconds() <= expiry_seconds
        ]

    def in_quiet_hours(self, start: str, end: str, now: datetime | None = None) -> bool:
        current = (now or utcnow()).timetz().replace(tzinfo=None)
        start_t = _parse_hhmm(start)
        end_t = _parse_hhmm(end)
        if start_t == end_t:
            return False
        if start_t < end_t:
            return start_t <= current < end_t
        return current >= start_t or current < end_t

    def tick(
        self,
        *,
        gap_seconds: int,
        max_seconds: int,
        quiet_start: str,
        quiet_end: str,
        pick_clip,
        now: datetime | None = None,
    ) -> QueueItem | None:
        current = now or utcnow()
        if self.paused_for_clip:
            return self.current
        if self.current and self.current_started:
            elapsed = (current - self.current_started).total_seconds()
            if elapsed < max_seconds:
                return self.current
            self._finish_current(current)
        if self.in_quiet_hours(quiet_start, quiet_end, current):
            return None
        if self.last_finished and (current - self.last_finished).total_seconds() < gap_seconds:
            return None
        if not self.queue:
            return None
        item = self.queue.pop(0)
        item.clip = pick_clip(item.scientific_name, item.call_type)
        if item.clip is None:
            return None
        self.current = item
        self.current_started = current
        self.last_played_species[item.scientific_name] = current
        return item

    def drop_current(self, now: datetime | None = None) -> None:
        if self.current is None:
            return
        self._finish_current(now or utcnow())

    def pause_for_detection_clip(self) -> None:
        self.paused_for_clip = True

    def resume_after_detection_clip(self) -> None:
        self.paused_for_clip = False

    def snapshot(self) -> dict[str, Any]:
        playing = None
        if self.current and self.current.clip:
            clip_type = self.current.clip.call_type or self.current.call_type
            playing = {
                "scientific_name": self.current.scientific_name,
                "common_name": self.current.common_name,
                "clip": self.current.clip.to_dict(),
                "attribution": self.current.clip.attribution_line(),
                "url": f"api/songs/file/{self.current.clip.filename}",
                "call_type": clip_type,
                "now_playing": now_playing_label(self.current.common_name, clip_type),
            }
        return {
            "playing": playing,
            "queue": [
                {
                    "scientific_name": item.scientific_name,
                    "common_name": item.common_name,
                    "detection_id": item.detection_id,
                    "call_type": item.call_type,
                }
                for item in self.queue
            ],
            "paused_for_clip": self.paused_for_clip,
        }

    def _finish_current(self, now: datetime) -> None:
        self.current = None
        self.current_started = None
        self.last_finished = now


def _parse_hhmm(value: str) -> time:
    try:
        hour, minute = value.split(":", 1)
        return time(int(hour), int(minute))
    except (ValueError, AttributeError):
        return time(0, 0)
