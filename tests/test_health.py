"""Health endpoint coverage."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_returns_ok_and_dev_version(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "0.2.0-dev"}
    assert response.headers["content-type"].startswith("application/json")
