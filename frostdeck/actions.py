from __future__ import annotations

import os
import threading

from .config import (
    COLUMN_PANELS,
    DEFAULT_COLUMNS,
    DISPLAY_ORDER,
    MAX_PANEL_HEIGHT,
    MINIMAL_DEFAULT,
    MINIMAL_PANELS,
    MIN_PANEL_HEIGHT,
    PANELS,
    SOMAFM_STATIONS,
    THEME_ORDER,
    TRENDING_SOURCE_IDS,
    save_options,
    save_theme,
)
from .media import control_local_media
from .util import fmt_secs, open_in_browser


class ActionsMixin:
    # ---------- Actions ----------
    def _refresh_payload(self) -> None:
        self.payload = self.state.build_payload()

    def _save_opts(self) -> None:
        save_options(
            self.state.enabled,
            self.state.minimal,
            self.state.minimal_panels,
            self.state.columns,
            self.state.heights,
            self.state.trending_sources,
        )

    def _set_height(self, key: str, rows: int | None) -> None:
        s = self.state
        with s.lock:
            if rows is None:
                s.heights.pop(key, None)
            else:
                s.heights[key] = max(MIN_PANEL_HEIGHT, min(MAX_PANEL_HEIGHT, int(rows)))

    def _ensure_panel_order(self) -> list[str]:
        order = getattr(self, "panel_order", None)
        if not isinstance(order, list) or not order:
            order = list(DISPLAY_ORDER)
            self.panel_order = order
        return order

    def _ensure_minimized_set(self) -> set[str]:
        mset = getattr(self, "minimized_panels", None)
        if not isinstance(mset, set):
            mset = set(mset) if isinstance(mset, (list, tuple)) else set()
            self.minimized_panels = mset
        return mset

    def _toggle_panel_minimize(self, key: str) -> None:
        if not key:
            return
        mset = self._ensure_minimized_set()
        if key in mset:
            mset.remove(key)
            self.state.notify(f"{key}: restored")
        else:
            mset.add(key)
            self.state.notify(f"{key}: minimized")

    def _target_column_for_x(self, x: int) -> int:
        w = max(1, int(getattr(self, "size", (120, 40))[0]))
        col_w = max(1.0, w / 3.0)
        return max(0, min(2, int(x // col_w)))

    def _move_panel_to(self, key: str, target_col: int, target_key: str | None = None) -> None:
        if not key:
            return
        order = self._ensure_panel_order()
        if key not in order:
            order.append(key)
        with self.state.lock:
            self.state.columns[key] = max(0, min(2, int(target_col)))
        order.remove(key)
        if target_key and target_key != key and target_key in order:
            idx = order.index(target_key)
            order.insert(idx, key)
        else:
            col_slots = getattr(self, "_col_slots", [[], [], []])
            col_list = col_slots[target_col] if 0 <= target_col < len(col_slots) else []
            if col_list and col_list[-1] in order:
                idx = order.index(col_list[-1]) + 1
                order.insert(idx, key)
            else:
                order.append(key)
        self.panel_order = order
        self._save_opts()

    def _dispatch(self, act: tuple) -> None:
        s = self.state
        kind = act[0]
        if kind == "quit":
            self.running = False
        elif kind == "opt":
            self.options_open = not self.options_open
        elif kind == "mode":
            with s.lock:
                s.minimal = not s.minimal
                self._save_opts()
            s.notify(f"mode: {'minimal' if s.minimal else 'full'}")
        elif kind == "mode_set":
            with s.lock:
                s.minimal = bool(act[1])
                self._save_opts()
            s.notify(f"mode: {'minimal' if s.minimal else 'full'}")
        elif kind == "theme":
            with s.lock:
                s.theme = THEME_ORDER[(THEME_ORDER.index(s.theme) + 1) % len(THEME_ORDER)]
                save_theme(s.theme)
            s.notify(f"theme: {s.theme}")
        elif kind == "theme_set":
            with s.lock:
                s.theme = act[1]
                save_theme(s.theme)
            s.notify(f"theme: {s.theme}")
        elif kind == "trend_src":
            sid = act[1]
            if sid in TRENDING_SOURCE_IDS:
                with s.lock:
                    s.trending_sources.symmetric_difference_update({sid})
                    self._save_opts()
                self.trending_offset = 0
                state_txt = "enabled" if sid in s.trending_sources else "disabled"
                s.notify(f"trending {sid}: {state_txt}")
        elif kind == "pfull":
            with s.lock:
                s.enabled.symmetric_difference_update({act[1]})
                self._save_opts()
        elif kind == "pmin":
            with s.lock:
                s.minimal_panels.symmetric_difference_update({act[1]})
                self._save_opts()
        elif kind == "pcol":
            _, panel, col = act
            if panel in COLUMN_PANELS and 0 <= int(col) <= 2:
                with s.lock:
                    s.columns[panel] = int(col)
                    self._save_opts()
                s.notify(f"{panel} -> column {int(col) + 1}")
        elif kind == "panel_minimize_toggle" and len(act) >= 2:
            self._toggle_panel_minimize(str(act[1]))
        elif kind == "panel_drag_start" and len(act) >= 2:
            key = str(act[1])
            self.panel_drag = {"key": key, "col": s.columns.get(key, DEFAULT_COLUMNS.get(key, 0))}
            s.notify(f"dragging {key} (release over target)")
        elif kind == "resize_reset":
            self._set_height(act[1], None)
            with s.lock:
                self._save_opts()
            s.notify(f"{act[1]}: auto height")
        elif kind == "opt_sizes_reset":
            with s.lock:
                s.heights = {}
                self._save_opts()
            s.notify("panel sizes reset")
        elif kind == "opt_all":
            with s.lock:
                s.enabled = set(PANELS)
                self._save_opts()
            s.notify("all panels enabled")
        elif kind == "opt_cols_reset":
            with s.lock:
                s.columns = dict(DEFAULT_COLUMNS)
                self._save_opts()
            s.notify("columns reset")
        elif kind == "opt_reset":
            with s.lock:
                s.enabled = set(PANELS)
                self.minimized_panels = set()
                self.panel_order = list(DISPLAY_ORDER)
                s.minimal_panels = set(MINIMAL_DEFAULT)
                s.columns = dict(DEFAULT_COLUMNS)
                s.heights = {}
                s.trending_sources = set(TRENDING_SOURCE_IDS)
                self._save_opts()
            s.notify("options reset")
        elif kind == "radio":
            s.radio.toggle()
            s.notify("radio toggled")
        elif kind == "radio_stop":
            s.radio.stop()
            s.notify("radio stopped")
        elif kind == "volume_down":
            vol = s.radio.volume_down()
            s.notify(f"radio volume: {vol}%")
        elif kind == "volume_up":
            vol = s.radio.volume_up()
            s.notify(f"radio volume: {vol}%")
        elif kind == "toggle_mute":
            muted = s.radio.toggle_mute()
            s.notify("radio muted" if muted else f"radio unmuted ({s.radio.volume}%)")
        elif kind == "stations":
            self.stations_open = not self.stations_open
        elif kind == "station":
            idx = int(act[1])
            if 0 <= idx < len(SOMAFM_STATIONS):
                s.radio.select_station(idx, autoplay=True)
                s.notify(f"station: {SOMAFM_STATIONS[idx][1]}")
                self.stations_open = False
        elif kind == "media":
            _, action, player = act
            ok = control_local_media(action, player)
            if ok:
                s.media.trigger_refresh()
            s.notify(f"media: {action}" if ok else "media unavailable (install playerctl)")
        elif kind == "seek":
            _, player, secs = act
            ok = control_local_media("position", player, f"{float(secs):.1f}")
            if ok:
                s.media.trigger_refresh()
            s.notify(f"seek: {fmt_secs(float(secs))}" if ok else "seek unavailable")
        elif kind == "notes_edit":
            self._notes_focus(True)
        elif kind == "sig_filter":
            self.signal_filter = act[1] if act[1] in ("all", "dm", "groups") else "all"
            self.signal_offset = 0
        elif kind == "sig_seen":
            s.signal.mark_seen()
            s.notify("signal: marked seen (local only)")
        elif kind == "sig_open":
            self.signal_open = None if self.signal_open == act[1] else act[1]
        elif kind == "url":
            _ok, note = open_in_browser(act[1])
            s.notify(note)
        elif kind in ("proton_read", "proton_top"):
            msg_id = act[1] if kind == "proton_read" else None

            def worker():
                _ok, note = s.proton.mark_read(msg_id) if msg_id else s.proton.mark_top_read()
                s.notify(f"proton: {note}")
                self._request_redraw()

            threading.Thread(target=worker, daemon=True).start()
        self._refresh_payload()

    def _scroll(self, target: str, delta: int) -> bool:
        if target == "rss":
            self.rss_offset = max(0, self.rss_offset + delta)
            return True
        if target == "bsky":
            self.bsky_offset = max(0, self.bsky_offset + delta)
            return True
        if target == "trending":
            self.trending_offset = max(0, self.trending_offset + delta)
            return True
        if target == "signal":
            self.signal_offset = max(0, self.signal_offset + delta)
            return True
        if target == "notes":
            self.notes_top = max(0, self.notes_top + delta)
            self.notes_follow = False
            return True
        return False

    # ---------- Notes editing ----------
    def _notes_focus(self, on: bool) -> None:
        if on == self.notes_editing:
            return
        self.notes_editing = on
        self.notes_follow = True
        self._notes_last_cr = False
        if not on:
            store = self.state.notes
            if store.dirty:
                ok = store.maybe_save(force=True)
                self.state.notify(f"notes saved to {store.path.name}" if ok else f"notes: {store.error}")

    def _notes_key(self, key: str) -> None:
        store = self.state.notes
        was_cr, self._notes_last_cr = self._notes_last_cr, False
        self.notes_follow = True
        if key == "esc":
            self._notes_focus(False)
        elif key == "\r":
            store.insert("\n")
            self._notes_last_cr = True
        elif key == "\n":
            if not was_cr:
                store.insert("\n")
        elif key in ("\x7f", "\x08"):
            store.backspace()
        elif key == "\x17":
            store.delete_word_back()
        elif key == "delete":
            store.delete()
        elif key == "\t":
            store.insert("    ")
        elif key == "left":
            store.cursor = max(0, store.cursor - 1)
        elif key == "right":
            store.cursor = min(len(store.text), store.cursor + 1)
        elif key == "wordleft":
            store.cursor = store.word_left(store.cursor)
        elif key == "wordright":
            store.cursor = store.word_right(store.cursor)
        elif key == "up":
            store.move_rows(self.notes_width, -1)
        elif key == "down":
            store.move_rows(self.notes_width, 1)
        elif key == "pgup":
            store.move_rows(self.notes_width, -max(1, self.notes_vis - 1))
        elif key == "pgdn":
            store.move_rows(self.notes_width, max(1, self.notes_vis - 1))
        elif key == "home":
            store.cursor = store.line_bounds(store.cursor)[0]
        elif key == "end":
            store.cursor = store.line_bounds(store.cursor)[1]
        elif len(key) == 1 and key >= " " and key != "\x7f":
            store.insert(key)

    def _handle_key(self, key: str) -> None:
        if self.notes_editing and not self.drag:
            self._notes_key(key)
            return
        if getattr(self, "panel_drag", None) and key == "esc":
            self.panel_drag = None
            self.state.notify("panel move cancelled")
            self._refresh_payload()
            return
        if self.drag and key == "esc":
            self._set_height(self.drag["key"], self.drag["orig"])
            self.drag = None
            self._refresh_payload()
            return
        if self.options_open:
            n = len(PANELS)
            p = PANELS[self.opt_cursor]
            if key in ("esc", "o", "O"):
                self.options_open = False
            elif key in ("up", "k"):
                self.opt_cursor = (self.opt_cursor - 1) % n
            elif key in ("down", "j"):
                self.opt_cursor = (self.opt_cursor + 1) % n
            elif key in ("right", "\t"):
                self.opt_col = (self.opt_col + 1) % 3
            elif key in ("left", "btab"):
                self.opt_col = (self.opt_col - 1) % 3
            elif key in ("1", "2", "3"):
                self._dispatch(("pcol", p, int(key) - 1))
            elif key in (" ", "\r", "\n"):
                if self.opt_col == 0:
                    self._dispatch(("pfull", p))
                elif self.opt_col == 1 and p in MINIMAL_PANELS:
                    self._dispatch(("pmin", p))
                elif self.opt_col == 2 and p in COLUMN_PANELS:
                    with self.state.lock:
                        nxt = (self.state.columns.get(p, 0) + 1) % 3
                    self._dispatch(("pcol", p, nxt))
            elif key in ("q", "Q", "\x03"):
                self.running = False
            elif key in ("m", "M"):
                self._dispatch(("mode",))
            elif key in ("t", "T"):
                self._dispatch(("theme",))
            self._refresh_payload()
            return

        mapping = {
            "q": ("quit",), "Q": ("quit",), "\x03": ("quit",),
            "o": ("opt",), "O": ("opt",),
            "m": ("mode",), "M": ("mode",),
            "t": ("theme",), "T": ("theme",),
            "r": ("radio",), "R": ("radio",),
            "s": ("radio_stop",), "S": ("radio_stop",),
            "-": ("volume_down",), "_": ("volume_down",),
            "=": ("volume_up",), "+": ("volume_up",),
            "0": ("toggle_mute",),
            "p": ("media", "play-pause", ""), "P": ("media", "play-pause", ""),
            "[": ("media", "previous", ""),
            "]": ("media", "next", ""),
            "d": ("proton_top",), "D": ("proton_top",),
            "l": ("stations",), "L": ("stations",),
            "g": ("sig_seen",), "G": ("sig_seen",),
            "n": ("notes_edit",), "N": ("notes_edit",),
        }
        if key in mapping:
            self._dispatch(mapping[key])
        elif key == "esc" and self.stations_open:
            self.stations_open = False
        elif key.isdigit() and 1 <= int(key) <= min(9, len(SOMAFM_STATIONS)):
            self._dispatch(("station", int(key) - 1))

    def _handle_mouse(self, btn: int, x: int, y: int, pressed: bool) -> bool:
        code = btn & ~(4 | 8 | 16)
        meta = self._meta_at(x, y)

        pdrag = getattr(self, "panel_drag", None)
        if isinstance(pdrag, dict) and pdrag.get("key"):
            if code & 32:
                return False
            if code == 0 and not pressed:
                moving_key = pdrag["key"]
                self.panel_drag = None
                target_col = self._target_column_for_x(x)
                act = meta.get("act")
                target_key = act[1] if isinstance(act, (list, tuple)) and len(act) >= 2 and act[0] in ("panel_drag_start", "panel_minimize_toggle") else None
                self._move_panel_to(moving_key, target_col, target_key=target_key)
                self.state.notify(f"moved {moving_key} -> col {target_col + 1}")
                self._refresh_payload()
                return True

        if self.drag is not None:
            if code == 32:
                d = self.drag
                new_h = d["start_h"] + (y - d["start_y"])
                new_h = max(MIN_PANEL_HEIGHT, min(MAX_PANEL_HEIGHT, self.size[1] - 2, new_h))
                if new_h != self.state.heights.get(d["key"]):
                    self._set_height(d["key"], new_h)
                    self._refresh_payload()
                    return True
                return False
            if code == 0 and not pressed:
                key = self.drag["key"]
                self.drag = None
                with self.state.lock:
                    rows = self.state.heights.get(key)
                    self._save_opts()
                self.state.notify(f"{key}: {rows} rows" if rows else f"{key}: auto height")
                self._refresh_payload()
                return True
            if code & 32:
                return False

        if code & 64:
            if not pressed:
                return False
            delta = -1 if code == 64 else 1
            if self.options_open:
                self.opt_cursor = (self.opt_cursor + delta) % len(PANELS)
                return True
            return self._scroll(meta.get("scroll") or "", delta)
        if code & 32:
            act = meta.get("act")
            if act != self.hover_act:
                self.hover_act = act
                return True
            return False

        resize_key = meta.get("resize")
        if resize_key and pressed:
            if code == 0:
                cur = self.rendered_h.get(resize_key) or self.state.heights.get(resize_key) or MIN_PANEL_HEIGHT
                self.drag = {
                    "key": resize_key,
                    "start_y": y,
                    "start_h": cur,
                    "orig": self.state.heights.get(resize_key),
                }
                self._set_height(resize_key, cur)
                self._refresh_payload()
                return True
            if code == 2:
                self._dispatch(("resize_reset", resize_key))
                return True

        if code == 0 and pressed:
            in_notes = meta.get("scroll") == "notes" and not self.options_open
            if "notepos" in meta and in_notes:
                self._notes_focus(True)
                self.state.notes.cursor = max(0, min(len(self.state.notes.text), int(meta["notepos"])))
                self.notes_follow = True
                return True
            if in_notes and not meta.get("act"):
                self._notes_focus(True)
                return True
            if self.notes_editing and not in_notes:
                self._notes_focus(False)
                if not meta.get("act"):
                    return True
            act = meta.get("act")
            if act and act[0] != "resize":
                self._dispatch(tuple(act))
                return True
        return False

    def _request_redraw(self) -> None:
        wpipe = getattr(self, "_wpipe", None)
        if wpipe is not None:
            try:
                os.write(wpipe, b"r")
            except OSError:
                pass
