"""Size-capped LRU file cache for proxied clips, spectrograms, and photos."""

from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path


class LruCache:
    """Disk LRU cache that evicts oldest files when the size cap is exceeded."""

    def __init__(self, root: Path, max_bytes: int) -> None:
        self.root = root
        self.max_bytes = max(0, int(max_bytes))
        self.root.mkdir(parents=True, exist_ok=True)

    def set_max_bytes(self, max_bytes: int) -> None:
        self.max_bytes = max(0, int(max_bytes))
        self.evict()

    def path_for(self, key: str, suffix: str = "") -> Path:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        safe_suffix = suffix if suffix.startswith(".") or suffix == "" else f".{suffix}"
        return self.root / f"{digest}{safe_suffix}"

    def get(self, key: str, suffix: str = "") -> Path | None:
        path = self.path_for(key, suffix)
        if not path.is_file():
            return None
        now = time.time()
        os.utime(path, (now, now))
        return path

    def put_bytes(self, key: str, data: bytes, suffix: str = "") -> Path:
        path = self.path_for(key, suffix)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
        self.evict()
        return path

    def usage_bytes(self) -> int:
        total = 0
        for path in self._files():
            total += path.stat().st_size
        return total

    def clear(self) -> None:
        for path in self._files():
            path.unlink(missing_ok=True)

    def evict(self) -> None:
        files = self._files()
        total = sum(path.stat().st_size for path in files)
        if total <= self.max_bytes:
            return
        files.sort(key=lambda item: item.stat().st_atime)
        for path in files:
            if total <= self.max_bytes:
                break
            size = path.stat().st_size
            path.unlink(missing_ok=True)
            total -= size

    def _files(self) -> list[Path]:
        if not self.root.is_dir():
            return []
        return [
            path
            for path in self.root.iterdir()
            if path.is_file() and not path.name.endswith(".tmp")
        ]
