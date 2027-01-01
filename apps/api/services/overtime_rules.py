"""Overtime rules as data (TT2, SCOPE D299): one YAML file per country.

`region_packs/overtime/<country>.yaml` holds the numbers the law (or a
collective agreement) sets: daily limit, surcharges, rest day, public
holidays. A file may also say that the surcharge rises after the first hours of
overtime, and that overtime worked at night costs more.
**No `if country == "AT"` anywhere**: a company's country picks the
file whose `countries:` lists it. A sheet keeps `RuleSet.as_dict()` as it was
when the sheet was made, so editing a file never changes an approved sheet.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time, timedelta
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import yaml

DIRECTORY = Path(__file__).resolve().parents[1] / "region_packs" / "overtime"

NORMAL, REST_DAY, HOLIDAY = "weekday", "rest_day", "holiday"


class RulesError(ValueError):
    pass


@dataclass(frozen=True)
class RuleSet:
    pack: str
    name: str
    countries: tuple[str, ...]
    confirmed: bool
    normal_daily_minutes: int
    max_daily_minutes: int
    overtime_surcharge_percent: Decimal
    rest_day_surcharge_percent: Decimal
    rest_weekday: int
    fixed_holidays: tuple[str, ...]
    easter_offsets: tuple[int, ...]
    source: str = ""
    #: The first surcharge step lasts this many overtime minutes; None = one flat surcharge.
    overtime_first_minutes: Optional[int] = None
    overtime_later_surcharge_percent: Optional[Decimal] = None
    #: "HH:MM". Overtime inside this window takes at least the night surcharge; None = no night rule.
    night_start: Optional[str] = None
    night_end: Optional[str] = None
    night_overtime_surcharge_percent: Optional[Decimal] = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "pack": self.pack, "name": self.name, "countries": list(self.countries), "confirmed": self.confirmed,
            "normal_daily_minutes": self.normal_daily_minutes, "max_daily_minutes": self.max_daily_minutes,
            "overtime_surcharge_percent": str(self.overtime_surcharge_percent),
            "rest_day_surcharge_percent": str(self.rest_day_surcharge_percent),
            "rest_weekday": self.rest_weekday, "source": self.source,
            "overtime_first_minutes": self.overtime_first_minutes,
            "overtime_later_surcharge_percent": _text(self.overtime_later_surcharge_percent),
            "night_start": self.night_start, "night_end": self.night_end,
            "night_overtime_surcharge_percent": _text(self.night_overtime_surcharge_percent),
        }


def _text(value: Optional[Decimal]) -> Optional[str]:
    return None if value is None else str(value)


def _percent(raw: Any) -> Optional[Decimal]:
    return None if raw is None else Decimal(str(raw))


def _clock(raw: Any) -> Optional[str]:
    """A "HH:MM" from a rules file; anything else fails the load, not the sheet."""
    if raw is None:
        return None
    return time.fromisoformat(str(raw)).strftime("%H:%M")


def easter(year: int) -> date:
    """Western Easter Sunday (anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    el = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * el) // 451
    month = (h + el - 7 * m + 114) // 31
    day = (h + el - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def _load(path: Path) -> RuleSet:
    try:
        raw = yaml.safe_load(path.read_text()) or {}
        # Half a rule is a mistake in the file, not "no rule".
        for group in (("overtime_first_minutes", "overtime_later_surcharge_percent"),
                      ("night_start", "night_end", "night_overtime_surcharge_percent")):
            if len({raw.get(key) is None for key in group}) > 1:
                raise ValueError(f"{', '.join(group)} belong together")
        return RuleSet(
            pack=path.stem,
            name=str(raw["name"]),
            countries=tuple(str(c).strip().upper() for c in raw["countries"]),
            confirmed=bool(raw.get("confirmed", False)),
            normal_daily_minutes=int(raw["normal_daily_minutes"]),
            max_daily_minutes=int(raw["max_daily_minutes"]),
            overtime_surcharge_percent=Decimal(str(raw["overtime_surcharge_percent"])),
            rest_day_surcharge_percent=Decimal(str(raw["rest_day_surcharge_percent"])),
            rest_weekday=int(raw["rest_weekday"]),
            fixed_holidays=tuple(str(x) for x in (raw.get("holidays") or {}).get("fixed", [])),
            easter_offsets=tuple(int(x) for x in (raw.get("holidays") or {}).get("easter_offsets", [])),
            source=str(raw.get("source") or ""),
            overtime_first_minutes=None if raw.get("overtime_first_minutes") is None else int(raw["overtime_first_minutes"]),
            overtime_later_surcharge_percent=_percent(raw.get("overtime_later_surcharge_percent")),
            night_start=_clock(raw.get("night_start")),
            night_end=_clock(raw.get("night_end")),
            night_overtime_surcharge_percent=_percent(raw.get("night_overtime_surcharge_percent")),
        )
    except (KeyError, TypeError, ValueError, yaml.YAMLError) as error:
        raise RulesError(f"{path.name}: the overtime rules cannot be read ({error}).") from None


@lru_cache(maxsize=1)
def all_rules() -> tuple[RuleSet, ...]:
    return tuple(_load(p) for p in sorted(DIRECTORY.glob("*.yaml")))


def rules_for_country(code: Optional[str]) -> Optional[RuleSet]:
    code = (code or "").strip().upper()
    for rules in all_rules():
        if code and code in rules.countries:
            return rules
    return None


def is_holiday(rules: RuleSet, day: date) -> bool:
    if day.strftime("%m-%d") in rules.fixed_holidays:
        return True
    base = easter(day.year)
    return any(base + timedelta(days=n) == day for n in rules.easter_offsets)


def day_kind(rules: RuleSet, day: date) -> str:
    if is_holiday(rules, day):
        return HOLIDAY
    return REST_DAY if day.weekday() == rules.rest_weekday else NORMAL


def is_night(rules: RuleSet, clock_minute: int) -> bool:
    """Does the minute that starts `clock_minute` minutes after a midnight fall in the night window?"""
    if rules.night_start is None:
        return False
    start, end = (int(t[:2]) * 60 + int(t[3:]) for t in (rules.night_start, rules.night_end))
    minute = clock_minute % (24 * 60)
    return start <= minute < end if start < end else minute >= start or minute < end


def overtime_portions(
    rules: RuleSet, day: date, *, end: time, worked_minutes: int, base_minutes: int, overtime_minutes: int,
    agreed_factor: Decimal,
) -> tuple[str, list[tuple[Decimal, int]]]:
    """(day kind, [(surcharge in percent, minutes)]) for one person's overtime on one day.

    * The overtime is the **last** `overtime_minutes` of the shift, counted back
      from `end`. The break has no time of its own, so it counts as taken before.
    * The first step counts from the **project's** daily hours (`base_minutes`),
      not from the rules' normal day (Mathias, 2027-01-01): with a 10 h project
      day, the 11th and 12th hour take the first step.
    * Each minute takes the largest of: its step, the night surcharge, the rest
      day's on a Sunday or holiday, and the project's agreed factor.
    """
    kind = day_kind(rules, day)
    floor = max((Decimal(agreed_factor) - 1) * 100, Decimal(0))
    if kind != NORMAL:
        floor = max(floor, rules.rest_day_surcharge_percent)
    end_minute = end.hour * 60 + end.minute
    found: dict[Decimal, int] = {}
    for i in range(overtime_minutes):
        # Which overtime minute of the day this is: earlier ones may already be on a TT1 quote.
        nth = worked_minutes - base_minutes - overtime_minutes + i
        later = rules.overtime_first_minutes is not None and nth >= rules.overtime_first_minutes
        percent = rules.overtime_later_surcharge_percent if later else rules.overtime_surcharge_percent
        if is_night(rules, end_minute - overtime_minutes + i):
            percent = max(percent, rules.night_overtime_surcharge_percent)
        percent = max(percent, floor)
        found[percent] = found.get(percent, 0) + 1
    return kind, sorted(found.items())
