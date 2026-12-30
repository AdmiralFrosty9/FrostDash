# FROSTDECK

Run: `python3 run_frostdeck.py` (or `python3 -m frostdeck`). Install deps: `pip install -r requirements.txt`.
Full feature/setup notes are in the docstring of `frostdeck/__init__.py`.

| Module | Contents |
|---|---|
| `config.py` | constants, defaults, panel/column lists, themes, options + theme persistence |
| `util.py` | formatting helpers, `open_in_browser` |
| `solar.py` | sunrise/sunset + day-arc data |
| `weather.py` | Open-Meteo fetch + `WeatherPoller` |
| `media.py` | GPU poller, playerctl media, SomaFM radio |
| `games.py` | AsyncTI4 and 18xx pollers |
| `proton.py` | Proton Mail Bridge IMAP |
| `notifications.py` | Bluesky / Reddit notification clients |
| `notes.py` | `NotesStore` + wrapping helpers |
| `signal_feed.py` | read-only Signal (signal-cli) poller |
| `trends.py` | Bluesky trends + multi-source trending |
| `feeds.py` / `jellyfin.py` | RSS and Jellyfin pollers |
| `state.py` | `DashboardState` (owns all pollers, builds payload) |
| `fonts.py` / `terminal.py` | block fonts; raw terminal + mouse input parsing |
| `widgets.py` | BigClock, SegGauge, HudFrame, NotesView |
| `panels.py` | `PanelsMixin`: per-panel renderers |
| `options.py` | `OptionsMixin`: config screen |
| `layout.py` | `LayoutMixin`: layout, painting, hit-map |
| `actions.py` | `ActionsMixin`: clicks, keys, mouse, notes editing |
| `app.py` | `FrostDeckTUI` (combines mixins) + main loop |
| `cli.py` | argument parser + `main()` |
# FrostDash
