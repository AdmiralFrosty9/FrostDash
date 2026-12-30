from __future__ import annotations

import os
import re
import select
import sys
from rich.style import Style



# ---------- Terminal I/O: xterm SGR mouse protocol (Konsole native) ----------
MOUSE_ON = "\x1b[?1000h\x1b[?1002h\x1b[?1003h\x1b[?1006h"
MOUSE_OFF = "\x1b[?1003l\x1b[?1002l\x1b[?1000l\x1b[?1006l"
TERM_ENTER = "\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[2J"
TERM_LEAVE = "\x1b[0m\x1b[?7h\x1b[?25h\x1b[?1049l"
HOVER_STYLE = Style(reverse=True)

_SGR_MOUSE_RE = re.compile(r"\x1b\[<(\d+);(\d+);(\d+)([Mm])")
_CSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_CSI_PARTIAL_RE = re.compile(r"\x1b(\[[0-9;<?]*)?\Z")
_KEYMAP = {
    "\x1b[A": "up", "\x1b[B": "down", "\x1b[C": "right", "\x1b[D": "left",
    "\x1bOA": "up", "\x1bOB": "down", "\x1bOC": "right", "\x1bOD": "left",
    "\x1b[H": "home", "\x1b[F": "end", "\x1bOH": "home", "\x1bOF": "end",
    "\x1b[1~": "home", "\x1b[4~": "end", "\x1b[7~": "home", "\x1b[8~": "end",
    "\x1b[3~": "delete", "\x1b[5~": "pgup", "\x1b[6~": "pgdn",
    "\x1b[1;5D": "wordleft", "\x1b[1;5C": "wordright",
    "\x1b[Z": "btab",
}


def parse_input(buf: str) -> tuple[list[tuple], str]:
    """Split raw terminal input into ('mouse', btn, x, y, pressed) / ('key', name) events.

    Returns (events, leftover) where leftover is an incomplete escape sequence."""
    events: list[tuple] = []
    i = 0
    n = len(buf)
    while i < n:
        ch = buf[i]
        if ch != "\x1b":
            events.append(("key", ch))
            i += 1
            continue
        m = _SGR_MOUSE_RE.match(buf, i)
        if m:
            events.append(("mouse", int(m.group(1)), int(m.group(2)) - 1, int(m.group(3)) - 1, m.group(4) == "M"))
            i = m.end()
            continue
        m = _CSI_RE.match(buf, i)
        if m:
            events.append(("key", _KEYMAP.get(m.group(), "")))
            i = m.end()
            continue
        if buf.startswith("\x1bO", i) and i + 2 < n:
            events.append(("key", _KEYMAP.get(buf[i:i + 3], "")))
            i += 3
            continue
        if _CSI_PARTIAL_RE.match(buf, i) or buf[i:] == "\x1bO":
            return events, buf[i:]
        events.append(("key", "esc"))
        i += 1
    return events, ""


def _term_write(data: str) -> None:
    raw = data.encode("utf-8", errors="replace")
    fd = sys.stdout.fileno()
    while raw:
        try:
            written = os.write(fd, raw)
        except BlockingIOError:
            select.select([], [fd], [], 0.1)
            continue
        raw = raw[written:]
