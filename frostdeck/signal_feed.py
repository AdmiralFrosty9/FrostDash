from __future__ import annotations

import json
import requests
import threading
import time

from .config import CONFIG_DIR, UA


# ---------- Signal (read-only, via signal-cli daemon --http) ----------
SIGNAL_MAX_MESSAGES = 200
SIGNAL_STATE_FILE = CONFIG_DIR / "signal_state.json"   # stores ONLY the "seen up to" timestamp, never message text
SIGNAL_REPLAY_ALL_ID = "frostdeck-replay-all"          # unknown id -> daemon replays its whole in-memory buffer


class SignalPoller:
    """Read-only Signal feed from a local signal-cli daemon (HTTP mode).

    Listens to GET /api/v1/events (Server-Sent Events). Never sends messages,
    read receipts, or typing indicators. Message text is kept in memory only.
    Group names come from the envelope, falling back to a JSON-RPC listGroups call.
    """

    def __init__(self, url: str, account: str = "", include_groups: bool = True):
        self.url = (url or "").strip().rstrip("/")
        self.account = (account or "").strip()
        self.include_groups = include_groups
        self.configured = bool(self.url)
        self.lock = threading.Lock()
        self.messages: list[dict] = []          # newest first
        self.connected = False
        self.status = "connecting" if self.configured else "disabled"
        self.error: str | None = None
        self.group_names: dict[str, str] = {}
        self._groups_t = 0.0
        self.last_event_id = SIGNAL_REPLAY_ALL_ID
        self.seen_ts = self._load_seen()
        self._stop = threading.Event()
        if self.configured:
            threading.Thread(target=self._run, daemon=True).start()

    # ----- persistence (seen marker only) -----
    @staticmethod
    def _load_seen() -> float:
        try:
            raw = json.loads(SIGNAL_STATE_FILE.read_text())
            v = float(raw.get("seen_ts", 0))
            if v > 0:
                return v
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        return time.time() * 1000.0             # first run: nothing already received counts as new

    def _save_seen(self) -> None:
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            SIGNAL_STATE_FILE.write_text(json.dumps({"seen_ts": self.seen_ts}) + "\n")
        except OSError:
            pass

    # ----- SSE loop -----
    def _run(self):
        backoff = 2.0
        while not self._stop.is_set():
            try:
                headers = {"Accept": "text/event-stream", "User-Agent": UA, "Cache-Control": "no-cache"}
                if self.last_event_id:
                    headers["Last-Event-ID"] = self.last_event_id
                with requests.get(self.url + "/api/v1/events", headers=headers, stream=True, timeout=(5, 180)) as r:
                    r.raise_for_status()
                    with self.lock:
                        self.connected, self.status, self.error = True, "live", None
                    backoff = 2.0
                    self._refresh_groups(force=True)
                    self._consume(r)
                with self.lock:
                    self.connected, self.status = False, "reconnecting"
            except requests.exceptions.ReadTimeout:
                with self.lock:
                    self.connected, self.status = False, "reconnecting"
                continue
            except requests.exceptions.ConnectionError:
                with self.lock:
                    self.connected, self.status = False, "offline"
                    self.error = "signal-cli daemon not reachable"
            except Exception as e:  # noqa: BLE001
                with self.lock:
                    self.connected, self.status = False, "offline"
                    self.error = str(e)[:60]
            self._stop.wait(backoff)
            backoff = min(60.0, backoff * 2)

    def _consume(self, r) -> None:
        ev_id = None
        data: list[str] = []
        for raw in r.iter_lines(chunk_size=1):
            if self._stop.is_set():
                return
            line = (raw or b"").decode("utf-8", "replace").rstrip("\r")
            if line == "":
                if data:
                    self._handle_event("\n".join(data))
                    if ev_id:
                        self.last_event_id = ev_id
                data, ev_id = [], None
                continue
            if line.startswith(":"):
                continue
            field, _, value = line.partition(":")
            if value.startswith(" "):
                value = value[1:]
            if field == "data":
                data.append(value)
            elif field == "id":
                ev_id = value

    # ----- group names -----
    def _refresh_groups(self, force: bool = False) -> None:
        if not force and time.time() - self._groups_t < 60:
            return
        self._groups_t = time.time()
        req = {"jsonrpc": "2.0", "method": "listGroups", "id": "frostdeck-groups"}
        if self.account:
            req["params"] = {"account": self.account}
        try:
            r = requests.post(self.url + "/api/v1/rpc", json=req, timeout=5, headers={"User-Agent": UA})
            res = r.json().get("result") or []
            names = {g.get("id"): (g.get("name") or "").strip() for g in res if isinstance(g, dict) and g.get("id")}
            with self.lock:
                self.group_names.update({k: v for k, v in names.items() if v})
                for m in self.messages:
                    if m["group_id"] and m["group"] == "Group" and self.group_names.get(m["group_id"]):
                        m["group"] = self.group_names[m["group_id"]]
        except Exception:  # noqa: BLE001
            pass

    # ----- event parsing -----
    @staticmethod
    def _apply_mentions(text: str, mentions) -> str:
        if not text or "\ufffc" not in text or not isinstance(mentions, list):
            return text
        for m in sorted((m for m in mentions if isinstance(m, dict)), key=lambda m: m.get("start", 0)):
            name = m.get("name") or m.get("number") or "someone"
            text = text.replace("\ufffc", f"@{name}", 1)
        return text

    def _handle_event(self, payload: str) -> None:
        try:
            obj = json.loads(payload)
        except ValueError:
            return
        if isinstance(obj, dict) and isinstance(obj.get("params"), dict):
            obj = obj["params"]
        if not isinstance(obj, dict):
            return
        acct = obj.get("account")
        if self.account and acct and acct != self.account:
            return
        env = obj.get("envelope") or {}
        src_name = env.get("sourceName") or env.get("sourceNumber") or env.get("source") or "Unknown"
        src_id = env.get("sourceUuid") or env.get("sourceNumber") or env.get("source") or "?"

        em = env.get("editMessage")
        if isinstance(em, dict):
            target = em.get("targetSentTimestamp")
            new_dm = em.get("dataMessage") or {}
            new_text = self._apply_mentions(new_dm.get("message") or "", new_dm.get("mentions"))
            with self.lock:
                for m in self.messages:
                    if m["ts_ms"] == target and m["sender_id"] == src_id:
                        m["text"], m["edited"] = new_text, True
            return

        dm = env.get("dataMessage")
        outgoing = False
        dest = ""
        if not isinstance(dm, dict):
            sent = (env.get("syncMessage") or {}).get("sentMessage")
            if not isinstance(sent, dict):
                return
            dm, outgoing = sent, True
            dest = sent.get("destinationName") or sent.get("destinationNumber") or sent.get("destination") or ""

        rd = dm.get("remoteDelete")
        if isinstance(rd, dict):
            with self.lock:
                for m in self.messages:
                    if m["ts_ms"] == rd.get("timestamp") and (m["sender_id"] == src_id or outgoing):
                        m["deleted"], m["text"] = True, ""
            return
        if dm.get("reaction"):
            return

        text = self._apply_mentions(dm.get("message") or "", dm.get("mentions"))
        atts = dm.get("attachments") or []
        sticker = bool(dm.get("sticker"))
        if not text and not atts and not sticker:
            return

        group = dm.get("groupInfo") or {}
        gid = group.get("groupId") if isinstance(group, dict) else None
        if gid and not self.include_groups:
            return
        gname = None
        if gid:
            gname = (group.get("groupName") or "").strip() or self.group_names.get(gid)
            if not gname:
                self._refresh_groups()
                gname = self.group_names.get(gid) or "Group"

        ts_ms = dm.get("timestamp") or env.get("timestamp") or int(time.time() * 1000)
        msg = {
            "key": f"{'me' if outgoing else src_id}:{ts_ms}",
            "ts_ms": ts_ms,
            "ts": ts_ms / 1000.0,
            "sender": "You" if outgoing else src_name,
            "sender_id": "me" if outgoing else src_id,
            "to": dest if (outgoing and not gid) else "",
            "group": gname,
            "group_id": gid,
            "text": text,
            "attachments": len(atts) if isinstance(atts, list) else 0,
            "sticker": sticker,
            "view_once": bool(dm.get("viewOnce")),
            "quote": bool(dm.get("quote")),
            "expires": int(dm.get("expiresInSeconds") or 0),
            "outgoing": outgoing,
            "edited": False,
            "deleted": False,
        }
        with self.lock:
            if any(m["key"] == msg["key"] for m in self.messages):
                return
            self.messages.append(msg)
            self.messages.sort(key=lambda m: m["ts_ms"], reverse=True)
            del self.messages[SIGNAL_MAX_MESSAGES:]

    # ----- public -----
    def mark_seen(self) -> None:
        with self.lock:
            newest = max((m["ts_ms"] for m in self.messages), default=0)
            self.seen_ts = max(self.seen_ts, newest, time.time() * 1000.0)
        self._save_seen()

    def snapshot(self) -> dict:
        now = time.time()
        with self.lock:
            self.messages = [m for m in self.messages if not m["expires"] or m["ts"] + m["expires"] > now]
            msgs = [dict(m) for m in self.messages]
            seen = self.seen_ts
            return {
                "configured": self.configured,
                "connected": self.connected,
                "status": self.status,
                "error": self.error,
                "url": self.url,
                "messages": msgs,
                "seen_ts": seen,
                "new_count": sum(1 for m in msgs if not m["outgoing"] and m["ts_ms"] > seen),
            }
