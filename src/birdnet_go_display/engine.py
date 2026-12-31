"""Sidecar runtime: detections, cards, cache, songs, playback, and optional Call Type."""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from birdnet_go_display.birdnet_client import BirdNetGoClient
from birdnet_go_display.cache import LruCache
from birdnet_go_display.call_type import CallTypeClassifier, is_alarm_call, normalize_call_type
from birdnet_go_display.config import AppConfig, friendly_source_name
from birdnet_go_display.demo import demo_detections, demo_species_history
from birdnet_go_display.models import Detection, SpeciesCard, utcnow
from birdnet_go_display.photos import (
    PhotoCredit,
    PhotoStore,
    SpeciesPhoto,
    fetch_species_photo,
    is_real_photo,
)
from birdnet_go_display.playback import PlaybackScheduler
from birdnet_go_display.songs import SongClip, SongLibrary, refresh_species_songs


class DisplayEngine:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.data_dir = _writable_data_dir(config.data_dir)
        self.cache = LruCache(self.data_dir / "cache", config.cache_max_mb * 1024 * 1024)
        self.photo_cache = LruCache(
            self.data_dir / "photos", config.photo_cache_max_mb * 1024 * 1024
        )
        self.photos = PhotoStore(self.photo_cache)
        self.songs = SongLibrary(self.data_dir / "audio")
        self.playback = PlaybackScheduler()
        self.call_type = CallTypeClassifier(self.data_dir / "models", self.data_dir / "audio")
        self._configure_call_type()
        self.detections: list[Detection] = []
        self.cleared_special: set[str] = set()
        self.connected = False
        self.last_error = ""
        self.species_history: dict[str, dict[str, str | int]] = {}
        self._species_history_at: datetime | None = None
        self._lock = threading.Lock()
        self._subscribers: list[asyncio.Queue] = []
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self._client: BirdNetGoClient | None = None
        if config.demo_mode:
            self.ingest(demo_detections())

    def update_config(self, config: AppConfig) -> None:
        self.config = config
        self.cache.set_max_bytes(config.cache_max_mb * 1024 * 1024)
        self.photo_cache.set_max_bytes(config.photo_cache_max_mb * 1024 * 1024)
        if self._client is not None:
            self._client.close()
            self._client = None
        self._configure_call_type()
        if config.call_type_enabled:
            self.call_type.ensure_ready(True)
        if config.demo_mode:
            self.ingest(demo_detections())

    async def start(self) -> None:
        self._stop = asyncio.Event()
        self.call_type.start()
        if self.config.call_type_enabled:
            self.call_type.ensure_ready(True)
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        self._stop.set()
        self.call_type.stop()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        if self._client is not None:
            self._client.close()

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=8)
        self._subscribers.append(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        if queue in self._subscribers:
            self._subscribers.remove(queue)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            cards = self._build_cards()
        pinned = [card for card in cards if card.is_new or card.is_rare]
        regular = [card for card in cards if not (card.is_new or card.is_rare)]
        pinned.sort(key=lambda card: card.last_detection.timestamp, reverse=True)
        regular.sort(key=lambda card: card.last_detection.timestamp, reverse=True)
        ordered = _dedupe_cards(pinned + regular)
        visible = ordered[: self.config.max_recent_cards]
        today_species = {card.scientific_name for card in cards}
        today_detections = sum(card.today_count for card in cards)
        playback = self.playback.snapshot()
        return {
            "title": self.config.display_title,
            "demo_mode": self.config.demo_mode,
            "connected": self.connected or self.config.demo_mode,
            "last_error": self.last_error,
            "species_today": len(today_species),
            "detections_today": today_detections,
            "recent": [self._public_card(card) for card in visible],
            "special": [self._public_card(card) for card in pinned],
            "playback": playback,
            "layout": {
                "columns": self.config.layout_columns,
                "density": self.config.layout_density,
                "tile_size": self.config.tile_size,
                "max_recent_cards": self.config.max_recent_cards,
                "font_scale": self.config.font_scale,
                "clock_24h": self.config.clock_24h,
            },
            "volume": self.config.volume,
            "call_type_enabled": self.config.call_type_enabled,
            "now_window_seconds": self.config.now_window_seconds,
        }

    def _public_card(self, card: SpeciesCard) -> dict[str, Any]:
        payload = card.to_dict()
        if not self.config.call_type_enabled:
            payload["call_type"] = ""
            payload["is_alarm"] = False
            if payload.get("highlight") == "alarm":
                payload["highlight"] = _highlight(
                    False, card.is_playing, card.is_now, card.is_new or card.is_rare
                )
        return payload

    def clear_special(self, scientific_name: str | None = None) -> None:
        with self._lock:
            if scientific_name:
                self.cleared_special.add(scientific_name)
            else:
                for card in self._build_cards():
                    if card.is_new or card.is_rare:
                        self.cleared_special.add(card.scientific_name)
        self._publish()

    def ingest(self, detections: list[Detection]) -> None:
        floor = self.config.confidence_floor
        with self._lock:
            by_id = {item.id: item for item in self.detections}
            for detection in detections:
                if detection.confidence < floor:
                    continue
                if self.config.call_type_enabled:
                    detection.call_type = self._resolve_call_type(
                        detection, by_id.get(detection.id)
                    )
                else:
                    detection.call_type = ""
                if detection.id in by_id:
                    by_id[detection.id] = detection
                    continue
                by_id[detection.id] = detection
                if detection.demo:
                    continue
                self.playback.enqueue(
                    detection.scientific_name,
                    detection.common_name,
                    max_queue=self.config.song_max_queue,
                    cooldown_seconds=self.config.song_cooldown_seconds,
                    detection_id=detection.id,
                    call_type=detection.call_type,
                )
            self.detections = list(by_id.values())
            cutoff = utcnow() - timedelta(days=2)
            self.detections = [item for item in self.detections if item.timestamp >= cutoff]
        self._publish()

    def refresh_songs_for_visible(self) -> dict[str, Any]:
        snapshot = self.snapshot()
        cards = _unique_public_cards(snapshot["recent"] + snapshot.get("special", []))
        refreshed = 0
        for card in cards:
            added = refresh_species_songs(
                self.songs,
                common_name=card["common_name"],
                scientific_name=card["scientific_name"],
                api_key=self.config.xenocanto_api_key,
                max_seconds=self.config.song_max_seconds,
                prefer_call_types=self.config.call_type_enabled,
            )
            refreshed += len(added)
        if self.config.call_type_enabled:
            self.call_type.rebuild_index(force=False)
        return {"refreshed_clips": refreshed, **self.songs.status()}

    def disk_usage(self) -> dict[str, Any]:
        return {
            "cache_bytes": self.cache.usage_bytes(),
            "photo_bytes": self.photo_cache.usage_bytes(),
            "cache_max_mb": self.config.cache_max_mb,
            "photo_cache_max_mb": self.config.photo_cache_max_mb,
            "songs": self.songs.status(),
        }

    def clear_caches(self) -> None:
        self.cache.clear()
        self.photo_cache.clear()

    async def _run(self) -> None:
        while not self._stop.is_set():
            try:
                await self._refresh_detections()
                self._tick_playback()
                self._publish()
            except Exception as exc:
                self.last_error = str(exc)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=2.0)
            except TimeoutError:
                continue

    async def _refresh_detections(self) -> None:
        if self.config.demo_mode:
            self.connected = True
            self.last_error = ""
            self.ingest(demo_detections())
            return
        client = self._ensure_client()
        await self._refresh_species_history(client)
        detections = await asyncio.to_thread(client.recent_detections, 500)
        if detections:
            self.connected = True
            self.last_error = ""
            self.ingest(detections)
        else:
            probe = await asyncio.to_thread(client.test_connection)
            self.connected = bool(probe.get("ok"))
            if not self.connected:
                self.last_error = "BirdNET-Go is unreachable"

    async def _refresh_species_history(self, client: BirdNetGoClient) -> None:
        now = utcnow()
        if (
            self._species_history_at is not None
            and (now - self._species_history_at).total_seconds() < 300
        ):
            return
        try:
            rows = await asyncio.to_thread(client.species_summary)
        except Exception:
            self._species_history_at = now
            return
        mapped = map_species_summary(
            rows, previous=self.species_history, today=now.date().isoformat()
        )
        if mapped:
            self.species_history = mapped
        self._species_history_at = now

    def _tick_playback(self) -> None:
        self.playback.expire(self.config.song_expiry_seconds)
        current = self.playback.current
        if current and current.clip and self.song_file(current.clip.filename) is None:
            self.playback.drop_current()
        self._refresh_queued_call_types()
        self.playback.tick(
            gap_seconds=self.config.song_gap_seconds,
            max_seconds=self.config.song_max_seconds,
            quiet_start=self.config.quiet_hours_start,
            quiet_end=self.config.quiet_hours_end,
            pick_clip=self._pick_playable_clip,
        )

    def _refresh_queued_call_types(self) -> None:
        if not self.config.call_type_enabled:
            for item in self.playback.queue:
                item.call_type = ""
            return
        by_id = {detection.id: detection for detection in self.detections}
        latest: dict[str, Detection] = {}
        for detection in self.detections:
            previous = latest.get(detection.scientific_name)
            if previous is None or detection.timestamp >= previous.timestamp:
                latest[detection.scientific_name] = detection
        for item in self.playback.queue:
            detection = by_id.get(item.detection_id) or latest.get(item.scientific_name)
            if detection is not None and detection.call_type:
                item.call_type = detection.call_type

    def _pick_playable_clip(self, scientific_name: str, call_type: str = "") -> SongClip | None:
        wanted = ""
        if self.config.call_type_enabled and self.config.match_song_to_call_type:
            wanted = call_type
        clip = self.songs.pick_clip(scientific_name, wanted)
        if clip is None or self.song_file(clip.filename) is None:
            return None
        return clip

    def _ensure_client(self) -> BirdNetGoClient:
        if self._client is None:
            self._client = BirdNetGoClient(
                self.config.birdnet_url, api_token=self.config.birdnet_api_token
            )
        return self._client

    def _build_cards(self) -> list[SpeciesCard]:
        now = utcnow()
        grouped: dict[str, list[Detection]] = defaultdict(list)
        for detection in self.detections:
            grouped[detection.scientific_name].append(detection)
        history = demo_species_history() if self.config.demo_mode else self.species_history
        playing_name = ""
        if self.playback.current:
            playing_name = self.playback.current.scientific_name
        cards: list[SpeciesCard] = []
        today = now.date().isoformat()
        for scientific, items in grouped.items():
            items.sort(key=lambda item: item.timestamp, reverse=True)
            latest = items[0]
            today_count = sum(1 for item in items if item.timestamp.date().isoformat() == today)
            meta = history.get(scientific, {})
            has_history = bool(meta)
            if has_history:
                first_seen = str(meta.get("first_seen") or "")
                all_time = int(meta.get("all_time") or 0)
                prior = str(meta.get("prior") or "")
                is_new = bool(first_seen) and (
                    first_seen == today
                    or (
                        latest.timestamp >= now - timedelta(hours=self.config.new_window_hours)
                        and all_time <= today_count
                    )
                )
                is_rare = _is_rare_return(prior, today, self.config.rare_return_months)
                if not first_seen:
                    first_seen = latest.timestamp.date().isoformat()
                if all_time <= 0:
                    all_time = max(len(items), today_count)
            else:
                first_seen = latest.timestamp.date().isoformat()
                all_time = max(len(items), today_count)
                prior = ""
                is_new = False
                is_rare = False
            if scientific in self.cleared_special:
                is_new = False
                is_rare = False
            age = (now - latest.timestamp).total_seconds()
            is_now = age <= self.config.now_window_seconds
            is_playing = scientific == playing_name
            is_alarm = self.config.call_type_enabled and is_alarm_call(latest.call_type)
            card = SpeciesCard(
                scientific_name=scientific,
                common_name=latest.common_name,
                last_detection=latest,
                today_count=today_count or 1,
                all_time_count=all_time,
                first_seen=first_seen,
                last_seen_before_today=prior,
                is_new=is_new,
                is_rare=is_rare,
                is_now=is_now,
                is_playing=is_playing,
                is_alarm=is_alarm,
                photo_url=f"api/photos/{scientific}",
                photo_credit=self._cached_photo_credit(scientific),
                source_label=friendly_source_name(self.config, latest.source),
                highlight=_highlight(is_alarm, is_playing, is_now, is_new or is_rare),
            )
            cards.append(card)
        return cards

    def photo_bytes(self, scientific_name: str) -> tuple[bytes, str]:
        cached = self.photos.get_cached(scientific_name)
        if cached is not None:
            data = cached.read_bytes()
            if is_real_photo(data):
                return data, _image_type(data)
        photo = None
        if not self.config.demo_mode:
            photo = _as_species_photo(
                fetch_species_photo(
                    scientific_name,
                    birdnet_url=self.config.birdnet_url,
                    api_token=self.config.birdnet_api_token,
                )
            )
        if photo is not None and is_real_photo(photo.data):
            self.photos.store(scientific_name, photo.data, photo.credit)
            return photo.data, _image_type(photo.data)
        placeholder = self.photos.placeholder_bytes()
        return placeholder, "image/svg+xml"

    def photo_credit(self, scientific_name: str) -> dict[str, str]:
        cached = self.photos.get_credit(scientific_name)
        if cached is not None:
            return cached.to_dict()
        if self.photos.get_cached(scientific_name) is None and not self.config.demo_mode:
            self.photo_bytes(scientific_name)
            cached = self.photos.get_credit(scientific_name)
            if cached is not None:
                return cached.to_dict()
        return PhotoCredit(source="placeholder").to_dict()

    def _cached_photo_credit(self, scientific_name: str) -> str:
        cached = self.photos.get_credit(scientific_name)
        return cached.attribution_line() if cached is not None else ""

    def _configure_call_type(self) -> None:
        self.call_type.configure(
            enabled=self.config.call_type_enabled,
            demo_mode=self.config.demo_mode,
            model_url=self.config.call_type_model_url,
            min_similarity=self.config.call_type_min_confidence,
            xenocanto_api_key=self.config.xenocanto_api_key,
            fetch_clip=self._clip_bytes_for_classifier,
            on_result=self._on_call_type_result,
        )

    def _resolve_call_type(self, detection: Detection, previous: Detection | None) -> str:
        if detection.demo:
            return normalize_call_type(detection.call_type) or detection.call_type
        cached = self.call_type.cached(detection.id)
        if cached is not None:
            return cached
        if previous is not None and previous.call_type:
            return previous.call_type
        self.call_type.enqueue(
            detection_id=detection.id,
            scientific_name=detection.scientific_name,
            begin_time=detection.begin_time,
            end_time=detection.end_time,
        )
        return ""

    def _clip_bytes_for_classifier(self, detection_id: str) -> bytes | None:
        result = self.clip_bytes(detection_id)
        if result is None:
            return None
        return result[0]

    def _on_call_type_result(self, detection_id: str, call_type: str) -> None:
        with self._lock:
            for detection in self.detections:
                if detection.id == detection_id:
                    detection.call_type = call_type
                    break
        self._publish()

    def clip_bytes(self, detection_id: str) -> tuple[bytes, str] | None:
        cached = self.cache.get(f"clip:{detection_id}", ".bin")
        if cached is not None:
            data = cached.read_bytes()
            return data, "audio/mpeg"
        if self.config.demo_mode or detection_id.startswith("demo-"):
            return None
        client = self._ensure_client()
        try:
            data, content_type = client.fetch_bytes(client.audio_url(detection_id))
        except Exception:
            return None
        self.cache.put_bytes(f"clip:{detection_id}", data, ".bin")
        return data, content_type

    def spectrogram_bytes(self, detection_id: str) -> tuple[bytes, str] | None:
        cached = self.cache.get(f"spec:{detection_id}", ".bin")
        if cached is not None:
            return cached.read_bytes(), "image/png"
        if self.config.demo_mode or detection_id.startswith("demo-"):
            return None
        client = self._ensure_client()
        try:
            data, content_type = client.fetch_bytes(client.spectrogram_url(detection_id))
        except Exception:
            return None
        self.cache.put_bytes(f"spec:{detection_id}", data, ".bin")
        return data, content_type

    def song_file(self, filename: str) -> Path | None:
        safe = Path(filename).name
        path = self.songs.audio_dir / safe
        return path if path.is_file() else None

    def _publish(self) -> None:
        payload = self.snapshot()
        for queue in list(self._subscribers):
            if queue.full():
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                continue


def map_species_summary(
    rows: list[Any],
    *,
    previous: dict[str, dict[str, str | int]] | None = None,
    today: str | None = None,
) -> dict[str, dict[str, str | int]]:
    """Normalize BirdNET-Go species summary rows into card history fields."""
    current_day = today or utcnow().date().isoformat()
    prior_history = previous or {}
    mapped: dict[str, dict[str, str | int]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        scientific = str(
            row.get("scientific_name") or row.get("scientificName") or row.get("species") or ""
        ).strip()
        if not scientific:
            continue
        first_seen = _history_date(
            _first_present(row, ("first_heard", "firstHeard", "first_seen", "firstSeen"))
        )
        last_seen = _history_date(
            _first_present(row, ("last_heard", "lastHeard", "last_seen", "lastSeen"))
        )
        all_time = _history_count(
            _first_present(row, ("count", "all_time", "allTime", "allTimeCount"))
        )
        prior = str(
            row.get("last_seen_before_today")
            or row.get("lastSeenBeforeToday")
            or row.get("prior")
            or ""
        )
        prior = _history_date(prior) if prior else ""
        cached = prior_history.get(scientific, {})
        if not prior:
            cached_last = str(cached.get("last_seen") or cached.get("prior") or "")
            if last_seen and last_seen < current_day:
                prior = last_seen
            elif cached_last and cached_last < current_day:
                prior = cached_last
        mapped[scientific] = {
            "first_seen": first_seen,
            "all_time": all_time,
            "prior": prior,
            "last_seen": last_seen,
        }
    return mapped


def _first_present(row: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def _history_date(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if "T" in text:
        text = text.split("T", 1)[0]
    elif " " in text:
        text = text.split(" ", 1)[0]
    return text[:10]


def _history_count(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _writable_data_dir(preferred: Path) -> Path:
    try:
        preferred.mkdir(parents=True, exist_ok=True)
        probe = preferred / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return preferred
    except OSError:
        fallback = Path.cwd() / "data"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def _dedupe_cards(cards: list[SpeciesCard]) -> list[SpeciesCard]:
    seen: set[str] = set()
    unique: list[SpeciesCard] = []
    for card in cards:
        if card.scientific_name in seen:
            continue
        seen.add(card.scientific_name)
        unique.append(card)
    return unique


def _unique_public_cards(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for card in cards:
        name = str(card.get("scientific_name") or "")
        if not name or name in seen:
            continue
        seen.add(name)
        unique.append(card)
    return unique


def _highlight(is_alarm: bool, is_playing: bool, is_now: bool, is_special: bool) -> str:
    if is_alarm:
        return "alarm"
    if is_playing:
        return "playing"
    if is_now:
        return "now"
    if is_special:
        return "special"
    return ""


def _is_rare_return(prior: str, today: str, months: int) -> bool:
    if not prior:
        return False
    try:
        previous = datetime.fromisoformat(prior).date()
        current = datetime.fromisoformat(today).date()
    except ValueError:
        return False
    return (current - previous).days >= max(1, months) * 30


def _as_species_photo(result: SpeciesPhoto | bytes | None) -> SpeciesPhoto | None:
    if result is None:
        return None
    if isinstance(result, SpeciesPhoto):
        return result
    if isinstance(result, (bytes, bytearray)) and is_real_photo(bytes(result)):
        return SpeciesPhoto(
            data=bytes(result),
            credit=PhotoCredit(source="BirdNET-Go"),
        )
    return None


def _image_type(data: bytes) -> str:
    if data.startswith(b"\x89PNG"):
        return "image/png"
    if data.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if data.lstrip().startswith(b"<svg"):
        return "image/svg+xml"
    if data.startswith(b"RIFF"):
        return "image/webp"
    return "application/octet-stream"
