"""Species photo lookup with license checks and per-photo attribution."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlparse

import httpx

from birdnet_go_display.cache import LruCache
from birdnet_go_display.licenses import is_allowed_license, license_label

# Wikimedia currently 403s User-Agents whose client token is "birdnet-go-display/…".
# The underscore form stays descriptive, includes the project URL, and is accepted.
USER_AGENT = "birdnet_go_display/1.0.0 (https://github.com/chuck99z28/birdnet-go-display)"
PLACEHOLDER_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200" role="img">
  <rect width="320" height="200" fill="#1e293b"/>
  <ellipse cx="168" cy="108" rx="62" ry="38" fill="#334155"/>
  <circle cx="214" cy="86" r="22" fill="#475569"/>
  <circle cx="222" cy="82" r="4" fill="#e2e8f0"/>
  <path d="M236 88 L268 80 L236 98 Z" fill="#f59e0b"/>
  <path d="M120 118 Q90 150 70 132" stroke="#64748b" stroke-width="8" fill="none"/>
</svg>
"""
_PLACEHOLDER_BYTES = PLACEHOLDER_SVG.encode("utf-8")
_PREFERRED_MIMES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
_SKIP_TITLE_MARKERS = (
    "icon",
    "logo",
    "map",
    "range",
    "distribution",
    "locator",
    "silhouette",
)
_COMMONS_API = "https://commons.wikimedia.org/w/api.php"
_THUMB_PREFIX = re.compile(r"^\d+px-", re.IGNORECASE)


@dataclass(slots=True)
class PhotoCredit:
    """Author, license, and source for one species photo."""

    author: str = ""
    license: str = ""
    source: str = ""
    source_url: str = ""
    title: str = ""

    def attribution_line(self) -> str:
        if self.source == "BirdNET-Go" and not self.author and not self.license:
            return "Photo: BirdNET-Go species image"
        if self.source == "placeholder":
            return ""
        author = self.author or "Unknown author"
        license_text = self.license or "Unknown license"
        source = self.source or "Wikimedia"
        title = f"{self.title}, " if self.title else ""
        return f"Photo: {title}{author}, {license_text} ({source})"

    def to_dict(self) -> dict[str, str]:
        payload = asdict(self)
        payload["attribution"] = self.attribution_line()
        return payload

    @classmethod
    def from_dict(cls, raw: Any) -> PhotoCredit:
        if not isinstance(raw, dict):
            return cls()
        return cls(
            author=str(raw.get("author") or ""),
            license=str(raw.get("license") or ""),
            source=str(raw.get("source") or ""),
            source_url=str(raw.get("source_url") or ""),
            title=str(raw.get("title") or ""),
        )


@dataclass(slots=True)
class SpeciesPhoto:
    data: bytes
    credit: PhotoCredit


def is_placeholder_image(data: bytes) -> bool:
    """Return True when *data* is the built-in silhouette or any SVG stand-in."""
    stripped = data.lstrip()
    return stripped == _PLACEHOLDER_BYTES.lstrip() or stripped.startswith(b"<svg")


def is_real_photo(data: bytes | None) -> bool:
    if not data or is_placeholder_image(data):
        return False
    return data.startswith((b"\xff\xd8", b"\x89PNG", b"RIFF", b"GIF8"))


class PhotoStore:
    def __init__(self, cache: LruCache) -> None:
        self.cache = cache

    def placeholder_bytes(self) -> bytes:
        return _PLACEHOLDER_BYTES

    def get_cached(self, scientific_name: str) -> Path | None:
        path = self.cache.get(f"photo:{scientific_name}", ".img")
        if path is None:
            return None
        data = path.read_bytes()
        if not is_real_photo(data):
            path.unlink(missing_ok=True)
            self._meta_path(scientific_name).unlink(missing_ok=True)
            return None
        return path

    def get_credit(self, scientific_name: str) -> PhotoCredit | None:
        path = self.cache.get(f"photo-meta:{scientific_name}", ".json")
        if path is None:
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        credit = PhotoCredit.from_dict(raw)
        return credit if credit.attribution_line() or credit.source else None

    def store(
        self,
        scientific_name: str,
        data: bytes,
        credit: PhotoCredit | None = None,
    ) -> Path | None:
        if not is_real_photo(data):
            return None
        path = self.cache.put_bytes(f"photo:{scientific_name}", data, ".img")
        if credit is not None:
            payload = json.dumps(credit.to_dict(), indent=2) + "\n"
            self.cache.put_bytes(
                f"photo-meta:{scientific_name}",
                payload.encode("utf-8"),
                ".json",
            )
        return path

    def _meta_path(self, scientific_name: str) -> Path:
        return self.cache.path_for(f"photo-meta:{scientific_name}", ".json")


def fetch_species_photo(
    scientific_name: str,
    *,
    birdnet_url: str = "",
    api_token: str = "",
    client: httpx.Client | None = None,
) -> SpeciesPhoto | None:
    owns_client = client is None
    headers = {"User-Agent": USER_AGENT}
    if api_token:
        headers["Authorization"] = f"Bearer {api_token}"
    http = client or httpx.Client(timeout=15.0, headers=headers, follow_redirects=True)
    try:
        wiki_photo = _photo_from_wikipedia(http, scientific_name)
        if wiki_photo:
            return wiki_photo
        commons_photo = _photo_from_commons(http, scientific_name)
        if commons_photo:
            return commons_photo
        if birdnet_url:
            url = birdnet_url.rstrip("/") + f"/api/v2/media/image/{quote(scientific_name)}"
            photo = _get_image(http, url)
            if photo:
                return SpeciesPhoto(
                    data=photo,
                    credit=PhotoCredit(
                        source="BirdNET-Go",
                        source_url=url,
                        title=scientific_name,
                    ),
                )
        return None
    finally:
        if owns_client:
            http.close()


def _photo_from_wikipedia(client: httpx.Client, scientific_name: str) -> SpeciesPhoto | None:
    wiki = (
        "https://en.wikipedia.org/api/rest_v1/page/summary/"
        + quote(scientific_name.replace(" ", "_"))
    )
    try:
        response = client.get(
            wiki,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        if response.status_code >= 400:
            return None
        payload = response.json()
    except (httpx.HTTPError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    seen: set[str] = set()
    for key in ("originalimage", "thumbnail"):
        source = str((payload.get(key) or {}).get("source") or "")
        if not source or source in seen:
            continue
        seen.add(source)
        filename = _filename_from_upload_url(source)
        credit = _commons_credit_for_file(client, filename) if filename else None
        if credit is None:
            continue
        photo = _get_image(client, source)
        if photo:
            return SpeciesPhoto(data=photo, credit=credit)
    return None


def _photo_from_commons(client: httpx.Client, scientific_name: str) -> SpeciesPhoto | None:
    try:
        response = client.get(
            _COMMONS_API,
            params={
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrsearch": f"{scientific_name} bird",
                "gsrnamespace": 6,
                "gsrlimit": 8,
                "prop": "imageinfo",
                "iiprop": "url|mime|extmetadata",
            },
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        if response.status_code >= 400:
            return None
        pages = response.json().get("query", {}).get("pages", {})
    except (httpx.HTTPError, ValueError, AttributeError):
        return None
    for url, credit in _commons_photo_candidates(pages):
        photo = _get_image(client, url)
        if photo:
            return SpeciesPhoto(data=photo, credit=credit)
    return None


def _commons_photo_candidates(pages: Any) -> list[tuple[str, PhotoCredit]]:
    if not isinstance(pages, dict):
        return []
    ranked: list[tuple[int, str, PhotoCredit]] = []
    for page in pages.values():
        if not isinstance(page, dict):
            continue
        title = str(page.get("title") or "")
        lowered = title.lower()
        if any(marker in lowered for marker in _SKIP_TITLE_MARKERS):
            continue
        info = (page.get("imageinfo") or [{}])[0]
        if not isinstance(info, dict):
            continue
        mime = str(info.get("mime") or "").lower()
        url = str(info.get("url") or "")
        if not url or not mime.startswith("image/"):
            continue
        if "svg" in mime or url.lower().endswith(".svg"):
            continue
        license_raw = _commons_license(info)
        if not is_allowed_license(license_raw):
            continue
        preferred = mime in _PREFERRED_MIMES or url.lower().endswith(
            (".jpg", ".jpeg", ".png", ".webp")
        )
        credit = PhotoCredit(
            author=_commons_artist(info),
            license=license_label(license_raw),
            source="Wikimedia Commons",
            source_url=_commons_file_page(title),
            title=title.replace("File:", ""),
        )
        ranked.append((0 if preferred else 1, url, credit))
    ranked.sort(key=lambda item: item[0])
    return [(url, credit) for _, url, credit in ranked]


def _commons_credit_for_file(client: httpx.Client, filename: str) -> PhotoCredit | None:
    title = filename if filename.lower().startswith("file:") else f"File:{filename}"
    try:
        response = client.get(
            _COMMONS_API,
            params={
                "action": "query",
                "format": "json",
                "titles": title,
                "prop": "imageinfo",
                "iiprop": "url|mime|extmetadata",
            },
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        if response.status_code >= 400:
            return None
        pages = response.json().get("query", {}).get("pages", {})
    except (httpx.HTTPError, ValueError, AttributeError):
        return None
    if not isinstance(pages, dict):
        return None
    for page in pages.values():
        if not isinstance(page, dict) or page.get("missing") is not None:
            continue
        info = (page.get("imageinfo") or [{}])[0]
        if not isinstance(info, dict):
            continue
        license_raw = _commons_license(info)
        if not is_allowed_license(license_raw):
            return None
        page_title = str(page.get("title") or title)
        return PhotoCredit(
            author=_commons_artist(info),
            license=license_label(license_raw),
            source="Wikimedia Commons",
            source_url=_commons_file_page(page_title),
            title=page_title.replace("File:", ""),
        )
    return None


def _filename_from_upload_url(url: str) -> str:
    path = unquote(urlparse(url).path)
    name = path.rsplit("/", 1)[-1]
    if _THUMB_PREFIX.match(name):
        name = _THUMB_PREFIX.sub("", name)
    return name


def _commons_license(info: dict[str, Any]) -> str:
    meta = info.get("extmetadata") or {}
    for key in ("LicenseShortName", "License", "UsageTerms"):
        value = meta.get(key, {})
        if isinstance(value, dict) and value.get("value"):
            return str(value["value"])
    return ""


def _commons_artist(info: dict[str, Any]) -> str:
    meta = info.get("extmetadata") or {}
    artist = meta.get("Artist", {})
    if isinstance(artist, dict) and artist.get("value"):
        return _strip_html(str(artist["value"]))
    return "Wikimedia Commons contributor"


def _commons_file_page(title: str) -> str:
    safe = title if title.lower().startswith("file:") else f"File:{title}"
    return "https://commons.wikimedia.org/wiki/" + quote(safe.replace(" ", "_"))


def _strip_html(value: str) -> str:
    out: list[str] = []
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


def _get_image(client: httpx.Client, url: str) -> bytes | None:
    try:
        response = client.get(url, headers={"User-Agent": USER_AGENT})
    except httpx.HTTPError:
        return None
    content_type = response.headers.get("content-type", "").lower()
    if response.status_code >= 400 or not response.content:
        return None
    if is_placeholder_image(response.content):
        return None
    if content_type.startswith("image/") and "svg" not in content_type:
        return response.content if is_real_photo(response.content) else None
    if is_real_photo(response.content):
        return response.content
    return None
