# Security policy

## Supported versions

Security fixes land on the latest `main` branch. Pre-release tags may change
without notice.

## Reporting a vulnerability

Please report suspected vulnerabilities privately through GitHub Security
Advisories on this repository. Do not open a public issue for an unfixed
security problem.

Include:

- A short description of the issue
- Steps to reproduce
- The version or commit you tested
- Any suggested fix, if you have one

You should receive an acknowledgement after the report is reviewed.

## Deployment notes

- `/admin` has no password and no built-in login. Keep the display (port 8090
  and `/admin`) on your home network / LAN only.
- Never expose the display to the internet: no port-forward, and no public
  reverse proxy unless you put your own authentication in front.
- Home Assistant Ingress is fine on a trusted LAN. Optional BirdNET-Go tokens
  and Xeno-canto API keys are stored in `/data/config.json`. Do not commit that
  file or expose `/data`.
- Call Type model files are downloaded only after an explicit opt-in and live
  under `/data/models/`.
