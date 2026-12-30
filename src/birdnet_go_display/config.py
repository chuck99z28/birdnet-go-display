"""Runtime configuration loaded from defaults, /data/config.json, then environment."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any

DEFAULT_DATA_DIR = Path("/data")
DEFAULT_CONFIG_FILENAME = "config.json"

# Safe blank / example defaults. No secrets, no personal hosts, no real keys.
DEFAULTS: dict[str, Any] = {
    "birdnet_url": "http://birdnet-go.local:8080",
    "xenocanto_api_key": "",
    "confidence_floor": 0.70,
    "new_window_hours": 12,
    "now_window_seconds": 90,
    "song_gap_seconds": 8,
    "song_max_seconds": 20,
    "quiet_hours_start": "22:00",
    "quiet_hours_end": "07:00",
    "volume": 0.60,
    "cache_max_mb": 350,
    "layout_density": "comfortable",
    "call_type_enabled": False,
    "mic_friendly_names": {},
    "host": "0.0.0.0",
    "port": 8090,
}

_ENV_MAP: dict[str, str] = {
    "BIRDNET_URL": "birdnet_url",
    "XENOCANTO_API_KEY": "xenocanto_api_key",
    "CONFIDENCE_FLOOR": "confidence_floor",
    "NEW_WINDOW_HOURS": "new_window_hours",
    "NOW_WINDOW_SECONDS": "now_window_seconds",
    "SONG_GAP_SECONDS": "song_gap_seconds",
    "SONG_MAX_SECONDS": "song_max_seconds",
    "QUIET_HOURS_START": "quiet_hours_start",
    "QUIET_HOURS_END": "quiet_hours_end",
    "VOLUME": "volume",
    "CACHE_MAX_MB": "cache_max_mb",
    "LAYOUT_DENSITY": "layout_density",
    "CALL_TYPE_ENABLED": "call_type_enabled",
    "HOST": "host",
    "PORT": "port",
}

_BOOL_FIELDS = {"call_type_enabled"}
_INT_FIELDS = {
    "new_window_hours",
    "now_window_seconds",
    "song_gap_seconds",
    "song_max_seconds",
    "cache_max_mb",
    "port",
}
_FLOAT_FIELDS = {"confidence_floor", "volume"}


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Resolved runtime settings for the display sidecar."""

    birdnet_url: str
    xenocanto_api_key: str
    confidence_floor: float
    new_window_hours: int
    now_window_seconds: int
    song_gap_seconds: int
    song_max_seconds: int
    quiet_hours_start: str
    quiet_hours_end: str
    volume: float
    cache_max_mb: int
    layout_density: str
    call_type_enabled: bool
    mic_friendly_names: dict[str, str]
    host: str
    port: int
    data_dir: Path
    config_path: Path

    def public_dict(self) -> dict[str, Any]:
        """Return settings safe to expose on placeholder pages (API key redacted)."""
        payload = asdict(self)
        payload["data_dir"] = str(self.data_dir)
        payload["config_path"] = str(self.config_path)
        payload["xenocanto_api_key"] = "set" if self.xenocanto_api_key else ""
        return payload


def default_config_path(data_dir: Path | None = None) -> Path:
    root = data_dir if data_dir is not None else DEFAULT_DATA_DIR
    return root / DEFAULT_CONFIG_FILENAME


def load_config(
    *,
    config_path: Path | None = None,
    data_dir: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> AppConfig:
    """Load config: built-in defaults, then JSON file, then environment overrides."""
    env = os.environ if environ is None else environ
    resolved_data_dir = Path(env.get("DATA_DIR", str(data_dir or DEFAULT_DATA_DIR)))
    resolved_path = Path(
        env.get("CONFIG_PATH", str(config_path or default_config_path(resolved_data_dir)))
    )

    values: dict[str, Any] = dict(DEFAULTS)
    file_values = _read_config_file(resolved_path)
    values.update(_coerce_known_fields(file_values))
    values.update(_env_overrides(env))

    names = values.get("mic_friendly_names") or {}
    if not isinstance(names, dict):
        names = {}
    values["mic_friendly_names"] = {str(k): str(v) for k, v in names.items()}

    known = {item.name for item in fields(AppConfig)}
    filtered = {key: values[key] for key in DEFAULTS if key in known}
    return AppConfig(
        **filtered,
        data_dir=resolved_data_dir,
        config_path=resolved_path,
    )


def with_overrides(config: AppConfig, **changes: Any) -> AppConfig:
    """Return a copy of *config* with selected fields replaced (tests / admin preview)."""
    return replace(config, **changes)


def _read_config_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _coerce_known_fields(raw: Mapping[str, Any]) -> dict[str, Any]:
    coerced: dict[str, Any] = {}
    for key, value in raw.items():
        if key not in DEFAULTS:
            continue
        coerced[key] = _coerce_value(key, value)
    return coerced


def _env_overrides(env: Mapping[str, str]) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    for env_name, field_name in _ENV_MAP.items():
        if env_name not in env:
            continue
        raw = env[env_name]
        if raw == "" and field_name != "xenocanto_api_key":
            continue
        overrides[field_name] = _coerce_value(field_name, raw)
    return overrides


def _coerce_value(field_name: str, value: Any) -> Any:
    if field_name in _BOOL_FIELDS:
        return _as_bool(value)
    if field_name in _INT_FIELDS:
        return int(value)
    if field_name in _FLOAT_FIELDS:
        return float(value)
    if field_name == "mic_friendly_names":
        return value if isinstance(value, dict) else {}
    return str(value) if value is not None else DEFAULTS[field_name]


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off", ""}:
        return False
    return False
