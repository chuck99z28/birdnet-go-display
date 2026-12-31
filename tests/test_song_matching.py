"""Call-type song matching, Commons typing, and playback threading."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from birdnet_go_display.app import create_app
from birdnet_go_display.config import load_config, with_overrides
from birdnet_go_display.engine import DisplayEngine
from birdnet_go_display.models import Detection, utcnow
from birdnet_go_display.songs import (
    SongClip,
    SongLibrary,
    infer_commons_call_type,
    now_playing_label,
    refresh_species_songs,
)


def _clip(
    filename: str,
    *,
    scientific_name: str = "Thryothorus ludovicianus",
    species: str = "Carolina Wren",
    call_type: str = "",
    source_id: str = "",
) -> SongClip:
    return SongClip(
        species=species,
        scientific_name=scientific_name,
        recordist="Demo Recordist",
        source="xeno-canto.org",
        source_id=source_id or filename,
        license="CC BY-NC-SA 4.0",
        url="https://example.invalid/clip",
        filename=filename,
        call_type=call_type,
    )


def _seed_library(audio_dir: Path, clips: list[SongClip]) -> SongLibrary:
    audio_dir.mkdir(parents=True, exist_ok=True)
    library = SongLibrary(audio_dir)
    for clip in clips:
        (audio_dir / clip.filename).write_bytes(b"ID3fake-reference")
    library.save_manifest(clips)
    return library


def test_pick_clip_prefers_same_call_type(tmp_path: Path) -> None:
    library = _seed_library(
        tmp_path / "audio",
        [
            _clip("song.mp3", call_type="song"),
            _clip("alarm.mp3", call_type="alarm call"),
            _clip("plain.mp3", call_type=""),
        ],
    )
    chosen = library.pick_clip("Thryothorus ludovicianus", "Alarm")
    assert chosen is not None
    assert chosen.filename == "alarm.mp3"


def test_pick_clip_fallback_prefers_song_then_untyped(tmp_path: Path) -> None:
    library = _seed_library(
        tmp_path / "audio",
        [
            _clip("call.mp3", call_type="call"),
            _clip("song.mp3", call_type="Song"),
            _clip("plain.mp3", call_type=""),
        ],
    )
    chosen = library.pick_clip("Thryothorus ludovicianus", "Flight Call")
    assert chosen is not None
    assert chosen.filename == "song.mp3"

    library = _seed_library(
        tmp_path / "audio-untyped",
        [
            _clip("call.mp3", call_type="Call"),
            _clip("plain.mp3", call_type=""),
        ],
    )
    fallback = library.pick_clip("Thryothorus ludovicianus", "Alarm")
    assert fallback is not None
    assert fallback.filename == "plain.mp3"


def test_pick_clip_avoids_immediate_repeat_when_matches_exist(tmp_path: Path) -> None:
    library = _seed_library(
        tmp_path / "audio",
        [
            _clip("alarm-a.mp3", call_type="Alarm"),
            _clip("alarm-b.mp3", call_type="alarm"),
            _clip("song.mp3", call_type="Song"),
        ],
    )
    first = library.pick_clip("Thryothorus ludovicianus", "Alarm")
    second = library.pick_clip("Thryothorus ludovicianus", "Alarm")
    assert first is not None and second is not None
    assert first.filename != second.filename
    assert {first.filename, second.filename} == {"alarm-a.mp3", "alarm-b.mp3"}


def test_blank_call_type_keeps_random_skip_last(tmp_path: Path) -> None:
    library = _seed_library(
        tmp_path / "audio",
        [
            _clip("song.mp3", call_type="Song"),
            _clip("alarm.mp3", call_type="Alarm"),
        ],
    )
    first = library.pick_clip("Thryothorus ludovicianus")
    second = library.pick_clip("Thryothorus ludovicianus", "")
    assert first is not None and second is not None
    assert first.filename != second.filename


def test_commons_keyword_typing() -> None:
    assert infer_commons_call_type("File:Carolina Wren alarm call.ogg") == "Alarm"
    assert infer_commons_call_type("File:Wren flight call.ogg") == "Flight Call"
    assert infer_commons_call_type("File:Wren song.ogg") == "Song"
    assert infer_commons_call_type("File:Wren call.ogg") == "Call"
    assert infer_commons_call_type("File:Thryothorus ludovicianus.ogg", "A field recording") == ""
    assert infer_commons_call_type("File:unknown.ogg") == ""


def test_now_playing_label_includes_known_type() -> None:
    assert now_playing_label("Carolina Wren", "Alarm") == "Carolina Wren, alarm call"
    assert now_playing_label("Carolina Wren", "") == "Carolina Wren"


def test_admin_status_includes_per_type_counts(client: TestClient, isolated_env: Path) -> None:
    audio_dir = isolated_env / "audio"
    _seed_library(
        audio_dir,
        [
            _clip("song.mp3", call_type="song"),
            _clip("call.mp3", call_type="Call"),
            _clip("alarm.mp3", call_type="alarm call"),
            _clip("flight.mp3", call_type="flight call"),
            _clip("plain.mp3", call_type=""),
        ],
    )
    payload = client.get("/api/admin/config").json()
    counts = payload["songs"]["call_type_counts"]
    assert counts["Song"] == 1
    assert counts["Call"] == 1
    assert counts["Alarm"] == 1
    assert counts["Flight Call"] == 1
    assert counts["untyped"] == 1
    assert payload["config"]["match_song_to_call_type"] is True


def _live_engine(isolated_env: Path, **overrides) -> DisplayEngine:
    config = with_overrides(
        load_config(),
        demo_mode=False,
        data_dir=isolated_env,
        birdnet_url="http://birdnet-go.local:8080",
        quiet_hours_start="00:00",
        quiet_hours_end="00:00",
        song_gap_seconds=0,
        song_cooldown_seconds=0,
        **overrides,
    )
    return DisplayEngine(config)


def test_playback_uses_call_type_known_at_play_time(isolated_env: Path) -> None:
    engine = _live_engine(isolated_env, call_type_enabled=True, match_song_to_call_type=True)
    _seed_library(
        engine.songs.audio_dir,
        [
            _clip("song.mp3", call_type="Song"),
            _clip("alarm.mp3", call_type="Alarm"),
        ],
    )
    engine.call_type._store_result("live-wren", "")
    engine.ingest(
        [
            Detection(
                id="live-wren",
                common_name="Carolina Wren",
                scientific_name="Thryothorus ludovicianus",
                confidence=0.91,
                timestamp=utcnow(),
                source="Garden mic",
            )
        ]
    )
    queued = engine.playback.queue[0]
    assert queued.detection_id == "live-wren"
    assert queued.call_type == ""
    engine.call_type._store_result("live-wren", "Alarm")
    engine.detections[0].call_type = "Alarm"
    engine._tick_playback()
    playing = engine.playback.snapshot()["playing"]
    assert playing is not None
    assert playing["clip"]["filename"] == "alarm.mp3"
    assert playing["now_playing"] == "Carolina Wren, alarm call"
    engine.call_type.stop()


def test_call_type_off_keeps_untyped_random_pick(isolated_env: Path) -> None:
    engine = _live_engine(isolated_env, call_type_enabled=False, match_song_to_call_type=True)
    _seed_library(
        engine.songs.audio_dir,
        [
            _clip("song.mp3", call_type="Song"),
            _clip("alarm.mp3", call_type="Alarm"),
        ],
    )
    engine.ingest(
        [
            Detection(
                id="live-wren",
                common_name="Carolina Wren",
                scientific_name="Thryothorus ludovicianus",
                confidence=0.91,
                timestamp=utcnow(),
                source="Garden mic",
                call_type="Alarm",
            )
        ]
    )
    assert engine.playback.queue[0].call_type == ""
    engine._tick_playback()
    playing = engine.playback.snapshot()["playing"]
    assert playing is not None
    assert playing["clip"]["filename"] in {"song.mp3", "alarm.mp3"}
    engine.call_type.stop()


def test_match_toggle_off_keeps_untyped_random_pick(isolated_env: Path) -> None:
    engine = _live_engine(isolated_env, call_type_enabled=True, match_song_to_call_type=False)
    _seed_library(
        engine.songs.audio_dir,
        [
            _clip("song.mp3", call_type="Song"),
            _clip("alarm.mp3", call_type="Alarm"),
        ],
    )
    engine.call_type._store_result("live-wren", "Alarm")
    engine.ingest(
        [
            Detection(
                id="live-wren",
                common_name="Carolina Wren",
                scientific_name="Thryothorus ludovicianus",
                confidence=0.91,
                timestamp=utcnow(),
                source="Garden mic",
            )
        ]
    )
    engine._tick_playback()
    playing = engine.playback.snapshot()["playing"]
    assert playing is not None
    assert playing["clip"]["filename"] in {"song.mp3", "alarm.mp3"}
    engine.call_type.stop()


def test_typed_refresh_keeps_existing_and_fills_missing_types(
    tmp_path: Path, monkeypatch
) -> None:
    library = _seed_library(
        tmp_path / "audio",
        [_clip("cached-song.mp3", call_type="Song", source_id="XC1")],
    )
    downloads: list[str] = []

    def fake_xc(scientific_name, api_key, *, client=None, vocalization=""):
        mapping = {
            "song": [
                {
                    "id": "1",
                    "type": "song",
                    "file": "https://example.invalid/song",
                    "lic": "CC BY 4.0",
                    "rec": "A",
                }
            ],
            "call": [
                {
                    "id": "2",
                    "type": "call",
                    "file": "https://example.invalid/call",
                    "lic": "CC BY 4.0",
                    "rec": "A",
                }
            ],
            "alarm call": [
                {
                    "id": "3",
                    "type": "alarm call",
                    "file": "https://example.invalid/alarm",
                    "lic": "CC BY 4.0",
                    "rec": "A",
                }
            ],
            "flight call": [],
        }
        return mapping.get(vocalization, [])

    def fake_commons(scientific_name, *, client=None, vocalization=""):
        if vocalization == "flight call":
            return [
                {
                    "title": "File:Carolina Wren flight call.ogg",
                    "imageinfo": [
                        {
                            "url": "https://example.invalid/flight",
                            "extmetadata": {
                                "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                "ImageDescription": {"value": "Flight call of a Carolina Wren"},
                            },
                        }
                    ],
                }
            ]
        return []

    def fake_store(library, client, candidate, **kwargs):
        downloads.append(str(candidate["source_id"]))
        filename = f"{candidate['source_id']}.mp3"
        (library.audio_dir / filename).write_bytes(b"ID3typed")
        return _clip(
            filename,
            call_type=str(candidate.get("call_type") or ""),
            source_id=str(candidate["source_id"]),
        )

    monkeypatch.setattr("birdnet_go_display.songs.fetch_xenocanto", fake_xc)
    monkeypatch.setattr("birdnet_go_display.songs.fetch_commons", fake_commons)
    monkeypatch.setattr("birdnet_go_display.songs._store_candidate", fake_store)

    added = refresh_species_songs(
        library,
        common_name="Carolina Wren",
        scientific_name="Thryothorus ludovicianus",
        api_key="example-key-not-real",
        prefer_call_types=True,
    )
    names = {clip.filename for clip in library.clips_for("Thryothorus ludovicianus")}
    assert "cached-song.mp3" in names
    assert "XC2.mp3" in names
    assert "XC3.mp3" in names
    assert "Carolina Wren flight call.ogg.mp3" in names
    assert "XC1" not in downloads
    assert {clip.call_type for clip in added} == {"Call", "Alarm", "Flight Call"}


def test_admin_toggle_round_trip(isolated_env: Path) -> None:
    config = with_overrides(load_config(), demo_mode=True, data_dir=isolated_env)
    app = create_app(config)
    with TestClient(app) as client:
        saved = client.post("/api/admin/config", json={"match_song_to_call_type": False})
        assert saved.status_code == 200
        assert saved.json()["config"]["match_song_to_call_type"] is False
        assert load_config().match_song_to_call_type is False
