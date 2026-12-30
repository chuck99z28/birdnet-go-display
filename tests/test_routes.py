"""Placeholder display and admin routes."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_display_placeholder_route(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    body = response.text.lower()
    assert "birdnet-go-display" in body
    assert "placeholder" in body or "coming soon" in body


def test_admin_placeholder_route(client: TestClient) -> None:
    response = client.get("/admin")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    body = response.text.lower()
    assert "admin" in body
    assert "birdnet-go.local:8080" in body


def test_static_stylesheet_is_served(client: TestClient) -> None:
    response = client.get("/static/css/app.css")
    assert response.status_code == 200
    assert "text/css" in response.headers["content-type"]
