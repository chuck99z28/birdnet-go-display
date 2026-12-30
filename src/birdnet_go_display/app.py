"""ASGI application: health check plus Step 1 placeholder pages."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from birdnet_go_display import __version__
from birdnet_go_display.config import AppConfig, load_config

STATIC_DIR_ENV = "STATIC_DIR"


def resolve_static_dir() -> Path:
    """Locate the repo-level static/ directory for local runs and the container."""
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

    app = FastAPI(
        title="birdnet-go-display",
        version=__version__,
        docs_url=None,
        redoc_url=None,
    )
    app.state.config = settings
    app.state.static_dir = static_dir

    if static_dir.is_dir():
        app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.get("/health")
    def health() -> JSONResponse:
        return JSONResponse({"status": "ok", "version": __version__})

    @app.get("/", response_class=HTMLResponse)
    def display_home() -> HTMLResponse:
        return _page(static_dir / "index.html", _fallback_home())

    @app.get("/admin", response_class=HTMLResponse)
    def admin_home() -> HTMLResponse:
        return _page(static_dir / "admin.html", _fallback_admin())

    return app


def _page(path: Path, fallback: str) -> HTMLResponse:
    if path.is_file():
        return HTMLResponse(path.read_text(encoding="utf-8"))
    return HTMLResponse(fallback)


def _fallback_home() -> str:
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<title>birdnet-go-display</title></head><body>"
        "<h1>birdnet-go-display</h1>"
        "<p>Live bird display placeholder. Full cards arrive in later steps.</p>"
        "</body></html>"
    )


def _fallback_admin() -> str:
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<title>Admin · birdnet-go-display</title></head><body>"
        "<h1>Admin</h1>"
        "<p>Settings placeholder. Management knobs arrive in later steps.</p>"
        "</body></html>"
    )


app = create_app()
