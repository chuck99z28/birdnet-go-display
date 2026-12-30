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
USER_AGENT = "birdnet_go_display/0.2 (https://github.com/chuck99z28/birdnet-go-display)"
XC_ENDPOINT = "https://xeno-canto.org/api/3/recordings"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"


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

    def pick_clip(self, scientific_name: str) -> SongClip | None:
        clips = self.clips_for(scientific_name)
        if not clips:
            return None
        last = self._last_played.get(scientific_name)
        choices = [clip for clip in clips if clip.filename != last] or clips
        chosen = random.choice(choices)
        self._last_played[scientific_name] = chosen.filename
        return chosen

    def status(self) -> dict[str, Any]:
        clips = self.load_manifest()
        species = sorted({clip.scientific_name for clip in clips})
        return {
            "clip_count": len(clips),
            "species_count": len(species),
            "species": species,
        }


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
) -> list[dict[str, Any]]:
    owns_client = client is None
    http = client or httpx.Client(timeout=20.0, headers={"User-Agent": USER_AGENT})
    try:
        response = http.get(
            COMMONS_API,
            params={
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrsearch": f"{scientific_name} filetype:audio",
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
) -> list[SongClip]:
    """Download, license-filter, trim, and normalize clips for one species."""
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
        for candidate in candidates[:4]:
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
    scientific_name: str, api_key: str, client: httpx.Client
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for item in fetch_xenocanto(scientific_name, api_key, client=client):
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
                "call_type": str(item.get("type") or ""),
            }
        )
    if candidates:
        return candidates
    for page in fetch_commons(scientific_name, client=client):
        info = (page.get("imageinfo") or [{}])[0]
        license_raw = _commons_license(page)
        title = str(page.get("title") or "Commons file")
        candidates.append(
            {
                "url": str(info.get("url") or ""),
                "recordist": _commons_artist(page),
                "source": "commons.wikimedia.org",
                "source_id": title.replace("File:", ""),
                "license": license_label(license_raw),
                "license_raw": license_raw,
                "call_type": "",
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
) -> SongClip | None:
    url = str(candidate.get("url") or "")
    license_raw = str(candidate.get("license_raw") or candidate.get("license"))
    if not url or not is_allowed_license(license_raw):
        return None
    try:
        response = client.get(url)
        response.raise_for_status()
    except httpx.HTTPError:
        return None
    raw_path = library.audio_dir / f"raw-{quote(scientific_name, safe='')}-{candidate['source_id']}"
    raw_path.write_bytes(response.content)
    safe_id = "".join(ch if ch.isalnum() else "-" for ch in str(candidate["source_id"]))[:80]
    filename = f"{scientific_name.replace(' ', '_')}_{safe_id}.mp3"
    dest = library.audio_dir / filename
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
