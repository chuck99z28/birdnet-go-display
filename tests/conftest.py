"""Shared fixtures for the Step 1 test suite."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from birdnet_go_display.app import create_app
from birdnet_go_display.config import load_config


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point config loading at a temporary data directory with a clean environment."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("CONFIG_PATH", str(data_dir / "config.json"))
    monkeypatch.delenv("BIRDNET_URL", raising=False)
    monkeypatch.delenv("XENOCANTO_API_KEY", raising=False)
    monkeypatch.delenv("CALL_TYPE_ENABLED", raising=False)
    monkeypatch.delenv("CACHE_MAX_MB", raising=False)
    return data_dir


@pytest.fixture
def client(isolated_env: Path) -> Iterator[TestClient]:
    config = load_config()
    app = create_app(config)
    with TestClient(app) as test_client:
        yield test_client
