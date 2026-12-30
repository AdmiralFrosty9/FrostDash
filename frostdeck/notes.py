from __future__ import annotations

import os
import time
from pathlib import Path
from rich.cells import cell_len



# ---------- Notes (free-form text, saved next to this script) ----------
NOTES_FILENAME = "frostdeck_notes.txt"
NOTES_DEFAULT_PATH = Path(__file__).resolve().parent.parent / NOTES_FILENAME
NOTES_SAVE_IDLE = 1.0        # save this many seconds after the last keystroke...
NOTES_SAVE_MAX = 5.0         # ...or at least this often while typing continuously


def notes_wrap(text: str, width: int) -> list[tuple[int, int]]:
    """Word-wrap `text` into visual rows of at most `width` cells.

    Returns (start, end) character offsets per row; `end` excludes the newline."""
    width = max(1, width)
    rows: list[tuple[int, int]] = []
    pos = 0
    for line in text.split("\n"):
        n = len(line)
        if n == 0:
            rows.append((pos, pos))
        i = 0
        while i < n:
            w = 0
            j = i
            last_space = -1
            while j < n:
                cw = notes_cell_width(line[j])
                if w + cw > width:
                    break
                if line[j] == " ":
                    last_space = j
                w += cw
                j += 1
            if j < n and last_space >= i:
                j = last_space + 1           # break after the last space that fits
            if j == i:
                j = i + 1                    # a single glyph wider than the panel
            rows.append((pos + i, pos + j))
            i = j
        pos += n + 1
    return rows


def notes_cell_width(ch: str) -> int:
    if ch == "\t" or ch < " ":
        return 1
    return max(1, cell_len(ch))


def notes_display_char(ch: str) -> str:
    if ch == "\t":
        return " "
    if ch < " " or ch == "\x7f":
        return "·"
    return ch


class NotesStore:
    """In-memory notes buffer with cursor, autosave and external-change reload.

    The file is written atomically (temp file + rename) so a crash mid-save can
    never leave a half-written notes file behind."""

    def __init__(self, path: Path):
        self.path = Path(path).expanduser()
        self.text = ""
        self.cursor = 0
        self.dirty = False
        self.first_dirty_t = 0.0
        self.last_edit_t = 0.0
        self.saved_t = 0.0
        self.error: str | None = None
        self.version = 0
        self._mtime_ns: int | None = None
        self._wrap_cache: tuple[int, int, list] | None = None
        self.load()

    # ----- file I/O -----
    def load(self) -> None:
        try:
            raw = self.path.read_text(encoding="utf-8", errors="replace")
            self.text = raw.replace("\r\n", "\n").replace("\r", "\n")
            self._mtime_ns = self.path.stat().st_mtime_ns
            self.error = None
        except FileNotFoundError:
            self.text, self._mtime_ns = "", None
        except OSError as e:
            self.error = f"read failed: {e.strerror or e}"[:60]
        self.cursor = min(self.cursor, len(self.text))
        self.dirty = False
        self._bump()

    def save(self) -> bool:
        tmp = self.path.with_name(f".{self.path.name}.tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                f.write(self.text)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
            self._mtime_ns = self.path.stat().st_mtime_ns
            self.dirty = False
            self.saved_t = time.time()
            self.error = None
            return True
        except OSError as e:
            self.error = f"save failed: {e.strerror or e}"[:60]
            try:
                tmp.unlink()
            except OSError:
                pass
            return False

    def maybe_save(self, force: bool = False) -> bool:
        if not self.dirty:
            return False
        now = time.time()
        if force or now - self.last_edit_t >= NOTES_SAVE_IDLE or now - self.first_dirty_t >= NOTES_SAVE_MAX:
            return self.save()
        return False

    def check_external(self) -> bool:
        """Reload if the file was changed by another program (only when we have no unsaved edits)."""
        if self.dirty:
            return False
        try:
            m = self.path.stat().st_mtime_ns
        except OSError:
            return False
        if m != self._mtime_ns:
            self.load()
            return True
        return False

    # ----- editing -----
    def _bump(self) -> None:
        self.version += 1
        self._wrap_cache = None

    def _changed(self) -> None:
        now = time.time()
        if not self.dirty:
            self.first_dirty_t = now
        self.dirty = True
        self.last_edit_t = now
        self._bump()

    def insert(self, s: str) -> None:
        if not s:
            return
        c = self.cursor
        self.text = self.text[:c] + s + self.text[c:]
        self.cursor = c + len(s)
        self._changed()

    def backspace(self) -> None:
        if self.cursor > 0:
            c = self.cursor
            self.text = self.text[:c - 1] + self.text[c:]
            self.cursor = c - 1
            self._changed()

    def delete(self) -> None:
        if self.cursor < len(self.text):
            c = self.cursor
            self.text = self.text[:c] + self.text[c + 1:]
            self._changed()

    def delete_word_back(self) -> None:
        c = self.cursor
        i = self.word_left(c)
        if i < c:
            self.text = self.text[:i] + self.text[c:]
            self.cursor = i
            self._changed()

    def word_left(self, c: int) -> int:
        t = self.text
        while c > 0 and t[c - 1].isspace():
            c -= 1
        while c > 0 and not t[c - 1].isspace():
            c -= 1
        return c

    def word_right(self, c: int) -> int:
        t, n = self.text, len(self.text)
        while c < n and not t[c].isspace():
            c += 1
        while c < n and t[c].isspace():
            c += 1
        return c

    def line_bounds(self, c: int) -> tuple[int, int]:
        start = self.text.rfind("\n", 0, c) + 1
        end = self.text.find("\n", c)
        return start, (len(self.text) if end < 0 else end)

    def line_col(self) -> tuple[int, int]:
        c = self.cursor
        return self.text.count("\n", 0, c) + 1, c - (self.text.rfind("\n", 0, c) + 1) + 1

    def rows(self, width: int) -> list[tuple[int, int]]:
        if self._wrap_cache and self._wrap_cache[0] == self.version and self._wrap_cache[1] == width:
            return self._wrap_cache[2]
        rows = notes_wrap(self.text, width)
        self._wrap_cache = (self.version, width, rows)
        return rows

    def row_of(self, rows: list[tuple[int, int]], c: int) -> int:
        n = len(self.text)
        for i, (s, e) in enumerate(rows):
            if s <= c < e:
                return i
            if c == e and (e == n or self.text[e] == "\n"):
                return i
        return max(0, len(rows) - 1)

    def move_rows(self, width: int, delta: int) -> None:
        """Move the cursor up/down by visual rows, keeping the same screen column."""
        rows = self.rows(width)
        r = self.row_of(rows, self.cursor)
        s, _e = rows[r]
        col = sum(notes_cell_width(ch) for ch in self.text[s:self.cursor])
        t = max(0, min(len(rows) - 1, r + delta))
        if t == r:
            self.cursor = 0 if delta < 0 else len(self.text)
            return
        ts, te = rows[t]
        line_end = te == len(self.text) or self.text[te] == "\n"
        limit = te if line_end else max(ts, te - 1)
        c, w = ts, 0
        while c < limit and w + notes_cell_width(self.text[c]) <= col:
            w += notes_cell_width(self.text[c])
            c += 1
        self.cursor = c
