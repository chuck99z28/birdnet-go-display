"""LRU cache size cap and eviction."""

from __future__ import annotations

import time
from pathlib import Path

from birdnet_go_display.cache import LruCache


def test_cache_evicts_oldest_when_over_cap(tmp_path: Path) -> None:
    cache = LruCache(tmp_path / "cache", max_bytes=25)
    cache.put_bytes("one", b"1234567890", ".bin")
    time.sleep(0.02)
    cache.put_bytes("two", b"abcdefghij", ".bin")
    time.sleep(0.02)
    cache.put_bytes("three", b"ABCDEFGHIJ", ".bin")
    assert cache.usage_bytes() <= 25
    assert cache.get("three", ".bin") is not None
    remaining = [key for key in ("one", "two", "three") if cache.get(key, ".bin") is not None]
    assert "three" in remaining
    assert len(remaining) <= 2


def test_cache_clear_removes_files(tmp_path: Path) -> None:
    cache = LruCache(tmp_path / "cache", max_bytes=1000)
    cache.put_bytes("clip", b"hello", ".bin")
    assert cache.usage_bytes() > 0
    cache.clear()
    assert cache.usage_bytes() == 0
