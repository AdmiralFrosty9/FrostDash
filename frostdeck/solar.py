from __future__ import annotations

import math
from datetime import datetime
from datetime import timedelta



# ---------- Solar / Day-Arc ----------
def compute_sun_times(now: datetime, lat: float, lon: float) -> tuple[datetime, datetime]:
    local_now = now if now.tzinfo is not None else now.astimezone()
    tz_offset_hours = (local_now.utcoffset() or timedelta(0)).total_seconds() / 3600.0
    doy = local_now.timetuple().tm_yday
    gamma = (2.0 * math.pi / 365.0) * (doy - 1)
    eqtime = 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2.0 * gamma)
        - 0.040849 * math.sin(2.0 * gamma)
    )
    decl = (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2.0 * gamma)
        + 0.000907 * math.sin(2.0 * gamma)
        - 0.002697 * math.cos(3.0 * gamma)
        + 0.00148 * math.sin(3.0 * gamma)
    )
    lat_rad = math.radians(lat)
    zenith_rad = math.radians(90.833)
    cos_ha = (
        math.cos(zenith_rad) / (math.cos(lat_rad) * math.cos(decl))
        - math.tan(lat_rad) * math.tan(decl)
    )
    cos_ha = max(-1.0, min(1.0, cos_ha))
    ha_deg = math.degrees(math.acos(cos_ha))
    sunrise_min = 720.0 - 4.0 * (lon + ha_deg) - eqtime + tz_offset_hours * 60.0
    sunset_min = 720.0 - 4.0 * (lon - ha_deg) - eqtime + tz_offset_hours * 60.0
    midnight = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight + timedelta(minutes=sunrise_min), midnight + timedelta(minutes=sunset_min)


def build_sun_arc_data(now: datetime, lat: float, lon: float) -> dict:
    local_now = now if now.tzinfo is not None else now.astimezone()
    sunrise_dt, sunset_dt = compute_sun_times(local_now, lat, lon)
    midnight = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    progress = max(0.0, min(1.0, (local_now - midnight).total_seconds() / 86400.0))
    rise_pct = max(0.0, min(100.0, (sunrise_dt - midnight).total_seconds() / 86400.0 * 100.0))
    set_pct = max(0.0, min(100.0, (sunset_dt - midnight).total_seconds() / 86400.0 * 100.0))
    is_day = sunrise_dt <= local_now <= sunset_dt
    return {
        "progress_pct": round(progress * 100.0, 2),
        "rise_pct": round(rise_pct, 2),
        "set_pct": round(set_pct, 2),
        "sunrise": sunrise_dt.strftime("%I:%M %p").lstrip("0"),
        "sunset": sunset_dt.strftime("%I:%M %p").lstrip("0"),
        "is_day": is_day,
        "icon": "☀" if is_day else "☾",
        "phase": "DAYLIGHT" if is_day else "NIGHT",
    }
