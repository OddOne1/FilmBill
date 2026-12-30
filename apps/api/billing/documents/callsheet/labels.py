"""The words a call sheet prints by itself, in English and German (C1).

There is no general i18n system yet (SCOPE, C1), so a call sheet's own
generated words — weekday and month names, "TBD", default column and block
titles — come from this one small table, chosen by the sheet's `language`.
Anything a person types is printed as typed, in whatever language it is.
"""

from __future__ import annotations

from datetime import date, time
from typing import Optional

LANGUAGES: tuple[str, ...] = ("en", "de")
DEFAULT_LANGUAGE = "en"

WEEKDAYS = {
    "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
    "de": ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"),
}
WEEKDAYS_SHORT = {
    "en": ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"),
    "de": ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"),
}
MONTHS = {
    "en": (
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    ),
    "de": (
        "Januar", "Februar", "März", "April", "Mai", "Juni",
        "Juli", "August", "September", "Oktober", "November", "Dezember",
    ),
}
MONTHS_SHORT = {
    "en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
    "de": ("Jan.", "Feb.", "März", "Apr.", "Mai", "Juni", "Juli", "Aug.", "Sep.", "Okt.", "Nov.", "Dez."),
}

#: Every other generated word. One key, both languages, always.
LABELS: dict[str, dict[str, str]] = {
    "tbd": {"en": "TBD", "de": "TBD"},
    "call": {"en": "Call", "de": "Call"},
    "wrap": {"en": "Wrap", "de": "Wrap"},
    "tentative": {"en": "tentative", "de": "vorläufig"},
    "not_verified": {"en": "not verified", "de": "nicht geprüft"},
    "verified_by_on": {"en": "verified by {who} on {when}", "de": "geprüft von {who} am {when}"},
    "verified_on": {"en": "verified on {when}", "de": "geprüft am {when}"},
    "call_sheet": {"en": "Call sheet", "de": "Dispo"},
    "via": {"en": "via {text}", "de": "über {text}"},
    "hidden_details": {"en": "Via production office", "de": "Über das Produktionsbüro"},
    "no_group": {"en": "Crew", "de": "Crew"},
    # Column titles.
    "col_name": {"en": "Name", "de": "Name"},
    "col_position": {"en": "Position", "de": "Position"},
    "col_group": {"en": "Department", "de": "Abteilung"},
    "col_call": {"en": "Call", "de": "Call"},
    "col_wrap": {"en": "Wrap", "de": "Wrap"},
    "col_phone": {"en": "Phone", "de": "Telefon"},
    "col_email": {"en": "Email", "de": "E-Mail"},
    "col_hotel": {"en": "Hotel", "de": "Hotel"},
    "col_time": {"en": "Time", "de": "Zeit"},
    "col_activity": {"en": "Activity", "de": "Ablauf"},
    "col_place": {"en": "Place", "de": "Ort"},
    "col_notes": {"en": "People / notes", "de": "Personen / Notizen"},
    # Block titles.
    "block_crew": {"en": "Crew", "de": "Crew"},
    "block_key_times": {"en": "Key times", "de": "Zeiten"},
    "block_schedule": {"en": "Schedule", "de": "Ablauf"},
    "block_locations": {"en": "Locations", "de": "Drehorte"},
    "block_hotels": {"en": "Hotels", "de": "Hotels"},
    "block_emergency": {"en": "Emergency", "de": "Notfall"},
    "block_notes": {"en": "Notes", "de": "Notizen"},
    "block_remarks": {"en": "General remarks", "de": "Allgemeine Hinweise"},
    "block_table": {"en": "Table", "de": "Tabelle"},
    # Key times.
    "kt_crew_call": {"en": "General crew call", "de": "Allgemeiner Crew Call"},
    "kt_camera_ready": {"en": "Camera ready", "de": "Kamera bereit"},
    "kt_lunch": {"en": "Lunch", "de": "Mittagessen"},
    "kt_wrap": {"en": "Wrap", "de": "Drehschluss"},
    # Locations, hotels, emergency.
    "map": {"en": "Map", "de": "Karte"},
    "route": {"en": "Route", "de": "Route"},
    "coordinates": {"en": "Coordinates", "de": "Koordinaten"},
    "access": {"en": "Access", "de": "Zufahrt"},
    "contact": {"en": "Contact", "de": "Kontakt"},
    "source": {"en": "Link", "de": "Link"},
    "check_in_out": {"en": "{check_in} – {check_out}", "de": "{check_in} – {check_out}"},
    "police": {"en": "Police", "de": "Polizei"},
    "fire": {"en": "Fire brigade", "de": "Feuerwehr"},
    "ambulance": {"en": "Ambulance", "de": "Rettung"},
    "general": {"en": "Emergency (EU)", "de": "Notruf (EU)"},
    "on_site": {"en": "On-location emergency contact", "de": "Notfallkontakt am Set"},
    "hospitals": {"en": "Hospitals", "de": "Krankenhäuser"},
    # Weather (C2).
    "block_weather": {"en": "Weather", "de": "Wetter"},
    "wx_sky": {"en": "Sky", "de": "Himmel"},
    "wx_temp": {"en": "Temperature", "de": "Temperatur"},
    "wx_wind": {"en": "Wind", "de": "Wind"},
    "wx_sunrise": {"en": "Sunrise", "de": "Sonnenaufgang"},
    "wx_sunset": {"en": "Sunset", "de": "Sonnenuntergang"},
    "wx_temp_range": {"en": "{low} to {high} °C", "de": "{low} bis {high} °C"},
    "wx_gusts": {"en": "gusts {speed} km/h", "de": "Böen {speed} km/h"},
    "wx_as_of": {"en": "Forecast as of {when}", "de": "Vorhersage Stand {when}"},
    "wx_source": {"en": "Weather data: {source}", "de": "Wetterdaten: {source}"},
    "wx_not_yet": {"en": "No forecast yet", "de": "Noch keine Vorhersage"},
    "wx_none": {"en": "No forecast", "de": "Keine Vorhersage"},
    "wx_no_place": {"en": "No forecast: the location has no position", "de": "Keine Vorhersage: der Drehort hat keine Position"},
    "wx_clear": {"en": "Clear", "de": "Klar"},
    "wx_mainly_clear": {"en": "Mostly clear", "de": "Überwiegend klar"},
    "wx_partly_cloudy": {"en": "Partly cloudy", "de": "Teilweise bewölkt"},
    "wx_overcast": {"en": "Overcast", "de": "Bedeckt"},
    "wx_fog": {"en": "Fog", "de": "Nebel"},
    "wx_drizzle": {"en": "Drizzle", "de": "Nieselregen"},
    "wx_freezing_drizzle": {"en": "Freezing drizzle", "de": "Gefrierender Niesel"},
    "wx_light_rain": {"en": "Light rain", "de": "Leichter Regen"},
    "wx_rain": {"en": "Rain", "de": "Niederschlag"},
    "wx_moderate_rain": {"en": "Rain", "de": "Regen"},
    "wx_heavy_rain": {"en": "Heavy rain", "de": "Starker Regen"},
    "wx_freezing_rain": {"en": "Freezing rain", "de": "Gefrierender Regen"},
    "wx_light_snow": {"en": "Light snow", "de": "Leichter Schneefall"},
    "wx_snow": {"en": "Snow", "de": "Schneefall"},
    "wx_heavy_snow": {"en": "Heavy snow", "de": "Starker Schneefall"},
    "wx_showers": {"en": "Rain showers", "de": "Regenschauer"},
    "wx_heavy_showers": {"en": "Heavy showers", "de": "Starke Regenschauer"},
    "wx_snow_showers": {"en": "Snow showers", "de": "Schneeschauer"},
    "wx_thunderstorm": {"en": "Thunderstorm", "de": "Gewitter"},
    "wx_thunderstorm_hail": {"en": "Thunderstorm with hail", "de": "Gewitter mit Hagel"},
    "remarks_default": {
        "en": "All times are local times unless stated otherwise.",
        "de": "Alle Zeiten sind Ortszeiten, sofern nicht anders angegeben.",
    },
    "draft": {"en": "DRAFT", "de": "ENTWURF"},
    "revision_footer": {
        "en": "Revision {n} · released {when}",
        "de": "Revision {n} · freigegeben am {when}",
    },
    "page_of": {"en": "page {x} of {y}", "de": "Seite {x} von {y}"},
}


def language_of(value: Optional[str]) -> str:
    return value if value in LANGUAGES else DEFAULT_LANGUAGE


def label(key: str, language: Optional[str], **values: str) -> str:
    """The word for `key` in `language`; English when the key has no entry
    for it (never an empty string, never a KeyError on the page)."""
    entry = LABELS.get(key)
    if entry is None:
        return key
    text = entry.get(language_of(language)) or entry["en"]
    return text.format(**values) if values else text


def fmt_date(d: Optional[date], language: Optional[str], *, short: bool = False, weekday: bool = True) -> str:
    """`Tuesday 14 July 2026` / `Dienstag, 14. Juli 2026`; short forms
    `Tue 14 Jul` / `Di, 14. Juli`. An empty string for no date."""
    if d is None:
        return ""
    lang = language_of(language)
    if short:
        day_name = WEEKDAYS_SHORT[lang][d.weekday()]
        month = MONTHS_SHORT[lang][d.month - 1]
        if lang == "de":
            return f"{day_name}, {d.day}. {month}" if weekday else f"{d.day}. {month}"
        return f"{day_name} {d.day} {month}" if weekday else f"{d.day} {month}"
    day_name = WEEKDAYS[lang][d.weekday()]
    month = MONTHS[lang][d.month - 1]
    if lang == "de":
        body = f"{d.day}. {month} {d.year}"
        return f"{day_name}, {body}" if weekday else body
    body = f"{d.day} {month} {d.year}"
    return f"{day_name} {body}" if weekday else body


def fmt_date_range(days: list[date], language: Optional[str]) -> str:
    """One date, or the first and the last: `Tuesday 14 July 2026 – Thursday
    16 July 2026`."""
    ordered = sorted(set(d for d in days if d is not None))
    if not ordered:
        return ""
    if len(ordered) == 1:
        return fmt_date(ordered[0], language)
    return f"{fmt_date(ordered[0], language)} – {fmt_date(ordered[-1], language)}"


def fmt_time(t: Optional[time]) -> Optional[str]:
    """24 h, `14:45`. None stays None: the caller prints TBD, never a guess."""
    if t is None:
        return None
    return f"{t.hour:02d}:{t.minute:02d}"


def time_or_tbd(value: Optional[str], language: Optional[str]) -> str:
    """What a time cell prints: the time, else TBD (decision 4)."""
    return value if value else label("tbd", language)
