"""HTTP REST + SSE client for an upstream BirdNET-Go instance."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterable
from typing import Any
from urllib.parse import quote, urljoin

import httpx

from birdnet_go_display.models import Detection, parse_timestamp

USER_AGENT = "birdnet-go-display/1.0.0 (https://github.com/chuck99z28/birdnet-go-display)"


class BirdNetGoClient:
    """Talk to BirdNET-Go over its public HTTP API. Never opens local DB files."""

    def __init__(
        self,
        base_url: str,
        *,
        api_token: str = "",
        timeout: float = 12.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/") + "/"
        self.api_token = api_token
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if api_token:
            headers["Authorization"] = f"Bearer {api_token}"
            headers["X-API-Token"] = api_token
        self._client = httpx.Client(
            base_url=self.base_url,
            headers=headers,
            timeout=timeout,
            transport=transport,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def test_connection(self) -> dict[str, Any]:
        last_error = "unreachable"
        for path in ("api/v2/health", "health", "api/v2/sse/status"):
            try:
                response = self._client.get(path)
            except httpx.HTTPError as exc:
                last_error = str(exc)
                continue
            if response.status_code < 500:
                return {
                    "ok": response.status_code < 400,
                    "status_code": response.status_code,
                    "path": path,
                    "detail": _safe_json(response),
                }
            last_error = f"HTTP {response.status_code}"
        return {"ok": False, "status_code": 0, "path": "", "detail": last_error}

    def recent_detections(self, limit: int = 500) -> list[Detection]:
        payload = self._get_json("api/v2/detections/recent", params={"limit": limit})
        if payload is None:
            payload = self._get_json("api/v2/detections", params={"limit": limit})
        return [normalize_detection(item) for item in _as_list(payload)]

    def species_summary(self) -> list[dict[str, Any]]:
        payload = self._get_json("api/v2/analytics/species/summary")
        if payload is None:
            payload = self._get_json("api/v2/species")
        return _as_list(payload)

    def daily_species(self) -> list[dict[str, Any]]:
        payload = self._get_json("api/v2/analytics/species/daily")
        return _as_list(payload)

    def audio_url(self, detection_id: str) -> str:
        return urljoin(self.base_url, f"api/v2/audio/{quote(str(detection_id))}")

    def spectrogram_url(self, detection_id: str) -> str:
        return urljoin(self.base_url, f"api/v2/spectrogram/{quote(str(detection_id))}")

    def species_image_url(self, scientific_name: str) -> str:
        return urljoin(self.base_url, f"api/v2/media/image/{quote(scientific_name)}")

    def fetch_bytes(self, url: str) -> tuple[bytes, str]:
        response = self._client.get(url)
        response.raise_for_status()
        content_type = response.headers.get("content-type", "application/octet-stream")
        return response.content, content_type

    def stream_detections(self) -> Iterable[Detection]:
        """Yield detections from SSE, trying the documented stream paths."""
        for path in ("api/v2/detections/stream", "api/v2/sse", "api/v2/sse/detections"):
            try:
                headers = {"Accept": "text/event-stream"}
                with self._client.stream("GET", path, headers=headers) as response:
                    if response.status_code >= 400:
                        continue
                    for event in _iter_sse(response.iter_lines()):
                        detection = _detection_from_sse(event)
                        if detection is not None:
                            yield detection
                    return
            except httpx.HTTPError:
                continue

    async def astream_detections(self) -> AsyncIterator[Detection]:
        headers = {"User-Agent": USER_AGENT, "Accept": "text/event-stream"}
        if self.api_token:
            headers["Authorization"] = f"Bearer {self.api_token}"
        async with httpx.AsyncClient(
            base_url=self.base_url, headers=headers, timeout=None, follow_redirects=True
        ) as client:
            for path in ("api/v2/detections/stream", "api/v2/sse"):
                try:
                    async with client.stream("GET", path) as response:
                        if response.status_code >= 400:
                            continue
                        buffer = ""
                        async for chunk in response.aiter_text():
                            buffer += chunk
                            while "\n\n" in buffer:
                                raw, buffer = buffer.split("\n\n", 1)
                                detection = _detection_from_sse(raw)
                                if detection is not None:
                                    yield detection
                        return
                except httpx.HTTPError:
                    continue

    def _get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        try:
            response = self._client.get(path, params=params)
            if response.status_code >= 400:
                return None
            return response.json()
        except (httpx.HTTPError, json.JSONDecodeError, ValueError):
            return None


def normalize_detection(raw: Any) -> Detection:
    item = raw if isinstance(raw, dict) else {}
    detection_id = str(
        item.get("id")
        or item.get("detectionId")
        or item.get("detection_id")
        or item.get("clipName")
        or ""
    )
    timestamp = (
        item.get("timestamp")
        or item.get("beginTime")
        or item.get("begin_time")
        or _combine_date_time(item)
    )
    source = _source_name(item)
    scientific = str(item.get("scientificName") or item.get("scientific_name") or "Unknown species")
    common = str(item.get("commonName") or item.get("common_name") or scientific)
    confidence = float(item.get("confidence") or item.get("score") or 0.0)
    clip = str(item.get("clipName") or item.get("clip_name") or "")
    return Detection(
        id=detection_id or f"{scientific}-{timestamp}",
        common_name=common,
        scientific_name=scientific,
        confidence=confidence,
        timestamp=parse_timestamp(timestamp),
        source=source,
        clip_path=f"/api/v2/audio/{detection_id}" if detection_id else clip,
        spectrogram_path=f"/api/v2/spectrogram/{detection_id}" if detection_id else "",
        species_code=str(item.get("speciesCode") or item.get("species_code") or ""),
        begin_time=_clip_offset(
            item.get("begin_time")
            or item.get("beginTime")
            or item.get("clipBegin")
            or item.get("clip_begin")
        ),
        end_time=_clip_offset(
            item.get("end_time")
            or item.get("endTime")
            or item.get("clipEnd")
            or item.get("clip_end")
        ),
    )


def _clip_offset(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if 0.0 <= number <= 600.0:
        return number
    return None


def _source_name(item: dict[str, Any]) -> str:
    for key in (
        "source",
        "sourceName",
        "source_name",
        "mic",
        "micName",
        "mic_name",
        "node",
        "nodeName",
        "node_name",
    ):
        value = item.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text and text.lower() != "unknown source":
            return text
    return ""


def _combine_date_time(item: dict[str, Any]) -> str:
    date = str(item.get("date") or "")
    time = str(item.get("time") or "")
    if date and time:
        return f"{date}T{time}"
    return date or time


def _as_list(payload: Any) -> list[Any]:
    if payload is None:
        return []
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("data", "detections", "species", "items", "results"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
        if "scientificName" in payload or "commonName" in payload or "id" in payload:
            return [payload]
    return []


def _safe_json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return response.text[:200]


def _iter_sse(lines: Iterable[str]) -> Iterable[str]:
    event_lines: list[str] = []
    for line in lines:
        if line == "":
            if event_lines:
                yield "\n".join(event_lines)
                event_lines = []
            continue
        event_lines.append(line)
    if event_lines:
        yield "\n".join(event_lines)


def _detection_from_sse(raw: str) -> Detection | None:
    data_lines = []
    event_name = "message"
    for line in raw.splitlines():
        if line.startswith("event:"):
            event_name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_lines.append(line.split(":", 1)[1].strip())
    if event_name in {"heartbeat", "connection", "status"}:
        return None
    if not data_lines:
        return None
    try:
        payload = json.loads("\n".join(data_lines))
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("eventType") in {"heartbeat", "connection"}:
        return None
    has_species = any(
        key in payload for key in ("scientificName", "scientific_name", "commonName")
    )
    if not has_species:
        return None
    return normalize_detection(payload)
