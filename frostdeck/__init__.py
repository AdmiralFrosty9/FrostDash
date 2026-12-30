"""
FROSTDECK -- cyberdeck HUD dashboard for Konsole on KDE
Zero-flicker line-diff terminal HUD with full mouse + keyboard control.

Layout:
    * HUD banner: full-width block clock, date, sun arc, weather + node info
    * Telemetry strip: CPU / MEM / NET / GPU / TEMP / DISK tiles with
      segmented gauges (green -> amber -> red as load rises)
    * Three bracket-framed columns of panels (choose columns in Options)
    * Alerts (and "your turn" game panels) flash amber
    * COMMS // SIGNAL: read-only Signal messages (DMs + groups) from a local
      signal-cli daemon; never sends messages or read receipts
    * NOTES: click the panel and type; text autosaves to frostdeck_notes.txt
      in the same folder as this script (override with --notes-file)

Mouse:
    * Click header / footer buttons ([OPTIONS] [MODE] [THEME] [QUIT] ...)
    * Media panel: PREV / PLAY-PAUSE / NEXT buttons per player, click the
      progress bar to seek, radio PLAY/STOP and an expandable STATIONS menu
    * Options menu: click checkboxes to toggle panels (full + minimal sets),
      click [1][2][3] to choose which screen column a panel lives in,
      click a theme swatch, click [CLOSE] (or press Esc / o)
    * Bluesky trends, multi-source Trending + RSS headlines: click to open in
      your default browser (xdg-open / kde-open); mouse wheel scrolls lists
    * Proton panel: click [✓] to mark that message read
    * Drag a panel's bottom corner up/down to resize it; right-click the
      corner to return it to automatic height
    * Hold Shift while dragging to select text normally in Konsole

Setup:
    pip install rich requests feedparser psutil
    # Optional: playerctl (media buttons), mpv / ffplay / cvlc (SomaFM radio)
    # Links open with xdg-open (xdg-utils) or kde-open, both standard on KDE.

Signal panel (optional):
    1. Install signal-cli (github.com/AsamK/signal-cli/releases) and link it as a
       secondary device:   signal-cli link -n "FrostDeck"
       then scan the QR code in Signal on your phone (Settings > Linked Devices).
    2. Keep the daemon running (systemd user service, tmux, ...):
           signal-cli -a +1YOURNUMBER daemon --http 127.0.0.1:8080
       Do NOT add --send-read-receipts; the panel is meant to be read-only.
    3. FrostDeck connects to http://127.0.0.1:8080 by default. Override with
       --signal-url / SIGNAL_HTTP_URL, set --signal-account / SIGNAL_ACCOUNT in
       multi-account mode, --signal-no-groups to hide group chats, or
       --signal-url "" to turn the feature off.
    Message text is held in memory only; just a "seen up to" timestamp is saved.

Run in Konsole:
    python3 run_frostdeck.py   # or: python3 -m frostdeck
    konsole --fullscreen --hide-menubar --hide-tabbar -e python3 run_frostdeck.py   # or: python3 -m frostdeck

Settings live in ~/.config/frostdeck (copied once from ~/.config/frostdash_desktop).
"""

from .config import APP_NAME, VERSION

__all__ = ["APP_NAME", "VERSION"]
