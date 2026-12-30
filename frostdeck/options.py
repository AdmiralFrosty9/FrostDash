from __future__ import annotations

from rich import box
from rich.align import Align
from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .config import (
    APP_NAME,
    COLUMN_PANELS,
    DISPLAY_ORDER,
    MINIMAL_PANELS,
    OPTIONS_FILE,
    PANELS,
    RESIZABLE_PANELS,
    THEME_ORDER,
    TRENDING_SOURCES,
    get_theme_palette,
)


class OptionsMixin:
    # ---------- Options menu (mouse + keyboard) ----------
    def _render_options(self, st: dict, pal: dict) -> Panel:
        enabled = set(st["enabled"])
        min_set = set(st["minimal_panels"])
        columns = st["columns"]
        heights = st["heights"]
        active_srcs = set(st["trending_sources"])

        mode_row = Text("MODE   ", style="#64748b")
        mode_row.append_text(self._join([
            self._btn("FULL", ("mode_set", False), pal, active=not st["minimal"]),
            self._btn("MINIMAL", ("mode_set", True), pal, active=st["minimal"]),
        ]))

        theme_row = Text("THEME  ", style="#64748b")
        theme_btns = []
        for name in THEME_ORDER:
            swatch = get_theme_palette(name, self.state.trip_period)["accent"]
            theme_btns.append(self._btn(name.upper(), ("theme_set", name), pal,
                                        active=name == st["theme_name"], color=swatch))
        theme_row.append_text(self._join(theme_btns))

        trends_row = Text("TRENDS ", style="#64748b")
        trend_btns = []
        for sid, sname, scol in TRENDING_SOURCES:
            on = sid in active_srcs
            trend_btns.append(
                self._btn(f"{'x' if on else ' '} {sname.upper()}", ("trend_src", sid), pal,
                          active=on, color=scol if on else "#64748b")
            )
        trends_row.append_text(self._join(trend_btns))

        def panel_table(names: list[tuple[int, str]]) -> Table:
            t = Table(box=box.SIMPLE_HEAD, expand=True, padding=(0, 1), header_style=f"bold {pal['accent_dim']}",
                      border_style=pal["border"], show_edge=False)
            t.add_column("PANEL", ratio=1, no_wrap=True, overflow="ellipsis")
            t.add_column("FULL", justify="center", no_wrap=True)
            t.add_column("MIN", justify="center", no_wrap=True)
            t.add_column("COLUMN", justify="center", no_wrap=True)
            t.add_column("HEIGHT", justify="center", no_wrap=True)
            for idx, p in names:
                cur = idx == self.opt_cursor
                label = Text(("› " if cur else "  ") + p.upper(),
                             style=f"bold {pal['accent']}" if cur else "#cbd5e1")
                full_on = p in enabled
                full = self._btn("x" if full_on else " ", ("pfull", p), pal, active=cur and self.opt_col == 0,
                                 color=None if full_on else "#64748b")
                if p in MINIMAL_PANELS:
                    min_on = p in min_set
                    mini = self._btn("x" if min_on else " ", ("pmin", p), pal, active=cur and self.opt_col == 1,
                                     color=None if min_on else "#64748b")
                else:
                    mini = Text("—", style="#475569")
                if p in COLUMN_PANELS:
                    cur_col = columns.get(p, 0)
                    col_btns = []
                    for c in range(3):
                        selected = c == cur_col
                        col_btns.append(self._btn(
                            str(c + 1), ("pcol", p, c), pal, active=selected,
                            color=(pal["warn"] if (cur and self.opt_col == 2 and selected) else None) if selected else "#64748b",
                        ))
                    colcell = self._join(col_btns, sep="")
                else:
                    colcell = Text("HUD", style="#475569")
                if p in RESIZABLE_PANELS:
                    if p in heights:
                        hcell = self._btn(f"{heights[p]}↺", ("resize_reset", p), pal, color=pal["warn"])
                    else:
                        hcell = Text("auto", style="#64748b")
                else:
                    hcell = Text("—", style="#475569")
                t.add_row(label, full, mini, colcell, hcell)
            return t

        indexed = list(enumerate(PANELS))
        half = (len(indexed) + 1) // 2
        grid = Table.grid(expand=True, padding=(0, 2))
        grid.add_column(ratio=1)
        grid.add_column(ratio=1)
        grid.add_row(panel_table(indexed[:half]), panel_table(indexed[half:]))

        preview = Table.grid(expand=True, padding=(0, 2))
        for c in range(3):
            preview.add_column(ratio=1)
        cells = []
        for c in range(3):
            names = [p for p in DISPLAY_ORDER if columns.get(p) == c]
            cell = Text(f"COLUMN {c + 1}: ", style=f"bold {pal['accent_dim']}")
            cell.append(", ".join(n.upper() for n in names) or "(empty)", style="#94a3b8")
            cells.append(cell)
        preview.add_row(*cells)

        actions = self._join([
            self._btn("ALL PANELS ON", ("opt_all",), pal),
            self._btn("RESET COLUMNS", ("opt_cols_reset",), pal),
            self._btn("RESET SIZES", ("opt_sizes_reset",), pal),
            self._btn("RESET DEFAULTS", ("opt_reset",), pal),
            self._btn("CLOSE", ("opt",), pal, active=True),
        ], sep="  ")
        hint = Text("click to toggle / pick column • drag a panel's bottom corner to resize, right-click it for auto • "
                    "↑↓ select • ←→ field • space toggle • 1-3 set column • esc close",
                    style="#64748b", overflow="fold", justify="center")
        body = Group(mode_row, theme_row, trends_row, Text(""), grid, Text(""), preview, Text(""),
                     Align.center(actions), hint)
        return Panel(
            body,
            title=f"[bold {pal['accent']}]◢ {APP_NAME} // CONFIG ◣[/] [dim]({OPTIONS_FILE})[/]",
            title_align="left",
            border_style=pal["accent"],
            box=box.HEAVY,
            padding=(1, 2),
            width=min(128, max(40, self.size[0] - 4)),
        )
