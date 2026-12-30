from __future__ import annotations

import time
from rich import box
from rich.console import Group
from rich.padding import Padding
from rich.panel import Panel
from rich.style import Style
from rich.table import Table
from rich.text import Text

from .config import APP_NAME, RESIZABLE_PANELS, SOMAFM_STATIONS, VERSION
from .fonts import BIG_FONT, SMALL_FONT, big_text_width
from .util import ascii_bar, fmt_age, fmt_secs
from .widgets import (
    BigClock,
    HudFrame,
    NotesView,
    SegGauge,
    _SunTrack,
)


class PanelsMixin:
    # ---------- clickable widgets & panel right-click menu ----------
    @staticmethod
    def _act(act: tuple, **style_kw) -> Style:
        return Style(meta={"act": act}, **style_kw)

    def _btn(self, label: str, act: tuple, pal: dict, active: bool = False, color: str | None = None) -> Text:
        col = color or pal["accent"]
        if active:
            style = self._act(act, color="#0b0f0c", bgcolor=col, bold=True)
        else:
            style = self._act(act, color=col, bold=True)
        return Text(f"[{label}]", style=style)

    @staticmethod
    def _join(items: list[Text], sep: str = " ") -> Text:
        out = Text(no_wrap=False)
        for i, it in enumerate(items):
            if i:
                out.append(sep)
            out.append_text(it)
        return out

    def _panel_menu_state(self) -> dict | None:
        menu = getattr(self, "panel_menu", None)
        if not isinstance(menu, dict) or not menu.get("key"):
            return None
        return menu

    def open_panel_menu(self, key: str | None) -> None:
        if not key:
            return
        self.panel_menu = {"key": key}

    def close_panel_menu(self) -> None:
        self.panel_menu = None

    def handle_panel_right_click(self, key: str | None) -> bool:
        """Call from your UI/event router on right-click over a panel with its panel key."""
        if not key:
            return False
        cur = self._panel_menu_state()
        if cur and cur.get("key") == key:
            self.close_panel_menu()
        else:
            self.open_panel_menu(key)
        return True

    def _panel_order_list(self, st: dict) -> list[str]:
        if st.get("minimal"):
            order = st.get("minimal_panels")
            if isinstance(order, list):
                return order
        order = getattr(self.state, "order", None)
        if isinstance(order, list):
            return order
        enabled = st.get("enabled")
        return enabled if isinstance(enabled, list) else []

    def _move_panel_in_list(self, items: list[str], key: str, delta: int) -> bool:
        if key not in items:
            return False
        idx = items.index(key)
        new_idx = max(0, min(len(items) - 1, idx + delta))
        if new_idx == idx:
            return False
        items.pop(idx)
        items.insert(new_idx, key)
        return True

    def apply_panel_menu_action(self, act: tuple, st: dict | None = None) -> bool:
        """
        Handle actions emitted by the right-click menu:
          ("panel_move", key, -1 | 1)
          ("panel_remove", key)
          ("panel_menu_close",)
        """
        if not act:
            return False
        kind = act[0]
        if kind == "panel_menu_close":
            self.close_panel_menu()
            return True

        state_dict = st if isinstance(st, dict) else {}
        if kind == "panel_move" and len(act) >= 3:
            key = str(act[1])
            delta = int(act[2])
            moved = False
            if state_dict.get("minimal") and isinstance(state_dict.get("minimal_panels"), list):
                moved = self._move_panel_in_list(state_dict["minimal_panels"], key, delta)
            if not moved and isinstance(getattr(self.state, "order", None), list):
                moved = self._move_panel_in_list(self.state.order, key, delta)
            if not moved and isinstance(state_dict.get("enabled"), list):
                moved = self._move_panel_in_list(state_dict["enabled"], key, delta)
            self.close_panel_menu()
            return moved

        if kind == "panel_remove" and len(act) >= 2:
            key = str(act[1])
            removed = False
            if state_dict.get("minimal") and isinstance(state_dict.get("minimal_panels"), list):
                if key in state_dict["minimal_panels"]:
                    state_dict["minimal_panels"].remove(key)
                    removed = True
            enabled = getattr(self.state, "enabled", None)
            if isinstance(enabled, (list, set)) and key in enabled:
                enabled.remove(key)
                removed = True
            elif isinstance(state_dict.get("enabled"), (list, set)) and key in state_dict["enabled"]:
                state_dict["enabled"].remove(key)
                removed = True
            self.close_panel_menu()
            return removed

        return False

    def _render_panel_menu_bar(self, key: str, pal: dict) -> Panel:
        menu_items = [
            self._btn("▲ MOVE UP", ("panel_move", key, -1), pal),
            self._btn("▼ MOVE DOWN", ("panel_move", key, 1), pal),
            self._btn("✕ REMOVE", ("panel_remove", key), pal, color=pal["bad"]),
            self._btn("CLOSE", ("panel_menu_close",), pal, color="#94a3b8"),
        ]
        bar = Text(no_wrap=True, overflow="ellipsis")
        bar.append(f"PANEL [{key.upper()}]  ", style=f"bold {pal['warn']}")
        bar.append_text(self._join(menu_items, sep=" "))
        return Panel(
            bar,
            border_style=pal["warn"],
            box=box.SQUARE,
            padding=(0, 1),
        )

    def _is_panel_minimized(self, st: dict, key: str | None) -> bool:
        if not key:
            return False
        local_min = getattr(self, "minimized_panels", None)
        if isinstance(local_min, (set, list, tuple)) and key in local_min:
            return True
        st_min = st.get("minimized_panels") if isinstance(st, dict) else None
        if isinstance(st_min, (set, list, tuple)) and key in st_min:
            return True
        return False

    def _render_panel_min_strip(self, key: str, pal: dict, minimized: bool, minimal_mode: bool = False) -> Text:
        min_act = ("panel_minimize_toggle", key)
        strip = Text(justify="center" if (minimized or minimal_mode) else "right", no_wrap=True)
        strip.append_text(
            self._btn(
                "▢" if minimized else "─",
                min_act,
                pal,
                active=minimized,
                color=pal["warn"] if minimized else pal["accent_dim"],
            )
        )
        return strip

    def _should_show(self, st: dict, key: str) -> bool:
        if st["minimal"]:
            return key in st["minimal_panels"]
        return key in st["enabled"]

    def _card(self, body, title: str, right: str, pal: dict, minimal: bool, alert: bool = False,
              scroll: str | None = None, focused: bool = False, center_title: bool = False,
              center_block: bool = False):
        cur_key = getattr(self, "_cur_key", None)
        res_key = cur_key if cur_key in RESIZABLE_PANELS else None
        height = self.state.heights.get(res_key) if res_key else None
        menu = self._panel_menu_state()
        show_menu = bool(menu and cur_key and menu.get("key") == cur_key)
        minimized = self._is_panel_minimized(getattr(self, "payload", {}) or {}, cur_key)

        parts = []
        if show_menu and cur_key:
            parts.append(self._render_panel_menu_bar(cur_key, pal))
        if cur_key and cur_key not in ("cpu", "mem", "net", "gpu", "temp", "disk"):
            parts.append(self._render_panel_min_strip(cur_key, pal, minimized, minimal_mode=minimal))

        if minimized:
            inner_body = Text("[minimized]", style="#64748b", justify="center")
        elif minimal:
            inner_body = body
        else:
            inner_body = body

        parts.append(inner_body)
        content = Group(*parts) if len(parts) > 1 else inner_body
        return HudFrame(content, title, right, pal, alert=alert, scroll=scroll, minimal=minimal,
                        key=res_key, height=height, on_height=self._note_height, focused=focused,
                        center_title=center_title, center_block=center_block or scroll is not None)

    def _note_height(self, key: str, rows: int) -> None:
        self.rendered_h[key] = rows

    def _kv_table(self, rows: list[tuple[str, str]], pal: dict) -> Table:
        t = Table.grid(expand=True, padding=(0, 1))
        t.add_column(style="#64748b", ratio=1, no_wrap=True, overflow="ellipsis")
        t.add_column(style=f"bold {pal['accent']}", justify="right", no_wrap=True, overflow="ellipsis")
        for k, v in rows:
            t.add_row(k, v)
        return t

    def _hud_fonts(self) -> tuple:
        return (BIG_FONT, SMALL_FONT) if self.size[1] >= 34 else (SMALL_FONT,)

    def _hud_height(self) -> int:
        return len(self._hud_fonts()[0]["0"]) + 2

    def _sun_track(self, arc: dict, width: int, pal: dict) -> Text:
        width = max(8, width)
        pos = int(round((arc["progress_pct"] / 100.0) * (width - 1)))
        rise = int(round((arc["rise_pct"] / 100.0) * (width - 1)))
        sset = int(round((arc["set_pct"] / 100.0) * (width - 1)))
        t = Text(no_wrap=True)
        for i in range(width):
            if i == pos:
                t.append(arc["icon"], style=f"bold {pal['warn']}")
            elif i in (rise, sset):
                t.append("│", style=pal["accent_dim"])
            elif rise < i < sset:
                t.append("━", style=pal["accent"])
            else:
                t.append("─", style="#334155")
        return t

    def _render_hud(self, st: dict, pal: dict) -> Panel:
        show_arc = "sun-arc" in st["enabled"] and not st["minimal"]
        mid = st["minimal"]
        clock = BigClock(st["clock"], pal["accent"], pal["accent_dim"], fonts=self._hud_fonts(),
                         align="center" if mid else "left")
        clock_w = big_text_width(st["clock"].partition(" ")[0], self._hud_fonts()[0]) + 5

        info: list = [Text(st["date_short"], style=f"bold {pal['accent']}", no_wrap=True, overflow="ellipsis")]
        if show_arc:
            arc = st["sun_arc"]
            info.append(Text.assemble(("◢ SUN ", f"bold {pal['accent_dim']}"), (arc["phase"].upper(), "#94a3b8"), no_wrap=True))
            info.append(_SunTrack(self, arc, pal))
            info.append(Text(f"↑ {arc['sunrise']}   ↓ {arc['sunset']}", style="#94a3b8", no_wrap=True))
        w = st["weather"]["data"]
        if w and w.get("temp") is not None:
            info.append(Text(f"{w['icon']} {round(w['temp'])}°F {w['condition']}".upper(),
                             style=f"bold {pal['accent_dim']}", no_wrap=True, overflow="ellipsis"))

        sysd = st["system"]
        node: list = []
        alerts = len(st["alerts"])
        unread = st["proton"]["unread_count"] if st["proton"].get("configured") else 0
        node.append(Text.assemble(
            ("SIG  ", "#64748b"),
            (f"⚠ {alerts} ALERT{'S' if alerts != 1 else ''}" if alerts else "◉ NOMINAL",
             f"bold {pal['warn']}" if alerts else pal["accent"]),
            no_wrap=True))
        if unread:
            node.append(Text.assemble(("MAIL ", "#64748b"), (f"✉ {unread} UNREAD", f"bold {pal['warn']}"), no_wrap=True))
        sg = st["signal"]
        if sg["configured"] and "signal" in st["enabled"]:
            if sg["new_count"]:
                node.append(Text.assemble(("SGNL ", "#64748b"), (f"✉ {sg['new_count']} NEW", f"bold {pal['warn']}"), no_wrap=True))
            elif not sg["connected"]:
                node.append(Text.assemble(("SGNL ", "#64748b"), ("○ " + sg["status"].upper(), "#64748b"), no_wrap=True))
        if sysd.get("available"):
            node.append(Text.assemble(("NODE ", "#64748b"), (sysd["host"].upper(), f"bold {pal['accent']}"), no_wrap=True, overflow="ellipsis"))
            node.append(Text.assemble(("UP   ", "#64748b"), (sysd["uptime"], pal["accent_dim"]), no_wrap=True))
            node.append(Text.assemble(("LOAD ", "#64748b"), (sysd["load"], pal["accent_dim"]), no_wrap=True))

        grid = Table.grid(expand=True, padding=(0, 2))
        if mid:
            # Equal side columns keep the clock in the exact middle of the screen.
            grid.add_column(ratio=1, justify="right")
            grid.add_column(width=clock_w, no_wrap=True)
            grid.add_column(ratio=1)
            grid.add_row(Group(*info), clock, Group(*node))
        else:
            grid.add_column(width=clock_w, no_wrap=True)
            grid.add_column(ratio=3)
            grid.add_column(ratio=2)
            grid.add_row(clock, Group(*info), Group(*node))
        return Panel(
            grid,
            title=f"[bold {pal['accent']}]◢ {APP_NAME} ◣[/]",
            title_align="center" if mid else "left",
            subtitle=f"[{pal['accent_dim']}]v{VERSION} // CYBERDECK HUD[/]",
            subtitle_align="center" if mid else "right",
            border_style=pal["accent_dim"],
            box=box.SIMPLE,
            padding=(0, 1),
            height=self._hud_height(),
        )

    def _render_telemetry(self, st: dict, pal: dict) -> Table | None:
        s = st["system"]
        tiles: list[HudFrame] = []
        mid = st["minimal"]
        if s.get("available"):
            tiles.append(self._card(SegGauge(s["cpu_pct"], f"{s['cpu_pct']:.0f}%", pal), "CPU", "", pal, False, center_title=mid))
            tiles.append(self._card(SegGauge(s["mem_pct"], f"{s['mem_pct']:.0f}%", pal), "MEM", "", pal, False, center_title=mid))
            net = Text.assemble(("↓", pal["accent_dim"]), (s["rx_rate"].replace("/s", ""), f"bold {pal['accent']}"),
                                (" ↑", pal["accent_dim"]), (s["tx_rate"].replace("/s", ""), f"bold {pal['accent']}"),
                                no_wrap=True, overflow="ellipsis",
                                justify="center" if mid else "default")
            tiles.append(self._card(net, "NET", "", pal, False, center_title=mid))
        gpus = st["gpu"]["gpus"]
        if gpus and gpus[0].get("load") is not None:
            g = gpus[0]
            tiles.append(self._card(SegGauge(g["load"], f"{g['load']:.0f}%", pal), "GPU", "", pal, False, center_title=mid))
        temp = s.get("cpu_temp") if s.get("available") else None
        if temp is None and gpus and gpus[0].get("temp") is not None:
            temp = gpus[0]["temp"]
        if temp is not None:
            hot = temp >= 85
            t = Text(f"{temp}°C", style=f"bold {pal['bad'] if hot else (pal['warn'] if temp >= 70 else pal['accent'])}",
                     justify="center", no_wrap=True)
            tiles.append(self._card(t, "TEMP", "", pal, False, center_title=mid, alert=hot))
        if s.get("available") and s.get("root_pct") is not None:
            tiles.append(self._card(SegGauge(s["root_pct"], f"{s['root_pct']:.0f}%", pal), "DISK", "", pal, False, center_title=mid))
        if not tiles:
            return None
        row = Table.grid(expand=True, padding=(0, 0))
        for t in tiles:
            row.add_column(ratio=1)
        row.add_row(*tiles)
        return row

    def _render_alerts(self, st: dict, pal: dict) -> HudFrame:
        rows = [(f"{a['label']} ({a['sub']})", a["value"]) for a in st["alerts"]]
        return self._card(self._kv_table(rows, pal), "ALERTS", f"{len(rows)} ACTIVE", pal, st["minimal"], alert=True)

    def _render_ti4(self, st: dict, pal: dict) -> Panel:
        t = st["ti4"]
        gs = t["state"]
        if not gs:
            return self._card(Text(t["error"] or "fetching...", style="#64748b"), "ASYNC TI4", "", pal, st["minimal"])
        ap = gs["active_player"]
        is_my = bool(ap and (ap.get("name") or "").lower() == self.state.ti4_player.lower())
        rows = [("ACTIVE", f"{ap['name']} ({ap['color']})" if ap else (gs["active_color"] or "none"))]
        if gs["turn_elapsed"]:
            rows.append(("TURN AGE", f"{gs['turn_elapsed']} ago"))
        for p in gs["players"]:
            prefix = "▶ " if p["is_active"] else ""
            star = " ★" if p["speaker"] else ""
            rows.append((f"{prefix}{p['name']} [{p['color'][:3].upper()}]{star}", f"{p['vps']} VP"))
        return self._card(self._kv_table(rows, pal), f"ASYNC TI4 // {gs['game_id'].upper()}", gs["phase"], pal, st["minimal"], alert=is_my)

    def _render_g18(self, st: dict, pal: dict) -> Panel:
        gs = st["g18"]["state"]
        rows = [
            ("GAME", str(gs["title"])[:26]),
            ("ROUND", str(gs["round"] if gs["round"] is not None else "--")),
            ("ACTING", ", ".join(gs["acting_names"])[:26] or "--"),
        ]
        return self._card(self._kv_table(rows, pal), f"18XX // {gs['game_id']}", gs["status"].upper(), pal, st["minimal"], alert=gs["is_my_turn"])

    def _render_media(self, st: dict, pal: dict) -> HudFrame:
        players = st["media"]["players"]
        radio = st["radio"]
        parts = []
        if players:
            for p in players[:2]:
                name = p["raw_player"]
                playing = p["status"] == "Playing"
                head = Text(no_wrap=True, overflow="ellipsis")
                head.append("▶ " if playing else "‖ ", style=f"bold {pal['accent'] if playing else pal['warn']}")
                head.append(p["title"].upper(), style="bold #e2e8f0")
                if p["artist"]:
                    head.append(f" // {p['artist'].upper()}", style=pal["accent_dim"])
                parts.append(head)
                parts.append(Text(f"  {p['player'].upper()} • {p['album'] or 'LOCAL STREAM'}", style="#64748b",
                                  no_wrap=True, overflow="ellipsis"))
                if p["length"] > 0:
                    width = 24
                    pct = max(0.0, min(1.0, p["pos"] / p["length"]))
                    filled = int(round(pct * width))
                    bar = Text(no_wrap=True)
                    for i in range(width):
                        secs = round((i + 0.5) / width * p["length"], 1)
                        on = i < filled
                        bar.append("▰" if on else "▱", style=self._act(("seek", name, secs),
                                                                       color=pal["accent"] if on else "#334155", bold=on))
                    bar.append(f" {fmt_secs(p['pos'])}/{fmt_secs(p['length'])}", style="#94a3b8")
                    parts.append(bar)
                parts.append(self._join([
                    self._btn("◀◀", ("media", "previous", name), pal),
                    self._btn("▶‖", ("media", "play-pause", name), pal, active=playing),
                    self._btn("▶▶", ("media", "next", name), pal),
                ]))
        else:
            parts.append(Text("◌ NO LOCAL PLAYBACK", style="#64748b"))

        parts.append(Text("┄" * 30, style="#1e293b", no_wrap=True, overflow="crop"))
        r_col = pal["accent"] if radio["playing"] else "#64748b"
        hdr = Text(no_wrap=True, overflow="ellipsis")
        hdr.append("◉ " if radio["playing"] else "○ ", style=f"bold {r_col}")
        hdr.append("SOMA FM ", style=f"bold {pal['accent_dim']}")
        hdr.append(f"{radio['station_name'].upper()} [{radio['status'].upper()}]", style=f"bold {r_col}")
        parts.append(hdr)

        artist_disp = radio.get("artist_display") or radio.get("artist") or ""
        title_disp = radio.get("title_display") or radio.get("title") or ""
        if title_disp:
            track_line = Text(no_wrap=True, overflow="ellipsis")
            track_line.append("  ♪ ", style=f"bold {pal['accent']}" if radio["playing"] else "#64748b")
            track_line.append(title_disp, style="bold #e2e8f0" if radio["playing"] else "#94a3b8")
            if artist_disp:
                track_line.append(f" // {artist_disp}", style=pal["accent_dim"] if radio["playing"] else "#64748b")
            parts.append(track_line)
        else:
            fallback_track = radio.get("track_label") or ("Tuning in..." if radio["playing"] else "Not playing")
            parts.append(Text(f"  ♪ {fallback_track}", style=pal["accent"] if radio["playing"] else "#64748b",
                              no_wrap=True, overflow="ellipsis"))

        n_st = len(SOMAFM_STATIONS)
        parts.append(self._join([
            self._btn("■ STOP" if radio["playing"] else "▶ TUNE IN", ("radio",), pal, active=radio["playing"]),
            self._btn("■", ("radio_stop",), pal, color=pal["warn"]),
            self._btn(f"▴ STATIONS ({n_st})" if self.stations_open else f"▾ STATIONS ({n_st})",
                      ("stations",), pal, active=self.stations_open, color=pal["accent_dim"]),
        ]))

        vol_btns = [
            self._btn(
                f"{b['icon']} {b['label']} ({radio['effective_volume']}%)" if b["id"] == "volume_mute" else f"{b['icon']} {b['label']}",
                (b["action"],),
                pal,
                active=bool(b.get("active")),
                color="#475569" if not b.get("enabled", True) else (pal["warn"] if b.get("active") else pal["accent_dim"]),
            )
            for b in radio.get("volume_buttons", [])
        ]
        if vol_btns:
            parts.append(self._join(vol_btns))

        if self.stations_open:
            rows = []
            for idx, (_sid, sname, _url) in enumerate(SOMAFM_STATIONS):
                is_cur = idx == radio["station_idx"]
                act = ("station", idx)
                row = Text(no_wrap=True, overflow="ellipsis")
                row.append(" ├" if idx < n_st - 1 else " └", style=self._act(act, color=pal["accent_dim"]))
                if is_cur:
                    row.append(f" {idx + 1} ", style=self._act(act, color="#0b0f14", bgcolor=pal["accent"], bold=True))
                    row.append(f" {sname.upper()} ", style=self._act(act, color=pal["accent"], bold=True))
                    row.append("◉ LIVE" if radio["playing"] else "● TUNED", style=self._act(act, color=pal["accent_dim"]))
                else:
                    row.append(f" {idx + 1} ", style=self._act(act, color=pal["accent_dim"], bold=True))
                    row.append(f" {sname.upper()}", style=self._act(act, color="#94a3b8"))
                rows.append(row)
            if st["minimal"]:
                widest = max(r.cell_len for r in rows)
                for (i, r) in enumerate(rows):
                    r.pad_right(widest - r.cell_len)
                    r.stylize(Style(meta={"act": ("station", i)}))
            parts.extend(rows)
        return self._card(Group(*parts), "AUDIO // MEDIA + RADIO", "", pal, st["minimal"])

    def _render_cpu(self, st: dict, pal: dict) -> Panel:
        s = st["system"]
        parts = [
            self._kv_table([("CPU", f"{s['cpu_pct']}%")], pal),
            SegGauge(s["cpu_pct"], "", pal),
            self._kv_table([("RAM", f"{s['mem_used']} / {s['mem_total']} ({s['mem_pct']}%)")], pal),
            SegGauge(s["mem_pct"], "", pal),
            self._kv_table([("SWAP", f"{s['swap_pct']}%")], pal),
        ]
        return self._card(Group(*parts), "CORE // CPU + MEM", f"{s['cpu_pct']}%", pal, st["minimal"])

    def _render_sysinfo(self, st: dict, pal: dict) -> Panel:
        s = st["system"]
        rows = [
            ("OS", s["os"][:26]),
            ("CPU", s["cpu_model"][:26]),
            ("UPTIME", s["uptime"]),
            ("LOAD", s["load"]),
        ]
        return self._card(self._kv_table(rows, pal), "NODE // SYSINFO", s["host"], pal, st["minimal"])

    def _render_storage(self, st: dict, pal: dict) -> Panel:
        s = st["system"]
        parts = [self._kv_table([("NET ↓", s["rx_rate"]), ("NET ↑", s["tx_rate"])], pal)]
        for d in s["disks"]:
            parts.append(self._kv_table([(d["mount"], f"{d['used']} / {d['total']} ({d['pct']}%)")], pal))
            parts.append(SegGauge(d["pct"], "", pal))
        return self._card(Group(*parts), "DATA // STORAGE + NET", "", pal, st["minimal"])

    def _render_gpu(self, st: dict, pal: dict) -> Panel:
        parts = []
        for g in st["gpu"]["gpus"]:
            parts.append(self._kv_table([("GPU", g["name"][:28])], pal))
            if g["load"] is not None:
                parts.append(self._kv_table([("LOAD", f"{g['load']}%")], pal))
                parts.append(SegGauge(g["load"], "", pal))
            if g["vram_pct"] is not None:
                parts.append(self._kv_table([("VRAM", f"{g['vram_used']} / {g['vram_total']}")], pal))
                parts.append(SegGauge(g["vram_pct"], "", pal))
            if g["temp"] is not None:
                parts.append(self._kv_table([("TEMP", f"{g['temp']}°C")], pal))
        return self._card(Group(*parts), "GFX // GPU", "", pal, st["minimal"])

    def _render_weather(self, st: dict, pal: dict) -> Panel:
        w = st["weather"]["data"]
        temp_txt = f"{w['icon']} {round(w['temp'])}°F — {w['condition']}" if w["temp"] is not None else w["condition"]
        feels = f"{round(w['feels_like'])}°F" if w["feels_like"] is not None else "--"
        hum = w["humidity"] if w["humidity"] is not None else "--"
        wind = w["wind"] if w["wind"] is not None else "--"
        rows = []
        for d in w["weekly"]:
            hi = f"{round(d['hi'])}°" if d["hi"] is not None else "--"
            lo = f"{round(d['lo'])}°" if d["lo"] is not None else "--"
            rows.append((f"{d['day']} {d['icon']}", f"{hi} / {lo} {d['desc']}"))
        parts = [
            Text(temp_txt, style=f"bold {pal['accent']}"),
            Text(f"Feels {feels} • Hum {hum}% • Wind {wind} mph", style="#64748b"),
            self._kv_table(rows, pal),
        ]
        return self._card(Group(*parts), f"ATMOS // {w['zipcode']}", st["weather"]["age"] or "", pal, st["minimal"])

    def _render_jf_server(self, st: dict, pal: dict) -> Panel:
        jf = st["jellyfin"]
        c = jf["counts"]
        rows = [
            ("SERVER", str(jf["server_name"])),
            ("VERSION", str(jf["version"])),
            ("STREAMS", f"{len(jf['active'])} active / {jf['session_count']} sess"),
            ("LIBRARY", f"{c.get('MovieCount', 0)}M • {c.get('SeriesCount', 0)}S • {c.get('EpisodeCount', 0)}E"),
        ]
        return self._card(self._kv_table(rows, pal), "MEDIA NODE // JELLYFIN", "ONLINE" if jf["online"] else "OFFLINE", pal, st["minimal"])

    def _render_jf_activity(self, st: dict, pal: dict) -> Panel:
        act = st["jellyfin"]["active"]
        if not act:
            body = Text("-- no active streams --", style="#64748b")
        else:
            lines = []
            for a in act:
                lines.append(Text(f"{a['user']} @ {a['device']} [{a['method']}]", style=pal["warn"]))
                lines.append(Text(a["title"], style="#e2e8f0", no_wrap=True, overflow="ellipsis"))
                lines.append(Text(ascii_bar(a["pct"], 28), style=pal["accent"]))
            body = Group(*lines)
        return self._card(body, "STREAMS // JELLYFIN", "", pal, st["minimal"])

    def _render_proton(self, st: dict, pal: dict) -> Panel:
        p = st["proton"]
        msgs = p["messages"]
        if not msgs:
            body = Text(p["error"] or "-- no unread messages --", style="#64748b")
        else:
            lines = []
            for m in msgs[:5]:
                head = self._btn("✓", ("proton_read", m["msg_id"]), pal)
                head.append(f" {m['sender'][:26]} • {m['age']}", style=pal["accent_dim"])
                lines.append(head)
                lines.append(Text(f"    {m['subject']}", style="#e2e8f0", no_wrap=True, overflow="ellipsis"))
            body = Group(*lines)
        return self._card(body, "COMMS // PROTONMAIL", f"{p['unread_count']} UNREAD", pal, st["minimal"],
                          center_block=True)

    def _render_notes(self, st: dict, pal: dict) -> HudFrame:
        store = self.state.notes
        fixed_h = st["heights"].get("notes")
        if fixed_h:
            frame_rows = 1 + (0 if st["minimal"] else 1)
            max_rows, fixed = max(1, fixed_h - frame_rows - 1), True
        else:
            max_rows, fixed = self.NOTES_AUTO_ROWS, False
        if store.error:
            right = "⚠ " + store.error.upper()
        elif store.dirty:
            right = "● UNSAVED"
        elif store.saved_t and time.time() - store.saved_t < 3:
            right = "✓ SAVED"
        else:
            words = len(store.text.split())
            right = f"{words} WORD{'S' if words != 1 else ''}"
        return self._card(NotesView(self, pal, max_rows, fixed), "LOG // NOTES", right, pal, st["minimal"],
                          scroll="notes", focused=self.notes_editing)

    def _render_signal(self, st: dict, pal: dict) -> HudFrame:
        sg = st["signal"]
        new = sg["new_count"]
        flt = self.signal_filter
        msgs = sg["messages"]
        if flt == "dm":
            msgs = [m for m in msgs if not m["group_id"]]
        elif flt == "groups":
            msgs = [m for m in msgs if m["group_id"]]

        lines: list = []
        tools = [
            self._btn("ALL", ("sig_filter", "all"), pal, active=flt == "all", color=None if flt == "all" else "#64748b"),
            self._btn("DMS", ("sig_filter", "dm"), pal, active=flt == "dm", color=None if flt == "dm" else "#64748b"),
            self._btn("GROUPS", ("sig_filter", "groups"), pal, active=flt == "groups",
                      color=None if flt == "groups" else "#64748b"),
        ]
        if new:
            tools.append(self._btn(f"✓ SEEN ({new})", ("sig_seen",), pal, color=pal["warn"]))
        lines.append(self._join(tools))

        if not sg["connected"] and not sg["messages"]:
            lines.append(Text(f"○ {sg['status'].upper()}" + (f" — {sg['error']}" if sg["error"] else ""),
                              style=f"bold {pal['warn']}", overflow="fold"))
            lines.append(Text(f"  waiting for signal-cli at {sg['url']}", style="#64748b", overflow="fold"))
            lines.append(Text("  signal-cli -a +1NUMBER daemon --http 127.0.0.1:8080", style="#475569", overflow="fold"))
        elif not msgs:
            lines.append(Text("◌ NO MESSAGES YET" if flt == "all" else "◌ NOTHING IN THIS FILTER", style="#64748b"))
        else:
            fixed_h = st["heights"].get("signal")
            visible = max(1, (fixed_h - 3) // 2) if fixed_h else self.SIGNAL_VISIBLE
            self.signal_offset = max(0, min(self.signal_offset, max(0, len(msgs) - visible)))
            for m in msgs[self.signal_offset:self.signal_offset + visible]:
                act = ("sig_open", m["key"])
                is_new = not m["outgoing"] and m["ts_ms"] > sg["seen_ts"]
                head = Text(no_wrap=True, overflow="ellipsis")
                head.append("● " if is_new else "  ", style=self._act(act, color=pal["warn"], bold=True))
                if m["group"]:
                    head.append(f"#{m['group']}", style=self._act(act, color=pal["accent_dim"], bold=True))
                    head.append(" › ", style=self._act(act, color="#475569"))
                who_col = "#94a3b8" if m["outgoing"] else pal["accent"]
                head.append(m["sender"], style=self._act(act, color=who_col, bold=True))
                if m["to"]:
                    head.append(f" → {m['to']}", style=self._act(act, color="#94a3b8"))
                meta = f" • {fmt_age(m['ts'])}"
                if m["attachments"]:
                    meta += f" • +{m['attachments']} file{'s' if m['attachments'] != 1 else ''}"
                if m["edited"]:
                    meta += " • edited"
                if m["expires"]:
                    meta += " • ⏱"
                head.append(meta, style=self._act(act, color="#64748b"))
                lines.append(head)

                if m["deleted"]:
                    body, body_style = "⊘ message deleted", self._act(act, color="#64748b", italic=True)
                else:
                    body = m["text"]
                    if not body:
                        body = "[view-once media]" if m["view_once"] else ("[sticker]" if m["sticker"] else "[attachment]")
                    if m["quote"]:
                        body = "↪ " + body
                    body_style = self._act(act, color="#e2e8f0" if not m["outgoing"] else "#94a3b8")
                if self.signal_open == m["key"]:
                    lines.append(Padding(Text(body, style=body_style, overflow="fold"), (0, 0, 0, 4)))
                else:
                    lines.append(Text("    " + " ".join(body.split()), style=body_style, no_wrap=True, overflow="ellipsis"))

        if new:
            right = f"{new} NEW"
        elif sg["connected"]:
            right = f"LIVE • {len(sg['messages'])}"
        else:
            right = sg["status"].upper()
        return self._card(Group(*lines), "COMMS // SIGNAL", right, pal, st["minimal"], alert=bool(new), scroll="signal")

    def _render_bsky(self, st: dict, pal: dict) -> Panel:
        topics = st["bsky_trends"]["topics"]
        self.bsky_offset = max(0, min(self.bsky_offset, max(0, len(topics) - 1)))
        lines = []
        for i, t in enumerate(topics[self.bsky_offset:], self.bsky_offset + 1):
            act = ("url", t.get("url") or "")
            line = Text(overflow="fold")
            line.append(f"{i:>2}. ", style=self._act(act, color="#64748b"))
            line.append(t["name"], style=self._act(act, color=pal["accent"], bold=True))
            if t.get("count"):
                line.append(f"  {int(t['count']):,} posts", style=self._act(act, color="#64748b"))
            line.append(" ↗", style=self._act(act, color=pal["accent_dim"]))
            lines.append(line)
            if t.get("desc"):
                lines.append(Text(f"    {t['desc']}", style=self._act(act, color="#94a3b8"), overflow="fold"))
        right = f"{self.bsky_offset + 1}-{len(topics)}/{len(topics)} • CLICK TO OPEN"
        return self._card(Group(*lines), "SIGNAL // BLUESKY TRENDS", right, pal, st["minimal"], scroll="bsky")

    def _render_trending(self, st: dict, pal: dict) -> Panel:
        active_srcs = set(st["trending_sources"])
        all_items = [it for it in st["multi_trends"]["items"] if it["source"] in active_srcs]
        fixed_h = st["heights"].get("trending")
        visible = max(1, fixed_h - 2) if fixed_h else self.TRENDING_VISIBLE
        self.trending_offset = max(0, min(self.trending_offset, max(0, len(all_items) - visible)))
        items = all_items[self.trending_offset:self.trending_offset + visible]

        if not active_srcs:
            body = Text("◌ ALL TRENDING SOURCES DISABLED (press o to enable)", style="#64748b")
        elif not items:
            body = Text("fetching trends..." if not st["multi_trends"]["polled"] else "◌ NO TRENDS AVAILABLE", style="#64748b")
        else:
            lines = []
            for it in items:
                act = ("url", it.get("url") or "")
                t = Text(no_wrap=True, overflow="ellipsis")
                t.append("◆ ", style=self._act(act, color=pal["accent_dim"]))
                t.append(f"{it['tag']} ", style=self._act(act, color=it.get("color") or pal["accent"], bold=True))
                t.append(it["title"], style=self._act(act, color="#e2e8f0"))
                if it.get("meta"):
                    t.append(f" • {it['meta']}", style=self._act(act, color="#64748b"))
                lines.append(t)
            body = Group(*lines)

        lo = self.trending_offset + 1 if items else 0
        right = f"{lo}-{self.trending_offset + len(items)}/{len(all_items)} • {len(active_srcs)}/5 SRC"
        return self._card(body, "PULSE // TRENDING", right, pal, st["minimal"], scroll="trending")

    def _render_rss(self, st: dict, pal: dict) -> Panel:
        all_items = st["rss"]["items"]
        fixed_h = st["heights"].get("rss")
        visible = max(1, fixed_h - 2) if fixed_h else self.RSS_VISIBLE
        self.rss_offset = max(0, min(self.rss_offset, max(0, len(all_items) - visible)))
        items = all_items[self.rss_offset:self.rss_offset + visible]
        lines = []
        for it in items:
            col = it.get("color") or pal["accent"]
            act = ("url", it.get("link") or "")
            t = Text(no_wrap=True, overflow="ellipsis")
            t.append("◆ ", style=self._act(act, color=pal["accent_dim"]))
            t.append(f"{it['tag']} ", style=self._act(act, color=col, bold=True))
            t.append(f"{it['age']} ", style=self._act(act, color="#64748b"))
            t.append(it["title"], style=self._act(act, color="#e2e8f0"))
            lines.append(t)
        lo = self.rss_offset + 1 if items else 0
        right = f"{lo}-{self.rss_offset + len(items)}/{len(all_items)} ITEMS"
        return self._card(Group(*lines), "INTEL FEED // RSS", right, pal, st["minimal"], scroll="rss")
