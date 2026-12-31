"""Display, admin, Ingress, and media routes."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_display_route_renders_live_shell(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    body = response.text
    assert "Sound off" in body
    assert "heard" not in body.lower()
    assert "static/js/display.js?v=" in body
    assert "static/css/app.css?v=" in body
    assert 'id="overlay-clip-status"' in body
    assert 'aria-label="Admin settings"' in body
    assert "⚙" in body
    assert "birdnet-go-display" in body
    assert "Backyard Birds" not in body
    assert "special-section" not in body
    assert "special-grid" not in body
    assert "Special · First-ever / Rare" not in body
    assert "No first-time or rare visitors right now." not in body
    assert "Recent detections" not in body
    assert 'id="live-dot"' in body
    assert 'id="recent-grid"' in body
    admin = client.get("/admin")
    assert "Bird Tile Size" in admin.text
    assert 'id="tile_size"' in admin.text
    assert 'id="max_recent_cards"' in admin.text
    assert 'id="default_source_name"' in admin.text
    assert 'id="call_type_min_confidence"' in admin.text
    assert 'id="call_type_model_url"' in admin.text
    assert 'id="rebuild-call-type"' in admin.text
    assert 'id="match_song_to_call_type"' in admin.text
    assert 'type="password"' not in admin.text
    assert 'id="birdnet_api_value"' in admin.text
    assert 'id="xenocanto_api_value"' in admin.text
    assert 'id="clear-birdnet-api"' in admin.text
    assert 'id="clear-xenocanto-api"' in admin.text
    assert "data-1p-ignore" in admin.text
    assert 'data-lpignore="true"' in admin.text


def test_admin_route_renders_settings(client: TestClient) -> None:
    response = client.get("/admin")
    assert response.status_code == 200
    body = response.text.lower()
    assert "admin" in body
    assert "birdnet-go" in body
    assert "test connection" in body
    assert 'type="password"' not in response.text
    assert "clear saved token" in body
    assert "clear saved key" in body


def test_ingress_injects_base_href(client: TestClient) -> None:
    response = client.get("/", headers={"X-Ingress-Path": "/api/hassio_ingress/example"})
    assert response.status_code == 200
    assert '<base href="/api/hassio_ingress/example/">' in response.text
    admin = client.get("/admin", headers={"X-Ingress-Path": "/api/hassio_ingress/example"})
    assert '<base href="/api/hassio_ingress/example/">' in admin.text


def test_static_assets_are_served(client: TestClient) -> None:
    css = client.get("/static/css/app.css")
    js = client.get("/static/js/display.js")
    assert css.status_code == 200
    assert js.status_code == 200
    assert "text/css" in css.headers["content-type"]
    assert css.headers.get("cache-control") == "no-cache"
    assert js.headers.get("cache-control") == "no-cache"
    busted = client.get("/static/js/display.js?v=0.2.0-dev")
    assert busted.status_code == 200
    html = client.get("/")
    assert html.headers.get("cache-control") == "no-cache"
    stylesheet = css.text
    assert "grid-auto-rows: minmax(0, 1fr)" not in stylesheet
    assert "overflow-y: auto" in stylesheet
    assert "aspect-ratio: 16 / 10" in stylesheet
    assert "object-position: center 25%" in stylesheet
    assert ".card-grid > .empty" in stylesheet
    script = js.text
    assert 'class="stats"' in script
    assert "Conf " in script
    assert "visibleSource" in script
    assert 'text.toLowerCase() === "unknown source"' in script
    assert "escapeHtml(card.source_label)" not in script
    assert "card-clear" in script
    assert "stopPropagation" in script
    assert "special-grid" not in script
    assert "Backyard Birds" not in script
    assert ".card-clear" in stylesheet
    assert "timeAgo" not in script
    assert 'class="ago"' not in script
    assert "min ago" not in script
    assert ".ago" not in stylesheet
    assert 'tag playing">Playing' in script
    assert 'tag now">Now' in script
    assert "tag call-type" in script
    assert "else if (card.is_playing)" in script
    assert "card.call_type" in script
    assert script.index("card.call_type") > script.index("card.is_playing")
    assert 'els.sound.textContent = on ? "Sound on" : "Sound off"' in script
    assert "Sound on ·" not in script
    assert "updateSoundPill" not in script
    assert ".sound-pill.on" in stylesheet
    assert "box-shadow: 0 0 0 3px rgba(56, 189, 248, 0.18)" not in stylesheet


def test_display_api_and_demo_media(client: TestClient) -> None:
    snapshot = client.get("/api/display")
    assert snapshot.status_code == 200
    payload = snapshot.json()
    assert "recent" in payload
    assert payload["title"] == "birdnet-go-display"
    assert len(payload["recent"]) == 20
    names = [card["scientific_name"] for card in payload["recent"]]
    assert len(names) == len(set(names))
    pinned = [card for card in payload["recent"] if card["is_new"] or card["is_rare"]]
    assert pinned
    assert payload["recent"][0]["is_new"] or payload["recent"][0]["is_rare"]
    photo = client.get("/api/photos/Bubo virginianus")
    assert photo.status_code == 200
    clip = client.get("/api/clips/demo-1")
    assert clip.status_code == 404
    assert clip.json() == {"detail": "No clip"}
    spec = client.get("/api/spectrograms/demo-1")
    assert spec.status_code == 200
