"""Species photo fallbacks, Wikimedia headers, licenses, and attribution."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from birdnet_go_display.app import create_app
from birdnet_go_display.cache import LruCache
from birdnet_go_display.config import load_config, with_overrides
from birdnet_go_display.engine import DisplayEngine
from birdnet_go_display.photos import (
    USER_AGENT,
    PhotoCredit,
    PhotoStore,
    SpeciesPhoto,
    fetch_species_photo,
    is_placeholder_image,
)
from birdnet_go_display.songs import USER_AGENT as SONG_USER_AGENT
from birdnet_go_display.songs import fetch_commons

JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 32
THUMB_BYTES = b"\xff\xd8\xff\xe1" + b"\x11" * 32
PROJECT_URL = "https://github.com/chuck99z28/birdnet-go-display"


def _assert_wikimedia_ua(request: httpx.Request) -> None:
    agent = request.headers.get("user-agent", "")
    assert agent == USER_AGENT
    assert PROJECT_URL in agent
    assert "species photos" not in agent
    assert agent.startswith("birdnet_go_display/")


def _commons_page(
    title: str,
    url: str,
    *,
    license_name: str = "CC BY-SA 4.0",
    artist: str = "A. Photographer",
    mime: str = "image/jpeg",
) -> dict:
    return {
        "title": title,
        "imageinfo": [
            {
                "url": url,
                "mime": mime,
                "extmetadata": {
                    "LicenseShortName": {"value": license_name},
                    "Artist": {"value": artist},
                },
            }
        ],
    }


def test_user_agent_is_wikimedia_compliant() -> None:
    expected = f"birdnet_go_display/1.0.0 ({PROJECT_URL})"
    assert expected == USER_AGENT
    assert expected == SONG_USER_AGENT
    assert "species photos" not in USER_AGENT
    assert "reference-song fetcher" not in SONG_USER_AGENT


def test_wikipedia_falls_back_from_originalimage_to_thumbnail() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        host = request.url.host
        path = request.url.path
        if host == "en.wikipedia.org" and "/api/rest_v1/page/summary/" in path:
            _assert_wikimedia_ua(request)
            return httpx.Response(
                200,
                json={
                    "originalimage": {"source": "https://upload.wikimedia.org/original.jpg"},
                    "thumbnail": {"source": "https://upload.wikimedia.org/thumb.jpg"},
                },
            )
        if host == "commons.wikimedia.org":
            _assert_wikimedia_ua(request)
            titles = request.url.params.get("titles", "")
            if titles.endswith("original.jpg"):
                return httpx.Response(
                    200,
                    json={
                        "query": {
                            "pages": {
                                "1": _commons_page(
                                    "File:original.jpg",
                                    "https://upload.wikimedia.org/original.jpg",
                                )
                            }
                        }
                    },
                )
            if titles.endswith("thumb.jpg"):
                return httpx.Response(
                    200,
                    json={
                        "query": {
                            "pages": {
                                "2": _commons_page(
                                    "File:thumb.jpg",
                                    "https://upload.wikimedia.org/thumb.jpg",
                                    artist="T. Thumb",
                                )
                            }
                        }
                    },
                )
        if str(request.url) == "https://upload.wikimedia.org/original.jpg":
            _assert_wikimedia_ua(request)
            return httpx.Response(403, text="blocked")
        if str(request.url) == "https://upload.wikimedia.org/thumb.jpg":
            _assert_wikimedia_ua(request)
            return httpx.Response(200, content=THUMB_BYTES, headers={"content-type": "image/jpeg"})
        return httpx.Response(500, text=f"unexpected {request.url}")

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    try:
        photo = fetch_species_photo(
            "Hesperiphona vespertina",
            birdnet_url="http://birdnet-go.local:8080",
            client=client,
        )
    finally:
        client.close()
    assert isinstance(photo, SpeciesPhoto)
    assert photo.data == THUMB_BYTES
    assert photo.credit.author == "T. Thumb"
    assert "CC BY-SA" in photo.credit.license
    assert "T. Thumb" in photo.credit.attribution_line()
    wiki_calls = [req for req in seen if req.url.host == "en.wikipedia.org"]
    assert wiki_calls
    _assert_wikimedia_ua(wiki_calls[0])


def test_commons_search_uses_file_namespace_and_compliant_ua() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "en.wikipedia.org":
            _assert_wikimedia_ua(request)
            return httpx.Response(404)
        if request.url.host == "commons.wikimedia.org":
            _assert_wikimedia_ua(request)
            seen["gsrnamespace"] = request.url.params.get("gsrnamespace", "")
            seen["generator"] = request.url.params.get("generator", "")
            seen["iiprop"] = request.url.params.get("iiprop", "")
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "1": _commons_page(
                                "File:Acanthis flammea map.svg",
                                "https://upload.wikimedia.org/map.svg",
                                mime="image/svg+xml",
                            ),
                            "2": _commons_page(
                                "File:Acanthis flammea.jpg",
                                "https://upload.wikimedia.org/redpoll.jpg",
                            ),
                        }
                    }
                },
            )
        if str(request.url) == "https://upload.wikimedia.org/redpoll.jpg":
            _assert_wikimedia_ua(request)
            return httpx.Response(200, content=JPEG_BYTES, headers={"content-type": "image/jpeg"})
        if str(request.url).endswith(".svg"):
            return httpx.Response(
                200,
                content=b"<svg></svg>",
                headers={"content-type": "image/svg+xml"},
            )
        return httpx.Response(500, text=f"unexpected {request.url}")

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    try:
        photo = fetch_species_photo(
            "Acanthis flammea",
            birdnet_url="http://birdnet-go.local:8080",
            client=client,
        )
    finally:
        client.close()
    assert isinstance(photo, SpeciesPhoto)
    assert photo.data == JPEG_BYTES
    assert photo.credit.author == "A. Photographer"
    assert seen["gsrnamespace"] == "6"
    assert seen["generator"] == "search"
    assert "extmetadata" in seen["iiprop"]


def test_commons_nd_photos_are_rejected() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "en.wikipedia.org":
            return httpx.Response(404)
        if request.url.host == "commons.wikimedia.org":
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "1": _commons_page(
                                "File:nd-bird.jpg",
                                "https://upload.wikimedia.org/nd-bird.jpg",
                                license_name="CC BY-ND 4.0",
                            )
                        }
                    }
                },
            )
        if request.url.host == "birdnet-go.local":
            return httpx.Response(404)
        return httpx.Response(500, text=f"unexpected {request.url}")

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    try:
        photo = fetch_species_photo(
            "Acanthis flammea",
            birdnet_url="http://birdnet-go.local:8080",
            client=client,
        )
    finally:
        client.close()
    assert photo is None


def test_birdnet_photo_is_used_when_wikimedia_has_no_licensed_image() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "en.wikipedia.org":
            return httpx.Response(404)
        if request.url.host == "commons.wikimedia.org":
            return httpx.Response(200, json={"query": {"pages": {}}})
        if request.url.host == "birdnet-go.local" and "/api/v2/media/image/" in request.url.path:
            return httpx.Response(200, content=JPEG_BYTES, headers={"content-type": "image/jpeg"})
        return httpx.Response(500, text=f"unexpected {request.url}")

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    try:
        photo = fetch_species_photo(
            "Acanthis flammea",
            birdnet_url="http://birdnet-go.local:8080",
            client=client,
        )
    finally:
        client.close()
    assert isinstance(photo, SpeciesPhoto)
    assert photo.data == JPEG_BYTES
    assert photo.credit.source == "BirdNET-Go"
    assert photo.credit.attribution_line() == "Photo: BirdNET-Go species image"


def test_song_commons_request_uses_compliant_ua_and_file_namespace() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["user_agent"] = request.headers.get("user-agent", "")
        seen["gsrnamespace"] = request.url.params.get("gsrnamespace", "")
        return httpx.Response(200, json={"query": {"pages": {}}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        pages = fetch_commons("Hesperiphona vespertina", client=client)
    finally:
        client.close()
    assert pages == []
    assert seen["user_agent"] == SONG_USER_AGENT
    assert PROJECT_URL in seen["user_agent"]
    assert seen["gsrnamespace"] == "6"


def test_placeholder_svg_is_never_cached(tmp_path: Path) -> None:
    store = PhotoStore(LruCache(tmp_path / "photos", 1024 * 1024))
    placeholder = store.placeholder_bytes()
    assert is_placeholder_image(placeholder)
    assert store.store("Hesperiphona vespertina", placeholder) is None
    assert store.get_cached("Hesperiphona vespertina") is None
    leftover = store.cache.path_for("photo:Hesperiphona vespertina", ".img")
    leftover.write_bytes(placeholder)
    assert store.get_cached("Hesperiphona vespertina") is None
    assert not leftover.is_file()
    stored = store.store(
        "Hesperiphona vespertina",
        JPEG_BYTES,
        PhotoCredit(author="A. Photographer", license="CC BY 4.0", source="Wikimedia Commons"),
    )
    assert stored is not None
    assert store.get_cached("Hesperiphona vespertina") is not None
    credit = store.get_credit("Hesperiphona vespertina")
    assert credit is not None
    assert "A. Photographer" in credit.attribution_line()
    assert "CC BY 4.0" in credit.attribution_line()


def test_transient_photo_failure_does_not_stick_placeholder(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = with_overrides(
        load_config(),
        demo_mode=False,
        data_dir=isolated_env,
        birdnet_url="http://birdnet-go.local:8080",
    )
    engine = DisplayEngine(config)
    calls = {"count": 0}

    def fake_fetch(scientific_name: str, **_kwargs) -> bytes | None:
        calls["count"] += 1
        if calls["count"] == 1:
            return None
        return JPEG_BYTES

    monkeypatch.setattr("birdnet_go_display.engine.fetch_species_photo", fake_fetch)
    first, first_type = engine.photo_bytes("Acanthis flammea")
    assert first_type == "image/svg+xml"
    assert is_placeholder_image(first)
    assert engine.photos.get_cached("Acanthis flammea") is None
    second, second_type = engine.photo_bytes("Acanthis flammea")
    assert second == JPEG_BYTES
    assert second_type == "image/jpeg"
    cached = engine.photos.get_cached("Acanthis flammea")
    assert cached is not None
    assert cached.read_bytes() == JPEG_BYTES


def test_live_photo_route_serves_placeholder_without_caching(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = with_overrides(
        load_config(),
        demo_mode=False,
        data_dir=isolated_env,
        birdnet_url="http://birdnet-go.local:8080",
    )
    monkeypatch.setattr(
        "birdnet_go_display.engine.fetch_species_photo",
        lambda *_args, **_kwargs: None,
    )
    app = create_app(config)
    with TestClient(app) as live_client:
        response = live_client.get("/api/photos/Hesperiphona vespertina")
        assert response.status_code == 200
        assert "image/svg+xml" in response.headers["content-type"]
        photos_dir = isolated_env / "photos"
        cached = list(photos_dir.glob("*")) if photos_dir.is_dir() else []
        assert cached == []
        meta = live_client.get("/api/photo-meta/Hesperiphona vespertina")
        assert meta.status_code == 200
        assert meta.json()["attribution"] == ""


def test_photo_meta_route_returns_cached_attribution(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = with_overrides(
        load_config(),
        demo_mode=False,
        data_dir=isolated_env,
        birdnet_url="http://birdnet-go.local:8080",
    )

    def fake_fetch(scientific_name: str, **_kwargs) -> SpeciesPhoto:
        return SpeciesPhoto(
            data=JPEG_BYTES,
            credit=PhotoCredit(
                author="A. Photographer",
                license="CC BY-SA 4.0",
                source="Wikimedia Commons",
                title="Redpoll.jpg",
            ),
        )

    monkeypatch.setattr("birdnet_go_display.engine.fetch_species_photo", fake_fetch)
    app = create_app(config)
    with TestClient(app) as live_client:
        photo = live_client.get("/api/photos/Acanthis flammea")
        assert photo.status_code == 200
        meta = live_client.get("/api/photo-meta/Acanthis flammea")
        payload = meta.json()
        assert payload["author"] == "A. Photographer"
        assert payload["license"] == "CC BY-SA 4.0"
        assert "A. Photographer" in payload["attribution"]
        assert "CC BY-SA 4.0" in payload["attribution"]
