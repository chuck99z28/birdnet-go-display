"""Run the sidecar with uvicorn."""

from __future__ import annotations

import uvicorn

from birdnet_go_display.config import load_config


def main() -> None:
    settings = load_config()
    uvicorn.run(
        "birdnet_go_display.app:app",
        host=settings.host,
        port=settings.port,
        factory=False,
    )


if __name__ == "__main__":
    main()
