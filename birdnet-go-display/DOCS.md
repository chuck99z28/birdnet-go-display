# Bird Display

This Home Assistant App wraps the `birdnet-go-display` sidecar and opens it
through Ingress. No custom Lovelace card is required.

## Setup

1. Keep a BirdNET-Go instance reachable from Home Assistant.
2. Install this App and start it.
3. Open **Bird Display** from the sidebar.
4. Use `/admin` (also available through Ingress) to set the BirdNET-Go URL,
   optional API token, optional Xeno-canto key, tile size, and optional default
   source name. Call Type stays off unless you enable it. When Call Type is on,
   reference songs can match the detection's Song / Call / Alarm / Flight Call
   label unless **Match reference songs to call type** is turned off.

The App stores settings and caches under `/data`. The default BirdNET-Go
address is `http://birdnet-go.local:8080`.

## Ingress

Ingress serves the same UI as a direct visit to port 8090. Frontend assets,
API calls, SSE, clips, and spectrograms use relative URLs so they keep working
behind `X-Ingress-Path`.
