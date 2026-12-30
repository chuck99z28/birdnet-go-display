"""Species photo lookup with BirdNET-Go, Wikipedia fallback, and SVG placeholder."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from birdnet_go_display.cache import LruCache

# Wikimedia currently 403s User-Agents whose client token is "birdnet-go-display/…".
# The underscore form stays descriptive, includes the project URL, and is accepted.
USER_AGENT = "birdnet_go_display/0.2 (https://github.com/chuck99z28/birdnet-go-display)"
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
            return None
        return path

    def store(self, scientific_name: str, data: bytes) -> Path | None:
        if not is_real_photo(data):
            return None
        return self.cache.put_bytes(f"photo:{scientific_name}", data, ".img")


def fetch_species_photo(
    scientific_name: str,
    *,
    birdnet_url: str = "",
    api_token: str = "",
    client: httpx.Client | None = None,
) -> bytes | None:
    owns_client = client is None
    headers = {"User-Agent": USER_AGENT}
    if api_token:
        headers["Authorization"] = f"Bearer {api_token}"
    http = client or httpx.Client(timeout=15.0, headers=headers, follow_redirects=True)
    try:
        if birdnet_url:
            url = birdnet_url.rstrip("/") + f"/api/v2/media/image/{quote(scientific_name)}"
            photo = _get_image(http, url)
            if photo:
                return photo
        wiki = (
            "https://en.wikipedia.org/api/rest_v1/page/summary/"
            + quote(scientific_name.replace(" ", "_"))
        )
        try:
            response = http.get(
                wiki,
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            )
            if response.status_code < 400:
                payload = response.json()
                photo = _photo_from_wikipedia_summary(http, payload)
                if photo:
                    return photo
        except (httpx.HTTPError, ValueError):
            pass
        commons = "https://commons.wikimedia.org/w/api.php"
        try:
            response = http.get(
                commons,
                params={
                    "action": "query",
                    "format": "json",
                    "generator": "search",
                    "gsrsearch": f"{scientific_name} bird",
                    "gsrnamespace": 6,
                    "gsrlimit": 8,
                    "prop": "imageinfo",
                    "iiprop": "url|mime",
                },
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            )
            if response.status_code < 400:
                pages = response.json().get("query", {}).get("pages", {})
                for url in _commons_image_urls(pages):
                    photo = _get_image(http, url)
                    if photo:
                        return photo
        except (httpx.HTTPError, ValueError, AttributeError):
            return None
        return None
    finally:
        if owns_client:
            http.close()


def _photo_from_wikipedia_summary(client: httpx.Client, payload: Any) -> bytes | None:
    if not isinstance(payload, dict):
        return None
    seen: set[str] = set()
    for key in ("originalimage", "thumbnail"):
        source = str((payload.get(key) or {}).get("source") or "")
        if not source or source in seen:
            continue
        seen.add(source)
        photo = _get_image(client, source)
        if photo:
            return photo
    return None


def _commons_image_urls(pages: Any) -> list[str]:
    if not isinstance(pages, dict):
        return []
    ranked: list[tuple[int, str]] = []
    for page in pages.values():
        if not isinstance(page, dict):
            continue
        title = str(page.get("title") or "").lower()
        if any(marker in title for marker in _SKIP_TITLE_MARKERS):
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
        preferred = mime in _PREFERRED_MIMES or url.lower().endswith(
            (".jpg", ".jpeg", ".png", ".webp")
        )
        ranked.append((0 if preferred else 1, url))
    ranked.sort(key=lambda item: item[0])
    return [url for _, url in ranked]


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
