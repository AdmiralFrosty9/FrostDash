from __future__ import annotations

import os
import platform
import socket
import threading
import time
from datetime import datetime
from pathlib import Path

try:
    import psutil
except ImportError:  # noqa: BLE001
    psutil = None

from .config import (
    FEEDS,
    MINIMAL_DEFAULT,
    MINIMAL_PANELS,
    PANELS,
    TRENDING_SOURCE_IDS,
    VERSION,
    get_theme_palette,
    load_saved_options,
    load_theme,
    sanitize_columns,
    sanitize_heights,
)
from .feeds import FeedPoller
from .games import G18Poller, Ti4Poller
from .jellyfin import JellyfinPoller
from .media import DesktopRadioPlayer, GpuPoller, LocalMediaPoller
from .notes import NOTES_DEFAULT_PATH, NotesStore
from .notifications import BskyClient, NotifPoller, RedditClient
from .proton import ProtonMailPoller
from .signal_feed import SignalPoller
from .solar import build_sun_arc_data
from .trends import BskyTrendsPoller, TrendingPoller
from .util import fmt_uptime, human_bytes, human_rate
from .weather import WeatherPoller


# ---------- State Manager ----------
class DashboardState:
    def __init__(self, args):
        saved = load_saved_options()
        if isinstance(saved.get("enabled"), list) and saved["enabled"]:
            known = saved.get("known") if isinstance(saved.get("known"), list) else [
                p for p in PANELS if p not in ("telemetry", "signal", "notes", "trending")
            ]
            self.enabled: set[str] = {p for p in saved["enabled"] if p in PANELS} | {p for p in PANELS if p not in known}
        else:
            self.enabled = set(PANELS)
        self.minimal: bool = bool(args.minimal) if args.minimal is not None else bool(saved.get("minimal", False))
        self.minimal_panels: set[str] = (
            {p for p in saved["minimal_panels"] if p in MINIMAL_PANELS}
            if isinstance(saved.get("minimal_panels"), list)
            else set(MINIMAL_DEFAULT)
        )
        self.columns: dict[str, int] = sanitize_columns(saved.get("columns"))
        self.heights: dict[str, int] = sanitize_heights(saved.get("heights"))
        if isinstance(saved.get("trending_sources"), list):
            self.trending_sources: set[str] = {
                s for s in saved["trending_sources"] if s in TRENDING_SOURCE_IDS
            }
        else:
            self.trending_sources = set(TRENDING_SOURCE_IDS)
        self.theme: str = args.theme or load_theme()
        self.trip_period: float = max(10.0, args.trip_period)
        self.lat: float = args.lat
        self.lon: float = args.lon
        self.ti4_player: str = args.ti4_player
        self.host_name = socket.gethostname()
        self.os_name = platform.system() + " " + platform.release()
        self.cpu_name = platform.processor() or "Host CPU"

        self.lock = threading.Lock()
        self._net_prev = psutil.net_io_counters() if psutil else None
        self._net_t = time.time()
        self.rx_rate = 0.0
        self.tx_rate = 0.0
        self.last_action_msg = ""
        self.last_action_t = 0.0

        self.jf = JellyfinPoller(args.url, args.api, args.jf_interval)
        self.gpu = GpuPoller()
        self.media = LocalMediaPoller()
        self.radio = DesktopRadioPlayer()
        self.ti4 = Ti4Poller(args.ti4_game, args.ti4_interval)
        self.g18 = G18Poller(args.g18_game, args.g18_player, args.g18_interval)
        self.proton = ProtonMailPoller(
            args.proton_host,
            args.proton_port,
            args.proton_user,
            args.proton_pass,
            bool(args.proton_user and args.proton_pass),
            args.proton_interval,
        )
        self.weather = WeatherPoller(args.weather_zip, args.lat, args.lon, args.weather_interval)
        self.feeds = FeedPoller(list(FEEDS), args.rss_interval)
        self.trends = BskyTrendsPoller(args.bsky_interval)
        self.multi_trends = TrendingPoller(
            args.lemmy_url, args.mastodon_url, args.trends_geo, args.trends_interval
        )

        bsky = BskyClient(args.bsky_handle, args.bsky_password)
        self.bsky_notif = NotifPoller(bsky.fetch, bool(bsky.handle and bsky.password), args.bsky_notif_interval)
        reddit = RedditClient(args.reddit_feed)
        self.reddit_notif = NotifPoller(reddit.fetch, bool(reddit.feed_url), args.reddit_interval)
        self.notes = NotesStore(Path(args.notes_file) if args.notes_file else NOTES_DEFAULT_PATH)
        self.signal = SignalPoller(args.signal_url, args.signal_account, include_groups=not args.signal_no_groups)

    def notify(self, msg: str) -> None:
        with self.lock:
            self.last_action_msg = msg
            self.last_action_t = time.time()

    def _system_payload(self) -> dict:
        now = time.time()
        cached = getattr(self, "_sys_cache", None)
        if cached is not None and now - cached[0] < 0.9:
            return cached[1]
        payload = self._system_payload_uncached(now)
        self._sys_cache = (now, payload)
        return payload

    def _system_payload_uncached(self, now: float) -> dict:
        if psutil is None:
            return {"available": False}
        cpu_pct = psutil.cpu_percent(interval=None)
        vm = psutil.virtual_memory()
        sw = psutil.swap_memory()
        disks = []
        seen = set()
        for p in psutil.disk_partitions(all=False):
            if p.device in seen or any(x in p.mountpoint for x in ("/snap", "/boot/efi")):
                continue
            seen.add(p.device)
            try:
                u = psutil.disk_usage(p.mountpoint)
                disks.append({
                    "mount": p.mountpoint,
                    "pct": u.percent,
                    "used": human_bytes(u.used),
                    "total": human_bytes(u.total),
                })
            except OSError:
                continue
            if len(disks) >= 3:
                break

        net_cur = psutil.net_io_counters()
        with self.lock:
            dt = max(now - self._net_t, 1e-6)
            if self._net_prev and net_cur:
                self.rx_rate = (net_cur.bytes_recv - self._net_prev.bytes_recv) / dt
                self.tx_rate = (net_cur.bytes_sent - self._net_prev.bytes_sent) / dt
            self._net_prev = net_cur
            self._net_t = now
            rx = self.rx_rate
            tx = self.tx_rate

        load = os.getloadavg() if hasattr(os, "getloadavg") else (0.0, 0.0, 0.0)
        cpu_temp = None
        try:
            temps = psutil.sensors_temperatures() if hasattr(psutil, "sensors_temperatures") else {}
            for chip in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz"):
                readings = [t.current for t in temps.get(chip, []) if t.current]
                if readings:
                    cpu_temp = round(max(readings))
                    break
        except Exception:  # noqa: BLE001
            cpu_temp = None
        root_disk = next((d for d in disks if d["mount"] == "/"), disks[0] if disks else None)
        return {
            "cpu_temp": cpu_temp,
            "root_pct": root_disk["pct"] if root_disk else None,
            "available": True,
            "host": self.host_name,
            "os": self.os_name,
            "cpu_model": self.cpu_name,
            "uptime": fmt_uptime(now - psutil.boot_time()),
            "load": f"{load[0]:.2f} {load[1]:.2f} {load[2]:.2f}",
            "cpu_pct": round(cpu_pct, 1),
            "mem_pct": round(vm.percent, 1),
            "mem_used": human_bytes(vm.used),
            "mem_total": human_bytes(vm.total),
            "swap_pct": round(sw.percent, 1),
            "rx_rate": human_rate(rx),
            "tx_rate": human_rate(tx),
            "disks": disks,
        }

    def build_payload(self) -> dict:
        now = datetime.now()
        ti4_snap = self.ti4.snapshot()
        g18_snap = self.g18.snapshot()
        bsky_snap = self.bsky_notif.snapshot()
        reddit_snap = self.reddit_notif.snapshot()

        ti4_state = ti4_snap.get("state") or {}
        ap = ti4_state.get("active_player") or {}
        is_ti4_turn = bool(
            ap
            and not ti4_state.get("winner")
            and (ap.get("name") or "").strip().lower() == self.ti4_player.lower()
        )
        g18_state = g18_snap.get("state") or {}
        is_g18_turn = bool(g18_state.get("is_my_turn"))

        alerts = []
        if reddit_snap["configured"] and reddit_snap["count"] > 0:
            alerts.append({"label": "REDDIT", "value": str(reddit_snap["count"]), "sub": "unread"})
        if bsky_snap["configured"] and bsky_snap["count"] > 0:
            alerts.append({"label": "BLUESKY", "value": str(bsky_snap["count"]), "sub": "unread"})
        if is_ti4_turn:
            alerts.append({"label": "TI4 TURN", "value": "!", "sub": f"{ti4_state.get('phase', '')} • {ap.get('vps', 0)}VP"})
        if is_g18_turn:
            alerts.append({"label": "18XX TURN", "value": "!", "sub": str(g18_state.get("round") or g18_state.get("title") or "")[:18]})

        with self.lock:
            enabled_list = sorted(self.enabled)
            min_list = sorted(self.minimal_panels)
            columns = dict(self.columns)
            heights = dict(self.heights)
            trending_sources = sorted(self.trending_sources)
            minimal = self.minimal
            theme_name = self.theme
            if self.last_action_msg and time.time() - self.last_action_t > 6.0:
                self.last_action_msg = ""
            action_msg = self.last_action_msg

        gpu_raw = self.gpu.snapshot()
        gpus = [
            {
                "name": g["name"],
                "load": g["load"],
                "temp": g["temp"],
                "vram_used": human_bytes(g["vram_used"]),
                "vram_total": human_bytes(g["vram_total"]),
                "vram_pct": round((g["vram_used"] / g["vram_total"]) * 100, 1)
                if g["vram_used"] and g["vram_total"]
                else None,
            }
            for g in gpu_raw["gpus"]
        ]

        return {
            "version": VERSION,
            "clock": now.strftime("%I:%M %p").lstrip("0"),
            "date": f"{now:%A, %B} {now.day}, {now.year}".upper(),
            "date_short": f"{now:%a %d %b %Y}".upper(),
            "sun_arc": build_sun_arc_data(now, self.lat, self.lon),
            "theme_name": theme_name,
            "palette": get_theme_palette(theme_name, self.trip_period),
            "minimal": minimal,
            "enabled": enabled_list,
            "minimal_panels": min_list,
            "columns": columns,
            "heights": heights,
            "trending_sources": trending_sources,
            "action_msg": action_msg,
            "alerts": alerts,
            "system": self._system_payload(),
            "gpu": {"gpus": gpus, "polled": gpu_raw["polled"]},
            "media": self.media.snapshot(),
            "radio": self.radio.snapshot(),
            "ti4": ti4_snap,
            "g18": g18_snap,
            "proton": self.proton.snapshot(),
            "signal": self.signal.snapshot(),
            "weather": self.weather.snapshot(),
            "jellyfin": self.jf.snapshot(),
            "bsky_trends": self.trends.snapshot(),
            "multi_trends": self.multi_trends.snapshot(),
            "rss": self.feeds.snapshot(),
        }
