"""Creative Commons license helpers for reference-song filtering."""

from __future__ import annotations

import re
from urllib.parse import urlparse

ALLOWED_FAMILIES = {
    "CC0",
    "PD",
    "CC BY",
    "CC BY-SA",
    "CC BY-NC",
    "CC BY-NC-SA",
}

_ND_MARKERS = ("-nd", " nd", "noderiv", "no deriv", "noderivatives")


def normalize_license(raw: str | None) -> str:
    """Return a short license family such as 'CC BY-NC-SA' or 'CC0'."""
    if not raw:
        return ""
    text = str(raw).strip()
    lowered = text.lower()

    if "creativecommons.org" in lowered or lowered.startswith("http"):
        path = urlparse(text).path.lower()
        if "/publicdomain/zero/" in path or "/cc0" in path:
            return "CC0"
        if "/publicdomain/mark/" in path:
            return "PD"
        match = re.search(r"/licenses/([a-z0-9-]+)/", path)
        if match:
            return _family_from_tokens("CC " + match.group(1).replace("-", " ").upper())

    compact = re.sub(r"[^a-z0-9]+", " ", lowered).strip()
    if compact in {"cc0", "cc 0", "cc0 1 0", "public domain", "pd", "cc pd"}:
        return "CC0" if "cc0" in compact or compact == "cc 0" else "PD"
    if compact.startswith("cc0"):
        return "CC0"

    tokens = compact.replace("creative commons", "cc").upper()
    tokens = tokens.replace("ATTRIBUTION", "BY")
    return _family_from_tokens(tokens)


def is_nd_license(raw: str | None) -> bool:
    text = (raw or "").lower()
    family = normalize_license(raw)
    if "ND" in family.split("-") or family.endswith(" ND") or "-ND" in family:
        return True
    return any(marker in text for marker in _ND_MARKERS)


def is_allowed_license(raw: str | None) -> bool:
    """Accept only derivative-friendly families. ND is always rejected."""
    if is_nd_license(raw):
        return False
    family = normalize_license(raw)
    return family in ALLOWED_FAMILIES


def license_label(raw: str | None) -> str:
    family = normalize_license(raw)
    if not family:
        return "Unknown license"
    if family in {"CC0", "PD"}:
        return family
    version = _license_version(raw)
    return f"{family} {version}".strip()


def _family_from_tokens(tokens: str) -> str:
    upper = re.sub(r"\s+", " ", tokens.upper()).strip()
    upper = upper.replace("CC BY NC SA", "CC BY-NC-SA")
    upper = upper.replace("CC BY NC ND", "CC BY-NC-ND")
    upper = upper.replace("CC BY NC", "CC BY-NC")
    upper = upper.replace("CC BY SA", "CC BY-SA")
    upper = upper.replace("CC BY ND", "CC BY-ND")
    if upper in {"BY", "CC BY"}:
        return "CC BY"
    if "CC0" in upper:
        return "CC0"
    if upper in {"PD", "PUBLIC DOMAIN"}:
        return "PD"
    for family in (
        "CC BY-NC-SA",
        "CC BY-NC-ND",
        "CC BY-NC",
        "CC BY-SA",
        "CC BY-ND",
        "CC BY",
    ):
        if family in upper:
            return family
    return upper


def _license_version(raw: str | None) -> str:
    match = re.search(r"(\d+\.\d+)", raw or "")
    return match.group(1) if match else "4.0"
