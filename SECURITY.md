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

- `/admin` has no built-in login. Keep the display on a trusted LAN, behind
  Home Assistant Ingress, or behind a reverse proxy that you control.
- Optional BirdNET-Go tokens and Xeno-canto API keys are stored in
  `/data/config.json`. Do not commit that file or expose `/data`.
- Do not publish port 8090 to the public internet without additional access
  control.
- Call Type model files are downloaded only after an explicit opt-in and live
  under `/data/models/`.
