from __future__ import annotations

import re
import requests
import threading

from .config import G18_API_TEMPLATE, TI4_API_TEMPLATE, UA
from .util import fmt_age


# ---------- AsyncTI4 & 18xx.games ----------
def fetch_ti4_game(game_id: str) -> dict:
    url = TI4_API_TEMPLATE.format(game_id=game_id.strip())
    r = requests.get(url, headers={"User-Agent": UA, "Accept": "application/json"}, timeout=6)
    r.raise_for_status()
    data = r.json()
    gs = data.get("gameState") or {}
    raw_players = data.get("playerData") or []
    active_color = (gs.get("activePlayer") or "").lower()
    active_player = None
    players = []
    for p in raw_players:
        faction = (p.get("faction") or "").lower()
        color = (p.get("color") or "").lower()
        if faction == "neutral" or color == "aberration":
            continue
        uname = p.get("userName") or p.get("displayName") or p.get("flexibleDisplayName") or p.get("colorDisplayName") or "?"
        short_name = re.sub(r"\s*\(UTC[^)]*\)", "", str(uname)).strip()
        scs = sorted(p.get("scs") or [])
        is_active = bool(p.get("active")) or (active_color and color == active_color)
        entry = {
            "name": short_name,
            "color": p.get("colorDisplayName") or color.capitalize(),
            "faction": p.get("flexibleDisplayName") or faction,
            "vps": p.get("totalVps", 0),
            "scs": scs,
            "min_init": scs[0] if scs else 99,
            "is_active": is_active,
            "passed": bool(p.get("passed")),
            "speaker": bool(p.get("isSpeaker")),
        }
        players.append(entry)
        if is_active:
            active_player = entry
    players.sort(key=lambda x: (x["min_init"], -x["vps"]))
    turn_ms = gs.get("turnStartedAt")
    return {
        "game_id": game_id,
        "phase": (gs.get("phase") or "unknown").upper(),
        "active_player": active_player,
        "active_color": active_color,
        "active_combat": bool(gs.get("activeCombat")),
        "winner": gs.get("winner"),
        "turn_elapsed": fmt_age(turn_ms / 1000.0) if isinstance(turn_ms, (int, float)) else None,
        "players": players,
    }


class Ti4Poller:
    def __init__(self, game_id: str, interval: float = 30.0):
        self.game_id = game_id.strip()
        self.interval = max(10.0, interval)
        self.lock = threading.Lock()
        self.state = None
        self.error = None
        self.polled = False
        self._stop = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while not self._stop.is_set():
            try:
                st = fetch_ti4_game(self.game_id)
                with self.lock:
                    self.state, self.error, self.polled = st, None, True
            except Exception as e:  # noqa: BLE001
                with self.lock:
                    self.error = str(e)[:45]
                    self.polled = True
            self._stop.wait(self.interval)

    def snapshot(self) -> dict:
        with self.lock:
            return {"state": dict(self.state) if self.state else None, "error": self.error, "polled": self.polled}


def fetch_g18_game(game_id: str, my_name: str = "") -> dict:
    url = G18_API_TEMPLATE.format(game_id=game_id.strip())
    r = requests.get(url, headers={"User-Agent": UA, "Accept": "application/json"}, timeout=8)
    r.raise_for_status()
    data = r.json()
    raw_players = data.get("players") or []
    names = {}
    order = []
    extra = {}
    for p in raw_players:
        if isinstance(p, dict):
            pid = str(p.get("id"))
            names[pid] = str(p.get("name") or p.get("username") or pid)
            extra[pid] = p
        else:
            pid = str(p)
            names[pid] = pid
        order.append(pid)
    result = data.get("result") if isinstance(data.get("result"), dict) else {}
    acting_raw = data.get("acting") or []
    if not isinstance(acting_raw, (list, tuple)):
        acting_raw = [acting_raw]
    acting_ids = [str(a) for a in acting_raw]
    acting_names = [names.get(a, a) for a in acting_ids]
    status = str(data.get("status") or "unknown").lower()
    finished = status == "finished"
    players = []
    for pid in order:
        raw = extra.get(pid, {})
        val = result.get(pid, result.get(names[pid]))
        if val is None:
            val = raw.get("value")
        players.append({
            "name": names[pid],
            "value": val,
            "cash": raw.get("cash"),
            "is_active": pid in acting_ids,
        })
    me = (my_name or "").strip().lower()
    return {
        "game_id": game_id,
        "title": data.get("title") or data.get("description") or "18xx",
        "status": status,
        "finished": finished,
        "round": data.get("round"),
        "acting_names": acting_names,
        "is_my_turn": bool(me) and not finished and any(n.strip().lower() == me for n in acting_names),
        "players": players,
    }


class G18Poller:
    def __init__(self, game_id: str, player: str, interval: float = 60.0):
        self.game_id = game_id.strip()
        self.player = (player or "").strip()
        self.interval = max(30.0, interval)
        self.lock = threading.Lock()
        self.state = None
        self.error = None
        self.polled = False
        self._stop = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while not self._stop.is_set():
            try:
                st = fetch_g18_game(self.game_id, self.player)
                with self.lock:
                    self.state, self.error, self.polled = st, None, True
            except Exception as e:  # noqa: BLE001
                with self.lock:
                    self.error = str(e)[:45]
                    self.polled = True
            self._stop.wait(self.interval)

    def snapshot(self) -> dict:
        with self.lock:
            return {"state": dict(self.state) if self.state else None, "error": self.error, "polled": self.polled}
