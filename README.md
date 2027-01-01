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
- An optional local Call Type classifier (Song / Call / Alarm / Flight Call), **off by default**

> **LAN only.** `/admin` has no password. Keep the display (port 8090 and `/admin`) on your home network / LAN. Never expose it to the internet: no port-forward, and no public reverse proxy unless you put your own authentication in front.

## How the pieces fit together

![End-to-end architecture flow](docs/architecture.svg)

A backyard mic or RTSP stream feeds BirdNET-Go, which serves detections, clips, and spectrograms at `http://birdnet-go.local:8080`. The sidecar at `http://your-host:8090` consumes that HTTP REST + SSE API, optionally caches media under a size cap, fetches license-safe reference songs, and serves the family-room UI to a browser, wall tablet, or Home Assistant Ingress panel.

```mermaid
flowchart LR
  mic["Backyard Mic / RTSP Stream"] --> bng["BirdNET-Go<br/>http://birdnet-go.local:8080<br/>REST + SSE"]
  bng --> side["birdnet-go-display sidecar<br/>http://your-host:8090<br/>/data volume"]
  side --> screens["Family Room / Kitchen Screens<br/>Browser · Wall tablet · HA Ingress"]
  xc["Xeno-canto API v3"] --> side
  commons["Wikimedia Commons"] --> side
```

Inside the sidecar:

1. **API / SSE Client** — live detections and recent history, with polling fallback
2. **Clip and Spectrogram Proxy + Size-Capped LRU Cache** — default 300 MB
3. **Reference Song Fetcher** — Xeno-canto API v3, Wikimedia Commons fallback, FFmpeg to −18 LUFS, per-clip attribution, never ND licenses
4. **Optional Call Type Classifier** — off by default; downloads the BirdNET v2.4 embeddings ONNX model only when enabled
5. **/admin Settings UI** — BirdNET-Go URL, optional Xeno-canto key, default source name, mic names, confidence floor, song timings, quiet hours, volume, cache cap, layout density, tile size, Call Type controls

The display itself is a single wall of cards. First-ever and Rare visitors pin to the front of that grid. Each pinned card has its own **Clear** button.

## Card language

Border priority, highest first:

1. **Alarm** — flashing red
2. **Playing** — flashing purple
3. **Now** — pulsing green
4. **First-ever / Rare** — pinned at the front of the grid, with a per-card **Clear** button

| State | Meaning |
| --- | --- |
| **Alarm** | Flashing red border and Alarm tag when optional Call Type classifies the latest clip as Alarm |
| **Playing** | Flashing purple border and Playing tag while that species' reference song plays. The call-type tag stays visible beside Playing when Call Type is on |
| **Now** | Green pulsing border and Now badge for detections inside a configurable window (default 90 seconds). The call-type tag stays visible beside Now when Call Type is on |
| **First time! / New** | First-ever visitor, pinned to the front for a configurable window (default 12 hours) |
| **Rare** | Species returning after a configurable number of months, also pinned to the front |

The card body already shows the detection clock time, so the photo stays clean: there is no relative-age pill on the image. The green **Now** badge still appears while a bird is currently active.

The compact header **Sound on / Sound off** pill unlocks tablet audio and mutes playback in one tap. It does not show the species or call type.

## Reference songs and tap-to-hear

When a new species appears, the sidecar looks up a short, license-safe reference clip and queues it for automatic playback:

- **Xeno-canto API v3** is the preferred source. A free API key from [xeno-canto.org](https://xeno-canto.org/explore/api) is optional but strongly recommended.
- **Wikimedia Commons** is the no-key fallback when Xeno-canto is unavailable or returns nothing usable.
- Clips are loudness-normalized with FFmpeg to **−18 LUFS**.
- **No-Derivatives (ND)** recordings are never downloaded. Allowed families are CC0 / public domain, CC BY, CC BY-SA, CC BY-NC, and CC BY-NC-SA.
- Every kept clip keeps recordist / author, source ID, and license on screen.
- Species photos from Wikipedia / Wikimedia Commons keep author and license on the tap-to-hear overlay.
- By default the player picks a random cached clip for that species and skips the clip that just played.

When optional **Call Type** is on, `/admin` can also **Match reference songs to call type** (on by default). Playback then prefers a cached clip of the same type as the detection (`Song`, `Call`, `Alarm`, or `Flight Call`), still skipping an immediate repeat when more than one match exists. If that type is missing, it falls back to a `Song` clip, then an untyped clip, then any remaining clip. Unknown or blank call types keep the random picker. Matching needs Call Type enabled; with Call Type off, song choice stays random.

To make matching useful, a Call Type library refresh tries to keep at least one cached clip per available type. Xeno-canto uses each recording's `type` field when an API key is set. Wikimedia Commons infers type from title and description keywords such as `alarm`, `call`, `flight call`, and `song`, and leaves the type blank when the wording is unclear. Existing license, length, loudness, and cache rules still apply, and already-cached files are reused.

The footer now-playing line includes the clip type when it is known, for example `Carolina Wren, alarm call`. The card still uses the purple Playing border/tag and the call-type tag. `/admin` shows per-type reference counts in the song library status.

Playback respects quiet hours, a per-species cooldown, a gap between clips, a maximum queue depth, and clip expiry. Those knobs live in `/admin`.

Tap any card to open the overlay: species photo, photo author and license, the original BirdNET-Go detection clip, and a spectrogram / live analyzer view. Demo Mode has no real clips, so the overlay stays quiet and shows a placeholder spectrogram.

## Setup from scratch

You need a running BirdNET-Go instance and Docker. Defaults stay generic: BirdNET-Go at `http://birdnet-go.local:8080`, no API keys, Call Type off, cache cap 300 MB.

### Docker Compose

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

`/admin` has no password. Use these URLs on your home network / LAN only. Do not port-forward 8090 or put a public reverse proxy in front unless that proxy has your own authentication.

`docker-compose.example.yml` mounts a named `/data` volume and sets:

```yaml
BIRDNET_URL: http://birdnet-go.local:8080
```

Runtime settings load from environment variables, Home Assistant `/data/options.json`, and `/data/config.json`. `/data` also holds the media cache, reference songs, photos, and (only after you opt in) Call Type model files.

To preview the wall without BirdNET-Go, set `DEMO_MODE=true` or turn on Demo Mode in `/admin`.

### Home Assistant App / Ingress

1. In Home Assistant, add this repository as a custom App repository.
2. Install **Bird Display**.
3. Start the App. It uses Ingress on port 8090 and the published `ghcr.io/chuck99z28/birdnet-go-display` image.
4. Open **Bird Display** from the sidebar. Ingress serves the same UI as a direct visit to port 8090.

See [birdnet-go-display/DOCS.md](birdnet-go-display/DOCS.md) for the App wrapper notes.

### First-run `/admin` configuration

Open `/admin` and set at least:

1. **BirdNET-Go URL** — for example `http://birdnet-go.local:8080`. Use **Test Connection** to confirm the sidecar can reach it.
2. **Optional API token** — only if your BirdNET-Go instance requires one. Leave the field blank to keep a saved token, or use **Clear saved token** to remove it.
3. **Demo Mode** — leave off for a live wall; turn on if you want fictional sample cards first.
4. **Bird Tile Size** — `small`, `medium`, or `large` (default `large`).
5. **Default source name** — leave blank to hide a missing mic label, or fill in a household name such as `Garden mic` when BirdNET-Go does not send `source` / `mic` / `node`.
6. **Xeno-canto API key** — optional, but it improves reference-song coverage and Call Type / call-type song coverage. Leave the field blank to keep a saved key, or use **Clear saved key** to remove it.
7. Save settings.

Other useful knobs: display title (default `birdnet-go-display`), confidence floor, quiet hours, song cooldown / gap / volume, cache cap, layout density, Now-window seconds, and Rare-return months.

If a browser password manager fills the BirdNET-Go API token or Xeno-canto API key with a generated password, ignore that suggestion, paste the real value, and save. If a wrong value was already stored, use **Clear saved token** or **Clear saved key**, then paste the correct value.

### Local development

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
ruff check .
pytest
DEMO_MODE=true python -m birdnet_go_display
```

The development server listens on port `8090`. Optional Call Type extras: `pip install -e ".[call-type]"`. The Docker image already includes those extras; Call Type still stays off until you enable it.

## Optional Call Type classifier

Call Type is **off by default** (`call_type_enabled = False`). The repository and Docker image **never bundle BirdNET weights**. After you opt in, the sidecar downloads the model into `/data/models/` in the background so `/admin` stays responsive.

### Is this real? (plain English)

It's real, but it's a rough guess, not a sure thing. For each detection:

1. It takes 3 seconds of the actual BirdNET-Go clip.
2. It runs that through the BirdNET model's "sound fingerprint" (embedding) layer.
3. It compares the result to fingerprints of labeled recordings of that same species (Song, Call, Alarm, Flight Call), where the labels come from the recordists on Xeno-canto and Wikimedia Commons.
4. It shows a label only when the closest match is at least 45% similar (configurable) and clearly ahead of the other types. Otherwise the card gets no label.

So the Song / Call tags on the cards are real comparisons against real recordings. Coverage starts thin and grows as reference recordings are added; a free Xeno-canto key helps a lot. When song matching is on, the canned clip played for a tagged card is one its recordist labeled with that same type.

### What it does

BirdNET-Go already names the species. Call Type adds a second, local label for the **kind** of vocalization on that detection clip:

- **Song**
- **Call**
- **Alarm**
- **Flight Call**

When the latest clip is classified as **Alarm**, the card uses the highest-priority flashing red Alarm border (`Alarm > Playing > Now > First-ever / Rare`).

Call Type can also steer reference-song playback. With **Match reference songs to call type** left on, the player prefers a cached clip of the same type as the detection. Turn that toggle off in `/admin` if you want Call Type labels without changing which canned song plays. Matching stays inactive while Call Type is off.

Demo Mode still shows Song / Alarm sample labels when Call Type is enabled, without downloading the real model.

### How it works

1. Decode the BirdNET-Go clip (`.m4a`, `.mp3`, `.wav`, `.ogg`, `.flac`, …) with FFmpeg to mono 48 kHz `float32` PCM.
2. Take a 3.0-second window (144,000 samples), centered on the detection offsets when BirdNET-Go provides them, otherwise the highest-energy 3 seconds. Shorter clips are zero-padded.
3. Run the **BirdNET v2.4 embeddings** ONNX model. The default file is a verified embeddings backbone, not a species-logit classifier:
   - URL: `https://huggingface.co/biodiversica/BirdNET-onnx-backbone/resolve/main/model_backbone.onnx`
   - Input: `INPUT`, `float32`, `[batch, 144000]`
   - Output: `embedding`, `float32`, `[batch, 1024]`
4. L2-normalize the 1024-dim embedding and compare it with cosine similarity against per-species reference embeddings for Song / Call / Alarm / Flight Call.
5. Keep the winner only when similarity is at least the configured minimum (default **0.45**, range 0.20–0.90) and, if more than one call type is indexed, the winner is clearly ahead. Otherwise the card shows no call-type label rather than a wild guess.

Reference embeddings are stored compactly in `/data/models/call_type_index.npz` and `/data/models/call_type_index.json`. Raw Xeno-canto / Commons downloads used only for indexing are deleted after embedding.

The index is built in the background from:

- already-cached reference songs in `/data/audio/manifest.json` that have a usable call-type label
- Xeno-canto v3 recordings labeled `song`, `call`, `alarm call`, and `flight call`, when an API key is configured (ND licenses skipped, a few clips per type)
- Wikimedia Commons labeled audio as a no-key fallback, using the project User-Agent `birdnet_go_display/1.0.0 (https://github.com/chuck99z28/birdnet-go-display)`

Live classification runs on a background worker so SSE ingestion and `/api/display` stay fast. Results are cached by detection ID.

<img width="4032" height="3024" alt="IMG_1302" src="https://github.com/user-attachments/assets/981013c6-154f-49b8-822e-9072e077459c" />

https://github.com/user-attachments/assets/2a298e9e-45f5-4e99-a2b6-7744f5736ad5


https://github.com/user-attachments/assets/a9be20c7-f008-42c7-a84a-f32794c3ecea




### License notice

BirdNET v2.4 weights are **CC BY-NC-SA 4.0**. The default ONNX backbone file is redistributed on Hugging Face as **CC BY-NC 4.0**. Non-commercial terms apply to the model either way. When Call Type is used, keep this attribution:

> Powered by BirdNET  
> K. Lisa Yang Center for Conservation Bioacoustics at the Cornell Lab of Ornithology / Chemnitz University of Technology  
> https://birdnet.cornell.edu/

The same notice is shown in `/admin` and recorded in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md). Non-commercial terms apply to the BirdNET 2.4 model.

### Enable it in `/admin`

1. Open `/admin` → **Optional Call Type**.
2. Turn on **Enable Call Type**.
3. Optionally set **Call Type minimum confidence** (default 0.45).
4. Leave **Model URL override** blank to use the verified default embeddings URL, or paste a mirror / pinned URL that still outputs 1024-dim BirdNET v2.4 embeddings.
5. Save settings. The model download starts in the background.
6. Watch the live status lines: runtime (`numpy` + `onnxruntime`), model state (`Not downloaded` / `Downloading...` / `Ready (XX MB)` / `Error: ...`), species indexed, and reference embedding counts.
7. Use **Rebuild Call Type Index** after adding a Xeno-canto key or refreshing the reference-song library.

**Xeno-canto tip:** a free Xeno-canto v3 API key dramatically improves Song / Call / Alarm / Flight Call coverage. Without a key, Call Type can still use cached reference songs and Wikimedia Commons, but many species will have too few labeled examples and will abstain.

### Troubleshooting

| Status | What to check |
| --- | --- |
| Runtime not installed | The process needs `numpy` and `onnxruntime`. The Docker image includes them; a local venv needs `pip install -e ".[call-type]"`. |
| Model Not downloaded | Enable Call Type and save. Confirm the container can reach the model URL, or set a mirror in **Model URL override**. |
| Downloading... | Wait; `/admin` polls progress. The HTTP request itself is not blocked. |
| Error: ... | Read **Last error** in `/admin`. A species-logit BirdNET ONNX file (6522 outputs) cannot be used; the model must emit a 1024-dim embedding. |
| 0 species indexed | Refresh the reference library, add a Xeno-canto key, then **Rebuild Call Type Index**. Give the background indexer a minute. |
| Cards never show Song / Call / Alarm | Confirm Call Type is enabled, the model is Ready, and the species has reference embeddings. Raise or lower minimum confidence if labels are too rare or too eager. |
| Demo Mode | Enable Demo Mode and Call Type together to preview Song / Alarm styling without a model download. |

Environment overrides: `CALL_TYPE_ENABLED`, `CALL_TYPE_MIN_CONFIDENCE`, `CALL_TYPE_MODEL_URL`.

## Privacy and media rules

- Talks to BirdNET-Go only over HTTP. It does not copy the detector database or keep a second full audio archive.
- Optional LRU cache is size-capped for SD cards and eMMC.
- Xeno-canto and Wikimedia clips are filtered to licenses that allow the needed edits. No-Derivatives (ND) recordings are rejected.
- Every kept reference clip keeps recordist / author, source ID, and license on screen.
- Wikipedia and Wikimedia Commons photos are accepted only under CC0 / public domain, CC BY, CC BY-SA, CC BY-NC, or CC BY-NC-SA. The overlay shows author and license.
- Optional Call Type never ships model weights in this repository or in the container image.
- `/admin` has no password. Keep port 8090 and `/admin` on your home network / LAN only, and never expose them to the internet (no port-forward, no public reverse proxy without your own auth in front).

See [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) for upstream licenses and compliance notes, [SECURITY.md](SECURITY.md) for reporting, and [CONTRIBUTING.md](CONTRIBUTING.md) for development notes.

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

