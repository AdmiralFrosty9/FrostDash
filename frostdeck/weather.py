from __future__ import annotations

import requests
import threading
from datetime import datetime

from .config import (
    DEFAULT_LAT,
    DEFAULT_LON,
    DEFAULT_WEATHER_ZIP,
    OPEN_METEO_FORECAST_URL,
    OPEN_METEO_GEOCODE_URL,
    UA,
    ZIP_COORDS,
)
from .util import fmt_age


# ---------- Weather ----------
WMO_CODES = {
    0: ("☀", "Clear"),
    1: ("🌤", "Mostly Clear"),
    2: ("⛅", "Partly Cloudy"),
    3: ("☁", "Overcast"),
    45: ("🌫", "Fog"),
    48: ("🌫", "Rime Fog"),
    51: ("🌦", "Light Drizzle"),
    53: ("🌦", "Drizzle"),
    55: ("🌧", "Dense Drizzle"),
    61: ("🌧", "Light Rain"),
    63: ("🌧", "Rain"),
    65: ("🌧", "Heavy Rain"),
    71: ("❄", "Light Snow"),
    73: ("❄", "Snow"),
    75: ("❄", "Heavy Snow"),
    80: ("🌦", "Light Showers"),
    81: ("🌧", "Showers"),
    82: ("🌧", "Heavy Showers"),
    95: ("⛈", "Thunderstorm"),
}


def describe_wmo(code) -> tuple[str, str]:
    try:
        return WMO_CODES.get(int(code), ("•", f"Code {int(code)}"))
    except (TypeError, ValueError):
        return ("•", "Unknown")


def _resolve_zip_location(zipcode: str, fallback_lat: float, fallback_lon: float) -> tuple[float, float, str]:
    z = (zipcode or DEFAULT_WEATHER_ZIP).strip()
    if z in ZIP_COORDS:
        return ZIP_COORDS[z]
    try:
        r = requests.get(
            OPEN_METEO_GEOCODE_URL,
            params={"name": z, "count": 1, "language": "en", "format": "json"},
            headers={"User-Agent": UA},
            timeout=6,
        )
        r.raise_for_status()
        results = r.json().get("results") or []
        if results:
            top = results[0]
            label = f"{z} // {top.get('name') or z}, {top.get('admin1') or ''}".strip(", ")
            return float(top["latitude"]), float(top["longitude"]), label
    except Exception:  # noqa: BLE001
        pass
    return float(fallback_lat), float(fallback_lon), f"{z} ({fallback_lat:.2f}, {fallback_lon:.2f})"


def fetch_weather_forecast(zipcode: str = DEFAULT_WEATHER_ZIP, fallback_lat: float = DEFAULT_LAT, fallback_lon: float = DEFAULT_LON) -> dict:
    lat, lon, loc_label = _resolve_zip_location(zipcode, fallback_lat, fallback_lon)
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "auto",
        "forecast_days": 5,
    }
    r = requests.get(OPEN_METEO_FORECAST_URL, params=params, headers={"User-Agent": UA}, timeout=8)
    r.raise_for_status()
    data = r.json()
    cur = data.get("current") or {}
    daily = data.get("daily") or {}

    dates = daily.get("time") or []
    codes = daily.get("weather_code") or []
    highs = daily.get("temperature_2m_max") or []
    lows = daily.get("temperature_2m_min") or []

    weekly = []
    for i, d_str in enumerate(dates[:5]):
        try:
            dt = datetime.strptime(d_str, "%Y-%m-%d")
            day_label = "Today" if i == 0 else dt.strftime("%a")
        except ValueError:
            day_label = d_str[:6]
        icon, desc = describe_wmo(codes[i] if i < len(codes) else None)
        weekly.append({
            "day": day_label,
            "icon": icon,
            "desc": desc,
            "hi": highs[i] if i < len(highs) else None,
            "lo": lows[i] if i < len(lows) else None,
        })

    cur_icon, cur_desc = describe_wmo(cur.get("weather_code"))
    return {
        "zipcode": zipcode,
        "location": loc_label,
        "temp": cur.get("temperature_2m"),
        "feels_like": cur.get("apparent_temperature"),
        "humidity": cur.get("relative_humidity_2m"),
        "wind": cur.get("wind_speed_10m"),
        "icon": cur_icon,
        "condition": cur_desc,
        "weekly": weekly,
    }


class WeatherPoller:
    def __init__(self, zipcode: str, fallback_lat: float, fallback_lon: float, interval: float = 900.0):
        self.zipcode = (zipcode or DEFAULT_WEATHER_ZIP).strip()
        self.fallback_lat = fallback_lat
        self.fallback_lon = fallback_lon
        self.interval = max(60.0, interval)
        self.lock = threading.Lock()
        self.data = None
        self.error = None
        self.last_ok = None
        self.polled = False
        self._stop = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while not self._stop.is_set():
            try:
                data = fetch_weather_forecast(self.zipcode, self.fallback_lat, self.fallback_lon)
                with self.lock:
                    self.data = data
                    self.error = None
                    self.last_ok = datetime.now()
                    self.polled = True
            except Exception as e:  # noqa: BLE001
                with self.lock:
                    self.error = str(e)[:45]
                    self.polled = True
            self._stop.wait(self.interval)

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "data": dict(self.data) if self.data else None,
                "error": self.error,
                "age": fmt_age(self.last_ok.timestamp()) if self.last_ok else None,
                "polled": self.polled,
            }
