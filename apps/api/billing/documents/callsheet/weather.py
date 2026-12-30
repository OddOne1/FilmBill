"""The weather on a call sheet (C2): settings, the stored forecast, the words.

Pure: no database, no network (`services/weather_service.py` fetches, the call
sheet resolver calls in here). Three things live here:

* **Settings.** How much weather a sheet prints: `detail` (one line per day,
  or also every 3 hours / every hour from call to wrap), `show` (which of sky,
  temperature, rain, wind, sunrise and sunset) and `outlook_days` (how many
  days after the block's day get their own line). A call sheet's own settings
  win over its project's; without either, the defaults below.
* **The stored forecast.** `parse_reply` turns one Open-Meteo answer into the
  compact form kept on the sheet, one entry per day with the time it was
  fetched; `merge_place` keeps older days a new answer no longer covers.
* **The block's data.** `day_line` and `hour_rows` make the printed text, so
  the web app never computes or formats a value.

A value the forecast does not have prints as "—". It is never guessed.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any, Optional

from astral import Observer
from astral.sun import sunrise, sunset

from .labels import label, language_of

DETAILS: tuple[str, ...] = ("day", "3h", "1h")
SHOW: tuple[str, ...] = ("sky", "temp", "rain", "wind", "sun")
#: The forecast reaches 16 days including today.
FORECAST_DAYS = 16
MAX_OUTLOOK_DAYS = FORECAST_DAYS - 1
DEFAULTS: dict[str, Any] = {"detail": "3h", "show": list(SHOW), "outlook_days": 0}
#: The hours shown when a day has no call or wrap time.
DEFAULT_FROM, DEFAULT_TO = time(6, 0), time(20, 0)
SOURCE = "Open-Meteo.com (CC BY 4.0)"
NONE = "—"

#: WMO weather interpretation codes, as Open-Meteo sends them.
_CODES: dict[int, str] = {
    0: "wx_clear", 1: "wx_mainly_clear", 2: "wx_partly_cloudy", 3: "wx_overcast",
    45: "wx_fog", 48: "wx_fog",
    51: "wx_drizzle", 53: "wx_drizzle", 55: "wx_drizzle", 56: "wx_freezing_drizzle", 57: "wx_freezing_drizzle",
    61: "wx_light_rain", 63: "wx_moderate_rain", 65: "wx_heavy_rain", 66: "wx_freezing_rain", 67: "wx_freezing_rain",
    71: "wx_light_snow", 73: "wx_snow", 75: "wx_heavy_snow", 77: "wx_snow",
    80: "wx_showers", 81: "wx_showers", 82: "wx_heavy_showers", 85: "wx_snow_showers", 86: "wx_snow_showers",
    95: "wx_thunderstorm", 96: "wx_thunderstorm_hail", 99: "wx_thunderstorm_hail",
}

_DAILY = {
    "code": "weather_code",
    "tmin": "temperature_2m_min",
    "tmax": "temperature_2m_max",
    "prob": "precipitation_probability_max",
    "mm": "precipitation_sum",
    "wind": "wind_speed_10m_max",
    "gust": "wind_gusts_10m_max",
}
_HOURLY = {
    "code": "weather_code",
    "temp": "temperature_2m",
    "prob": "precipitation_probability",
    "mm": "precipitation",
    "wind": "wind_speed_10m",
    "gust": "wind_gusts_10m",
}
DAILY_VARIABLES = tuple(_DAILY.values())
HOURLY_VARIABLES = tuple(_HOURLY.values())


def check_settings(value: Any) -> Optional[dict]:
    """Clean settings, or None for "nothing of its own". Raises `ValueError`
    with a sentence for the user."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("Choose the weather settings again.")
    detail = value.get("detail")
    if detail not in DETAILS:
        raise ValueError("Choose how detailed the weather is: per day, every 3 hours or every hour.")
    show = value.get("show")
    if not isinstance(show, list) or not show or any(item not in SHOW for item in show):
        raise ValueError("Choose at least one weather value to show.")
    outlook = value.get("outlook_days")
    if not isinstance(outlook, int) or isinstance(outlook, bool) or not 0 <= outlook <= MAX_OUTLOOK_DAYS:
        raise ValueError(f"Choose between 0 and {MAX_OUTLOOK_DAYS} days of outlook.")
    return {"detail": detail, "show": [item for item in SHOW if item in show], "outlook_days": outlook}


def effective_settings(sheet: Optional[dict], project: Optional[dict]) -> dict:
    """The sheet's own, else the project's, else the defaults. Whole sets, not
    field by field: what the sheet's form shows is what the sheet prints."""
    for value in (sheet, project):
        try:
            clean = check_settings(value) if value else None
        except ValueError:
            clean = None
        if clean:
            return clean
    return {**DEFAULTS, "show": list(DEFAULTS["show"])}


def place_key(latitude: Any, longitude: Any) -> str:
    """One stored forecast per position, rounded to about 100 m."""
    return f"{float(latitude):.3f},{float(longitude):.3f}"


def _number(value: Any) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def parse_reply(body: Any, *, fetched_at: datetime) -> dict:
    """`{"timezone": …, "days": {iso: {…, "hours": [[HH:MM, …]], "at": …}}}`
    from an Open-Meteo answer. `ValueError` when it is not one."""
    if not isinstance(body, dict):
        raise ValueError("not an object")
    daily, hourly = body.get("daily"), body.get("hourly")
    zone = body.get("timezone")
    if not isinstance(daily, dict) or not isinstance(hourly, dict) or not isinstance(zone, str):
        raise ValueError("daily, hourly or timezone missing")

    def column(block: dict, name: str, size: int) -> list:
        values = block.get(name)
        return values if isinstance(values, list) and len(values) == size else [None] * size

    day_times = daily.get("time") or []
    hour_times = hourly.get("time") or []
    days: dict[str, dict] = {}
    daily_columns = {key: column(daily, name, len(day_times)) for key, name in _DAILY.items()}
    hourly_columns = {key: column(hourly, name, len(hour_times)) for key, name in _HOURLY.items()}
    for i, iso in enumerate(day_times):
        entry: dict[str, Any] = {key: _number(values[i]) for key, values in daily_columns.items()}
        if all(value is None for value in entry.values()):
            continue
        entry["hours"] = []
        entry["at"] = fetched_at.isoformat()
        days[str(iso)] = entry
    for i, stamp in enumerate(hour_times):
        iso, _, clock = str(stamp).partition("T")
        if iso in days:
            days[iso]["hours"].append([clock[:5]] + [_number(hourly_columns[key][i]) for key in _HOURLY])
    if not days:
        raise ValueError("no forecast days")
    return {"timezone": zone, "days": days}


def merge_place(old: Optional[dict], new: dict, *, keep: set[str], fetched_at: datetime) -> dict:
    """The new forecast, plus the older days in `keep` it no longer covers (a
    shoot that is over keeps the last forecast it had)."""
    days = dict(new["days"])
    for iso, entry in ((old or {}).get("days") or {}).items():
        if iso in keep and iso not in days:
            days[iso] = entry
    return {"timezone": new["timezone"], "days": days, "fetched_at": fetched_at.isoformat()}


# ─── words ──────────────────────────────────────────────────────────────────


def _whole(value: Optional[float]) -> str:
    return NONE if value is None else str(int(round(value)) + 0)


def _mm(value: float, language: str) -> str:
    text = f"{value:.1f}"
    return text.replace(".", ",") if language_of(language) == "de" else text


def sky_text(code: Optional[float], language: str) -> str:
    key = _CODES.get(int(code)) if code is not None else None
    return label(key, language) if key else NONE


def temp_text(low: Optional[float], high: Optional[float], language: str) -> str:
    if low is None and high is None:
        return NONE
    return label("wx_temp_range", language, low=_whole(low), high=_whole(high))


def rain_text(probability: Optional[float], millimetres: Optional[float], language: str) -> str:
    parts = []
    if probability is not None:
        parts.append(f"{_whole(probability)} %")
    if millimetres is not None and (probability is None or millimetres >= 0.05):
        parts.append(f"{_mm(millimetres, language)} mm")
    return " · ".join(parts) or NONE


def wind_text(speed: Optional[float], gust: Optional[float], language: str) -> str:
    parts = []
    if speed is not None:
        parts.append(f"{_whole(speed)} km/h")
    if gust is not None:
        parts.append(label("wx_gusts", language, speed=_whole(gust)))
    return ", ".join(parts) or NONE


def sun_times(latitude: Any, longitude: Any, day: date, zone: tzinfo) -> tuple[Optional[str], Optional[str]]:
    """Sunrise and sunset at the position, on `day`, in `zone`. None where the
    sun does not rise or set that day (far north or south)."""
    observer = Observer(latitude=float(latitude), longitude=float(longitude))
    out = []
    for event in (sunrise, sunset):
        try:
            at = event(observer, date=day, tzinfo=zone) + timedelta(seconds=30)  # to the nearest minute
        except ValueError:
            out.append(None)
            continue
        out.append(f"{at.hour:02d}:{at.minute:02d}")
    return out[0], out[1]


def day_line(entry: Optional[dict], language: str) -> dict:
    """The forecast cells of one day's line."""
    entry = entry or {}
    return {
        "sky": sky_text(entry.get("code"), language),
        "temp": temp_text(entry.get("tmin"), entry.get("tmax"), language),
        "rain": rain_text(entry.get("prob"), entry.get("mm"), language),
        "wind": wind_text(entry.get("wind"), entry.get("gust"), language),
    }


def hour_rows(days: dict[str, dict], day: date, *, call: Optional[time], wrap: Optional[time], step: int, language: str) -> list[dict]:
    """One row every `step` hours from the call to the wrap, past midnight
    when the wrap is earlier than the call. A day with no call or wrap time
    uses 06:00 and 20:00."""
    start = datetime.combine(day, call or DEFAULT_FROM).replace(minute=0)
    end = datetime.combine(day, wrap or DEFAULT_TO)
    if end <= start:
        end += timedelta(days=1)
    rows = []
    at = start
    while at <= end:
        clock = f"{at.hour:02d}:00"
        hours = (days.get(at.date().isoformat()) or {}).get("hours") or []
        found = next((h for h in hours if h and h[0] == clock), None)
        if found is not None:
            values = dict(zip(_HOURLY, found[1:]))
            rows.append(
                {
                    "time": clock,
                    "sky": sky_text(values.get("code"), language),
                    "temp": NONE if values.get("temp") is None else f"{_whole(values['temp'])} °C",
                    "rain": rain_text(values.get("prob"), values.get("mm"), language),
                    "wind": wind_text(values.get("wind"), values.get("gust"), language),
                }
            )
        at += timedelta(hours=step)
    return rows
