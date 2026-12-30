from __future__ import annotations

from rich.align import Align
from rich.cells import cell_len
from rich.color import ColorSystem
from rich.console import Group
from rich.layout import Layout
from rich.style import Style
from rich.table import Table
from rich.text import Text

from .config import APP_NAME, DEFAULT_COLUMNS, DISPLAY_ORDER, SOMAFM_STATIONS
from .terminal import HOVER_STYLE, _term_write


class LayoutMixin:
    # ---------- Layout ----------
    def _panel_for(self, key: str, st: dict, pal: dict):
        self._cur_key = key
        try:
            return self._panel_for_inner(key, st, pal)
        finally:
            self._cur_key = None

    def _panel_for_inner(self, key: str, st: dict, pal: dict):
        sysok = st["system"].get("available")
        if key == "notifications":
            return self._render_alerts(st, pal) if st["alerts"] else None
        if key == "ti4":
            return self._render_ti4(st, pal)
        if key == "18xx":
            return self._render_g18(st, pal) if st["g18"]["state"] else None
        if key == "media":
            return self._render_media(st, pal)
        if key == "cpu":
            return self._render_cpu(st, pal) if sysok else None
        if key == "sysinfo":
            return self._render_sysinfo(st, pal) if sysok else None
        if key == "storage":
            return self._render_storage(st, pal) if sysok else None
        if key == "gpu":
            return self._render_gpu(st, pal) if st["gpu"]["gpus"] else None
        if key == "weather":
            return self._render_weather(st, pal) if st["weather"]["data"] else None
        if key == "jf-server":
            return self._render_jf_server(st, pal)
        if key == "jf-activity":
            return self._render_jf_activity(st, pal)
        if key == "protonmail":
            return self._render_proton(st, pal) if st["proton"]["configured"] else None
        if key == "notes":
            return self._render_notes(st, pal)
        if key == "signal":
            return self._render_signal(st, pal) if st["signal"]["configured"] else None
        if key == "bsky":
            return self._render_bsky(st, pal) if st["bsky_trends"]["topics"] else None
        if key == "trending":
            return self._render_trending(st, pal)
        if key == "rss":
            return self._render_rss(st, pal) if st["rss"]["items"] else None
        return None

    def _ordered_display_keys(self, st: dict) -> list[str]:
        custom = getattr(self, "panel_order", None)
        if not isinstance(custom, list):
            custom = st.get("panel_order") if isinstance(st, dict) else None
        if isinstance(custom, list) and custom:
            seen = set()
            ordered = []
            for k in custom:
                if k in DISPLAY_ORDER and k not in seen:
                    ordered.append(k)
                    seen.add(k)
            for k in DISPLAY_ORDER:
                if k not in seen:
                    ordered.append(k)
            return ordered
        return list(DISPLAY_ORDER)

    def build_layout(self, st: dict) -> Layout:
        pal = st["palette"]
        root = Layout()
        root.split_column(
            Layout(name="header", size=1),
            Layout(name="body", ratio=1),
            Layout(name="footer", size=1),
        )
        sysd = st["system"]

        mode_tag = "MINIMAL" if st["minimal"] else "FULL"
        hdr_left = Text.from_markup(
            f"[bold {pal['accent_dim']}]◢◤[/][bold {pal['accent']}] {APP_NAME} [/][bold {pal['accent_dim']}]◥◣[/]"
            + (f" [#64748b]NODE[/] [{pal['accent']}]{sysd['host'].upper()}[/]" if sysd.get("available") else "")
            + (f"  [bold {pal['warn']}]{st['action_msg']}[/]" if st["action_msg"] else ""),
            overflow="ellipsis",
        )
        hdr_left.no_wrap = True
        hdr_right = self._join([
            self._btn("≡ CONFIG", ("opt",), pal, active=self.options_open),
            self._btn(f"MODE: {mode_tag}", ("mode",), pal),
            self._btn(f"THEME: {st['theme_name'].upper()}", ("theme",), pal),
            self._btn("✕ QUIT", ("quit",), pal, color=pal["bad"]),
        ])
        hdr_right.no_wrap = True
        hdr = Table.grid(expand=True)
        hdr.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
        hdr.add_column(justify="right", no_wrap=True)
        hdr.add_row(hdr_left, hdr_right)
        root["header"].update(hdr)

        hints = [
            ("o", "Config", ("opt",)),
            ("m", "Mode", ("mode",)),
            ("t", "Theme", ("theme",)),
            ("r", "Radio", ("radio",)),
            ("s", "Stop", ("radio_stop",)),
            ("l", "Stations", ("stations",)),
            ("n", "Notes", ("notes_edit",)),
            ("p", "Play/Pause", ("media", "play-pause", "")),
            ("[", "Prev", ("media", "previous", "")),
            ("]", "Next", ("media", "next", "")),
            ("d", "Proton Read", ("proton_top",)),
            ("q", "Quit", ("quit",)),
        ]
        ftr = Text(no_wrap=True, overflow="crop")
        ftr.append("▸ ", style=pal["accent_dim"])
        for key, label, act in hints:
            ftr.append(f" {key} ", style=self._act(act, color="#0b0f14", bgcolor=pal["accent_dim"], bold=True))
            ftr.append(f" {label.upper()} ", style=self._act(act, color="#94a3b8"))
        pdrag = getattr(self, "panel_drag", None)
        if self.notes_editing:
            ftr = Text(no_wrap=True, overflow="crop")
            ftr.append(" ✎ NOTES ", style=Style(color="#0b0f14", bgcolor=pal["accent"], bold=True))
            ftr.append(" TYPING GOES TO NOTES • ARROWS/HOME/END/PGUP/PGDN MOVE • CTRL+W DELETES WORD • "
                       "ESC OR CLICK OUTSIDE TO FINISH • AUTOSAVES TO ", style=Style(color="#94a3b8"))
            ftr.append(str(self.state.notes.path), style=Style(color=pal["accent_dim"]))
        elif isinstance(pdrag, dict) and pdrag.get("key"):
            ftr.append(f" ⠿ MOVING {str(pdrag['key']).upper()} • DRAG OVER TARGET & RELEASE TO DROP • ESC CANCELS",
                       style=f"bold {pal['warn']}")
        elif self.drag:
            ftr.append(f" ⇕ RESIZING {self.drag['key'].upper()}: {self.state.heights.get(self.drag['key'], '?')} ROWS • ESC CANCELS",
                       style=f"bold {pal['warn']}")
        else:
            ftr.append(f" 1-{min(9, len(SOMAFM_STATIONS))} STATION • DRAG ⠿ DRAG OR ┗ ┛ • ─ MIN TO COLLAPSE",
                       style="#475569")
        root["footer"].update(ftr)

        if self.options_open:
            root["body"].update(Align.center(self._render_options(st, pal), vertical="middle"))
            return root

        body = Layout(name="cols", ratio=1)
        stack: list[Layout] = []
        if self._should_show(st, "clock"):
            stack.append(Layout(self._render_hud(st, pal), name="hud", size=self._hud_height()))
        if self._should_show(st, "telemetry"):
            tele = self._render_telemetry(st, pal)
            if tele is not None:
                stack.append(Layout(tele, name="tele", size=3))
        stack.append(body)
        root["body"].split_column(*stack)

        cols: list[list] = [[], [], []]
        col_slots: list[list[str]] = [[], [], []]
        for key in self._ordered_display_keys(st):
            if not self._should_show(st, key):
                continue
            panel = self._panel_for(key, st, pal)
            if panel is not None:
                c_idx = st["columns"].get(key, DEFAULT_COLUMNS[key])
                cols[c_idx].append(panel)
                col_slots[c_idx].append(key)

        self._col_slots = col_slots
        columns = [Layout(Group(*col), name=f"c{i}", ratio=1) for i, col in enumerate(cols)]
        if st["minimal"]:
            # Show only the columns in use, at their usual width, centered on screen.
            used = [layout for layout, col in zip(columns, cols) if col]
            spare = len(columns) - len(used)
            if used and spare:
                for layout in used:
                    layout.ratio = 2
                used = [Layout(Text(" "), ratio=spare), *used, Layout(Text(" "), ratio=spare)]
            columns = used or columns
        body.split_row(*columns)
        return root

    # ---------- Screen painting with hit-map ----------
    def _paint(self, full: bool = False) -> None:
        w, h = self.size
        st = self.payload or self.state.build_payload()
        layout = self.build_layout(st)
        options = self.console.options.update_dimensions(w, h)
        lines = self.console.render_lines(layout, options, pad=True)

        out: list[str] = []
        new_prev: list[str] = []
        hit_map: list[list[tuple[int, int, dict]]] = []
        hover = self.hover_act
        drag_key = self.drag["key"] if self.drag else None
        pdrag = getattr(self, "panel_drag", None)
        pdrag_key = pdrag.get("key") if isinstance(pdrag, dict) else None
        for y, line in enumerate(lines[:h]):
            x = 0
            parts: list[str] = []
            spans: list[tuple[int, int, dict]] = []
            for seg in line:
                if seg.control:
                    continue
                text, style = seg.text, seg.style
                n = cell_len(text)
                meta = style.meta if style is not None else {}
                if meta:
                    spans.append((x, x + n, meta))
                    act = meta.get("act")
                    if act is not None and (
                        act == hover
                        or (drag_key and act == ("resize", drag_key))
                        or (pdrag_key and act == ("panel_drag_start", pdrag_key))
                    ):
                        style = style + HOVER_STYLE
                parts.append(style.render(text, color_system=ColorSystem.TRUECOLOR) if style else text)
                x += n
            row = "".join(parts)
            hit_map.append(spans)
            new_prev.append(row)
            if full or y >= len(self.prev_lines) or self.prev_lines[y] != row:
                out.append(f"[{y + 1};1H[0m{row}[0m")
        self.prev_lines = new_prev
        self.hit_map = hit_map
        if out:
            _term_write(("[2J" if full else "") + "".join(out))

    def _meta_at(self, x: int, y: int) -> dict:
        if 0 <= y < len(self.hit_map):
            for x0, x1, meta in self.hit_map[y]:
                if x0 <= x < x1:
                    return meta
        return {}
