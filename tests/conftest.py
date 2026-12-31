"""Shared fixtures for the display test suite."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from birdnet_go_display.app import create_app
from birdnet_go_display.config import load_config, with_overrides


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point config loading at a temporary data directory with a clean environment."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("CONFIG_PATH", str(data_dir / "config.json"))
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.delenv("BIRDNET_URL", raising=False)
    monkeypatch.delenv("XENOCANTO_API_KEY", raising=False)
    monkeypatch.delenv("CALL_TYPE_ENABLED", raising=False)
    monkeypatch.delenv("CALL_TYPE_MIN_CONFIDENCE", raising=False)
    monkeypatch.delenv("CALL_TYPE_MODEL_URL", raising=False)
    monkeypatch.delenv("MATCH_SONG_TO_CALL_TYPE", raising=False)
    monkeypatch.delenv("DEFAULT_SOURCE_NAME", raising=False)
    monkeypatch.delenv("CACHE_MAX_MB", raising=False)
    return data_dir


@pytest.fixture
def client(isolated_env: Path) -> Iterator[TestClient]:
    config = with_overrides(load_config(), demo_mode=True)
    app = create_app(config)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def live_client(isolated_env: Path) -> Iterator[TestClient]:
    config = with_overrides(
        load_config(),
        demo_mode=False,
        birdnet_url="http://127.0.0.1:9",
    )
    app = create_app(config)
    with TestClient(app) as test_client:
        yield test_client
