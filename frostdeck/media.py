from __future__ import annotations

import json
import shutil
import subprocess
import threading
import urllib.request

from .config import SOMAFM_STATIONS

SOMAFM_CHANNELS_URL = "https://somafm.com/channels.json"


# ---------- GPU, Local Media & Internet Radio ----------
def read_gpus() -> list[dict]:
    gpus = []
    exe = shutil.which("nvidia-smi")
    if exe:
        try:
            r = subprocess.run(
                [exe, "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=4,
            )
            if r.returncode == 0:
                for line in r.stdout.strip().splitlines():
                    parts = [p.strip() for p in line.rsplit(",", 4)]
                    if len(parts) == 5:
                        name, util, temp, used, total = parts
                        gpus.append({
                            "name": name,
                            "load": float(util) if util.replace(".", "", 1).isdigit() else None,
                            "temp": float(temp) if temp.replace(".", "", 1).isdigit() else None,
                            "vram_used": float(used) * 1024 * 1024 if used.replace(".", "", 1).isdigit() else None,
                            "vram_total": float(total) * 1024 * 1024 if total.replace(".", "", 1).isdigit() else None,
                        })
        except Exception:  # noqa: BLE001
            pass
    return gpus


class GpuPoller:
    def __init__(self, interval: float = 3.0):
        self.interval = interval
        self.lock = threading.Lock()
        self.gpus: list[dict] = []
        self.polled = False
        self._stop = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while not self._stop.is_set():
            g = read_gpus()
            with self.lock:
                self.gpus = g
                self.polled = True
            self._stop.wait(self.interval)

    def snapshot(self) -> dict:
        with self.lock:
            return {"gpus": list(self.gpus), "polled": self.polled}


def read_local_media() -> list[dict]:
    exe = shutil.which("playerctl")
    if not exe:
        return []
    fmt = "{{status}}\t{{playerName}}\t{{artist}}\t{{title}}\t{{album}}\t{{position}}\t{{mpris:length}}"
    try:
        r = subprocess.run([exe, "-a", "metadata", "--format", fmt], capture_output=True, text=True, timeout=2)
    except Exception:  # noqa: BLE001
        return []
    if r.returncode != 0:
        return []
    players = []
    for line in r.stdout.strip().splitlines():
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        status, raw_player, artist, title, album, pos_raw, len_raw = parts[:7]
        if status not in ("Playing", "Paused"):
            continue
        pos_sec = int(pos_raw) / 1_000_000.0 if pos_raw.isdigit() else 0.0
        len_sec = int(len_raw) / 1_000_000.0 if len_raw.isdigit() else 0.0
        players.append({
            "status": status,
            "raw_player": raw_player.strip(),
            "player": raw_player.capitalize() or "Media",
            "artist": artist.strip(),
            "title": title.strip() or "Unknown Title",
            "album": album.strip(),
            "pos": pos_sec,
            "length": len_sec,
        })
    players.sort(key=lambda p: 0 if p["status"] == "Playing" else 1)
    return players


def control_local_media(action: str, player_name: str = "", value: str = "") -> bool:
    exe = shutil.which("playerctl")
    if not exe or action not in ("previous", "play-pause", "next", "stop", "position"):
        return False
    cmd = [exe]
    if player_name:
        cmd.extend(["-p", player_name])
    cmd.append(action)
    if action == "position":
        if not value:
            return False
        cmd.append(value)
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=2)
        return True
    except Exception:  # noqa: BLE001
        return False


class LocalMediaPoller:
    def __init__(self, interval: float = 2.0):
        self.interval = interval
        self.lock = threading.Lock()
        self.players: list[dict] = []
        self.polled = False
        self._wake = threading.Event()
        self._stop = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def trigger_refresh(self):
        self._wake.set()

    def _run(self):
        while not self._stop.is_set():
            p = read_local_media()
            with self.lock:
                self.players = p
                self.polled = True
            self._wake.wait(self.interval)
            self._wake.clear()

    def snapshot(self) -> dict:
        with self.lock:
            return {"players": list(self.players), "polled": self.polled}


def _parse_now_playing(raw_track: str) -> tuple[str, str]:
    """Split 'Artist - Title' strings into (artist, title)."""
    cleaned = " ".join(raw_track.split()).strip()
    if not cleaned:
        return "", ""
    for sep in (" - ", " – ", " — ", " : ", " | "):
        if sep in cleaned:
            artist, title = cleaned.split(sep, 1)
            return artist.strip() or "Unknown Artist", title.strip() or cleaned
    return "Unknown Artist", cleaned


def _fetch_somafm_now_playing(station_id: str, timeout: float = 3.0) -> tuple[str, str, str]:
    """Return (artist, title, raw_track) for a SomaFM channel ID."""
    try:
        req = urllib.request.Request(
            SOMAFM_CHANNELS_URL,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        for ch in data.get("channels", []):
            if str(ch.get("id", "")).strip().lower() == station_id.strip().lower():
                raw_track = str(ch.get("lastPlaying", "")).strip()
                artist, title = _parse_now_playing(raw_track)
                return artist, title, raw_track
    except Exception:  # noqa: BLE001
        pass
    return "", "", ""


class DesktopRadioPlayer:
    """Plays SomaFM streams locally using mpv, ffplay, or cvlc with metadata & volume control."""

    def __init__(self, metadata_interval: float = 8.0, default_volume: int = 80, volume_step: int = 5):
        self.metadata_interval = max(2.0, float(metadata_interval))
        self.volume_step = max(1, min(50, int(volume_step)))
        self.lock = threading.Lock()
        self.station_idx = 0
        self.playing = False
        self.status = "READY"
        self.volume = max(0, min(100, int(default_volume)))
        self.muted = False
        self.artist = ""
        self.title = ""
        self.now_playing = ""
        self._proc: subprocess.Popen | None = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        threading.Thread(target=self._metadata_loop, daemon=True).start()

    @property
    def station(self) -> tuple[str, str, str]:
        return SOMAFM_STATIONS[self.station_idx]

    def _effective_volume(self) -> int:
        with self.lock:
            return 0 if self.muted else self.volume

    def _clear_metadata_locked(self) -> None:
        self.artist = ""
        self.title = ""
        self.now_playing = ""

    def _refresh_metadata_now(self) -> None:
        with self.lock:
            sid, _, _ = self.station
            is_playing = self.playing and self._proc is not None and self._proc.poll() is None
        if not is_playing:
            with self.lock:
                self._clear_metadata_locked()
            return

        artist, title, raw_track = _fetch_somafm_now_playing(sid)
        with self.lock:
            still_playing = (
                self.playing
                and self._proc is not None
                and self._proc.poll() is None
                and self.station[0] == sid
            )
            if still_playing:
                if raw_track:
                    self.artist = artist or "Unknown Artist"
                    self.title = title or raw_track
                    self.now_playing = raw_track
                elif not self.now_playing:
                    self.artist = ""
                    self.title = ""
                    self.now_playing = ""

    def _metadata_loop(self) -> None:
        while not self._stop.is_set():
            self._refresh_metadata_now()
            self._wake.wait(self.metadata_interval)
            self._wake.clear()

    def select_station(self, idx: int, autoplay: bool = True) -> None:
        if 0 <= idx < len(SOMAFM_STATIONS):
            with self.lock:
                self.station_idx = idx
                self._clear_metadata_locked()
            if autoplay:
                self.play()
            else:
                self._wake.set()

    def set_volume(self, volume: int) -> int:
        clamped = max(0, min(100, int(volume)))
        restart_needed = False
        with self.lock:
            changed = clamped != self.volume
            self.volume = clamped
            if changed and not self.muted and self.playing and self._proc is not None and self._proc.poll() is None:
                restart_needed = True
        if restart_needed:
            self._restart_for_volume()
        return clamped

    def volume_up(self, step: int | None = None) -> int:
        delta = self.volume_step if step is None else abs(int(step))
        with self.lock:
            target = self.volume + delta
        return self.set_volume(target)

    def volume_down(self, step: int | None = None) -> int:
        delta = self.volume_step if step is None else abs(int(step))
        with self.lock:
            target = self.volume - delta
        return self.set_volume(target)

    def toggle_mute(self) -> bool:
        restart_needed = False
        with self.lock:
            self.muted = not self.muted
            muted_now = self.muted
            if self.playing and self._proc is not None and self._proc.poll() is None:
                restart_needed = True
        if restart_needed:
            self._restart_for_volume()
        return muted_now

    def get_volume_buttons(self) -> list[dict]:
        """Return clickable volume button definitions reflecting current state."""
        with self.lock:
            vol = self.volume
            muted = self.muted
            step = self.volume_step
        mute_label = "Unmute" if muted else "Mute"
        mute_icon = "🔇" if muted else ("🔉" if vol < 50 else "🔊")
        return [
            {
                "id": "volume_down",
                "action": "volume_down",
                "label": f"-{step}%",
                "icon": "🔉",
                "enabled": not muted and vol > 0,
            },
            {
                "id": "volume_mute",
                "action": "toggle_mute",
                "label": mute_label,
                "icon": mute_icon,
                "active": muted,
                "enabled": True,
            },
            {
                "id": "volume_up",
                "action": "volume_up",
                "label": f"+{step}%",
                "icon": "🔊",
                "enabled": not muted and vol < 100,
            },
        ]

    def click_button(self, button_id: str, value: int | None = None) -> dict:
        """Handle a click on a volume or playback control button and return updated snapshot."""
        action_map = {
            "volume_down": "volume_down",
            "volume_up": "volume_up",
            "volume_mute": "toggle_mute",
            "mute": "toggle_mute",
            "toggle_mute": "toggle_mute",
            "set_volume": "set_volume",
            "play": "play",
            "stop": "stop",
            "toggle": "toggle",
        }
        action = action_map.get(button_id, button_id)
        if action == "volume_down":
            self.volume_down(value)
        elif action == "volume_up":
            self.volume_up(value)
        elif action == "toggle_mute":
            self.toggle_mute()
        elif action == "set_volume" and value is not None:
            self.set_volume(value)
        elif action == "play":
            self.play()
        elif action == "stop":
            self.stop()
        elif action == "toggle":
            self.toggle()
        return self.snapshot()

    def _restart_for_volume(self) -> None:
        with self.lock:
            artist = self.artist
            title = self.title
            now_playing = self.now_playing
        self.play(set_status=False)
        with self.lock:
            if self.playing:
                self.artist = artist
                self.title = title
                self.now_playing = now_playing

    def _find_player_cmd(self, url: str, vol: int) -> list[str] | None:
        if shutil.which("mpv"):
            return ["mpv", "--no-video", "--really-quiet", f"--volume={vol}", url]
        if shutil.which("ffplay"):
            return ["ffplay", "-nodisp", "-loglevel", "quiet", "-volume", str(vol), url]
        if shutil.which("cvlc"):
            return ["cvlc", "--intf", "dummy", "--play-and-exit", f"--gain={vol / 100.0:.2f}", url]
        return None

    def play(self, set_status: bool = True) -> None:
        self.stop(set_status=False, clear_meta=False)
        _, _, url = self.station
        vol = self._effective_volume()
        cmd = self._find_player_cmd(url, vol)
        if not cmd:
            with self.lock:
                self.playing = False
                self._clear_metadata_locked()
                self.status = "NO PLAYER (install mpv/ffplay/vlc)"
            return
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
            )
            with self.lock:
                self._proc = proc
                self.playing = True
                if set_status:
                    self.status = "LIVE"
            self._wake.set()
        except Exception as e:  # noqa: BLE001
            with self.lock:
                self.playing = False
                self._clear_metadata_locked()
                self.status = f"ERR: {str(e)[:28]}"

    def toggle(self) -> None:
        with self.lock:
            is_playing = self.playing and self._proc is not None and self._proc.poll() is None
        if is_playing:
            self.stop()
        else:
            self.play()

    def stop(self, set_status: bool = True, clear_meta: bool = True) -> None:
        with self.lock:
            proc = self._proc
            self._proc = None
            self.playing = False
            if clear_meta:
                self._clear_metadata_locked()
            if set_status:
                self.status = "STOPPED"
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=1.5)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass

    def close(self) -> None:
        self._stop.set()
        self._wake.set()
        self.stop(set_status=False)

    def snapshot(self) -> dict:
        with self.lock:
            if self.playing and self._proc is not None and self._proc.poll() is not None:
                self.playing = False
                self.status = "STOPPED"
                self._clear_metadata_locked()
                self._proc = None
            sid, name, url = self.station
            eff_vol = 0 if self.muted else self.volume
            artist_display = self.artist or ("Unknown Artist" if self.title else "")
            title_display = self.title or ""
            if artist_display and title_display:
                track_label = f"{artist_display} — {title_display}"
            else:
                track_label = self.now_playing or ("Tuning in..." if self.playing else "Not playing")

            return {
                "station_idx": self.station_idx,
                "station_id": sid,
                "station_name": name,
                "station_url": url,
                "playing": self.playing,
                "status": self.status,
                "artist": self.artist,
                "title": self.title,
                "artist_display": artist_display,
                "title_display": title_display,
                "track_label": track_label,
                "now_playing": self.now_playing,
                "volume": self.volume,
                "effective_volume": eff_vol,
                "muted": self.muted,
                "volume_buttons": [
                    {
                        "id": "volume_down",
                        "action": "volume_down",
                        "label": f"-{self.volume_step}%",
                        "icon": "🔉",
                        "enabled": not self.muted and self.volume > 0,
                    },
                    {
                        "id": "volume_mute",
                        "action": "toggle_mute",
                        "label": "Unmute" if self.muted else "Mute",
                        "icon": "🔇" if self.muted else ("🔉" if self.volume < 50 else "🔊"),
                        "active": self.muted,
                        "enabled": True,
                    },
                    {
                        "id": "volume_up",
                        "action": "volume_up",
                        "label": f"+{self.volume_step}%",
                        "icon": "🔊",
                        "enabled": not self.muted and self.volume < 100,
                    },
                ],
            }