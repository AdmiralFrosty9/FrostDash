from __future__ import annotations

import requests
import threading

from .util import fmt_ticks


class JellyfinPoller:
    def __init__(self, url: str, key: str, interval: float = 5.0):
        self.url = url.rstrip("/")
        self.key = key.strip()
        self.interval = max(2.0, interval)
        self.lock = threading.Lock()
        self.info: dict = {}
        self.counts: dict = {}
        self.sessions: list[dict] = []
        self.error: str | None = None
        self.polled = False
        self._stop = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _get(self, path: str):
        r = requests.get(
            self.url + path,
            headers={
                "Authorization": f'MediaBrowser Token="{self.key}"',
                "X-Emby-Token": self.key,
                "Accept": "application/json",
            },
            timeout=4,
        )
        r.raise_for_status()
        return r.json()

    def _run(self):
        while not self._stop.is_set():
            try:
                info = self._get("/System/Info")
                sessions = self._get("/Sessions")
                try:
                    counts = self._get("/Items/Counts")
                except requests.RequestException:
                    counts = {}
                with self.lock:
                    self.info, self.sessions, self.counts = info, sessions, counts
                    self.error = None
                    self.polled = True
            except Exception as e:  # noqa: BLE001
                with self.lock:
                    self.error = str(e)[:50]
                    self.polled = True
            self._stop.wait(self.interval)

    def snapshot(self) -> dict:
        with self.lock:
            active = []
            for s in self.sessions:
                item = s.get("NowPlayingItem")
                if not item:
                    continue
                ps = s.get("PlayState") or {}
                pos = ps.get("PositionTicks", 0) or 0
                total = item.get("RunTimeTicks") or 0
                title = item.get("Name", "?")
                if item.get("Type") == "Episode":
                    sn = item.get("ParentIndexNumber")
                    en = item.get("IndexNumber")
                    tag = f"S{sn:02}E{en:02} " if isinstance(sn, int) and isinstance(en, int) else ""
                    title = f"{item.get('SeriesName', '')} {tag}{title}".strip()
                active.append({
                    "user": s.get("UserName", "?"),
                    "device": s.get("DeviceName") or s.get("Client", "?"),
                    "title": title,
                    "paused": bool(ps.get("IsPaused")),
                    "method": ps.get("PlayMethod") or "DirectPlay",
                    "pct": round((pos / total) * 100, 1) if total else 0.0,
                    "pos": fmt_ticks(pos),
                    "total": fmt_ticks(total),
                })
            return {
                "url": self.url,
                "online": bool(self.info) and not self.error,
                "error": self.error,
                "polled": self.polled,
                "server_name": self.info.get("ServerName", "?"),
                "version": self.info.get("Version", "?"),
                "counts": self.counts,
                "active": active,
                "session_count": len(self.sessions),
            }
