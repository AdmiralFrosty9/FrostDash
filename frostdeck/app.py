from __future__ import annotations

import codecs
import math
import os
import select
import shutil
import signal
import sys
import termios
import time
import tty
from rich.console import Console

from .actions import ActionsMixin
from .layout import LayoutMixin
from .options import OptionsMixin
from .panels import PanelsMixin
from .state import DashboardState
from .terminal import (
    MOUSE_OFF,
    MOUSE_ON,
    TERM_ENTER,
    TERM_LEAVE,
    _term_write,
    parse_input,
)


class FrostDeckTUI(PanelsMixin, OptionsMixin, LayoutMixin, ActionsMixin):
    RSS_VISIBLE = 10
    TRENDING_VISIBLE = 10
    SIGNAL_VISIBLE = 6
    NOTES_AUTO_ROWS = 12

    def __init__(self, state: DashboardState):
        self.state = state
        self.console = Console(force_terminal=True, color_system="truecolor", legacy_windows=False)
        self.running = True
        self.payload: dict | None = None
        self.size = (80, 24)
        self.prev_lines: list[str] = []
        self.hit_map: list[list[tuple[int, int, dict]]] = []
        self.hover_act = None
        self.options_open = False
        self.opt_cursor = 0
        self.opt_col = 0
        self.rss_offset = 0
        self.bsky_offset = 0
        self.trending_offset = 0
        self.stations_open = False
        self.signal_offset = 0
        self.signal_filter = "all"
        self.signal_open: str | None = None
        self.notes_editing = False
        self.notes_top = 0
        self.notes_follow = True
        self.notes_width = 40
        self.notes_vis = 8
        self._notes_last_cr = False
        self.drag: dict | None = None
        self.rendered_h: dict[str, int] = {}
        self._cur_key: str | None = None

    # ---------- Main loop ----------
    def run(self):
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            print("frostdeck: needs an interactive terminal (run it inside Konsole).", file=sys.stderr)
            return
        fd = sys.stdin.fileno()
        old_attrs = termios.tcgetattr(fd)
        rpipe, wpipe = os.pipe()
        os.set_blocking(rpipe, False)
        self._wpipe = wpipe
        old_winch = signal.signal(signal.SIGWINCH, lambda *_: self._request_redraw())
        decoder = codecs.getincrementaldecoder("utf-8")(errors="ignore")
        buf = ""

        def _graceful_exit(*_):
            raise KeyboardInterrupt

        old_hup = signal.signal(signal.SIGHUP, _graceful_exit)
        old_term = signal.signal(signal.SIGTERM, _graceful_exit)
        try:
            tty.setcbreak(fd)
            _term_write(TERM_ENTER + MOUSE_ON)
            self.size = shutil.get_terminal_size((80, 24))
            self._refresh_payload()
            self._paint(full=True)
            next_tick = math.floor(time.time()) + 1.0
            while self.running:
                timeout = max(0.0, next_tick - time.time())
                if buf:
                    timeout = min(timeout, 0.05)
                rlist, _, _ = select.select([fd, rpipe], [], [], timeout)
                dirty = False
                full = False
                if rpipe in rlist:
                    try:
                        while os.read(rpipe, 1024):
                            pass
                    except BlockingIOError:
                        pass
                    dirty = True
                if fd in rlist:
                    data = os.read(fd, 4096)
                    if not data:
                        break
                    buf += decoder.decode(data)
                    events, buf = parse_input(buf)
                    for ev in events:
                        if ev[0] == "mouse":
                            dirty |= self._handle_mouse(*ev[1:])
                        else:
                            self._handle_key(ev[1])
                            dirty = True
                        if not self.running:
                            break
                elif buf and not rlist:
                    if buf == "\x1b":
                        self._handle_key("esc")
                        dirty = True
                    buf = ""
                if not self.running:
                    break
                notes = self.state.notes
                if notes.dirty and notes.maybe_save():
                    dirty = True
                now = time.time()
                if now >= next_tick:
                    if not self.notes_editing and notes.check_external():
                        self.state.notify("notes reloaded (file changed on disk)")
                    self._refresh_payload()
                    next_tick = math.floor(now) + 1.0
                    dirty = True
                new_size = shutil.get_terminal_size((80, 24))
                if tuple(new_size) != tuple(self.size):
                    self.size = new_size
                    self.prev_lines = []
                    dirty = full = True
                if dirty:
                    self._paint(full=full)
        except KeyboardInterrupt:
            pass
        finally:
            self.state.notes.maybe_save(force=True)
            try:
                _term_write(MOUSE_OFF + TERM_LEAVE)
                termios.tcsetattr(fd, termios.TCSADRAIN, old_attrs)
            except OSError:
                pass
            signal.signal(signal.SIGWINCH, old_winch)
            signal.signal(signal.SIGHUP, old_hup)
            signal.signal(signal.SIGTERM, old_term)
            self._wpipe = None
            os.close(rpipe)
            os.close(wpipe)
            self.state.radio.stop()
