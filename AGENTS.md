# AGENTS.md — FrostDeck TUI Guidelines

## Project Overview
- **App:** FrostDeck — Python / Rich terminal cyberdeck HUD dashboard.
- **Entrypoint:** `python run_frostdeck.py` (invokes `frostdeck.cli:main` -> `FrostDeckTUI`).
- **Core Modules (`frostdeck/`):**
  - `state.py` (`DashboardState`): Owns background pollers and passes state via `build_payload()`, including `"radio": self.radio.snapshot()`.
  - `panels.py` (`PanelsMixin`): Renders cards/panels via `_card()` -> `HudFrame`, `_render_media()`, and clickable widgets (`self._btn(...)`).
  - `layout.py` (`LayoutMixin`): Builds the 3-column layout, maintains `self.hit_map` in `_paint()`, handles hover styling (`HOVER_STYLE`), and manages custom ordering via `_ordered_display_keys()` and `self._col_slots`.
  - `actions.py` (`ActionsMixin`): Dispatches button/key actions (`_dispatch`, `_handle_key`, `_handle_mouse`), tracks panel drag/minimize state, and saves options (`_save_opts`).
  - `media.py`: `DesktopRadioPlayer` (SomaFM playback via `mpv`/`ffplay`/`cvlc`), `GpuPoller`, `LocalMediaPoller`.
  - `widgets.py`: Contains `HudFrame` and custom Rich renderables.

## UI & Behavior Conventions
1. **Radio Display & Controls**
   - Always render song/artist metadata (`title_display` / `artist_display`, falling back to `track_label`) in `_render_media()`.
   - Keep clickable volume controls (`-5%`, `Mute`/`Unmute` with current volume percentage, `+5%`) wired to `volume_down`, `toggle_mute`, and `volume_up` in `_dispatch()`.
   - Preserve matching keyboard shortcuts (`-`/`_` volume down, `=`/`+` volume up, `0` mute).

2. **Subtle Panel Dragging & Compact Minimize**
   - Do **not** add large `⠿ DRAG` header banners inside panels. Prefer subtle, border-only dragging via `HudFrame` outer frame metadata in `hit_map`.
   - Keep the minimize toggle compact (`[─]` / `[▢]`) and collapse minimized panels to a single compact line (`[min]`) with no extra blank padding.
   - Suppress panel-specific notifications when a panel is minimized (use a guard like `_notify_if_active(panel_key, msg)` before calling `self.state.notify()`).

3. **Jellyfin Configuration**
   - Keep Jellyfin pointing to `192.168.1.246` on its existing port (default `8096` unless overridden in `config.py` or environment).

## Code Safety & Verification
- **Always validate syntax** before finishing any edit:
  ```bash
  python -m compileall frostdeck run_frostdeck.py