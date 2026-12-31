# Changelog

## 1.0.0

- First public release of the family-room BirdNET-Go display.

## 0.2.0-dev

- Live display, admin settings, Ingress support, and optional Call Type toggle.
- Bird cards keep natural photo and text proportions; extra rows scroll instead of shrinking to fit.
- Species photos fall back to Wikipedia and Wikimedia Commons with a policy-compliant User-Agent, and missing BirdNET-Go mic names stay hidden.
- First-ever and Rare cards pin to the front of the main grid with per-card Clear buttons; the reserved Special row is gone.
- Default display title is `birdnet-go-display`, still customizable in `/admin`.
- Optional Call Type is a real local BirdNET v2.4 embeddings + cosine k-NN classifier, still off by default, with admin status, rebuild, and a minimum-confidence control.
- Species photos from Wikipedia and Wikimedia Commons keep author and license on the overlay, and ND / unknown photo licenses are skipped.
- `/admin` can set a default source name when BirdNET-Go omits mic/source labels.
- Bird photos no longer show a relative-age pill; the Now badge and card timestamp remain.
- Static CSS/JS URLs are cache-busted with the app version, and `/static/` responses send `Cache-Control: no-cache`.
- When Call Type is on, reference-song playback can prefer a cached clip of the same call type, with an `/admin` toggle and per-type library counts.
