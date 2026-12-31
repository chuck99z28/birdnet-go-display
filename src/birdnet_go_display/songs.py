"""Reference-song fetch, license filtering, FFmpeg normalize, and manifest."""

from __future__ import annotations

import json
import random
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from birdnet_go_display.licenses import is_allowed_license, license_label

# Same Wikimedia-compliant token as photos.py; hyphenated "birdnet-go-display/" is 403.
USER_AGENT = "birdnet_go_display/1.0.0 (https://github.com/chuck99z28/birdnet-go-display)"
XC_ENDPOINT = "https://xeno-canto.org/api/3/recordings"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
XC_VOCALIZATIONS = (
    ("song", "Song"),
    ("call", "Call"),
    ("alarm call", "Alarm"),
    ("flight call", "Flight Call"),
)
MAX_CLIPS_PER_SPECIES = 4


@dataclass(slots=True)
class SongClip:
    species: str
    scientific_name: str
    recordist: str
    source: str
    source_id: str
    license: str
    url: str
    filename: str
    call_type: str = ""

    def attribution_line(self) -> str:
        return (
            f"♪ {self.species} — recording: {self.recordist}, "
            f"{self.source_id}, {self.license} ({self.source})"
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _normalize_call_type(raw: str) -> str:
    from birdnet_go_display.call_type import normalize_call_type

    return normalize_call_type(raw)


def call_type_phrase(call_type: str) -> str:
    """Return a short now-playing phrase such as 'alarm call' or 'song'."""
    label = _normalize_call_type(call_type)
    if label == "Alarm":
        return "alarm call"
    if label == "Flight Call":
        return "flight call"
    if label == "Call":
        return "call"
    if label == "Song":
        return "song"
    return ""


def now_playing_label(common_name: str, call_type: str) -> str:
    phrase = call_type_phrase(call_type)
    name = str(common_name or "").strip()
    if name and phrase:
        return f"{name}, {phrase}"
    return name or phrase


class SongLibrary:
    def __init__(self, audio_dir: Path) -> None:
        self.audio_dir = audio_dir
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.audio_dir / "manifest.json"
        self._last_played: dict[str, str] = {}

    def load_manifest(self) -> list[SongClip]:
        if not self.manifest_path.is_file():
            return []
        try:
            raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        clips = raw.get("clips", raw) if isinstance(raw, dict) else raw
        result: list[SongClip] = []
        if not isinstance(clips, list):
            return result
        for item in clips:
            if isinstance(item, dict) and item.get("filename"):
                result.append(
                    SongClip(
                        species=str(item.get("species") or ""),
                        scientific_name=str(item.get("scientific_name") or ""),
                        recordist=str(item.get("recordist") or "Unknown recordist"),
                        source=str(item.get("source") or ""),
                        source_id=str(item.get("source_id") or ""),
                        license=str(item.get("license") or ""),
                        url=str(item.get("url") or ""),
                        filename=str(item.get("filename") or ""),
                        call_type=str(item.get("call_type") or ""),
                    )
                )
        return result

    def save_manifest(self, clips: list[SongClip]) -> None:
        payload = {"clips": [clip.to_dict() for clip in clips]}
        self.manifest_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    def clips_for(self, scientific_name: str) -> list[SongClip]:
        return [
            clip
            for clip in self.load_manifest()
            if clip.scientific_name == scientific_name
            and (self.audio_dir / clip.filename).is_file()
        ]

    def pick_clip(self, scientific_name: str, call_type: str = "") -> SongClip | None:
        clips = self.clips_for(scientific_name)
        if not clips:
            return None
        pool = _matching_pool(clips, call_type)
        last = self._last_played.get(scientific_name)
        choices = [clip for clip in pool if clip.filename != last] or pool
        chosen = random.choice(choices)
        self._last_played[scientific_name] = chosen.filename
        return chosen

    def status(self) -> dict[str, Any]:
        clips = self.load_manifest()
        species = sorted({clip.scientific_name for clip in clips})
        from birdnet_go_display.call_type import CALL_TYPES

        counts = {label: 0 for label in CALL_TYPES}
        counts["untyped"] = 0
        for clip in clips:
            label = _normalize_call_type(clip.call_type)
            if label:
                counts[label] += 1
            else:
                counts["untyped"] += 1
        return {
            "clip_count": len(clips),
            "species_count": len(species),
            "species": species,
            "call_type_counts": counts,
        }


def _matching_pool(clips: list[SongClip], call_type: str) -> list[SongClip]:
    wanted = _normalize_call_type(call_type)
    if not wanted:
        return clips
    same = [clip for clip in clips if _normalize_call_type(clip.call_type) == wanted]
    if same:
        return same
    songs = [clip for clip in clips if _normalize_call_type(clip.call_type) == "Song"]
    if songs:
        return songs
    untyped = [clip for clip in clips if not _normalize_call_type(clip.call_type)]
    if untyped:
        return untyped
    return clips


def filter_xenocanto_recordings(recordings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for item in recordings:
        license_raw = str(item.get("lic") or item.get("license") or "")
        if is_allowed_license(license_raw):
            kept.append(item)
    return kept


def filter_commons_files(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for page in pages:
        license_raw = _commons_license(page)
        if is_allowed_license(license_raw):
            kept.append(page)
    return kept


def infer_commons_call_type(title: str, description: str = "") -> str:
    """Infer Song / Call / Alarm / Flight Call from Commons title or description."""
    return _normalize_call_type(f"{title or ''} {description or ''}")


def fetch_xenocanto(
    scientific_name: str,
    api_key: str,
    *,
    client: httpx.Client | None = None,
    vocalization: str = "",
) -> list[dict[str, Any]]:
    if not api_key:
        return []
    genus, _, species = scientific_name.partition(" ")
    query = f"gen:{genus}+sp:{species}+q:A" if species else f"gen:{genus}+q:A"
    vocal = str(vocalization or "").strip()
    if vocal:
        query += f'+type:"{vocal}"'
    owns_client = client is None
    http = client or httpx.Client(timeout=20.0, headers={"User-Agent": USER_AGENT})
    try:
        response = http.get(
            XC_ENDPOINT,
            params={"query": query, "key": api_key, "per_page": 50},
        )
        if response.status_code >= 400:
            return []
        payload = response.json()
        recordings = payload.get("recordings", []) if isinstance(payload, dict) else []
        return filter_xenocanto_recordings(recordings if isinstance(recordings, list) else [])
    except (httpx.HTTPError, ValueError):
        return []
    finally:
        if owns_client:
            http.close()


def fetch_commons(
    scientific_name: str,
    *,
    client: httpx.Client | None = None,
    vocalization: str = "",
) -> list[dict[str, Any]]:
    owns_client = client is None
    http = client or httpx.Client(timeout=20.0, headers={"User-Agent": USER_AGENT})
    extra = str(vocalization or "").strip()
    search = (
        f"{scientific_name} {extra} filetype:audio"
        if extra
        else f"{scientific_name} filetype:audio"
    )
    try:
        response = http.get(
            COMMONS_API,
            params={
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrsearch": search,
                "gsrnamespace": 6,
                "gsrlimit": 12,
                "prop": "imageinfo",
                "iiprop": "url|extmetadata|mime",
            },
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        if response.status_code >= 400:
            return []
        payload = response.json()
        pages = payload.get("query", {}).get("pages", {}) if isinstance(payload, dict) else {}
        values = list(pages.values()) if isinstance(pages, dict) else []
        return filter_commons_files(values)
    except (httpx.HTTPError, ValueError):
        return []
    finally:
        if owns_client:
            http.close()


def refresh_species_songs(
    library: SongLibrary,
    *,
    common_name: str,
    scientific_name: str,
    api_key: str,
    max_seconds: int = 20,
    client: httpx.Client | None = None,
    prefer_call_types: bool = False,
) -> list[SongClip]:
    """Download, license-filter, trim, and normalize clips for one species."""
    if prefer_call_types:
        return _refresh_typed_species_songs(
            library,
            common_name=common_name,
            scientific_name=scientific_name,
            api_key=api_key,
            max_seconds=max_seconds,
            client=client,
        )
    existing = [clip for clip in library.load_manifest() if clip.scientific_name != scientific_name]
    added: list[SongClip] = []
    owns_client = client is None
    http = client or httpx.Client(
        timeout=30.0,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    )
    try:
        candidates = _candidate_downloads(scientific_name, api_key, http)
        for candidate in candidates[:MAX_CLIPS_PER_SPECIES]:
            clip = _store_candidate(
                library,
                http,
                candidate,
                common_name=common_name,
                scientific_name=scientific_name,
                max_seconds=max_seconds,
            )
            if clip is not None:
                added.append(clip)
    finally:
        if owns_client:
            http.close()
    library.save_manifest(existing + added)
    return added


def _refresh_typed_species_songs(
    library: SongLibrary,
    *,
    common_name: str,
    scientific_name: str,
    api_key: str,
    max_seconds: int,
    client: httpx.Client | None,
) -> list[SongClip]:
    manifest = library.load_manifest()
    others = [clip for clip in manifest if clip.scientific_name != scientific_name]
    kept = [
        clip
        for clip in manifest
        if clip.scientific_name == scientific_name and (library.audio_dir / clip.filename).is_file()
    ]
    known_ids = {clip.source_id for clip in kept if clip.source_id}
    added: list[SongClip] = []
    owns_client = client is None
    http = client or httpx.Client(
        timeout=30.0,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    )
    try:
        for query_type, call_type in XC_VOCALIZATIONS:
            if _has_call_type(kept, call_type):
                continue
            candidates = _candidate_downloads(
                scientific_name,
                api_key,
                http,
                vocalization=query_type,
                wanted_type=call_type,
                infer_commons_type=True,
            )
            for candidate in candidates:
                source_id = str(candidate.get("source_id") or "")
                if source_id and source_id in known_ids:
                    continue
                clip = _store_candidate(
                    library,
                    http,
                    candidate,
                    common_name=common_name,
                    scientific_name=scientific_name,
                    max_seconds=max_seconds,
                    reuse_existing=True,
                )
                if clip is None:
                    continue
                kept.append(clip)
                added.append(clip)
                if clip.source_id:
                    known_ids.add(clip.source_id)
                break
        if not kept:
            candidates = _candidate_downloads(
                scientific_name,
                api_key,
                http,
                infer_commons_type=True,
            )
            for candidate in candidates[:MAX_CLIPS_PER_SPECIES]:
                source_id = str(candidate.get("source_id") or "")
                if source_id and source_id in known_ids:
                    continue
                clip = _store_candidate(
                    library,
                    http,
                    candidate,
                    common_name=common_name,
                    scientific_name=scientific_name,
                    max_seconds=max_seconds,
                    reuse_existing=True,
                )
                if clip is None:
                    continue
                kept.append(clip)
                added.append(clip)
                if clip.source_id:
                    known_ids.add(clip.source_id)
    finally:
        if owns_client:
            http.close()
    library.save_manifest(others + kept)
    return added


def _has_call_type(clips: list[SongClip], call_type: str) -> bool:
    wanted = _normalize_call_type(call_type)
    return any(_normalize_call_type(clip.call_type) == wanted for clip in clips)


def normalize_audio(source: Path, dest: Path, max_seconds: int = 20) -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-y",
        "-i",
        str(source),
        "-t",
        str(max_seconds),
        "-af",
        "loudnorm=I=-18:LRA=11:TP=-1.5",
        "-ar",
        "44100",
        "-ac",
        "1",
        str(dest),
    ]
    try:
        completed = subprocess.run(command, check=False, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0 and dest.is_file()


def _candidate_downloads(
    scientific_name: str,
    api_key: str,
    client: httpx.Client,
    *,
    vocalization: str = "",
    wanted_type: str = "",
    infer_commons_type: bool = False,
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    wanted = _normalize_call_type(wanted_type)
    for item in fetch_xenocanto(
        scientific_name, api_key, client=client, vocalization=vocalization
    ):
        raw_type = str(item.get("type") or "")
        labeled = _normalize_call_type(raw_type) or raw_type
        if wanted and _normalize_call_type(labeled) != wanted:
            continue
        file_url = str(item.get("file") or "")
        if file_url.startswith("//"):
            file_url = "https:" + file_url
        candidates.append(
            {
                "url": file_url,
                "recordist": str(item.get("rec") or "Unknown recordist"),
                "source": "xeno-canto.org",
                "source_id": f"XC{item.get('id')}",
                "license": license_label(str(item.get("lic") or "")),
                "license_raw": str(item.get("lic") or ""),
                "call_type": labeled if infer_commons_type or wanted else raw_type,
            }
        )
    if candidates:
        return candidates
    for page in fetch_commons(scientific_name, client=client, vocalization=vocalization):
        info = (page.get("imageinfo") or [{}])[0]
        license_raw = _commons_license(page)
        title = str(page.get("title") or "Commons file")
        labeled = ""
        if infer_commons_type:
            labeled = infer_commons_call_type(title, _commons_description(page))
            if wanted and labeled and labeled != wanted:
                continue
            if wanted and not labeled:
                continue
        candidates.append(
            {
                "url": str(info.get("url") or ""),
                "recordist": _commons_artist(page),
                "source": "commons.wikimedia.org",
                "source_id": title.replace("File:", ""),
                "license": license_label(license_raw),
                "license_raw": license_raw,
                "call_type": labeled,
            }
        )
    return candidates


def _store_candidate(
    library: SongLibrary,
    client: httpx.Client,
    candidate: dict[str, Any],
    *,
    common_name: str,
    scientific_name: str,
    max_seconds: int,
    reuse_existing: bool = False,
) -> SongClip | None:
    url = str(candidate.get("url") or "")
    license_raw = str(candidate.get("license_raw") or candidate.get("license"))
    if not url or not is_allowed_license(license_raw):
        return None
    safe_id = "".join(ch if ch.isalnum() else "-" for ch in str(candidate["source_id"]))[:80]
    filename = f"{scientific_name.replace(' ', '_')}_{safe_id}.mp3"
    dest = library.audio_dir / filename
    if reuse_existing and dest.is_file():
        return SongClip(
            species=common_name,
            scientific_name=scientific_name,
            recordist=str(candidate.get("recordist") or "Unknown recordist"),
            source=str(candidate.get("source") or ""),
            source_id=str(candidate.get("source_id") or ""),
            license=str(candidate.get("license") or ""),
            url=url,
            filename=filename,
            call_type=str(candidate.get("call_type") or ""),
        )
    try:
        response = client.get(url)
        response.raise_for_status()
    except httpx.HTTPError:
        return None
    raw_path = library.audio_dir / f"raw-{quote(scientific_name, safe='')}-{candidate['source_id']}"
    raw_path.write_bytes(response.content)
    ok = normalize_audio(raw_path, dest, max_seconds=max_seconds)
    raw_path.unlink(missing_ok=True)
    if not ok:
        dest.unlink(missing_ok=True)
        return None
    return SongClip(
        species=common_name,
        scientific_name=scientific_name,
        recordist=str(candidate.get("recordist") or "Unknown recordist"),
        source=str(candidate.get("source") or ""),
        source_id=str(candidate.get("source_id") or ""),
        license=str(candidate.get("license") or ""),
        url=url,
        filename=filename,
        call_type=str(candidate.get("call_type") or ""),
    )


def _commons_license(page: dict[str, Any]) -> str:
    info = (page.get("imageinfo") or [{}])[0]
    meta = info.get("extmetadata") or {}
    for key in ("LicenseShortName", "License", "UsageTerms"):
        value = meta.get(key, {})
        if isinstance(value, dict) and value.get("value"):
            return str(value["value"])
    return ""


def _commons_description(page: dict[str, Any]) -> str:
    info = (page.get("imageinfo") or [{}])[0]
    meta = info.get("extmetadata") or {}
    for key in ("ImageDescription", "ObjectName"):
        value = meta.get(key, {})
        if isinstance(value, dict) and value.get("value"):
            return str(value["value"])
    return ""


def _commons_artist(page: dict[str, Any]) -> str:
    info = (page.get("imageinfo") or [{}])[0]
    meta = info.get("extmetadata") or {}
    artist = meta.get("Artist", {})
    if isinstance(artist, dict) and artist.get("value"):
        return _strip_html(str(artist["value"]))
    return "Wikimedia Commons contributor"


def _strip_html(value: str) -> str:
    out = []
    skip = False
    for char in value:
        if char == "<":
            skip = True
            continue
        if char == ">":
            skip = False
            continue
        if not skip:
            out.append(char)
    return "".join(out).strip() or "Wikimedia Commons contributor"
