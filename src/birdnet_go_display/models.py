"""Shared detection and card data structures."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any


def _visible_source(value: str) -> str:
    text = str(value or "").strip()
    if not text or text.lower() == "unknown source":
        return ""
    return text


def utcnow() -> datetime:
    return datetime.now(UTC)


def parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, (int, float)):
        stamp = float(value)
        if stamp > 1e12:
            stamp /= 1000.0
        return datetime.fromtimestamp(stamp, tz=UTC)
    text = str(value or "").strip()
    if not text:
        return utcnow()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return utcnow()
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@dataclass(slots=True)
class Detection:
    id: str
    common_name: str
    scientific_name: str
    confidence: float
    timestamp: datetime
    source: str
    clip_path: str = ""
    spectrogram_path: str = ""
    species_code: str = ""
    call_type: str = ""
    begin_time: float | None = None
    end_time: float | None = None
    demo: bool = False

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["timestamp"] = self.timestamp.isoformat()
        return payload


@dataclass(slots=True)
class SpeciesCard:
    scientific_name: str
    common_name: str
    last_detection: Detection
    today_count: int = 0
    all_time_count: int = 0
    first_seen: str = ""
    last_seen_before_today: str = ""
    is_new: bool = False
    is_rare: bool = False
    is_now: bool = False
    is_playing: bool = False
    is_alarm: bool = False
    photo_url: str = ""
    photo_credit: str = ""
    source_label: str = ""
    highlight: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        detection = self.last_detection
        return {
            "scientific_name": self.scientific_name,
            "common_name": self.common_name,
            "confidence": detection.confidence,
            "timestamp": detection.timestamp.isoformat(),
            "source": _visible_source(detection.source),
            "source_label": _visible_source(self.source_label) or _visible_source(detection.source),
            "detection_id": detection.id,
            "clip_path": detection.clip_path,
            "spectrogram_path": detection.spectrogram_path,
            "call_type": detection.call_type,
            "today_count": self.today_count,
            "all_time_count": self.all_time_count,
            "first_seen": self.first_seen,
            "is_new": self.is_new,
            "is_rare": self.is_rare,
            "is_now": self.is_now,
            "is_playing": self.is_playing,
            "is_alarm": self.is_alarm,
            "photo_url": self.photo_url,
            "photo_credit": self.photo_credit,
            "highlight": self.highlight,
        }
