from __future__ import annotations

import email
import imaplib
import re
import ssl
import threading
from email.header import decode_header
from email.header import make_header
from email.utils import parsedate_to_datetime

from .config import PROTON_ITEMS
from .util import fmt_age


# ---------- Proton Mail Bridge ----------
def _decode_mime(val: str) -> str:
    if not val:
        return ""
    try:
        return str(make_header(decode_header(val)))
    except Exception:  # noqa: BLE001
        return val


def _clean_sender(raw_from: str) -> str:
    decoded = re.sub(r"\s+", " ", _decode_mime(raw_from)).strip()
    m = re.match(r'^"?([^"<]+?)"?\s*<[^>]+>$', decoded)
    return m.group(1).strip() if m else (decoded or "unknown")


def _parse_ts(raw_date: str) -> float | None:
    if not raw_date:
        return None
    try:
        dt = parsedate_to_datetime(raw_date)
        if dt.tzinfo is None:
            dt = dt.astimezone()
        return dt.timestamp()
    except Exception:  # noqa: BLE001
        return None


def _connect_proton(host: str, port: int, username: str, password: str, readonly: bool = True):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    conn = imaplib.IMAP4(host, int(port), timeout=8)
    conn.starttls(ssl_context=ctx)
    typ, _ = conn.login(username, password)
    if typ != "OK":
        conn.logout()
        raise RuntimeError("IMAP login failed")
    typ, _ = conn.select("INBOX", readonly=readonly)
    if typ != "OK":
        conn.logout()
        raise RuntimeError("failed to select INBOX")
    return conn


def fetch_proton_inbox(host: str, port: int, username: str, password: str, limit: int = PROTON_ITEMS) -> tuple[int, list[dict]]:
    conn = _connect_proton(host, port, username, password, readonly=True)
    try:
        typ, unseen_data = conn.search(None, "UNSEEN")
        ids = unseen_data[0].split() if (typ == "OK" and unseen_data and unseen_data[0]) else []
        unread_count = len(ids)
        messages = []
        for mid in reversed(ids[-max(1, limit * 4):]):
            mid_str = mid.decode("ascii", errors="ignore").strip()
            typ, hdr_data = conn.fetch(mid, "(FLAGS BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            if typ != "OK" or not hdr_data:
                continue
            raw_hdr = b""
            for item in hdr_data:
                if isinstance(item, tuple) and len(item) > 1 and item[1]:
                    raw_hdr += item[1]
            msg = email.message_from_bytes(raw_hdr)
            ts = _parse_ts(msg.get("Date", ""))
            messages.append({
                "msg_id": mid_str,
                "sender": _clean_sender(msg.get("From", "")),
                "subject": re.sub(r"\s+", " ", _decode_mime(msg.get("Subject", ""))).strip() or "(no subject)",
                "ts": ts,
                "age": fmt_age(ts),
            })
        messages.sort(key=lambda m: m["ts"] or 0.0, reverse=True)
        return unread_count, messages[:limit]
    finally:
        try:
            conn.logout()
        except Exception:  # noqa: BLE001
            pass


def proton_mark_read(host: str, port: int, username: str, password: str, msg_id: str) -> None:
    conn = _connect_proton(host, port, username, password, readonly=False)
    try:
        typ, _ = conn.store(msg_id.encode("ascii"), "+FLAGS", "\\Seen")
        if typ != "OK":
            raise RuntimeError("mark read failed")
    finally:
        try:
            conn.logout()
        except Exception:  # noqa: BLE001
            pass


class ProtonMailPoller:
    def __init__(self, host: str, port: int, username: str, password: str, configured: bool, interval: float = 60.0):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.configured = configured
        self.interval = max(15.0, interval)
        self.lock = threading.Lock()
        self.unread_count = 0
        self.messages: list[dict] = []
        self.error = None
        self.polled = False
        self._wake = threading.Event()
        self._stop = threading.Event()
        if configured:
            threading.Thread(target=self._run, daemon=True).start()

    def mark_top_read(self) -> tuple[bool, str]:
        with self.lock:
            msg_id = self.messages[0]["msg_id"] if self.messages else ""
        return self.mark_read(msg_id)

    def mark_read(self, msg_id: str) -> tuple[bool, str]:
        if not self.configured or not msg_id:
            return False, "no unread msg"
        try:
            proton_mark_read(self.host, self.port, self.username, self.password, msg_id)
            with self.lock:
                self.messages = [m for m in self.messages if m["msg_id"] != msg_id]
                if self.unread_count > 0:
                    self.unread_count -= 1
                self.error = None
            self._wake.set()
            return True, "marked msg read"
        except Exception as e:  # noqa: BLE001
            msg = str(e)[:40]
            with self.lock:
                self.error = msg
            return False, msg

    def _run(self):
        while not self._stop.is_set():
            try:
                cnt, msgs = fetch_proton_inbox(self.host, self.port, self.username, self.password, limit=PROTON_ITEMS)
                with self.lock:
                    self.unread_count = cnt
                    self.messages = msgs
                    self.error = None
                    self.polled = True
            except Exception as e:  # noqa: BLE001
                with self.lock:
                    self.error = str(e)[:50]
                    self.polled = True
            self._wake.wait(self.interval)
            self._wake.clear()

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "configured": self.configured,
                "unread_count": self.unread_count,
                "messages": list(self.messages),
                "error": self.error,
                "polled": self.polled,
            }
