from __future__ import annotations

import html
import re
import shutil
import subprocess
import time



# ---------- Formatting Helpers ----------
def human_bytes(n: float | None) -> str:
    if n is None:
        return "n/a"
    val = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(val) < 1024:
            return f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{val:.1f} PB"


def human_rate(n: float) -> str:
    return human_bytes(n) + "/s"


def fmt_uptime(seconds: float) -> str:
    secs = max(0, int(seconds))
    d, rem = divmod(secs, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    return f"{d}d {h:02}h {m:02}m {s:02}s"


def fmt_secs(seconds: float) -> str:
    secs = max(0, int(seconds))
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def fmt_ticks(ticks: int) -> str:
    return fmt_secs((ticks or 0) / 10_000_000)


def fmt_age(ts: float | None) -> str:
    if ts is None:
        return "?"
    d = max(0.0, time.time() - ts)
    if d < 3600:
        return f"{int(d // 60)}m"
    if d < 86400:
        return f"{int(d // 3600)}h"
    return f"{int(d // 86400)}d"


def clean_title(t: str) -> str:
    t = re.sub(r"<[^>]+>", "", t or "")
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


def snip(s: str | None, n: int = 160) -> str:
    return re.sub(r"\s+", " ", s or "").strip()[:n]


def ascii_bar(pct: float | None, width: int = 22) -> str:
    ratio = max(0.0, min(1.0, float(pct or 0.0) / 100.0))
    filled = int(round(ratio * width))
    return "▰" * filled + "▱" * (width - filled)


def open_in_browser(url: str) -> tuple[bool, str]:
    """Launch the desktop browser detached from the terminal (KDE: xdg-open -> kde-open)."""
    if not url or not url.startswith(("http://", "https://")):
        return False, "no link"
    for exe in ("xdg-open", "kde-open", "kde-open5", "gio"):
        path = shutil.which(exe)
        if not path:
            continue
        cmd = [path, "open", url] if exe == "gio" else [path, url]
        try:
            subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True, "opened in browser"
        except Exception as e:  # noqa: BLE001
            return False, str(e)[:30]
    return False, "xdg-open not found"
