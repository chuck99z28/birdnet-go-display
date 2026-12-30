"""Species photo lookup with BirdNET-Go, Wikipedia fallback, and SVG placeholder."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

import httpx

from birdnet_go_display.cache import LruCache

USER_AGENT = "birdnet-go-display/0.2 (species photos)"
PLACEHOLDER_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200" role="img">
  <rect width="320" height="200" fill="#1e293b"/>
  <ellipse cx="168" cy="108" rx="62" ry="38" fill="#334155"/>
  <circle cx="214" cy="86" r="22" fill="#475569"/>
  <circle cx="222" cy="82" r="4" fill="#e2e8f0"/>
  <path d="M236 88 L268 80 L236 98 Z" fill="#f59e0b"/>
  <path d="M120 118 Q90 150 70 132" stroke="#64748b" stroke-width="8" fill="none"/>
</svg>
"""


class PhotoStore:
    def __init__(self, cache: LruCache) -> None:
        self.cache = cache

    def placeholder_bytes(self) -> bytes:
        return PLACEHOLDER_SVG.encode("utf-8")

    def get_cached(self, scientific_name: str) -> Path | None:
        return self.cache.get(f"photo:{scientific_name}", ".img")

    def store(self, scientific_name: str, data: bytes) -> Path:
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
                thumb = (
                    (payload.get("originalimage") or {}).get("source")
                    or (payload.get("thumbnail") or {}).get("source")
                )
                if thumb:
                    photo = _get_image(http, thumb)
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
                    "gsrlimit": 5,
                    "prop": "imageinfo",
                    "iiprop": "url|mime",
                },
            )
            if response.status_code < 400:
                pages = response.json().get("query", {}).get("pages", {})
                for page in pages.values():
                    info = (page.get("imageinfo") or [{}])[0]
                    mime = str(info.get("mime") or "")
                    url = str(info.get("url") or "")
                    if url and mime.startswith("image/"):
                        photo = _get_image(http, url)
                        if photo:
                            return photo
        except (httpx.HTTPError, ValueError, AttributeError):
            return None
        return None
    finally:
        if owns_client:
            http.close()


def _get_image(client: httpx.Client, url: str) -> bytes | None:
    try:
        response = client.get(url)
    except httpx.HTTPError:
        return None
    content_type = response.headers.get("content-type", "")
    if response.status_code >= 400 or not response.content:
        return None
    if content_type.startswith("image/") or response.content[:3] in {b"\xff\xd8\xff", b"\x89PN"}:
        return response.content
    if response.content.lstrip().startswith(b"<svg"):
        return response.content
    return None
