"""ASGI application: live display, admin, media proxy, and Ingress-safe APIs."""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response as StarletteResponse
from starlette.types import Scope

from birdnet_go_display import __version__
from birdnet_go_display.birdnet_client import BirdNetGoClient
from birdnet_go_display.call_type import BIRDNET_LICENSE_NOTICE
from birdnet_go_display.config import AppConfig, load_config, save_config
from birdnet_go_display.engine import DisplayEngine
from birdnet_go_display.ingress import inject_base_href

STATIC_DIR_ENV = "STATIC_DIR"
STATIC_ASSET_PATHS = (
    "static/css/app.css",
    "static/js/ingress.js",
    "static/js/display.js",
    "static/js/admin.js",
)
NO_CACHE_HEADERS = {"Cache-Control": "no-cache"}


class NoCacheStaticFiles(StaticFiles):
    """Serve UI assets with no-cache so tablets pick up container upgrades."""

    async def get_response(self, path: str, scope: Scope) -> StarletteResponse:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


def resolve_static_dir() -> Path:
    override = os.environ.get(STATIC_DIR_ENV)
    if override:
        return Path(override)
    candidates = [
        Path("/app/static"),
        Path(__file__).resolve().parents[2] / "static",
        Path.cwd() / "static",
    ]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[1]


def create_app(config: AppConfig | None = None) -> FastAPI:
    settings = config if config is not None else load_config()
    static_dir = resolve_static_dir()
    engine = DisplayEngine(settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await engine.start()
        try:
            yield
        finally:
            await engine.stop()

    app = FastAPI(
        title="birdnet-go-display",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.config = settings
    app.state.static_dir = static_dir
    app.state.engine = engine

    if static_dir.is_dir():
        app.mount("/static", NoCacheStaticFiles(directory=static_dir), name="static")

    @app.get("/health")
    def health() -> JSONResponse:
        return JSONResponse({"status": "ok", "version": __version__})

    @app.get("/", response_class=HTMLResponse)
    def display_home(request: Request) -> HTMLResponse:
        return _html_page(static_dir / "index.html", request, _fallback_home())

    @app.get("/admin", response_class=HTMLResponse)
    def admin_home(request: Request) -> HTMLResponse:
        return _html_page(static_dir / "admin.html", request, _fallback_admin())

    @app.get("/api/display")
    def display_snapshot() -> JSONResponse:
        return JSONResponse(engine.snapshot())

    @app.get("/api/events")
    async def display_events() -> StreamingResponse:
        queue = engine.subscribe()

        async def generate():
            try:
                yield _sse(engine.snapshot())
                while True:
                    try:
                        payload = await asyncio.wait_for(queue.get(), timeout=15.0)
                    except TimeoutError:
                        yield ": keepalive\n\n"
                        continue
                    yield _sse(payload)
            finally:
                engine.unsubscribe(queue)

        return StreamingResponse(generate(), media_type="text/event-stream")

    @app.post("/api/special/clear")
    async def clear_special(request: Request) -> JSONResponse:
        payload = await _json_body(request)
        scientific_name = payload.get("scientific_name")
        engine.clear_special(str(scientific_name) if scientific_name else None)
        return JSONResponse({"ok": True, "snapshot": engine.snapshot()})

    @app.post("/api/special/clear/{scientific_name:path}")
    def clear_special_species(scientific_name: str) -> JSONResponse:
        engine.clear_special(scientific_name)
        return JSONResponse({"ok": True, "snapshot": engine.snapshot()})

    @app.post("/api/playback/pause")
    def pause_playback() -> JSONResponse:
        engine.playback.pause_for_detection_clip()
        return JSONResponse(engine.playback.snapshot())

    @app.post("/api/playback/resume")
    def resume_playback() -> JSONResponse:
        engine.playback.resume_after_detection_clip()
        return JSONResponse(engine.playback.snapshot())

    @app.get("/api/photo-meta/{scientific_name:path}")
    def species_photo_meta(scientific_name: str) -> JSONResponse:
        return JSONResponse(engine.photo_credit(scientific_name))

    @app.get("/api/photos/{scientific_name:path}")
    def species_photo(scientific_name: str) -> Response:
        data, content_type = engine.photo_bytes(scientific_name)
        return Response(content=data, media_type=content_type)

    @app.get("/api/clips/{detection_id}")
    def detection_clip(detection_id: str) -> Response:
        result = engine.clip_bytes(detection_id)
        if result is None:
            return JSONResponse({"detail": "No clip"}, status_code=404)
        data, content_type = result
        return Response(content=data, media_type=content_type)

    @app.get("/api/spectrograms/{detection_id}")
    def detection_spectrogram(detection_id: str) -> Response:
        result = engine.spectrogram_bytes(detection_id)
        if result is None:
            svg = _demo_spectrogram_svg(detection_id)
            return Response(content=svg, media_type="image/svg+xml")
        data, content_type = result
        return Response(content=data, media_type=content_type)

    @app.get("/api/songs/file/{filename}")
    def song_file(filename: str) -> Response:
        path = engine.song_file(filename)
        if path is None:
            return JSONResponse({"detail": "No clip"}, status_code=404)
        media = "audio/mpeg" if path.suffix == ".mp3" else "application/octet-stream"
        return Response(content=path.read_bytes(), media_type=media)

    @app.get("/api/admin/config")
    def admin_config() -> JSONResponse:
        config = app.state.config
        engine_status = engine.call_type.status(config.call_type_enabled)
        return JSONResponse(
            {
                "config": config.public_dict(),
                "disk": engine.disk_usage(),
                "songs": engine.songs.status(),
                "call_type": engine_status,
                "license_notice": BIRDNET_LICENSE_NOTICE,
            }
        )

    @app.post("/api/admin/config")
    async def admin_save(request: Request) -> JSONResponse:
        payload = await _json_body(request)
        updated = save_config(app.state.config, payload)
        app.state.config = updated
        engine.update_config(updated)
        if updated.call_type_enabled:
            engine.call_type.ensure_ready(True)
        return JSONResponse(
            {
                "ok": True,
                "config": updated.public_dict(),
                "call_type": engine.call_type.status(updated.call_type_enabled),
            }
        )

    @app.post("/api/admin/test-connection")
    async def admin_test(request: Request) -> JSONResponse:
        payload = await _json_body(request)
        url = str(payload.get("birdnet_url") or app.state.config.birdnet_url)
        token = str(payload.get("birdnet_api_token") or app.state.config.birdnet_api_token)
        if token == "set":
            token = app.state.config.birdnet_api_token
        client = BirdNetGoClient(url, api_token=token)
        try:
            result = client.test_connection()
        finally:
            client.close()
        return JSONResponse(result)

    @app.post("/api/admin/cache/clear")
    def admin_clear_cache() -> JSONResponse:
        engine.clear_caches()
        return JSONResponse({"ok": True, "disk": engine.disk_usage()})

    @app.post("/api/admin/songs/refresh")
    def admin_refresh_songs() -> JSONResponse:
        result = engine.refresh_songs_for_visible()
        return JSONResponse({"ok": True, **result})

    @app.post("/api/admin/call-type/rebuild")
    def admin_rebuild_call_type() -> JSONResponse:
        config = app.state.config
        if config.call_type_enabled:
            engine.call_type.ensure_ready(True)
            status = engine.call_type.rebuild_index(force=True)
        else:
            status = engine.call_type.status(False)
        return JSONResponse({"ok": True, "call_type": status})

    return app


def _html_page(path: Path, request: Request, fallback: str) -> HTMLResponse:
    html = path.read_text(encoding="utf-8") if path.is_file() else fallback
    html = inject_base_href(html, request)
    html = _cache_bust_assets(html)
    return HTMLResponse(html, headers=NO_CACHE_HEADERS)


def _cache_bust_assets(html: str) -> str:
    token = __version__
    for asset in STATIC_ASSET_PATHS:
        html = html.replace(f'href="{asset}"', f'href="{asset}?v={token}"')
        html = html.replace(f'src="{asset}"', f'src="{asset}?v={token}"')
    return html


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


async def _json_body(request: Request) -> dict:
    try:
        payload = await request.json()
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _demo_spectrogram_svg(seed: str) -> bytes:
    bars = []
    for index in range(48):
        height = 20 + ((sum(ord(ch) for ch in seed) + index * 17) % 140)
        bars.append(
            f'<rect x="{8 + index * 6}" y="{180 - height}" '
            f'width="4" height="{height}" fill="#38bdf8"/>'
        )
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200">'
        '<rect width="320" height="200" fill="#0f172a"/>'
        + "".join(bars)
        + "</svg>"
    )
    return svg.encode("utf-8")


def _fallback_home() -> str:
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<title>birdnet-go-display</title></head><body>"
        "<h1>birdnet-go-display</h1></body></html>"
    )


def _fallback_admin() -> str:
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<title>Admin · birdnet-go-display</title></head><body>"
        "<h1>Admin</h1></body></html>"
    )


app = create_app()
