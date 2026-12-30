from __future__ import annotations

import re
import requests
import threading

try:
    import feedparser
except ImportError:  # noqa: BLE001
    feedparser = None

from .config import BSKY_PDS, UA
from .util import clean_title, snip


# ---------- Notifications, BlueSky Trends, Multi-Source Trending, RSS, Jellyfin ----------
BSKY_ICONS = {"like": "♥", "repost": "↻", "follow": "+", "mention": "@", "reply": "↩", "quote": "❞"}
BSKY_VERBS = {
    "like": "liked your post",
    "repost": "reposted your post",
    "follow": "followed you",
    "mention": "mentioned you",
    "reply": "replied",
    "quote": "quoted your post",
}


class BskyClient:
    def __init__(self, handle: str = "", password: str = "", pds: str = BSKY_PDS):
        self.handle = (handle or "").strip().lstrip("@")
        self.password = (password or "").strip()
        self.pds = pds.rstrip("/")
        self.access = self.refresh = None

    def _headers(self, token: str | None = None) -> dict:
        h = {"User-Agent": UA, "Accept": "application/json"}
        if token:
            h["Authorization"] = f"Bearer {token}"
        return h

    def login(self):
        r = requests.post(
            f"{self.pds}/xrpc/com.atproto.server.createSession",
            headers=self._headers(),
            json={"identifier": self.handle, "password": self.password},
            timeout=8,
        )
        r.raise_for_status()
        j = r.json()
        self.access, self.refresh = j["accessJwt"], j["refreshJwt"]

    def get(self, nsid: str, params: dict | None = None) -> dict:
        if not self.access:
            self.login()
        r = requests.get(f"{self.pds}/xrpc/{nsid}", params=params, headers=self._headers(self.access), timeout=8)
        if r.status_code in (400, 401):
            self.login()
            r = requests.get(f"{self.pds}/xrpc/{nsid}", params=params, headers=self._headers(self.access), timeout=8)
        r.raise_for_status()
        return r.json()

    def fetch(self) -> tuple[int, list[dict]]:
        count = int(self.get("app.bsky.notification.getUnreadCount").get("count", 0))
        data = self.get("app.bsky.notification.listNotifications", {"limit": 10})
        items = []
        for n in data.get("notifications", []):
            a = n.get("author") or {}
            who = a.get("displayName") or a.get("handle") or "?"
            base = (n.get("reason") or "").split("-via-")[0]
            txt = f"{who} {BSKY_VERBS.get(base, base)}"
            body = snip((n.get("record") or {}).get("text"), 100)
            if base in ("reply", "mention", "quote") and body:
                txt += f": {body}"
            items.append({"icon": BSKY_ICONS.get(base, "•"), "text": txt, "unread": not n.get("isRead", True)})
        return count, items


class RedditClient:
    def __init__(self, feed_url: str = ""):
        self.feed_url = (feed_url or "").strip()

    def fetch(self) -> tuple[int, list[dict]]:
        if not self.feed_url or feedparser is None:
            return 0, []
        r = requests.get(self.feed_url, timeout=8, headers={"User-Agent": UA})
        r.raise_for_status()
        parsed = feedparser.parse(r.content)
        items = []
        for e in (parsed.entries or [])[:10]:
            who = re.sub(r"^/", "", clean_title(e.get("author", "")))
            title = clean_title(e.get("title", ""))
            items.append({"icon": "✉", "text": f"{who}: {title}" if who else title, "unread": True})
        return len(parsed.entries or []), items


class NotifPoller:
    def __init__(self, fetch_fn, configured: bool, interval: float = 60.0):
        self.fetch_fn = fetch_fn
        self.configured = configured
        self.interval = max(15.0, interval)
        self.lock = threading.Lock()
        self.count = 0
        self.items: list[dict] = []
        self.error = None
        self.polled = False
        self._stop = threading.Event()
        if configured:
            threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while not self._stop.is_set():
            try:
                cnt, items = self.fetch_fn()
                with self.lock:
                    self.count, self.items, self.error, self.polled = cnt, items, None, True
            except Exception as e:  # noqa: BLE001
                with self.lock:
                    self.error = str(e)[:45]
                    self.polled = True
            self._stop.wait(self.interval)

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "configured": self.configured,
                "count": self.count,
                "items": list(self.items),
                "error": self.error,
                "polled": self.polled,
            }
