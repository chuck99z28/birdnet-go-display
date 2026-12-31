# Contributing

Thanks for helping with `birdnet-go-display`.

## Before you start

- Read [README.md](README.md) and [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
- Keep the project independent of BirdNET and BirdNET-Go. Do not copy upstream
  source unless the license is compatible and attribution is included.

## Development

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
ruff check .
pytest
```

Optional Call Type extras: `pip install -e ".[call-type]"`.

## Pull requests

- Keep changes focused and include tests when behavior changes.
- Do not commit API keys, tokens, `.env` files, `/data`, model weights, audio
  clips, photos, private hostnames, or real home-network addresses.
- Use generic example hosts such as `http://birdnet-go.local:8080`.
- Demo detections must stay fictional.

## License

By contributing, you agree that your contributions are licensed under the MIT
License in [LICENSE](LICENSE).
