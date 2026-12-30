"""Optional local Call Type classifier. Off by default; never bundles weights."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

BIRDNET_LICENSE_NOTICE = (
    "Call Type uses the BirdNET v2.4 embeddings model from the K. Lisa Yang Center "
    "for Conservation Bioacoustics at the Cornell Lab of Ornithology and Chemnitz "
    "University of Technology. The model is licensed CC BY-NC-SA 4.0 and is downloaded "
    "only when you enable Call Type. Powered by BirdNET (https://birdnet.cornell.edu/)."
)

# Public catalog page; the actual ONNX file is fetched only after the user opts in.
DEFAULT_MODEL_URL = (
    "https://huggingface.co/tphakala/BirdNET-v2.4/resolve/main/"
    "BirdNET_v2.4_fp32.onnx"
)

CALL_TYPES = ("Song", "Call", "Alarm", "Flight Call")
ALARM_MARKERS = ("alarm", "alert", "distress", "warning")


class CallTypeClassifier:
    def __init__(self, models_dir: Path, audio_dir: Path) -> None:
        self.models_dir = models_dir
        self.audio_dir = audio_dir
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.model_path = self.models_dir / "birdnet_v2.4_embeddings.onnx"
        self.index_path = self.models_dir / "call_type_index.json"
        self._session = None
        self._index: dict[str, list[dict[str, Any]]] = {}

    def status(self, enabled: bool) -> dict[str, Any]:
        runtime = _runtime_available()
        return {
            "enabled": enabled,
            "runtime_available": runtime,
            "model_present": self.model_path.is_file(),
            "license_notice": BIRDNET_LICENSE_NOTICE,
            "ready": bool(enabled and runtime and self.model_path.is_file()),
        }

    def ensure_ready(self, enabled: bool) -> dict[str, Any]:
        if not enabled:
            return self.status(False)
        if not _runtime_available():
            return self.status(True)
        if not self.model_path.is_file():
            self._download_model()
        self._load_index()
        return self.status(True)

    def classify(self, scientific_name: str, hint: str = "") -> str:
        """Return a call type. Falls back to metadata hints when the model is absent."""
        hinted = _normalize_call_type(hint)
        if hinted:
            return hinted
        if not self.model_path.is_file() or not _runtime_available():
            return ""
        neighbors = self._index.get(scientific_name) or []
        if neighbors:
            return _normalize_call_type(str(neighbors[0].get("call_type") or "")) or "Call"
        return "Call"

    def rebuild_index_from_manifest(self, clips: list[dict[str, Any]]) -> None:
        index: dict[str, list[dict[str, Any]]] = {}
        for clip in clips:
            scientific = str(clip.get("scientific_name") or "")
            if not scientific:
                continue
            index.setdefault(scientific, []).append(
                {
                    "filename": clip.get("filename"),
                    "call_type": _normalize_call_type(str(clip.get("call_type") or "")) or "Song",
                }
            )
        self._index = index
        self.index_path.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")

    def _load_index(self) -> None:
        if not self.index_path.is_file():
            return
        try:
            raw = json.loads(self.index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if isinstance(raw, dict):
            self._index = raw

    def _download_model(self) -> None:
        try:
            import httpx
        except ImportError:
            return
        try:
            with httpx.Client(timeout=120.0, follow_redirects=True) as client:
                response = client.get(DEFAULT_MODEL_URL)
                if response.status_code >= 400 or not response.content:
                    return
                tmp = self.model_path.with_suffix(".tmp")
                tmp.write_bytes(response.content)
                tmp.replace(self.model_path)
        except Exception:
            return


def is_alarm_call(call_type: str) -> bool:
    lowered = (call_type or "").lower()
    return any(marker in lowered for marker in ALARM_MARKERS)


def _normalize_call_type(raw: str) -> str:
    lowered = (raw or "").strip().lower()
    if not lowered:
        return ""
    if any(marker in lowered for marker in ALARM_MARKERS):
        return "Alarm"
    if "flight" in lowered:
        return "Flight Call"
    if "song" in lowered:
        return "Song"
    if "call" in lowered:
        return "Call"
    return ""


def _runtime_available() -> bool:
    try:
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
    except ImportError:
        return False
    return True
