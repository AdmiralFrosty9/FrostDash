from __future__ import annotations

import requests
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from datetime import timedelta
from datetime import timezone

try:
    import feedparser
except ImportError:  # noqa: BLE001
    feedparser = None

from .config import (
    BSKY_TRENDS_URL,
    BSKY_TREND_LIMIT,
    TRENDING_PER_SOURCE,
    TRENDING_SOURCE_IDS,
    UA,
)
from .util import clean_title, snip


def bsky_topic_url(topic: dict, name: str) -> str:
    """Trending-topic links come back as site-relative paths (e.g. /profile/.../feed/...)."""
    link = str(topic.get("link") or "").strip()
    if link.startswith(("http://", "https://")):
        return link
    if link.startswith("/"):
        return "https://bsky.app" + link
    return "https://bsky.app/search?q=" + requests.utils.quote(name)


class BskyTrendsPoller:
    def __init__(self, interval: float = 900.0):
        self.interval = max(60.0, interval)
        self.lock = threading.Lock()
        self.topics: list[dict] = []
        self.error = None
        self.polled = False
        self._stop = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while not self._stop.is_set():
            try:
                r = requests.get(BSKY_TRENDS_URL, params={"limit": BSKY_TREND_LIMIT}, headers={"User-Agent": UA}, timeout=8)
                r.raise_for_status()
                topics = []
                for t in r.json().get("topics", []):
                    name = (t.get("displayName") or t.get("topic") or "").strip()
                    if name:
                        topics.append({
                            "name": name,
                            "desc": snip(t.get("description"), 240),
                            "count": t.get("count"),
                            "url": bsky_topic_url(t, name),
                        })
                with self.lock:
                    self.topics, self.error, self.polled = topics, None, True
            except Exception as e:  # noqa: BLE001
                with self.lock:
                    self.error = str(e)[:45]
                    self.polled = True
            self._stop.wait(self.interval)

    def snapshot(self) -> dict:
        with self.lock:
            return {"topics": list(self.topics), "error": self.error, "polled": self.polled}


def _fetch_hn_trends(limit: int = TRENDING_PER_SOURCE) -> list[dict]:
    r = requests.get("https://hacker-news.firebaseio.com/v0/topstories.json", headers={"User-Agent": UA}, timeout=8)
    r.raise_for_status()
    ids = (r.json() or [])[:limit]
    items = []
    for sid in ids:
        ir = requests.get(f"https://hacker-news.firebaseio.com/v0/item/{sid}.json", headers={"User-Agent": UA}, timeout=6)
        ir.raise_for_status()
        d = ir.json() or {}
        title = clean_title(d.get("title", ""))
        if title:
            items.append({
                "source": "hn",
                "tag": "HN",
                "color": "#fb923c",
                "title": title,
                "meta": f"{d.get('score', 0)} pts",
                "url": d.get("url") or f"https://news.ycombinator.com/item?id={sid}",
            })
    return items


def _fetch_lemmy_trends(instance: str = "https://lemmy.world", limit: int = TRENDING_PER_SOURCE) -> list[dict]:
    r = requests.get(
        f"{instance.rstrip('/')}/api/v3/post/list",
        params={"sort": "Hot", "limit": limit, "type_": "All"},
        headers={"User-Agent": UA},
        timeout=8,
    )
    r.raise_for_status()
    items = []
    for row in (r.json().get("posts") or [])[:limit]:
        post = row.get("post") or {}
        comm = row.get("community") or {}
        counts = row.get("counts") or {}
        title = clean_title(post.get("name", ""))
        if title:
            cname = comm.get("name") or ""
            items.append({
                "source": "lemmy",
                "tag": "LMY",
                "color": "#4ade80",
                "title": title,
                "meta": f"!{cname} • {counts.get('score', 0)}↑" if cname else f"{counts.get('score', 0)}↑",
                "url": post.get("ap_id") or post.get("url") or "",
            })
    return items


def _fetch_mastodon_trends(instance: str = "https://mastodon.social", limit: int = TRENDING_PER_SOURCE) -> list[dict]:
    r = requests.get(
        f"{instance.rstrip('/')}/api/v1/trends/tags",
        params={"limit": limit},
        headers={"User-Agent": UA},
        timeout=8,
    )
    r.raise_for_status()
    items = []
    for tag in (r.json() or [])[:limit]:
        name = (tag.get("name") or "").strip()
        if not name:
            continue
        hist = tag.get("history") or []
        uses = sum(int(h.get("uses") or 0) for h in hist[:2])
        items.append({
            "source": "mastodon",
            "tag": "MST",
            "color": "#a78bfa",
            "title": f"#{name}",
            "meta": f"{uses:,} posts" if uses else "trending",
            "url": tag.get("url") or f"{instance.rstrip('/')}/tags/{name}",
        })
    return items


def _fetch_google_trends(geo: str = "US", limit: int = TRENDING_PER_SOURCE) -> list[dict]:
    if feedparser is None:
        return []
    r = requests.get(
        "https://trends.google.com/trending/rss",
        params={"geo": geo},
        headers={"User-Agent": UA},
        timeout=8,
    )
    r.raise_for_status()
    parsed = feedparser.parse(r.content)
    items = []
    for e in (parsed.entries or [])[:limit]:
        title = clean_title(e.get("title", ""))
        if not title:
            continue
        traffic = clean_title(e.get("ht_approx_traffic", ""))
        items.append({
            "source": "google",
            "tag": "GGL",
            "color": "#60a5fa",
            "title": title,
            "meta": traffic or "search trend",
            "url": e.get("link") or f"https://trends.google.com/trends/explore?q={requests.utils.quote(title)}",
        })
    return items


def _fetch_wikipedia_trends(limit: int = TRENDING_PER_SOURCE) -> list[dict]:
    for delta_days in (1, 2):
        dt = datetime.now(timezone.utc) - timedelta(days=delta_days)
        url = f"https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/all-access/{dt:%Y/%m/%d}"
        r = requests.get(url, headers={"User-Agent": "FrostDeck/2.4 (https://github.com/frostdeck)"}, timeout=8)
        if r.status_code != 200:
            continue
        articles = (((r.json().get("items") or [{}])[0]).get("articles") or [])
        items = []
        for art in articles:
            raw_title = str(art.get("article") or "")
            if not raw_title or raw_title == "Main_Page" or raw_title.startswith(("Special:", "Wikipedia:", "Portal:", "File:")):
                continue
            pretty = raw_title.replace("_", " ")
            views = int(art.get("views") or 0)
            items.append({
                "source": "wiki",
                "tag": "WIK",
                "color": "#f8fafc",
                "title": pretty,
                "meta": f"{views:,} views",
                "url": f"https://en.wikipedia.org/wiki/{requests.utils.quote(raw_title)}",
            })
            if len(items) >= limit:
                return items
    return []


class TrendingPoller:
    def __init__(self, lemmy_url: str, mastodon_url: str, google_geo: str, interval: float = 900.0):
        self.lemmy_url = lemmy_url
        self.mastodon_url = mastodon_url
        self.google_geo = google_geo
        self.interval = max(60.0, interval)
        self.lock = threading.Lock()
        self.items: list[dict] = []
        self.errors: dict[str, str] = {}
        self.polled = False
        self._stop = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        fetchers = {
            "hn": _fetch_hn_trends,
            "lemmy": lambda: _fetch_lemmy_trends(self.lemmy_url),
            "mastodon": lambda: _fetch_mastodon_trends(self.mastodon_url),
            "google": lambda: _fetch_google_trends(self.google_geo),
            "wiki": _fetch_wikipedia_trends,
        }
        while not self._stop.is_set():
            by_source: dict[str, list[dict]] = {}
            errors: dict[str, str] = {}
            with ThreadPoolExecutor(max_workers=len(fetchers)) as ex:
                futs = {src: ex.submit(fn) for src, fn in fetchers.items()}
            for src, fut in futs.items():
                try:
                    by_source[src] = fut.result()
                except Exception as e:  # noqa: BLE001
                    errors[src] = str(e)[:30]
            merged: list[dict] = []
            for idx in range(TRENDING_PER_SOURCE):
                for src in TRENDING_SOURCE_IDS:
                    bucket = by_source.get(src) or []
                    if idx < len(bucket):
                        merged.append(bucket[idx])
            with self.lock:
                self.items = merged
                self.errors = errors
                self.polled = True
            self._stop.wait(self.interval)

    def snapshot(self) -> dict:
        with self.lock:
            return {"items": list(self.items), "errors": dict(self.errors), "polled": self.polled}
