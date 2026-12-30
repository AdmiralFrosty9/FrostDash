from __future__ import annotations

import argparse
import os

from .app import FrostDeckTUI
from .config import (
    DEFAULT_API_KEY,
    DEFAULT_BSKY_APP_PASSWORD,
    DEFAULT_BSKY_HANDLE,
    DEFAULT_G18_GAME,
    DEFAULT_G18_PLAYER,
    DEFAULT_LAT,
    DEFAULT_LON,
    DEFAULT_PROTON_HOST,
    DEFAULT_PROTON_PASS,
    DEFAULT_PROTON_PORT,
    DEFAULT_PROTON_USER,
    DEFAULT_REDDIT_FEED,
    DEFAULT_TI4_GAME,
    DEFAULT_TI4_PLAYER,
    DEFAULT_URL,
    DEFAULT_WEATHER_ZIP,
    THEME_ORDER,
    VERSION,
    migrate_legacy_config,
)
from .notes import NOTES_FILENAME
from .state import DashboardState


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=f"FROSTDECK cyberdeck HUD v{VERSION}")
    ap.add_argument("--url", default=os.environ.get("JELLYFIN_URL", DEFAULT_URL))
    ap.add_argument("--api", "--key", dest="api", default=os.environ.get("JELLYFIN_API_KEY", DEFAULT_API_KEY))
    ap.add_argument("--jf-interval", type=float, default=5.0)
    ap.add_argument("--ti4-game", default=os.environ.get("TI4_GAME_ID", DEFAULT_TI4_GAME))
    ap.add_argument("--ti4-player", default=os.environ.get("TI4_PLAYER_NAME", DEFAULT_TI4_PLAYER))
    ap.add_argument("--ti4-interval", type=float, default=30.0)
    ap.add_argument("--g18-game", default=os.environ.get("G18_GAME_ID", DEFAULT_G18_GAME))
    ap.add_argument("--g18-player", default=os.environ.get("G18_PLAYER_NAME", DEFAULT_G18_PLAYER))
    ap.add_argument("--g18-interval", type=float, default=60.0)
    ap.add_argument("--proton-host", default=os.environ.get("PROTON_HOST", DEFAULT_PROTON_HOST))
    ap.add_argument("--proton-port", type=int, default=int(os.environ.get("PROTON_PORT", DEFAULT_PROTON_PORT)))
    ap.add_argument("--proton-user", default=os.environ.get("PROTON_USER", DEFAULT_PROTON_USER))
    ap.add_argument("--proton-pass", default=os.environ.get("PROTON_PASS", DEFAULT_PROTON_PASS))
    ap.add_argument("--proton-interval", type=float, default=60.0)
    ap.add_argument("--weather-zip", default=os.environ.get("FROSTDECK_WEATHER_ZIP") or os.environ.get("FROSTDASH_WEATHER_ZIP", DEFAULT_WEATHER_ZIP))
    ap.add_argument("--weather-interval", type=float, default=900.0)
    ap.add_argument("--lat", type=float, default=float(os.environ.get("FROSTDECK_LAT") or os.environ.get("FROSTDASH_LAT", DEFAULT_LAT)))
    ap.add_argument("--lon", type=float, default=float(os.environ.get("FROSTDECK_LON") or os.environ.get("FROSTDASH_LON", DEFAULT_LON)))
    ap.add_argument("--theme", choices=THEME_ORDER)
    ap.add_argument("--trip-period", type=float, default=120.0)
    ap.add_argument("--minimal", action="store_true", default=None)
    ap.add_argument("--rss-interval", type=float, default=900.0)
    ap.add_argument("--bsky-interval", type=float, default=900.0)
    ap.add_argument("--trends-interval", type=float, default=900.0)
    ap.add_argument("--lemmy-url", default=os.environ.get("LEMMY_URL", "https://lemmy.world"))
    ap.add_argument("--mastodon-url", default=os.environ.get("MASTODON_URL", "https://mastodon.social"))
    ap.add_argument("--trends-geo", default=os.environ.get("GOOGLE_TRENDS_GEO", "US"))
    ap.add_argument("--bsky-notif-interval", type=float, default=60.0)
    ap.add_argument("--reddit-interval", type=float, default=120.0)
    ap.add_argument("--bsky-handle", default=os.environ.get("BSKY_HANDLE", DEFAULT_BSKY_HANDLE))
    ap.add_argument("--bsky-password", default=os.environ.get("BSKY_APP_PASSWORD", DEFAULT_BSKY_APP_PASSWORD))
    ap.add_argument("--reddit-feed", default=os.environ.get("REDDIT_FEED_URL", DEFAULT_REDDIT_FEED))
    ap.add_argument("--notes-file", default=os.environ.get("FROSTDECK_NOTES", ""),
                    help=f"notes text file (default: {NOTES_FILENAME} next to this script)")
    ap.add_argument("--signal-url", default=os.environ.get("SIGNAL_HTTP_URL", "http://127.0.0.1:8080"),
                    help='signal-cli daemon HTTP endpoint ("" disables the Signal panel)')
    ap.add_argument("--signal-account", default=os.environ.get("SIGNAL_ACCOUNT", ""),
                    help="Signal number (E.164) when the daemon runs in multi-account mode")
    ap.add_argument("--signal-no-groups", action="store_true",
                    default=os.environ.get("SIGNAL_GROUPS", "1").strip().lower() in ("0", "false", "no", "off"),
                    help="hide group chats in the Signal panel")
    return ap


def main():
    args = build_parser().parse_args()
    migrate_legacy_config()
    state = DashboardState(args)
    FrostDeckTUI(state).run()

