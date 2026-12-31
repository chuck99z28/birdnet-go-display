"""Optional local Call Type classifier. Off by default; never bundles weights."""

from __future__ import annotations

import contextlib
import json
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from birdnet_go_display.licenses import is_allowed_license, license_label
from birdnet_go_display.songs import USER_AGENT, XC_ENDPOINT, filter_commons_files

BIRDNET_LICENSE_NOTICE = (
    "Call Type uses the BirdNET v2.4 embeddings model from the K. Lisa Yang Center "
    "for Conservation Bioacoustics at the Cornell Lab of Ornithology and Chemnitz "
    "University of Technology. BirdNET 2.4 is CC BY-NC-SA 4.0; the default ONNX "
    "backbone download is listed as CC BY-NC 4.0. Non-commercial terms apply. The "
    "model is downloaded only when you enable Call Type. Powered by BirdNET "
    "(https://birdnet.cornell.edu/)."
)

# Verified BirdNET v2.4 embeddings backbone (not species logits).
# Input: INPUT float32 [batch, 144000]  Output: embedding float32 [batch, 1024]
DEFAULT_MODEL_URL = (
    "https://huggingface.co/biodiversica/BirdNET-onnx-backbone/resolve/main/"
    "model_backbone.onnx"
)
DEFAULT_MODEL_FILENAME = "birdnet_v2.4_embeddings.onnx"
INDEX_NPZ_NAME = "call_type_index.npz"
INDEX_JSON_NAME = "call_type_index.json"
RESULT_CACHE_NAME = "call_type_results.json"
MODEL_META_NAME = "birdnet_v2.4_embeddings.meta.json"

SAMPLE_RATE = 48_000
WINDOW_SECONDS = 3.0
WINDOW_SAMPLES = 144_000
EMBEDDING_DIM = 1024
DEFAULT_MIN_SIMILARITY = 0.45
DEFAULT_MARGIN = 0.04
INDEX_TTL = timedelta(days=7)
MAX_REFS_PER_TYPE = 3
RESULT_CACHE_LIMIT = 512
API_MIN_INTERVAL = 1.05

CALL_TYPES = ("Song", "Call", "Alarm", "Flight Call")
ALARM_MARKERS = ("alarm", "alert", "distress", "warning")
XC_VOCALIZATIONS = (
    ("song", "Song"),
    ("call", "Call"),
    ("alarm call", "Alarm"),
    ("flight call", "Flight Call"),
)
COMMONS_API = "https://commons.wikimedia.org/w/api.php"

FetchClip = Callable[[str], bytes | None]
OnResult = Callable[[str, str], None]
EmbedFn = Callable[[Any], Any]


def is_alarm_call(call_type: str) -> bool:
    lowered = (call_type or "").lower()
    return any(marker in lowered for marker in ALARM_MARKERS)


def normalize_call_type(raw: str) -> str:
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


def runtime_available() -> bool:
    try:
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
    except ImportError:
        return False
    return True


def l2_normalize(vector: Any) -> Any:
    import numpy as np

    array = np.asarray(vector, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(array))
    if norm <= 1e-12:
        return array
    return (array / norm).astype(np.float32)


def extract_window(
    samples: Any,
    *,
    begin_time: float | None = None,
    end_time: float | None = None,
    sample_rate: int = SAMPLE_RATE,
    window_samples: int = WINDOW_SAMPLES,
) -> Any:
    """Return a 3-second window: centered, highest-RMS, or zero-padded."""
    import numpy as np

    audio = np.asarray(samples, dtype=np.float32).reshape(-1)
    if audio.size == 0:
        return np.zeros(window_samples, dtype=np.float32)
    if audio.size < window_samples:
        padded = np.zeros(window_samples, dtype=np.float32)
        padded[: audio.size] = audio
        return padded
    if begin_time is not None or end_time is not None:
        start_s = float(begin_time or 0.0)
        stop_s = float(end_time if end_time is not None else start_s + WINDOW_SECONDS)
        center = 0.5 * (start_s + stop_s)
        start = round(center * sample_rate - window_samples / 2.0)
    else:
        start = highest_rms_start(audio, window_samples, sample_rate=sample_rate)
    start = max(0, min(start, audio.size - window_samples))
    return audio[start : start + window_samples].copy()


def highest_rms_start(samples: Any, window_samples: int, *, sample_rate: int = SAMPLE_RATE) -> int:
    import numpy as np

    audio = np.asarray(samples, dtype=np.float32).reshape(-1)
    if audio.size <= window_samples:
        return 0
    hop = max(1, sample_rate // 2)
    best_start = 0
    best_rms = -1.0
    last = audio.size - window_samples
    starts = list(range(0, last + 1, hop))
    if starts[-1] != last:
        starts.append(last)
    for start in starts:
        chunk = audio[start : start + window_samples]
        rms = float(np.sqrt(np.mean(np.square(chunk))))
        if rms > best_rms:
            best_rms = rms
            best_start = start
    return best_start


def decode_audio_bytes(data: bytes, *, suffix: str = ".bin") -> Any:
    """Decode compressed audio to mono 48 kHz float32 PCM with ffmpeg."""
    import numpy as np

    if not data:
        return np.zeros(0, dtype=np.float32)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not installed")
    suffix = suffix if suffix.startswith(".") else f".{suffix}"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as handle:
        handle.write(data)
        source = Path(handle.name)
    try:
        return decode_audio_file(source)
    finally:
        source.unlink(missing_ok=True)


def decode_audio_file(path: Path) -> Any:
    import numpy as np

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not installed")
    command = [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(path),
        "-f",
        "f32le",
        "-ac",
        "1",
        "-ar",
        str(SAMPLE_RATE),
        "pipe:1",
    ]
    completed = subprocess.run(command, check=False, capture_output=True, timeout=60)
    if completed.returncode != 0 or not completed.stdout:
        detail = (completed.stderr or b"").decode("utf-8", errors="replace").strip()
        raise RuntimeError(detail or "ffmpeg could not decode audio")
    return np.frombuffer(completed.stdout, dtype=np.float32).copy()


def match_call_type(
    query: Any,
    references: list[tuple[str, Any]],
    *,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
    margin: float = DEFAULT_MARGIN,
) -> str:
    """Cosine prototype match. Abstain with '' when confidence or margin is low."""
    import numpy as np

    if not references:
        return ""
    probe = l2_normalize(query)
    scores: dict[str, float] = {}
    for call_type, embedding in references:
        label = normalize_call_type(call_type) or str(call_type)
        if label not in CALL_TYPES:
            continue
        similarity = float(np.dot(probe, l2_normalize(embedding)))
        previous = scores.get(label)
        if previous is None or similarity > previous:
            scores[label] = similarity
    if not scores:
        return ""
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    winner, best = ranked[0]
    if best < float(min_similarity):
        return ""
    if len(ranked) > 1 and (best - ranked[1][1]) < float(margin):
        return ""
    return winner


class CallTypeClassifier:
    def __init__(
        self,
        models_dir: Path,
        audio_dir: Path,
        *,
        embed_fn: EmbedFn | None = None,
        fetch_clip: FetchClip | None = None,
        on_result: OnResult | None = None,
    ) -> None:
        self.models_dir = models_dir
        self.audio_dir = audio_dir
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.model_path = self.models_dir / DEFAULT_MODEL_FILENAME
        self.index_npz_path = self.models_dir / INDEX_NPZ_NAME
        self.index_json_path = self.models_dir / INDEX_JSON_NAME
        self.result_cache_path = self.models_dir / RESULT_CACHE_NAME
        self.model_meta_path = self.models_dir / MODEL_META_NAME
        self._embed_fn = embed_fn
        self._fetch_clip = fetch_clip
        self._on_result = on_result
        self._session = None
        self._input_name = "INPUT"
        self._output_name = "embedding"
        self._index_rows: list[dict[str, Any]] = []
        self._index_embeddings: Any = None
        self._species_indexed_at: dict[str, str] = {}
        self._results: OrderedDict[str, str] = OrderedDict()
        self._pending: set[str] = set()
        self._model_state = "idle"
        self._index_state = "idle"
        self._last_error = ""
        self._download_bytes = 0
        self._download_total = 0
        self._model_url = DEFAULT_MODEL_URL
        self._min_similarity = DEFAULT_MIN_SIMILARITY
        self._xenocanto_api_key = ""
        self._enabled = False
        self._demo_mode = False
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._queue: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self._worker: threading.Thread | None = None
        self._download_thread: threading.Thread | None = None
        self._index_thread: threading.Thread | None = None
        self._limiter = _RateLimiter(API_MIN_INTERVAL)
        self._load_index()
        self._load_result_cache()
        if self.model_path.is_file():
            self._model_state = "ready"

    def configure(
        self,
        *,
        enabled: bool,
        demo_mode: bool = False,
        model_url: str = "",
        min_similarity: float = DEFAULT_MIN_SIMILARITY,
        xenocanto_api_key: str = "",
        fetch_clip: FetchClip | None = None,
        on_result: OnResult | None = None,
    ) -> None:
        self._enabled = bool(enabled)
        self._demo_mode = bool(demo_mode)
        override = str(model_url or "").strip()
        env_url = str(os.environ.get("CALL_TYPE_MODEL_URL") or "").strip()
        self._model_url = override or env_url or DEFAULT_MODEL_URL
        self._min_similarity = _clamp_similarity(min_similarity)
        self._xenocanto_api_key = str(xenocanto_api_key or "")
        if fetch_clip is not None:
            self._fetch_clip = fetch_clip
        if on_result is not None:
            self._on_result = on_result

    def start(self) -> None:
        self._stop.clear()
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(
                target=self._worker_loop, name="call-type-worker", daemon=True
            )
            self._worker.start()

    def stop(self) -> None:
        self._stop.set()
        self._queue.put(None)
        worker = self._worker
        if worker is not None and worker.is_alive():
            worker.join(timeout=2.0)
        self._worker = None

    def status(self, enabled: bool | None = None) -> dict[str, Any]:
        is_enabled = self._enabled if enabled is None else bool(enabled)
        runtime = runtime_available() or self._embed_fn is not None
        model_bytes = self.model_path.stat().st_size if self.model_path.is_file() else 0
        species = sorted({str(row.get("scientific_name") or "") for row in self._index_rows} - {""})
        ready = bool(
            is_enabled
            and (self._demo_mode or (runtime and self._model_ready() and self._session_ready()))
        )
        return {
            "enabled": is_enabled,
            "runtime_available": runtime,
            "model_present": self.model_path.is_file(),
            "model_state": self._model_state,
            "model_status": self._model_status_label(model_bytes),
            "model_bytes": model_bytes,
            "download_bytes": self._download_bytes,
            "download_total": self._download_total,
            "index_state": self._index_state,
            "species_indexed": len(species),
            "reference_count": len(self._index_rows),
            "last_error": self._last_error,
            "xenocanto_key_set": bool(self._xenocanto_api_key),
            "xenocanto_note": (
                ""
                if self._xenocanto_api_key
                else (
                    "No Xeno-canto API key is configured. Adding a free Xeno-canto v3 key "
                    "dramatically improves Song / Call / Alarm / Flight Call coverage."
                )
            ),
            "min_similarity": self._min_similarity,
            "model_url": self._model_url,
            "default_model_url": DEFAULT_MODEL_URL,
            "license_notice": BIRDNET_LICENSE_NOTICE,
            "ready": ready,
            "demo_mode": self._demo_mode,
        }

    def ensure_ready(self, enabled: bool) -> dict[str, Any]:
        self._enabled = bool(enabled)
        if not enabled:
            return self.status(False)
        self.start()
        if self._demo_mode:
            return self.status(True)
        if not runtime_available() and self._embed_fn is None:
            self._last_error = "numpy and onnxruntime are not installed"
            return self.status(True)
        if self._needs_download():
            self._start_download()
        elif self.model_path.is_file():
            self._load_session()
            self._model_state = "ready" if self._session_ready() else self._model_state
            self._start_index_build(force=False)
        return self.status(True)

    def rebuild_index(self, *, force: bool = True) -> dict[str, Any]:
        if not self._enabled:
            return self.status(False)
        self.start()
        if self._demo_mode:
            return self.status(True)
        if self._needs_download():
            self._start_download()
        self._start_index_build(force=force)
        return self.status(True)

    def classify(
        self,
        scientific_name: str,
        hint: str = "",
        *,
        embedding: Any | None = None,
    ) -> str:
        """Classify from a prepared embedding. Hints are used only as a last demo aid."""
        if embedding is not None:
            return self.classify_embedding(scientific_name, embedding)
        hinted = normalize_call_type(hint)
        if self._demo_mode and hinted:
            return hinted
        return ""

    def classify_embedding(self, scientific_name: str, embedding: Any) -> str:
        refs = self._references_for(scientific_name)
        return match_call_type(
            embedding,
            refs,
            min_similarity=self._min_similarity,
        )

    def cached(self, detection_id: str) -> str | None:
        with self._lock:
            if detection_id not in self._results:
                return None
            self._results.move_to_end(detection_id)
            return self._results[detection_id]

    def enqueue(
        self,
        *,
        detection_id: str,
        scientific_name: str,
        begin_time: float | None = None,
        end_time: float | None = None,
        clip_bytes: bytes | None = None,
    ) -> None:
        if not detection_id or not scientific_name:
            return
        if self.cached(detection_id) is not None:
            return
        with self._lock:
            if detection_id in self._pending:
                return
            self._pending.add(detection_id)
        self.start()
        self._queue.put(
            {
                "detection_id": detection_id,
                "scientific_name": scientific_name,
                "begin_time": begin_time,
                "end_time": end_time,
                "clip_bytes": clip_bytes,
            }
        )

    def classify_clip_bytes(
        self,
        scientific_name: str,
        data: bytes,
        *,
        begin_time: float | None = None,
        end_time: float | None = None,
        suffix: str = ".bin",
    ) -> str:
        samples = decode_audio_bytes(data, suffix=suffix)
        window = extract_window(samples, begin_time=begin_time, end_time=end_time)
        embedding = self.embed_window(window)
        return self.classify_embedding(scientific_name, embedding)

    def embed_window(self, window: Any) -> Any:
        import numpy as np

        audio = np.asarray(window, dtype=np.float32).reshape(-1)
        if audio.size != WINDOW_SAMPLES:
            audio = extract_window(audio)
        if self._embed_fn is not None:
            return l2_normalize(self._embed_fn(audio))
        self._load_session()
        if self._session is None:
            raise RuntimeError("Call Type model is not loaded")
        batch = audio.reshape(1, WINDOW_SAMPLES).astype(np.float32)
        outputs = self._session.run([self._output_name], {self._input_name: batch})
        vector = np.asarray(outputs[0], dtype=np.float32).reshape(-1)
        if vector.size != EMBEDDING_DIM:
            raise RuntimeError(
                f"Model output has {vector.size} values; expected a {EMBEDDING_DIM}-dim embedding"
            )
        return l2_normalize(vector)

    def save_index(self) -> None:
        import numpy as np

        embeddings = self._index_embeddings
        if embeddings is None:
            embeddings = np.zeros((0, EMBEDDING_DIM), dtype=np.float32)
        payload = {
            "version": 1,
            "updated_at": _utcnow_iso(),
            "species_indexed_at": self._species_indexed_at,
            "rows": self._index_rows,
        }
        tmp_json = self.models_dir / "call_type_index.json.tmp"
        tmp_npz = self.models_dir / "call_type_index.tmp.npz"
        tmp_json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        np.savez_compressed(tmp_npz, embeddings=np.asarray(embeddings, dtype=np.float32))
        tmp_json.replace(self.index_json_path)
        tmp_npz.replace(self.index_npz_path)

    def load_index(self) -> None:
        self._load_index()

    def seed_index(
        self,
        rows: list[dict[str, Any]],
        embeddings: Any,
        *,
        persist: bool = True,
    ) -> None:
        import numpy as np

        self._index_rows = [dict(row) for row in rows]
        self._index_embeddings = np.asarray(embeddings, dtype=np.float32)
        now = _utcnow_iso()
        for row in self._index_rows:
            scientific = str(row.get("scientific_name") or "")
            if scientific:
                self._species_indexed_at[scientific] = now
        if persist:
            self.save_index()

    def rebuild_index_from_manifest(self, clips: list[dict[str, Any]]) -> None:
        """Queue a background rebuild; kept for the existing engine refresh path."""
        del clips
        if self._enabled and not self._demo_mode:
            self._start_index_build(force=False)

    def _worker_loop(self) -> None:
        while not self._stop.is_set():
            try:
                job = self._queue.get(timeout=0.25)
            except queue.Empty:
                continue
            if job is None:
                break
            detection_id = str(job.get("detection_id") or "")
            call_type: str | None
            try:
                call_type = self._classify_job(job)
            except Exception as exc:
                call_type = None
                self._last_error = str(exc)
            with self._lock:
                self._pending.discard(detection_id)
            if call_type is None:
                continue
            self._store_result(detection_id, call_type)
            if self._on_result is not None:
                with contextlib.suppress(Exception):
                    self._on_result(detection_id, call_type)

    def _classify_job(self, job: dict[str, Any]) -> str | None:
        if not self._enabled or self._demo_mode:
            return None
        if not self._model_ready() and self._embed_fn is None:
            return None
        scientific = str(job.get("scientific_name") or "")
        if not self._references_for(scientific):
            self._start_index_build(force=False, species=scientific)
            return None
        data = job.get("clip_bytes")
        if not data and self._fetch_clip is not None:
            data = self._fetch_clip(str(job.get("detection_id") or ""))
        if not data:
            return None
        return self.classify_clip_bytes(
            scientific,
            data,
            begin_time=_as_offset(job.get("begin_time")),
            end_time=_as_offset(job.get("end_time")),
        )

    def _needs_download(self) -> bool:
        if self._embed_fn is not None:
            return False
        if not self.model_path.is_file():
            return True
        meta = _read_json(self.model_meta_path)
        saved_url = str(meta.get("url") or "")
        return bool(saved_url and saved_url != self._model_url)

    def _start_download(self) -> None:
        with self._lock:
            if self._download_thread is not None and self._download_thread.is_alive():
                return
            self._model_state = "downloading"
            self._last_error = ""
            self._download_thread = threading.Thread(
                target=self._download_model, name="call-type-download", daemon=True
            )
            self._download_thread.start()

    def _download_model(self) -> None:
        tmp = self.model_path.with_suffix(".tmp")
        try:
            headers = {"User-Agent": USER_AGENT}
            with (
                httpx.Client(timeout=180.0, follow_redirects=True, headers=headers) as client,
                client.stream("GET", self._model_url) as response,
            ):
                if response.status_code >= 400:
                    raise RuntimeError(f"Model download failed: HTTP {response.status_code}")
                total = int(response.headers.get("content-length") or 0)
                self._download_total = total
                written = 0
                with tmp.open("wb") as handle:
                    for chunk in response.iter_bytes(1024 * 256):
                        if self._stop.is_set():
                            raise RuntimeError("Model download cancelled")
                        handle.write(chunk)
                        written += len(chunk)
                        self._download_bytes = written
            if written < 1024:
                raise RuntimeError("Downloaded model file is too small")
            tmp.replace(self.model_path)
            self.model_meta_path.write_text(
                json.dumps({"url": self._model_url, "bytes": written}, indent=2) + "\n",
                encoding="utf-8",
            )
            self._session = None
            self._load_session()
            self._model_state = "ready"
            self._last_error = ""
            self._start_index_build(force=False)
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            self._model_state = "error"
            self._last_error = str(exc)

    def _load_session(self) -> None:
        if self._embed_fn is not None:
            return
        if self._session is not None:
            return
        if not self.model_path.is_file():
            return
        try:
            import onnxruntime as ort
        except ImportError as exc:
            self._model_state = "error"
            self._last_error = str(exc)
            return
        try:
            session = ort.InferenceSession(
                str(self.model_path), providers=["CPUExecutionProvider"]
            )
            input_name, output_name = _discover_tensors(session)
            self._session = session
            self._input_name = input_name
            self._output_name = output_name
            self._model_state = "ready"
        except Exception as exc:
            self._session = None
            self._model_state = "error"
            self._last_error = str(exc)

    def _session_ready(self) -> bool:
        if self._embed_fn is not None:
            return True
        if self._session is None and self.model_path.is_file() and runtime_available():
            self._load_session()
        return self._session is not None

    def _model_ready(self) -> bool:
        return self._embed_fn is not None or (
            self.model_path.is_file() and self._model_state == "ready"
        )

    def _model_status_label(self, model_bytes: int) -> str:
        if self._model_state == "downloading":
            if self._download_total:
                pct = int(100 * self._download_bytes / max(1, self._download_total))
                return f"Downloading... {pct}%"
            return "Downloading..."
        if self._model_state == "error":
            return f"Error: {self._last_error or 'unknown error'}"
        if self.model_path.is_file() and self._model_state == "ready":
            megabytes = model_bytes / (1024 * 1024)
            return f"Ready ({megabytes:.0f} MB)"
        if self.model_path.is_file():
            megabytes = model_bytes / (1024 * 1024)
            return f"Ready ({megabytes:.0f} MB)"
        return "Not downloaded"

    def _start_index_build(self, *, force: bool, species: str = "") -> None:
        if self._demo_mode or not self._enabled:
            return
        if self._embed_fn is None and not self._session_ready():
            return
        with self._lock:
            if self._index_thread is not None and self._index_thread.is_alive():
                return
            self._index_state = "building"
            self._index_thread = threading.Thread(
                target=self._build_index,
                kwargs={"force": force, "only_species": species},
                name="call-type-index",
                daemon=True,
            )
            self._index_thread.start()

    def _build_index(self, *, force: bool, only_species: str = "") -> None:
        try:
            manifest = _load_manifest_clips(self.audio_dir)
            species_names = []
            if only_species:
                species_names = [only_species]
            else:
                species_names = sorted(
                    {
                        str(clip.get("scientific_name") or "")
                        for clip in manifest
                        if clip.get("scientific_name")
                    }
                )
            if not species_names and not force:
                self._index_state = "ready"
                return
            kept_rows: list[dict[str, Any]] = []
            kept_vectors: list[Any] = []
            existing = self._existing_vectors()
            rebuild_species = set()
            for scientific in species_names:
                if not scientific:
                    continue
                if not force and self._species_fresh(scientific):
                    continue
                rebuild_species.add(scientific)
            for row, vector in existing:
                scientific = str(row.get("scientific_name") or "")
                if scientific in rebuild_species:
                    continue
                kept_rows.append(row)
                kept_vectors.append(vector)
            for scientific in sorted(rebuild_species):
                rows, vectors = self._index_species(scientific, manifest)
                kept_rows.extend(rows)
                kept_vectors.extend(vectors)
                self._species_indexed_at[scientific] = _utcnow_iso()
            import numpy as np

            self._index_rows = kept_rows
            if kept_vectors:
                self._index_embeddings = np.vstack(kept_vectors).astype(np.float32)
            else:
                self._index_embeddings = np.zeros((0, EMBEDDING_DIM), dtype=np.float32)
            self.save_index()
            self._index_state = "ready"
        except Exception as exc:
            self._index_state = "error"
            self._last_error = str(exc)

    def _index_species(
        self, scientific_name: str, manifest: list[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], list[Any]]:
        rows: list[dict[str, Any]] = []
        vectors: list[Any] = []
        per_type: dict[str, int] = {label: 0 for label in CALL_TYPES}

        for clip in manifest:
            if str(clip.get("scientific_name") or "") != scientific_name:
                continue
            call_type = normalize_call_type(str(clip.get("call_type") or ""))
            if not call_type or per_type[call_type] >= MAX_REFS_PER_TYPE:
                continue
            filename = str(clip.get("filename") or "")
            path = self.audio_dir / Path(filename).name
            if not path.is_file():
                continue
            embedded = self._embed_file(path)
            if embedded is None:
                continue
            rows.append(
                {
                    "scientific_name": scientific_name,
                    "call_type": call_type,
                    "source": str(clip.get("source") or "local-cache"),
                    "source_id": str(clip.get("source_id") or filename),
                    "license": str(clip.get("license") or ""),
                }
            )
            vectors.append(embedded)
            per_type[call_type] += 1

        if self._xenocanto_api_key:
            self._index_xenocanto(scientific_name, rows, vectors, per_type)
        if any(count == 0 for count in per_type.values()):
            self._index_commons(scientific_name, rows, vectors, per_type)
        return rows, vectors

    def _index_xenocanto(
        self,
        scientific_name: str,
        rows: list[dict[str, Any]],
        vectors: list[Any],
        per_type: dict[str, int],
    ) -> None:
        genus, _, species = scientific_name.partition(" ")
        if not genus:
            return
        headers = {"User-Agent": USER_AGENT}
        with httpx.Client(timeout=30.0, follow_redirects=True, headers=headers) as client:
            for query_type, call_type in XC_VOCALIZATIONS:
                if per_type[call_type] >= MAX_REFS_PER_TYPE:
                    continue
                self._limiter.wait()
                query = (
                    f"gen:{genus}+sp:{species}+type:\"{query_type}\""
                    if species
                    else f"gen:{genus}+type:\"{query_type}\""
                )
                try:
                    response = client.get(
                        XC_ENDPOINT,
                        params={
                            "query": query,
                            "key": self._xenocanto_api_key,
                            "per_page": 20,
                        },
                    )
                except httpx.HTTPError:
                    continue
                if response.status_code >= 400:
                    continue
                try:
                    payload = response.json()
                except ValueError:
                    continue
                recordings = payload.get("recordings", []) if isinstance(payload, dict) else []
                if not isinstance(recordings, list):
                    continue
                for item in recordings:
                    if per_type[call_type] >= MAX_REFS_PER_TYPE:
                        break
                    if not isinstance(item, dict):
                        continue
                    license_raw = str(item.get("lic") or item.get("license") or "")
                    if not is_allowed_license(license_raw):
                        continue
                    file_url = str(item.get("file") or "")
                    if file_url.startswith("//"):
                        file_url = "https:" + file_url
                    if not file_url:
                        continue
                    embedded = self._embed_remote(client, file_url)
                    if embedded is None:
                        continue
                    rows.append(
                        {
                            "scientific_name": scientific_name,
                            "call_type": call_type,
                            "source": "xeno-canto.org",
                            "source_id": f"XC{item.get('id')}",
                            "license": license_label(license_raw),
                        }
                    )
                    vectors.append(embedded)
                    per_type[call_type] += 1

    def _index_commons(
        self,
        scientific_name: str,
        rows: list[dict[str, Any]],
        vectors: list[Any],
        per_type: dict[str, int],
    ) -> None:
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        with httpx.Client(timeout=30.0, follow_redirects=True, headers=headers) as client:
            for query_type, call_type in XC_VOCALIZATIONS:
                if per_type[call_type] >= MAX_REFS_PER_TYPE:
                    continue
                self._limiter.wait()
                try:
                    response = client.get(
                        COMMONS_API,
                        params={
                            "action": "query",
                            "format": "json",
                            "generator": "search",
                            "gsrsearch": f"{scientific_name} {query_type} filetype:audio",
                            "gsrnamespace": 6,
                            "gsrlimit": 8,
                            "prop": "imageinfo",
                            "iiprop": "url|extmetadata|mime",
                        },
                    )
                except httpx.HTTPError:
                    continue
                if response.status_code >= 400:
                    continue
                try:
                    payload = response.json()
                except ValueError:
                    continue
                pages = (
                    payload.get("query", {}).get("pages", {})
                    if isinstance(payload, dict)
                    else {}
                )
                values = list(pages.values()) if isinstance(pages, dict) else []
                for page in filter_commons_files(values):
                    if per_type[call_type] >= MAX_REFS_PER_TYPE:
                        break
                    info = (page.get("imageinfo") or [{}])[0]
                    file_url = str(info.get("url") or "")
                    if not file_url:
                        continue
                    labeled = normalize_call_type(
                        f"{page.get('title') or ''} {_commons_description(page)}"
                    )
                    if labeled and labeled != call_type:
                        continue
                    embedded = self._embed_remote(client, file_url)
                    if embedded is None:
                        continue
                    title = str(page.get("title") or "Commons file")
                    rows.append(
                        {
                            "scientific_name": scientific_name,
                            "call_type": labeled or call_type,
                            "source": "commons.wikimedia.org",
                            "source_id": title.replace("File:", ""),
                            "license": license_label(_commons_license(page)),
                        }
                    )
                    vectors.append(embedded)
                    per_type[labeled or call_type] += 1

    def _embed_file(self, path: Path) -> Any | None:
        try:
            samples = decode_audio_file(path)
            window = extract_window(samples)
            return self.embed_window(window)
        except Exception:
            return None

    def _embed_remote(self, client: httpx.Client, url: str) -> Any | None:
        tmp_path: Path | None = None
        try:
            self._limiter.wait()
            response = client.get(url)
            response.raise_for_status()
            suffix = Path(url.split("?", 1)[0]).suffix or ".bin"
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as handle:
                handle.write(response.content)
                tmp_path = Path(handle.name)
            return self._embed_file(tmp_path)
        except Exception:
            return None
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)

    def _references_for(self, scientific_name: str) -> list[tuple[str, Any]]:
        refs: list[tuple[str, Any]] = []
        embeddings = self._index_embeddings
        if embeddings is None:
            return refs
        for index, row in enumerate(self._index_rows):
            if str(row.get("scientific_name") or "") != scientific_name:
                continue
            if index >= len(embeddings):
                break
            refs.append((str(row.get("call_type") or ""), embeddings[index]))
        return refs

    def _existing_vectors(self) -> list[tuple[dict[str, Any], Any]]:
        embeddings = self._index_embeddings
        if embeddings is None:
            return []
        pairs = []
        for index, row in enumerate(self._index_rows):
            if index >= len(embeddings):
                break
            pairs.append((row, embeddings[index]))
        return pairs

    def _species_fresh(self, scientific_name: str) -> bool:
        stamp = self._species_indexed_at.get(scientific_name)
        if not stamp:
            return False
        try:
            indexed_at = datetime.fromisoformat(stamp)
        except ValueError:
            return False
        if indexed_at.tzinfo is None:
            indexed_at = indexed_at.replace(tzinfo=UTC)
        return datetime.now(UTC) - indexed_at < INDEX_TTL

    def _load_index(self) -> None:
        payload = _read_json(self.index_json_path)
        rows = payload.get("rows") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            rows = []
        self._index_rows = [row for row in rows if isinstance(row, dict)]
        indexed = payload.get("species_indexed_at") if isinstance(payload, dict) else {}
        self._species_indexed_at = (
            {str(key): str(value) for key, value in indexed.items()}
            if isinstance(indexed, dict)
            else {}
        )
        if not self.index_npz_path.is_file():
            self._index_embeddings = None
            return
        try:
            import numpy as np

            loaded = np.load(self.index_npz_path)
            self._index_embeddings = np.asarray(loaded["embeddings"], dtype=np.float32)
        except Exception:
            self._index_embeddings = None

    def _load_result_cache(self) -> None:
        payload = _read_json(self.result_cache_path)
        rows = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(rows, dict):
            return
        for key, value in rows.items():
            self._results[str(key)] = str(value)

    def _store_result(self, detection_id: str, call_type: str) -> None:
        if not detection_id:
            return
        with self._lock:
            self._results[detection_id] = call_type
            self._results.move_to_end(detection_id)
            while len(self._results) > RESULT_CACHE_LIMIT:
                self._results.popitem(last=False)
            snapshot = dict(self._results)
        try:
            tmp = self.result_cache_path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps({"results": snapshot}, indent=2) + "\n", encoding="utf-8")
            tmp.replace(self.result_cache_path)
        except OSError:
            return

    def wait_until_idle(self, timeout: float = 5.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            download_busy = self._download_thread is not None and self._download_thread.is_alive()
            index_busy = self._index_thread is not None and self._index_thread.is_alive()
            with self._lock:
                pending = bool(self._pending)
            if not download_busy and not index_busy and not pending and self._queue.empty():
                return
            time.sleep(0.05)


class _RateLimiter:
    def __init__(self, min_interval: float) -> None:
        self.min_interval = min_interval
        self._last = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = self.min_interval - (now - self._last)
            if delay > 0:
                time.sleep(delay)
            self._last = time.monotonic()


def _discover_tensors(session: Any) -> tuple[str, str]:
    inputs = session.get_inputs()
    outputs = session.get_outputs()
    if not inputs or not outputs:
        raise RuntimeError("ONNX model is missing input or output tensors")
    input_name = inputs[0].name
    for item in inputs:
        shape = list(item.shape or [])
        if WINDOW_SAMPLES in shape or (shape and shape[-1] == WINDOW_SAMPLES):
            input_name = item.name
            break
    output_name = ""
    for item in outputs:
        shape = list(item.shape or [])
        if EMBEDDING_DIM in shape or (shape and shape[-1] == EMBEDDING_DIM):
            output_name = item.name
            break
    if not output_name:
        names = ", ".join(f"{item.name}{item.shape}" for item in outputs)
        raise RuntimeError(
            "ONNX model does not expose a 1024-dim embedding output "
            f"(found {names}). Species-logit classifiers cannot be used for Call Type."
        )
    return input_name, output_name


def _load_manifest_clips(audio_dir: Path) -> list[dict[str, Any]]:
    path = audio_dir / "manifest.json"
    payload = _read_json(path)
    clips = payload.get("clips", payload) if isinstance(payload, dict) else payload
    if not isinstance(clips, list):
        return []
    return [clip for clip in clips if isinstance(clip, dict)]


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _commons_license(page: dict[str, Any]) -> str:
    info = (page.get("imageinfo") or [{}])[0]
    meta = info.get("extmetadata") or {}
    for key in ("LicenseShortName", "License", "UsageTerms"):
        value = meta.get(key, {})
        if isinstance(value, dict) and value.get("value"):
            return str(value["value"])
    return ""


def _commons_description(page: dict[str, Any]) -> str:
    info = (page.get("imageinfo") or [{}])[0]
    meta = info.get("extmetadata") or {}
    for key in ("ImageDescription", "ObjectName"):
        value = meta.get(key, {})
        if isinstance(value, dict) and value.get("value"):
            return str(value["value"])
    return ""


def _clamp_similarity(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return DEFAULT_MIN_SIMILARITY
    return min(0.90, max(0.20, number))


def _as_offset(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if 0.0 <= number <= 600.0:
        return number
    return None


def _utcnow_iso() -> str:
    return datetime.now(UTC).isoformat()
