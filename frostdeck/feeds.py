from __future__ import annotations

import requests
import threading
from calendar import timegm
from concurrent.futures import ThreadPoolExecutor

try:
    import feedparser
except ImportError:  # noqa: BLE001
    feedparser = None

from .config import PER_FEED, UA
from .util import clean_title, fmt_age


def fetch_feed(feed: tuple[str, str, str, str]) -> list[dict]:
    tag, _name, url, color = feed
    if feedparser is None:
        return []
    r = requests.get(url, headers={"User-Agent": UA}, timeout=8)
    r.raise_for_status()
    parsed = feedparser.parse(r.content)
    out = []
    for e in (parsed.entries or [])[:PER_FEED]:
        title = clean_title(e.get("title", ""))
        if not title:
            continue
        ts_struct = e.get("published_parsed") or e.get("updated_parsed")
        ts = timegm(ts_struct) if ts_struct else None
        out.append({
            "tag": tag,
            "color": color,
            "title": title,
            "link": e.get("link", ""),
            "ts": ts,
            "age": fmt_age(ts),
        })
    return out


class FeedPoller:
    def __init__(self, feeds: list[tuple[str, str, str, str]], interval: float = 900.0):
        self.feeds = feeds
        self.interval = max(60.0, interval)
        self.lock = threading.Lock()
        self.items: list[dict] = []
        self.errors: dict[str, str] = {}
        self.polled = False
        self._stop = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while not self._stop.is_set():
            merged: list[dict] = []
            errors: dict[str, str] = {}
            seen = set()
            with ThreadPoolExecutor(max_workers=max(1, len(self.feeds))) as ex:
                futs = {f[0]: ex.submit(fetch_feed, f) for f in self.feeds}
            for tag, fut in futs.items():
                try:
                    for it in fut.result():
                        key = it["link"] or (it["tag"], it["title"])
                        if key not in seen:
                            seen.add(key)
                            merged.append(it)
                except Exception as e:  # noqa: BLE001
                    errors[tag] = str(e)[:30]
            merged.sort(key=lambda x: x["ts"] or 0, reverse=True)
            with self.lock:
                self.items = merged[:25]
                self.errors = errors
                self.polled = True
            self._stop.wait(self.interval)

    def snapshot(self) -> dict:
        with self.lock:
            return {"items": list(self.items), "errors": dict(self.errors), "polled": self.polled}
