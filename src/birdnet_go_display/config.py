"""Runtime configuration loaded from defaults, HA options, config.json, then env."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any

DEFAULT_DATA_DIR = Path("/data")
DEFAULT_CONFIG_FILENAME = "config.json"
HA_OPTIONS_FILENAME = "options.json"

# Safe blank / example defaults. No secrets, no personal hosts, no real keys.
DEFAULTS: dict[str, Any] = {
    "birdnet_url": "http://birdnet-go.local:8080",
    "birdnet_api_token": "",
    "xenocanto_api_key": "",
    "confidence_floor": 0.70,
    "new_window_hours": 12,
    "now_window_seconds": 90,
    "rare_return_months": 6,
    "song_cooldown_seconds": 180,
    "song_gap_seconds": 8,
    "song_max_seconds": 20,
    "song_max_queue": 6,
    "song_expiry_seconds": 900,
    "quiet_hours_start": "22:00",
    "quiet_hours_end": "07:00",
    "volume": 0.60,
    "cache_max_mb": 300,
    "photo_cache_max_mb": 80,
    "layout_columns": 0,
    "layout_density": "comfortable",
    "tile_size": "large",
    "max_recent_cards": 20,
    "font_scale": 1.0,
    "clock_24h": False,
    "call_type_enabled": False,
    "call_type_min_confidence": 0.45,
    "call_type_model_url": "",
    "match_song_to_call_type": True,
    "default_source_name": "",
    "demo_mode": False,
    "display_title": "birdnet-go-display",
    "mic_friendly_names": {},
    "host": "0.0.0.0",
    "port": 8090,
}

_ENV_MAP: dict[str, str] = {
    "BIRDNET_URL": "birdnet_url",
    "BIRDNET_API_TOKEN": "birdnet_api_token",
    "XENOCANTO_API_KEY": "xenocanto_api_key",
    "CONFIDENCE_FLOOR": "confidence_floor",
    "NEW_WINDOW_HOURS": "new_window_hours",
    "NOW_WINDOW_SECONDS": "now_window_seconds",
    "RARE_RETURN_MONTHS": "rare_return_months",
    "SONG_COOLDOWN_SECONDS": "song_cooldown_seconds",
    "SONG_GAP_SECONDS": "song_gap_seconds",
    "SONG_MAX_SECONDS": "song_max_seconds",
    "SONG_MAX_QUEUE": "song_max_queue",
    "SONG_EXPIRY_SECONDS": "song_expiry_seconds",
    "QUIET_HOURS_START": "quiet_hours_start",
    "QUIET_HOURS_END": "quiet_hours_end",
    "VOLUME": "volume",
    "CACHE_MAX_MB": "cache_max_mb",
    "PHOTO_CACHE_MAX_MB": "photo_cache_max_mb",
    "LAYOUT_COLUMNS": "layout_columns",
    "LAYOUT_DENSITY": "layout_density",
    "TILE_SIZE": "tile_size",
    "MAX_RECENT_CARDS": "max_recent_cards",
    "FONT_SCALE": "font_scale",
    "CLOCK_24H": "clock_24h",
    "CALL_TYPE_ENABLED": "call_type_enabled",
    "CALL_TYPE_MIN_CONFIDENCE": "call_type_min_confidence",
    "CALL_TYPE_MODEL_URL": "call_type_model_url",
    "MATCH_SONG_TO_CALL_TYPE": "match_song_to_call_type",
    "DEFAULT_SOURCE_NAME": "default_source_name",
    "DEMO_MODE": "demo_mode",
    "DISPLAY_TITLE": "display_title",
    "HOST": "host",
    "PORT": "port",
}

_BOOL_FIELDS = {"call_type_enabled", "demo_mode", "clock_24h", "match_song_to_call_type"}
_INT_FIELDS = {
    "new_window_hours",
    "now_window_seconds",
    "rare_return_months",
    "song_cooldown_seconds",
    "song_gap_seconds",
    "song_max_seconds",
    "song_max_queue",
    "song_expiry_seconds",
    "cache_max_mb",
    "photo_cache_max_mb",
    "layout_columns",
    "max_recent_cards",
    "port",
}
_FLOAT_FIELDS = {"confidence_floor", "volume", "font_scale", "call_type_min_confidence"}
_SECRET_FIELDS = {"birdnet_api_token", "xenocanto_api_key"}
_TILE_SIZES = {"small", "medium", "large"}
_LAYOUT_DENSITIES = {"compact", "comfortable", "roomy"}


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Resolved runtime settings for the display sidecar."""

    birdnet_url: str
    birdnet_api_token: str
    xenocanto_api_key: str
    confidence_floor: float
    new_window_hours: int
    now_window_seconds: int
    rare_return_months: int
    song_cooldown_seconds: int
    song_gap_seconds: int
    song_max_seconds: int
    song_max_queue: int
    song_expiry_seconds: int
    quiet_hours_start: str
    quiet_hours_end: str
    volume: float
    cache_max_mb: int
    photo_cache_max_mb: int
    layout_columns: int
    layout_density: str
    tile_size: str
    max_recent_cards: int
    font_scale: float
    clock_24h: bool
    call_type_enabled: bool
    call_type_min_confidence: float
    call_type_model_url: str
    match_song_to_call_type: bool
    default_source_name: str
    demo_mode: bool
    display_title: str
    mic_friendly_names: dict[str, str]
    host: str
    port: int
    data_dir: Path
    config_path: Path

    def public_dict(self) -> dict[str, Any]:
        """Return settings safe to expose to the UI (secrets redacted)."""
        payload = asdict(self)
        payload["data_dir"] = str(self.data_dir)
        payload["config_path"] = str(self.config_path)
        payload["birdnet_api_token"] = "set" if self.birdnet_api_token else ""
        payload["xenocanto_api_key"] = "set" if self.xenocanto_api_key else ""
        payload["birdnet_api_token_set"] = bool(self.birdnet_api_token)
        payload["xenocanto_api_key_set"] = bool(self.xenocanto_api_key)
        return payload

    def persistable_dict(self) -> dict[str, Any]:
        """Return values written to /data/config.json."""
        payload = asdict(self)
        payload.pop("data_dir", None)
        payload.pop("config_path", None)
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
    """Load config: defaults, HA options.json, config.json, then environment."""
    env = os.environ if environ is None else environ
    resolved_data_dir = Path(env.get("DATA_DIR", str(data_dir or DEFAULT_DATA_DIR)))
    resolved_path = Path(
        env.get("CONFIG_PATH", str(config_path or default_config_path(resolved_data_dir)))
    )

    values: dict[str, Any] = dict(DEFAULTS)
    values.update(_coerce_known_fields(_read_config_file(resolved_data_dir / HA_OPTIONS_FILENAME)))
    values.update(_coerce_known_fields(_read_config_file(resolved_path)))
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


def save_config(config: AppConfig, updates: Mapping[str, Any] | None = None) -> AppConfig:
    """Merge *updates* into config.json and return the reloaded config."""
    current = config.persistable_dict()
    if updates:
        incoming = dict(updates)
        if _as_bool(incoming.pop("clear_birdnet_api_token", False)):
            current["birdnet_api_token"] = ""
            incoming.pop("birdnet_api_token", None)
        if _as_bool(incoming.pop("clear_xenocanto_api_key", False)):
            current["xenocanto_api_key"] = ""
            incoming.pop("xenocanto_api_key", None)
        for secret in _SECRET_FIELDS:
            value = incoming.get(secret)
            if value in {None, "", "set"}:
                incoming.pop(secret, None)
        current.update(_coerce_known_fields(incoming))
        names = current.get("mic_friendly_names") or {}
        if isinstance(names, str):
            names = _parse_name_map(names)
        if not isinstance(names, dict):
            names = {}
        current["mic_friendly_names"] = {str(k): str(v) for k, v in names.items() if str(k).strip()}

    config.data_dir.mkdir(parents=True, exist_ok=True)
    config.config_path.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
    return load_config(config_path=config.config_path, data_dir=config.data_dir)


def with_overrides(config: AppConfig, **changes: Any) -> AppConfig:
    """Return a copy of *config* with selected fields replaced (tests / admin preview)."""
    return replace(config, **changes)


def friendly_source_name(config: AppConfig, source: str) -> str:
    text = str(source or "").strip()
    if not text or text.lower() == "unknown source":
        fallback = str(config.default_source_name or "").strip()
        if not fallback or fallback.lower() == "unknown source":
            return ""
        return fallback
    mapped = config.mic_friendly_names.get(text)
    return mapped if mapped else text


def _parse_name_map(raw: str) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for line in raw.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if key:
            mapping[key] = value
    return mapping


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
        if raw == "" and field_name not in _SECRET_FIELDS:
            continue
        overrides[field_name] = _coerce_value(field_name, raw)
    return overrides


def _coerce_value(field_name: str, value: Any) -> Any:
    if field_name in _BOOL_FIELDS:
        return _as_bool(value)
    if field_name in _INT_FIELDS:
        number = int(float(value))
        if field_name == "max_recent_cards":
            return min(100, max(1, number))
        return number
    if field_name in _FLOAT_FIELDS:
        number = float(value)
        if field_name == "call_type_min_confidence":
            return min(0.90, max(0.20, number))
        return number
    if field_name == "mic_friendly_names":
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            return _parse_name_map(value)
        return {}
    if field_name == "tile_size":
        text = str(value).strip().lower() if value is not None else ""
        return text if text in _TILE_SIZES else DEFAULTS["tile_size"]
    if field_name == "layout_density":
        text = str(value).strip().lower() if value is not None else ""
        return text if text in _LAYOUT_DENSITIES else DEFAULTS["layout_density"]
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
