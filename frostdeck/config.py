from __future__ import annotations

import colorsys
import json
import os
import shutil
import time
from pathlib import Path



VERSION = "2.4.0"
APP_NAME = "FROSTDECK"

# ---------- Default Configuration ----------
DEFAULT_URL = "http://192.168.1.207:8096"
DEFAULT_API_KEY = "addc4e1fe5bb48c6aae554056d4b1dbc"

DEFAULT_TI4_GAME = "pbd23940g"
DEFAULT_TI4_PLAYER = "AdmiralFrosty9"
TI4_API_TEMPLATE = "https://bot.asyncti4.com/api/public/game/{game_id}/web-data"

DEFAULT_G18_GAME = "276520"
DEFAULT_G18_PLAYER = "AdmiralFrosty9"
G18_API_TEMPLATE = "https://18xx.games/api/game/{game_id}"

DEFAULT_LAT = 35.7796
DEFAULT_LON = -78.6382

DEFAULT_WEATHER_ZIP = "27606"
ZIP_COORDS = {
    "27606": (35.7690, -78.6980, "27606 // Raleigh, NC"),
}
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"

DEFAULT_PROTON_HOST = "127.0.0.1"
DEFAULT_PROTON_PORT = 1143
DEFAULT_PROTON_USER = "iancdavis@protonmail.com"
DEFAULT_PROTON_PASS = "j_0-0_hNk2SB4v_URfMT0g"
PROTON_ITEMS = 8

BSKY_TRENDS_URL = "https://public.api.bsky.app/xrpc/app.bsky.unspecced.getTrendingTopics"
BSKY_TREND_LIMIT = 8

TRENDING_SOURCES = [
    ("hn", "Hacker News", "#fb923c"),
    ("lemmy", "Lemmy", "#4ade80"),
    ("mastodon", "Mastodon", "#a78bfa"),
    ("google", "Google Trends", "#60a5fa"),
    ("wiki", "Wikipedia", "#f8fafc"),
]
TRENDING_SOURCE_IDS = [s[0] for s in TRENDING_SOURCES]
TRENDING_PER_SOURCE = 4

DEFAULT_BSKY_HANDLE = "admiralfrosty.bsky.social"
DEFAULT_BSKY_APP_PASSWORD = "fpxu-4o7w-jqbk-6lzw"
BSKY_PDS = "https://bsky.social"

DEFAULT_REDDIT_FEED = (
    "https://www.reddit.com/message/unread/.rss"
    "?feed=4df4e9f8e33c69615939a8dbc31185187c974cf9&user=JohnBigBootey"
)

SOMAFM_STATIONS = [
    ("groovesalad", "Groove Salad", "https://ice1.somafm.com/groovesalad-128-mp3"),
    ("dronezone", "Drone Zone", "https://ice1.somafm.com/dronezone-128-mp3"),
    ("deepspaceone", "Deep Space One", "https://ice1.somafm.com/deepspaceone-128-mp3"),
    ("secretagent", "Secret Agent", "https://ice1.somafm.com/secretagent-128-mp3"),
    ("gsclassic", "Groove Salad Class", "https://ice1.somafm.com/gsclassic-128-mp3"),
    ("christmas", "Christmas Lounge", "https://ice1.somafm.com/christmas-128-mp3"),
    ("synphaera", "Synphaera Radio", "https://ice5.somafm.com/synphaera-128-mp3"),
]

FEEDS = [
    ("ARS", "Ars Technica", "https://feeds.arstechnica.com/arstechnica/index", "#4ade80"),
    ("VRG", "The Verge", "https://www.theverge.com/rss/index.xml", "#e879f9"),
    ("RPS", "Rock Paper Shotgun", "https://www.rockpapershotgun.com/feed", "#facc15"),
    ("404", "404 Media", "https://www.404media.co/rss/", "#22d3ee"),
    ("TD", "Techdirt", "https://www.techdirt.com/feed/", "#fb923c"),
]
PER_FEED = 12
UA = "Mozilla/5.0 (X11; Linux x86_64) frostdeck/2.0"

PANELS = [
    "clock",
    "sun-arc",
    "telemetry",
    "notifications",
    "sysinfo",
    "cpu",
    "gpu",
    "storage",
    "media",
    "notes",
    "ti4",
    "18xx",
    "protonmail",
    "signal",
    "weather",
    "jf-server",
    "jf-activity",
    "bsky",
    "trending",
    "rss",
]
MINIMAL_PANELS = [p for p in PANELS if p != "sun-arc"]
MINIMAL_DEFAULT = {"clock", "telemetry", "ti4", "media"}

# Which screen column (0 = left, 1 = middle, 2 = right) each panel lives in.
# The clock, sun arc and telemetry strip live in the fixed HUD at the top,
# so they have no column of their own.
HUD_PANELS = {"clock", "sun-arc", "telemetry"}
COLUMN_PANELS = [p for p in PANELS if p not in HUD_PANELS]
DEFAULT_COLUMNS = {
    "notifications": 0, "ti4": 0, "18xx": 0, "media": 0, "notes": 0,
    "cpu": 1, "sysinfo": 1, "storage": 1, "gpu": 1, "weather": 1, "jf-server": 1, "jf-activity": 1,
    "protonmail": 2, "signal": 2, "bsky": 2, "trending": 2, "rss": 2,
}
# Top-to-bottom stacking order inside whichever column a panel is assigned to.
DISPLAY_ORDER = [
    "notifications", "ti4", "18xx", "media", "notes",
    "cpu", "sysinfo", "storage", "gpu", "weather", "jf-server", "jf-activity",
    "protonmail", "signal", "bsky", "trending", "rss",
]
RESIZABLE_PANELS = list(COLUMN_PANELS)

# Manual panel heights (rows, including the frame). Missing = automatic height.
MIN_PANEL_HEIGHT = 3
MAX_PANEL_HEIGHT = 200


def sanitize_columns(raw) -> dict[str, int]:
    cols = dict(DEFAULT_COLUMNS)
    if isinstance(raw, dict):
        for p, c in raw.items():
            if p in cols and isinstance(c, int) and not isinstance(c, bool) and 0 <= c <= 2:
                cols[p] = c
    return cols


def sanitize_heights(raw) -> dict[str, int]:
    out: dict[str, int] = {}
    if isinstance(raw, dict):
        for p, h in raw.items():
            if p in PANELS and isinstance(h, int) and not isinstance(h, bool):
                out[p] = max(MIN_PANEL_HEIGHT, min(MAX_PANEL_HEIGHT, h))
    return out


THEMES = {
    "deck": {"accent": "#22d3ee", "accent_dim": "#a78bfa", "warn": "#fbbf24", "bad": "#fb7185", "border": "#0e7490"},
    "green": {"accent": "#4ade80", "accent_dim": "#16a34a", "warn": "#facc15", "bad": "#f87171", "border": "#22c55e"},
    "blue": {"accent": "#60a5fa", "accent_dim": "#2563eb", "warn": "#fde047", "bad": "#f87171", "border": "#3b82f6"},
    "red": {"accent": "#f87171", "accent_dim": "#dc2626", "warn": "#fde047", "bad": "#ffffff", "border": "#ef4444"},
    "white": {"accent": "#f8fafc", "accent_dim": "#cbd5e1", "warn": "#fde047", "bad": "#f87171", "border": "#94a3b8"},
    "teal": {"accent": "#2dd4bf", "accent_dim": "#14b8a6", "warn": "#fde047", "bad": "#f87171", "border": "#14b8a6"},
    "purple": {"accent": "#e879f9", "accent_dim": "#c026d3", "warn": "#fde047", "bad": "#f87171", "border": "#d946ef"},
    "trip": {"accent": "#e879f9", "accent_dim": "#a855f7", "warn": "#fde047", "bad": "#f87171", "border": "#c026d3"},
}
THEME_ORDER = list(THEMES)

_CONFIG_ROOT = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
CONFIG_DIR = _CONFIG_ROOT / "frostdeck"
LEGACY_CONFIG_DIR = _CONFIG_ROOT / "frostdash_desktop"
OPTIONS_FILE = CONFIG_DIR / "options.json"
THEME_FILE = CONFIG_DIR / "theme"


def migrate_legacy_config() -> None:
    """One-time copy of FrostDash settings into the FrostDeck config folder."""
    if CONFIG_DIR.exists() or not LEGACY_CONFIG_DIR.is_dir():
        return
    try:
        shutil.copytree(LEGACY_CONFIG_DIR, CONFIG_DIR)
    except OSError:
        pass


def _hsv_hex(h: float, s: float, v: float) -> str:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"


def get_theme_palette(theme_name: str, trip_period: float = 120.0) -> dict:
    base = dict(THEMES.get(theme_name, THEMES["green"]))
    if theme_name == "trip":
        h = (time.time() % max(10.0, trip_period)) / max(10.0, trip_period)
        accent = _hsv_hex(h, 0.70, 1.0)
        border = _hsv_hex(h, 0.80, 0.85)
        base.update(
            accent=accent,
            accent_dim=border,
            border=border,
            warn=_hsv_hex(h + 0.5, 0.70, 1.0),
        )
    return base


def load_saved_options() -> dict:
    try:
        raw = json.loads(OPTIONS_FILE.read_text())
        if isinstance(raw, dict):
            return raw
    except (OSError, ValueError, TypeError):
        pass
    return {}


def save_options(
    enabled: set[str],
    minimal: bool,
    minimal_panels: set[str],
    columns: dict[str, int] | None = None,
    heights: dict[str, int] | None = None,
    trending_sources: set[str] | None = None,
) -> None:
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        payload = {
            "enabled": [p for p in PANELS if p in enabled],
            "minimal": bool(minimal),
            "minimal_panels": [p for p in PANELS if p in minimal_panels],
            "columns": sanitize_columns(columns),
            "heights": sanitize_heights(heights),
            "trending_sources": [
                s for s in TRENDING_SOURCE_IDS if trending_sources is None or s in trending_sources
            ],
            "known": list(PANELS),
        }
        OPTIONS_FILE.write_text(json.dumps(payload, indent=2) + "\n")
    except OSError:
        pass


def load_theme() -> str:
    try:
        val = THEME_FILE.read_text().strip()
        return val if val in THEMES else "deck"
    except OSError:
        return "deck"


def save_theme(name: str) -> None:
    if name not in THEMES:
        return
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        THEME_FILE.write_text(name + "\n")
    except OSError:
        pass
