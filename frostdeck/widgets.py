from __future__ import annotations

import time
from rich.align import Align
from rich.cells import cell_len
from rich.segment import Segment
from rich.style import Style
from rich.text import Text

from .fonts import BIG_FONT, SMALL_FONT, big_text_rows
from .notes import notes_cell_width, notes_display_char


# ---------- Rich TUI Renderer ----------
class BigClock:
    """Large block-digit clock that picks the biggest font fitting the panel width."""

    def __init__(self, clock_str: str, color: str, dim: str, fonts: tuple | None = None, align: str = "center"):
        hms, _, ampm = clock_str.partition(" ")
        self.fonts = fonts or (BIG_FONT, SMALL_FONT)
        self.align = align
        self.hms = hms
        self.ampm = ampm
        self.color = color
        self.dim = dim

    def __rich_console__(self, console, options):
        width = options.max_width
        for font in self.fonts:
            rows = big_text_rows(self.hms, font)
            body_w = max(cell_len(r) for r in rows)
            suffix_w = (len(self.ampm) + 1) if self.ampm else 0
            if body_w + suffix_w <= width:
                pad = " " * (max(0, (width - body_w - suffix_w) // 2) if self.align == "center" else 1)
                for i, r in enumerate(rows):
                    line = Text(pad, no_wrap=True)
                    line.append(r.ljust(body_w), style=f"bold {self.color}")
                    if self.ampm:
                        line.append(" " + (self.ampm if i == 0 else " " * len(self.ampm)), style=f"bold {self.dim}")
                    yield line
                return
        yield Align.center(Text(f"{self.hms} {self.ampm}".strip(), style=f"bold {self.color}"))


def load_color(pct, pal: dict) -> str:
    """Gauge colour ramps accent -> amber -> red as load rises."""
    try:
        v = float(pct)
    except (TypeError, ValueError):
        return pal["accent"]
    if v >= 90:
        return pal["bad"]
    if v >= 70:
        return pal["warn"]
    return pal["accent"]


class SegGauge:
    """Segmented ▰▱ gauge that stretches to the available width, with a value label on the right."""

    def __init__(self, pct, label: str, pal: dict):
        self.pct = pct
        self.label = label
        self.pal = pal

    def __rich_console__(self, console, options):
        width = max(4, options.max_width)
        lab = f" {self.label}" if self.label else ""
        bar_w = max(3, width - cell_len(lab))
        ratio = 0.0 if self.pct is None else max(0.0, min(1.0, float(self.pct) / 100.0))
        filled = int(round(ratio * bar_w))
        col = load_color(self.pct, self.pal)
        t = Text(no_wrap=True, overflow="crop")
        t.append("▰" * filled, style=Style(color=col, bold=True))
        t.append("▱" * (bar_w - filled), style=Style(color="#334155"))
        t.append(lab, style=Style(color=col, bold=True))
        yield t


def _trim_blank(line: list, left: bool = True) -> list:
    """Drop the invisible padding spaces at the ends of a rendered line, so it can be centered.

    Spaces that are visible (background colour) or clickable are kept."""

    def blank_edge(seg, strip) -> str | None:
        style = seg.style
        if style is not None and (style.bgcolor or "act" in style.meta or "notepos" in style.meta):
            return None
        return strip(seg.text, " ")

    segs = list(line)
    ends = [(-1, str.rstrip)] + ([(0, str.lstrip)] if left else [])
    for index, strip in ends:
        while segs:
            text = blank_edge(segs[index], strip)
            if text is None:
                break
            if text:
                segs[index] = Segment(text, segs[index].style)
                break
            segs.pop(index)
    return segs


class HudFrame:
    """Corner-bracket frame: ┏━ ◆ TITLE ┄┄┄┄ RIGHT ━┓ with bracket sides only near the corners.

    When `key` is set, the two bottom corners are drag handles for resizing the panel,
    and `height` (rows incl. frame) forces a fixed size: content is cropped with a
    "▾ N more" marker, or padded with blank rows."""

    def __init__(self, body, title: str, right: str, pal: dict, alert: bool = False,
                 scroll: str | None = None, minimal: bool = False,
                 key: str | None = None, height: int | None = None, on_height=None,
                 focused: bool = False, center_title: bool = False, center_block: bool = False):
        self.center_title = center_title
        self.center_block = center_block
        self.body = body
        self.title = title
        self.right = right
        self.pal = pal
        self.alert = alert
        self.scroll = scroll
        self.minimal = minimal
        self.key = key
        self.height = height
        self.on_height = on_height
        self.focused = focused

    def __rich_console__(self, console, options):
        pal = self.pal
        w = max(8, options.max_width)
        base = Style(meta={"scroll": self.scroll}) if self.scroll else Style()
        flash_on = self.alert and int(time.time()) % 2 == 0
        if self.alert:
            edge_col = pal["warn"] if flash_on else pal["bad"]
        elif self.focused:
            edge_col = pal["accent"]
        else:
            edge_col = pal["border"]
        edge = base + Style(color=edge_col, bold=True)
        dim = base + Style(color=edge_col if (self.alert or self.focused) else "#1e293b")
        title_style = base + (Style(color="#0b0f14", bgcolor=pal["warn"], bold=True) if flash_on
                              else Style(color="#0b0f14", bgcolor=pal["accent"], bold=True) if self.focused
                              else Style(color=pal["warn"] if self.alert else pal["accent"], bold=True))
        right_style = base + Style(color=pal["accent_dim"])

        icon = "⚠" if self.alert else ("✎" if self.focused else "◆")
        title = f" {icon} {self.title} "
        right = f" {self.right} " if self.right else ""
        top_l, top_r = ("  ", "  ") if self.minimal else ("┏━", "━┓")
        avail = w - cell_len(top_l) - cell_len(top_r)
        if cell_len(title) > avail:
            title = title[:max(0, avail - 1)] + "…" if avail > 1 else ""
            right = ""
        elif cell_len(title) + cell_len(right) > avail:
            right = ""
        fill = max(0, avail - cell_len(title) - cell_len(right))
        top = Text(no_wrap=True, overflow="crop")
        if self.minimal:
            top.append(title.strip(), style=title_style)
            yield Align.center(top, width=w)
        else:
            lead = fill // 2 if self.center_title else 0
            top.append(top_l, style=edge)
            top.append("┄" * lead, style=dim)
            top.append(title, style=title_style)
            top.append("┄" * (fill - lead), style=dim)
            top.append(right, style=right_style)
            top.append(top_r, style=edge)
            yield from top.render(console, end="")
        yield Segment.line()

        inner = max(1, w - 4)
        lines = console.render_lines(self.body, options.update(width=inner, height=None), style=base, pad=True)
        has_bottom = not self.minimal
        if self.height:
            rows = max(1, self.height - 1 - (1 if has_bottom else 0))
            if len(lines) > rows:
                hidden = len(lines) - rows + 1
                more = Text(f"▾ {hidden} more", style=base + Style(color=pal["accent_dim"], italic=True),
                            no_wrap=True, overflow="crop", justify="right")
                lines = lines[:rows - 1] + console.render_lines(more, options.update(width=inner, height=None),
                                                                 style=base, pad=True)[:1]
            elif len(lines) < rows:
                blank = [Segment(" " * inner, base)]
                lines = list(lines) + [list(blank) for _ in range(rows - len(lines))]
        n = len(lines)
        if self.minimal:
            # Lists and editors move as one block (keeping their left edge); other lines center one by one.
            trimmed = [_trim_blank(line, left=not self.center_block) for line in lines]
            widths = [sum(cell_len(s.text) for s in line) for line in trimmed]
            block_pad = max(0, (w - max(widths, default=0)) // 2)
        for i, line in enumerate(lines):
            near_corner = i == 0 or i == n - 1
            side = "┃" if ((near_corner or self.focused) and not self.minimal) else ""
            if self.minimal:
                pad = block_pad if self.center_block else max(0, (w - widths[i]) // 2)
                yield Segment(" " * pad, base)
                yield from trimmed[i]
                yield Segment(" " * max(0, w - pad - widths[i]), base)
                yield Segment.line()
            else:
                yield Segment(side + " ", edge if side != "" else base)
                yield from line
                yield Segment(" " + side, edge if side != "" else base)
                yield Segment.line()

        if has_bottom:
            if self.key:
                grip_col = pal["warn"] if self.height else edge_col
                grip = base + Style(color=grip_col, bold=True,
                                    meta={"resize": self.key, "act": ("resize", self.key)})
                yield Segment("┗━◢" if self.height else "┗━━", grip)
                yield Segment(("━" if self.focused else " ") * max(0, w - 6), edge if self.focused else base)
                yield Segment("◣━┛" if self.height else "━━┛", grip)
            else:
                yield Segment("┗━━", edge)
                yield Segment(" " * max(0, w - 6), base)
                yield Segment("━━┛", edge)
            yield Segment.line()

        if self.key and self.on_height:
            self.on_height(self.key, 1 + n + (1 if has_bottom else 0))


class NotesView:
    """Renders the notes buffer: a status row, then word-wrapped text with a block cursor."""

    def __init__(self, ui, pal: dict, max_rows: int, fixed: bool):
        self.ui = ui
        self.pal = pal
        self.max_rows = max(1, max_rows)
        self.fixed = fixed

    def __rich_console__(self, console, options):
        ui, pal = self.ui, self.pal
        store = ui.state.notes
        editing = ui.notes_editing
        width = max(1, options.max_width)
        wrap_w = max(1, width - 1)
        ui.notes_width = wrap_w
        text = store.text
        rows = store.rows(wrap_w)
        cur_row = store.row_of(rows, store.cursor)
        n = len(rows)
        vis = self.max_rows if self.fixed else max(3, min(n, self.max_rows))
        ui.notes_vis = vis
        top = max(0, min(ui.notes_top, max(0, n - vis)))
        if editing and ui.notes_follow:
            if cur_row < top:
                top = cur_row
            elif cur_row >= top + vis:
                top = cur_row - vis + 1
        ui.notes_top = top

        status = Text(no_wrap=True, overflow="ellipsis")
        if editing:
            ln, col = store.line_col()
            status.append(" ✎ EDITING ", style=Style(color="#0b0f14", bgcolor=pal["accent"], bold=True))
            status.append(f" LN {ln} COL {col}", style=Style(color=pal["accent_dim"], bold=True))
            status.append(" • ESC / CLICK OUTSIDE = DONE", style=Style(color="#64748b"))
        else:
            status.append_text(ui._btn("✎ EDIT", ("notes_edit",), pal))
            status.append(" click the text to type", style=Style(color="#64748b"))
        above, below = top, max(0, n - (top + vis))
        if above or below:
            status.append(f"  ▲{above} ▼{below}", style=Style(color=pal["warn"]))
        yield status

        text_style = Style(color="#e2e8f0")
        cursor_style = Style(color="#0b0f14", bgcolor=pal["accent"], bold=True)
        if not text and not editing:
            ph = Text(f"◌ empty — click here to start typing. Saved to {store.path.name}", style=Style(color="#475569", italic=True))
            ph.stylize(Style(meta={"notepos": 0}))
            yield ph
            for _ in range(vis - 1):
                yield Text(" " * width, style=Style(meta={"notepos": 0}))
            return
        for r in range(top, top + vis):
            line = Text(no_wrap=True, overflow="crop")
            if r >= n:
                line.append(" " * width, style=Style(meta={"notepos": len(text)}))
                yield line
                continue
            s, e = rows[r]
            used = 0
            for i in range(s, e):
                ch = text[i]
                st = cursor_style if (editing and i == store.cursor) else text_style
                line.append(notes_display_char(ch), style=st + Style(meta={"notepos": i}))
                used += notes_cell_width(ch)
            pad = max(0, width - used)
            line_end = e == len(text) or text[e] == "\n"
            end_pos = e if line_end else max(s, e - 1)
            if pad:
                if editing and r == cur_row and store.cursor == e and line_end:
                    line.append(" ", style=cursor_style + Style(meta={"notepos": end_pos}))
                    pad -= 1
                line.append(" " * pad, style=Style(meta={"notepos": end_pos}))
            yield line


class _SunTrack:
    def __init__(self, ui, arc: dict, pal: dict):
        self.ui, self.arc, self.pal = ui, arc, pal

    def __rich_console__(self, console, options):
        yield self.ui._sun_track(self.arc, min(40, options.max_width), self.pal)
