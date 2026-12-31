"""Health endpoint coverage."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_returns_ok_and_release_version(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "1.0.0"}
    assert response.headers["content-type"].startswith("application/json")
