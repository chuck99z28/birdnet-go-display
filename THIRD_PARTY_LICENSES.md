# Third-party licenses and upstream attribution

`birdnet-go-display` is an independent companion project. It does **not** vendor
BirdNET-Go, BirdNET models, Xeno-canto recordings, or Wikimedia Commons media.
Those systems are used at runtime over public or local APIs, or as optional
external tools. Review each upstream license before you redistribute a running
system.

This file lists the projects, APIs, media sources, and Python/runtime
dependencies used by the current sidecar, including optional Call Type.

## Companion integration

### BirdNET-Go (`tphakala/birdnet-go`)

- **Role:** Upstream detector and media server. This sidecar talks to a running
  BirdNET-Go instance strictly over its HTTP REST + SSE API (detections,
  clips, spectrograms, optional species images). No BirdNET-Go source, database,
  or audio is copied into this repository.
- **License:** Creative Commons Attribution-NonCommercial-ShareAlike 4.0
  International (CC BY-NC-SA 4.0).
- **Compliance notes:** Keep BirdNET-Go attribution if you redistribute a
  combined deployment. Non-commercial and ShareAlike terms apply to
  BirdNET-Go itself. This project remains MIT-licensed and is not a fork of
  BirdNET-Go.
- **Project:** https://github.com/tphakala/birdnet-go
- **License text:** https://creativecommons.org/licenses/by-nc-sa/4.0/

## BirdNET models (optional Call Type)

### BirdNET

- **Role:** Optional local Call Type classification. When a user **explicitly
  enables** Call Type in `/admin` (off by default), the sidecar downloads the
  BirdNET v2.4 embeddings ONNX model at runtime into `/data/models/`. The model
  is **never bundled** in this repository or in the container image.
- **Default model URL:**
  `https://huggingface.co/biodiversica/BirdNET-onnx-backbone/resolve/main/model_backbone.onnx`
  (BirdNET v2.4 embeddings backbone: input `INPUT` `[batch, 144000]`, output
  `embedding` `[batch, 1024]`). Users may override the URL in `/admin` or with
  `CALL_TYPE_MODEL_URL`.
- **ONNX backbone source:**
  https://huggingface.co/biodiversica/BirdNET-onnx-backbone
  (`model_backbone.onnx`, extracted from BirdNET v2.4). The Hugging Face model
  card lists the v2.4 files as **CC BY-NC 4.0**.
- **Developed by:** K. Lisa Yang Center for Conservation Bioacoustics at the
  Cornell Lab of Ornithology and Chemnitz University of Technology.
- **BirdNET-Analyzer source license:** MIT.
- **BirdNET v2.4 model license:** Creative Commons
  Attribution-NonCommercial-ShareAlike 4.0 (CC BY-NC-SA 4.0), as stated in the
  BirdNET-Analyzer FAQ. The default ONNX backbone redistribution currently
  lists **CC BY-NC 4.0**. **Users must read and follow the license shipped with
  the model files they download.** Non-commercial terms apply in either case.
- **Required attribution when the model is used:**
  `Powered by BirdNET (https://birdnet.cornell.edu/)`
- **Compliance notes:** Non-commercial terms apply to BirdNET 2.4 weights.
  Educational and research use is treated as non-commercial by the BirdNET
  team; commercial use needs a separate arrangement with the rights holders.
  Do not commit `*.onnx` or `*.npz` files to this repository.
- **BirdNET:** https://birdnet.cornell.edu/
- **Analyzer:** https://github.com/birdnet-team/BirdNET-Analyzer
- **Model FAQ:** https://birdnet-team.github.io/BirdNET-Analyzer/stable/faq.html

## Species photos

Species photos are fetched at runtime and cached under `/data`. No photos are
stored in this repository or baked into the Docker image.

Lookup order:

1. Wikipedia / Wikimedia Commons, with license filtering and attribution
2. BirdNET-Go `/api/v2/media/image/{scientific_name}` if Wikimedia has no
   usable licensed photo
3. Built-in SVG placeholder

### Wikipedia and Wikimedia Commons photos

- **Role:** Preferred species photos for the card wall and tap-to-hear overlay.
- **Licenses:** Each file keeps the license chosen by its uploader.
- **Compliance notes:**
  - Accept only **CC0, public domain, CC BY, CC BY-SA, CC BY-NC, and
    CC BY-NC-SA**.
  - **Never** accept ND licenses, unknown licenses, or non-free files.
  - Show **author, license, and source** on the overlay.
  - Commons metadata can be wrong; treat license filters as a best-effort
    gate and keep attribution visible.
- **Wikipedia:** https://en.wikipedia.org/
- **Commons reuse guide:** https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia

### BirdNET-Go species images

If Wikimedia has no licensed photo, the sidecar may display the image served by
the user's own BirdNET-Go instance. That image is labeled as a BirdNET-Go
species image. Operators remain responsible for the media their detector
provides.

## Reference-song media sources

Reference songs are fetched at runtime, filtered by license, loudness-normalized
with FFmpeg, and shown with per-clip attribution. No example clips are stored
in this repository.

### Xeno-canto (`xeno-canto.org`)

- **Role:** Primary source for clean species reference songs via **API v3**.
- **API terms:** API v3 requires a user-supplied API key, a descriptive
  `User-Agent`, and tagged queries. Keys must never be committed. See
  https://xeno-canto.org/explore/api and https://xeno-canto.org/about/terms.
- **Recording licenses:** Each recording carries its own Creative Commons
  license chosen by the recordist.
- **Compliance notes:**
  - Strictly **exclude No-Derivatives (ND)** licenses (`CC BY-ND`,
    `CC BY-NC-ND`). Loudness normalization and trimming are derivatives.
  - Allowed families: CC0 / PD, CC BY, CC BY-SA, CC BY-NC, CC BY-NC-SA
    (never ND).
  - Preserve **recordist name, XC catalog ID, and CC license** on every clip.
  - Respect Xeno-canto fair-use / API guidance; do not bulk-scrape.

### Wikimedia Commons audio

- **Role:** No-key fallback when Xeno-canto is unavailable or returns no
  usable clip.
- **Licenses:** Commons hosts files under licenses chosen by each uploader.
- **Compliance notes:**
  - Accept only **CC0, public domain, CC BY, CC BY-SA, CC BY-NC, and
    CC BY-NC-SA**.
  - **Never** accept ND licenses or non-free / fair-use files.
  - Preserve author, source URL, and license on every clip.
  - Commons metadata can be wrong; treat license filters as a best-effort
    gate and keep attribution visible.
- **Reuse guide:** https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia

## External tools and optional native libraries

### FFmpeg

- **Role:** External CLI used to decode clips and loudness-normalize reference
  songs to **-18 LUFS**. Invoked as a separate process; not linked into the
  Python package.
- **License:** FFmpeg is LGPL-2.1-or-later, with optional GPL components
  depending on the build. The Debian `ffmpeg` package installed from
  `python:3.12-slim` is typically a GPL-enabled build because it includes
  GPL-licensed codecs.
- **Compliance notes:** If you redistribute the container image, you are
  redistributing that FFmpeg build. Provide the corresponding FFmpeg license
  notices and satisfy LGPL/GPL source-offer requirements for the binaries in
  the image. This repository does not modify FFmpeg. The image installs FFmpeg
  from Debian packages and does not vendor FFmpeg source.
- **Project:** https://ffmpeg.org/legal.html
- **Debian copyright:** https://tracker.debian.org/pkg/ffmpeg

### ONNX Runtime (optional)

- **Role:** Inference runtime for optional Call Type. The container image
  installs ONNX Runtime so the feature can run after a user opts in; Call Type
  itself stays off until enabled.
- **License:** MIT
- **Project:** https://github.com/microsoft/onnxruntime

### NumPy (optional)

- **Role:** Optional array support for Call Type feature extraction.
- **License:** BSD-3-Clause (with additional 0BSD / MIT / CC0-1.0 components in
  the published wheels)
- **Project:** https://numpy.org/

## Python web stack (runtime)

| Package | License | Role |
| --- | --- | --- |
| [FastAPI](https://github.com/fastapi/fastapi) | MIT | ASGI web framework |
| [Starlette](https://github.com/encode/starlette) | BSD-3-Clause | ASGI toolkit used by FastAPI |
| [Uvicorn](https://github.com/encode/uvicorn) | BSD-3-Clause | ASGI server |
| [HTTPX](https://github.com/encode/httpx) | BSD-3-Clause | BirdNET-Go, Xeno-canto, Wikipedia, and Wikimedia HTTP client |
| [httpcore](https://github.com/encode/httpcore) | BSD-3-Clause | HTTP transport used by HTTPX |
| [certifi](https://github.com/certifi/python-certifi) | MPL-2.0 | CA bundle used by HTTPX |
| [idna](https://github.com/kjd/idna) | BSD-3-Clause | Internationalized domain names used by HTTPX |
| [Pydantic](https://github.com/pydantic/pydantic) | MIT | Request/response validation (FastAPI dependency) |
| [AnyIO](https://github.com/agronholm/anyio) | MIT | Async compatibility layer |
| [click](https://github.com/pallets/click) | BSD-3-Clause | CLI helper used by Uvicorn |
| [h11](https://github.com/python-hyper/h11) | MIT | HTTP/1.1 protocol |
| [httptools](https://github.com/MagicStack/httptools) | MIT | Optional Uvicorn HTTP parser |
| [uvloop](https://github.com/MagicStack/uvloop) | MIT / Apache-2.0 | Optional event loop on Unix |
| [watchfiles](https://github.com/samuelcolvin/watchfiles) | MIT | Optional reload helper |
| [websockets](https://github.com/python-websockets/websockets) | BSD-3-Clause | Optional Uvicorn WebSocket support |
| [PyYAML](https://github.com/yaml/pyyaml) | MIT | Optional Uvicorn extra |
| [python-dotenv](https://github.com/theskumar/python-dotenv) | BSD-3-Clause | Optional env-file helper |
| [OpenTelemetry API](https://github.com/open-telemetry/opentelemetry-python) | Apache-2.0 | Optional FastAPI instrumentation hooks |
| [typing-extensions](https://github.com/python/typing_extensions) | PSF-2.0 | Typing backports used by FastAPI / Pydantic |
| [typing-inspection](https://github.com/pydantic/typing-inspection) | MIT | Runtime typing helpers used by Pydantic |
| [annotated-doc](https://github.com/fastapi/annotated-doc) | MIT | Docstring helper used by FastAPI |
| [annotated-types](https://github.com/annotated-types/annotated-types) | MIT | Constraint types used by Pydantic |
| [pydantic-core](https://github.com/pydantic/pydantic-core) | MIT | Pydantic validation core |

## Front-end assets

The display and `/admin` pages use original HTML, CSS, and JavaScript in
`static/`. No third-party JS/CSS libraries, web fonts, or icon packs are
bundled. The admin gear is a Unicode character, not an icon font.

## Development and CI tools

| Tool | License | Role |
| --- | --- | --- |
| [pytest](https://github.com/pytest-dev/pytest) | MIT | Unit tests |
| [Ruff](https://github.com/astral-sh/ruff) | MIT | Linter |
| [Hatchling](https://github.com/pypa/hatch) | MIT | Build backend |
| [Gitleaks](https://github.com/gitleaks/gitleaks) | MIT | Secret scanning in CI |
| [CPython](https://www.python.org/) | PSF License | Runtime (`python:3.12-slim`) |

## Home Assistant

This repository includes a thin Home Assistant App / Ingress wrapper under
`birdnet-go-display/`. Home Assistant itself is Apache-2.0. This project does
not vendor Home Assistant and does not require a custom Lovelace card.

## What this repository does not contain

- No BirdNET or BirdNET-Go model weights
- No Xeno-canto or Wikimedia audio
- No species photos
- No detection databases or personal recordings
- No API keys, tokens, or private host addresses
