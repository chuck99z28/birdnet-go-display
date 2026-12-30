# birdnet-go-display

A family-friendly living-room and kitchen wall display for [BirdNET-Go](https://github.com/tphakala/birdnet-go). Leave a tablet on the shelf, watch new visitors arrive as moving cards, hear a clean reference song, and tap any card to replay the original detection clip — especially nice when owls call after dark.

> **Independent Companion Project**
>
> `birdnet-go-display` is **not affiliated with or endorsed by** BirdNET (K. Lisa Yang Center for Conservation Bioacoustics at the Cornell Lab of Ornithology / Chemnitz University of Technology) or BirdNET-Go. It is a separate sidecar that talks to a BirdNET-Go instance you already run.

## What it does

BirdNET-Go already listens to a backyard microphone or RTSP stream and identifies birds. This project sits beside it as one small multi-architecture Docker container (`linux/amd64`, `linux/arm64`) and turns those detections into a calm household display:

- Live species cards with clear borders: **First time! / New**, **Rare**, **Now**, **Playing**, and optional **Alarm**
- Automatic reference-song playback with no local species model required
- Tap-to-hear of the original BirdNET-Go clip, with a live spectrogram / audio analyzer view
- An `/admin` page (direct or through Home Assistant Ingress) for the everyday knobs
- A size-capped cache so Raspberry Pi SD cards and HA Green eMMC stay healthy
- A Demo Mode with fictional sample detections for previewing the UI without a live BirdNET-Go server

## Architecture

![End-to-end architecture flow](docs/architecture.svg)

A backyard mic or RTSP stream feeds BirdNET-Go, which serves detections, clips, and spectrograms at `http://birdnet-go.local:8080`. The sidecar at `http://your-host:8090` consumes that HTTP REST + SSE API, optionally caches media under a size cap, fetches license-safe reference songs, and serves the family-room UI.

```mermaid
flowchart LR
  mic["Backyard Mic / RTSP Stream"] --> bng["BirdNET-Go<br/>http://birdnet-go.local:8080<br/>REST + SSE"]
  bng --> side["birdnet-go-display sidecar<br/>http://your-host:8090<br/>/data volume"]
  side --> screens["Family Room / Kitchen Screens<br/>Browser · Wall tablet · HA Ingress"]
  xc["Xeno-canto API v3"] --> side
  commons["Wikimedia Commons"] --> side
```

Inside the sidecar (see the diagram):

1. **API / SSE Client** — live detections and recent history, with polling fallback
2. **Clip and Spectrogram Proxy + Size-Capped LRU Cache** — default 300 MB
3. **Reference Song Fetcher** — Xeno-canto API v3, Wikimedia Commons fallback, FFmpeg to −18 LUFS, per-clip attribution, never ND licenses
4. **Optional Call Type Classifier** — off by default; downloads the BirdNET v2.4 embeddings ONNX model only when enabled
5. **/admin Settings UI** — BirdNET-Go URL, optional Xeno-canto key, mic names, confidence floor, song timings, quiet hours, volume, cache cap, layout density, Call Type toggle

## Quick start

You need a running BirdNET-Go instance and Docker.

```bash
git clone https://github.com/chuck99z28/birdnet-go-display.git
cd birdnet-go-display
cp docker-compose.example.yml docker-compose.yml
# Edit BIRDNET_URL if your BirdNET-Go host is not http://birdnet-go.local:8080
docker compose up --build
```

Then open:

- Display: [http://your-host:8090](http://your-host:8090)
- Admin: [http://your-host:8090/admin](http://your-host:8090/admin)
- Health: [http://your-host:8090/health](http://your-host:8090/health)

`docker-compose.example.yml` mounts a named `/data` volume and sets:

```yaml
BIRDNET_URL: http://birdnet-go.local:8080
```

To preview the wall without BirdNET-Go, set `DEMO_MODE=true` or turn on Demo Mode in `/admin`.

Runtime settings load from environment variables, Home Assistant `/data/options.json`, and `/data/config.json`. Defaults stay blank or generic: no API key, Call Type off, cache cap 300 MB.

### Home Assistant

Add this repository as a custom App repository, then install **Bird Display**. The App uses Ingress on port 8090 and the published `ghcr.io/chuck99z28/birdnet-go-display` image. See [birdnet-go-display/DOCS.md](birdnet-go-display/DOCS.md).

### Local development

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
ruff check .
pytest
DEMO_MODE=true python -m birdnet_go_display
```

The development server listens on port `8090`. Optional Call Type extras: `pip install -e ".[calltype]"`.

## Card language

Border priority, highest first: **Alarm** (flashing red) overrides **Playing** (flashing purple), which overrides **Now** (green pulse), which overrides **First time! / New** and **Rare** (gold/amber).

First-ever and Rare cards pin to the front of the main grid for the configured hold window. Each pinned card has its own **Clear** button; clearing one species unpins only that card on every connected screen.

| State | Meaning |
| --- | --- |
| **First time! / New** | Gold pinned card at the front of the main grid for a configurable window (default 12 hours), with a per-card Clear button |
| **Rare** | Rare-visitor badge, also pinned at the front until cleared or the hold window ends |
| **Now** | Green pulsing border and Now badge for detections inside a configurable window (default 90 seconds) |
| **Playing** | Flashing purple border and Playing tag while that species' reference song plays |
| **Alarm** | Flashing red border and Alarm tag when optional Call Type flags alarm / alert / distress |

The header **Sound on / Sound off** pill unlocks tablet audio and mutes playback in one tap.

## Privacy and media rules

- Talks to BirdNET-Go only over HTTP. It does not copy the detector database or keep a second full audio archive.
- Optional LRU cache is size-capped for SD cards and eMMC.
- Xeno-canto and Wikimedia clips are filtered to licenses that allow the needed edits. No-Derivatives (ND) recordings are rejected.
- Every kept reference clip keeps recordist / author, source ID, and license on screen.
- Optional Call Type never ships model weights in this repository.

See [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) for upstream licenses and compliance notes.

## Roadmap

| Step | Focus |
| --- | --- |
| **1** | Clean scaffold, MIT license, third-party attribution, hardened ignore files, gitleaks + multi-arch Docker CI, architecture diagram, `/health` stub |
| **2** | BirdNET-Go REST + SSE client, demo mode, media proxy, size-capped cache, reference-song fetcher |
| **3** | Live card wall, Sound toggle, tap-to-hear overlay, spectrogram view, full `/admin` |
| **4** | Home Assistant App / Ingress wrapper |
| **5** | Optional Call Type classifier, off by default |
| **6** | Kiosk polish and a tagged release |

## License

MIT License. Copyright (c) 2026 birdnet-go-display contributors. See [LICENSE](LICENSE).
