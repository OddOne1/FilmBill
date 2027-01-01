"""Overtime rules as data (TT2, SCOPE D299): one YAML file per country.

`region_packs/overtime/<country>.yaml` holds the numbers the law (or a
collective agreement) sets: daily limit, surcharges, rest day, public
holidays. A file may also say that the surcharge rises after the first hours of
overtime, and add surcharges for night, Saturday, Sunday and holiday work that
apply to the normal hours too.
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

NORMAL, SATURDAY, REST_DAY, HOLIDAY = "weekday", "saturday", "rest_day", "holiday"

#: What a portion (a sheet line) charges. OVERTIME is the hour **and** its
#: surcharge; the other three are a surcharge on top of hours the day rate
#: already pays.
OVERTIME, NIGHT_HOURS, SATURDAY_HOURS, REST_DAY_PAY = "overtime", "night", "saturday", "day"

#: Fields of a rules file that only mean something together.
_GROUPS = (
    ("overtime_first_minutes", "overtime_later_surcharge_percent"),
    ("night_start", "night_end", "night_overtime_surcharge_percent"),
    ("saturday_weekday", "saturday_after_minutes", "saturday_from", "saturday_surcharge_percent"),
)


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
    #: Night hours inside the normal day; and those of a night that begins on a
    #: Saturday, Sunday or holiday. None = only overtime has a night rule.
    night_surcharge_percent: Optional[Decimal] = None
    night_weekend_surcharge_percent: Optional[Decimal] = None
    #: Saturday: the surcharge applies from this many worked minutes, and from this time at the latest.
    saturday_weekday: Optional[int] = None
    saturday_after_minutes: Optional[int] = None
    saturday_from: Optional[str] = None
    saturday_surcharge_percent: Optional[Decimal] = None
    #: Sunday and holiday: a surcharge on the whole day rate; None = none.
    rest_day_rate_surcharge_percent: Optional[Decimal] = None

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
            "night_surcharge_percent": _text(self.night_surcharge_percent),
            "night_weekend_surcharge_percent": _text(self.night_weekend_surcharge_percent),
            "saturday_weekday": self.saturday_weekday, "saturday_after_minutes": self.saturday_after_minutes,
            "saturday_from": self.saturday_from, "saturday_surcharge_percent": _text(self.saturday_surcharge_percent),
            "rest_day_rate_surcharge_percent": _text(self.rest_day_rate_surcharge_percent),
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
        for group in _GROUPS:
            if len({raw.get(key) is None for key in group}) > 1:
                raise ValueError(f"{', '.join(group)} belong together")
        if raw.get("night_start") is None and any(raw.get(k) is not None for k in ("night_surcharge_percent", "night_weekend_surcharge_percent")):
            raise ValueError("a night surcharge needs night_start and night_end")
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
            night_surcharge_percent=_percent(raw.get("night_surcharge_percent")),
            night_weekend_surcharge_percent=_percent(raw.get("night_weekend_surcharge_percent")),
            saturday_weekday=None if raw.get("saturday_weekday") is None else int(raw["saturday_weekday"]),
            saturday_after_minutes=None if raw.get("saturday_after_minutes") is None else int(raw["saturday_after_minutes"]),
            saturday_from=_clock(raw.get("saturday_from")),
            saturday_surcharge_percent=_percent(raw.get("saturday_surcharge_percent")),
            rest_day_rate_surcharge_percent=_percent(raw.get("rest_day_rate_surcharge_percent")),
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
    if day.weekday() == rules.rest_weekday:
        return REST_DAY
    return SATURDAY if day.weekday() == rules.saturday_weekday else NORMAL


def _minute(clock: str) -> int:
    return int(clock[:2]) * 60 + int(clock[3:])


def is_night(rules: RuleSet, clock_minute: int) -> bool:
    """Does the minute that starts `clock_minute` minutes after a midnight fall in the night window?"""
    if rules.night_start is None:
        return False
    start, end = _minute(rules.night_start), _minute(rules.night_end)
    minute = clock_minute % (24 * 60)
    return start <= minute < end if start < end else minute >= start or minute < end


def _weekend_night(rules: RuleSet, day: date, minute: int) -> bool:
    """Is this night minute (counted from `day`'s midnight) part of a night that began on a weekend or holiday?

    A night belongs to the evening it starts on: Sunday 02:00 is Saturday's
    night, Monday 05:00 is Sunday's.
    """
    evening = day + timedelta(days=minute // (24 * 60))
    if minute % (24 * 60) < _minute(rules.night_end):
        evening -= timedelta(days=1)
    return day_kind(rules, evening) != NORMAL


def charge_portions(
    rules: RuleSet, day: date, *, start: time, end: time, worked_minutes: int, base_minutes: int,
    overtime_minutes: int, agreed_factor: Decimal, overtime: bool = True, night: bool = True, weekend: bool = True,
) -> tuple[str, list[tuple[str, Decimal, int]]]:
    """(day kind, [(what, surcharge in percent, minutes)]) for one person's day.

    `overtime_minutes` is what is still to be charged as overtime; `overtime`,
    `night` and `weekend` are the project's three switches.

    * Overtime is the **last** part of the shift, counted back from `end`, and
      the normal hours run forward from `start`: the break has no time of its
      own, so it counts as taken between the two.
    * The first overtime step counts from the **project's** daily hours
      (`base_minutes`), not from the rules' normal day (Mathias, 2027-01-01):
      with a 10 h project day, the 11th and 12th hour take the first step.
    * An overtime minute takes the largest of: its step, the night surcharge,
      the Saturday or rest day's, and the project's agreed factor.
    * A normal minute takes at most one surcharge, the larger of night and
      Saturday. A Sunday or holiday adds a surcharge on the whole day rate
      (`day`, minutes = the project's daily hours), beside any night hours.
    * Hours beyond the daily hours that are not charged as overtime (all-in)
      are surcharged like normal hours.
    * `day`, the date the shift started on, decides Saturday, Sunday and holiday.
    """
    kind = day_kind(rules, day)
    found: dict[tuple[str, Decimal], int] = {}

    def add(what: str, percent: Decimal, minutes: int = 1) -> None:
        found[(what, percent)] = found.get((what, percent), 0) + minutes

    rest_day = kind in (REST_DAY, HOLIDAY)
    first = start.hour * 60 + start.minute
    last = end.hour * 60 + end.minute
    if last <= first:
        last += 24 * 60
    saturday = weekend and kind == SATURDAY

    def on_saturday(index: int, minute: int) -> bool:
        """`index` = which worked minute of the day, `minute` = its time from `day`'s midnight."""
        return saturday and (index >= rules.saturday_after_minutes or _minute(rules.saturday_from) <= minute < 24 * 60)

    charged = max(overtime_minutes, 0) if overtime else 0
    floor = max((Decimal(agreed_factor) - 1) * 100, Decimal(0))
    if weekend and rest_day:
        floor = max(floor, rules.rest_day_surcharge_percent)
    for i in range(charged):
        index, minute = worked_minutes - charged + i, last - charged + i
        # Which overtime minute of the day this is: earlier ones may already be on a TT1 quote.
        nth = index - base_minutes
        later = rules.overtime_first_minutes is not None and nth >= rules.overtime_first_minutes
        percent = rules.overtime_later_surcharge_percent if later else rules.overtime_surcharge_percent
        if night and is_night(rules, minute):
            percent = max(percent, rules.night_overtime_surcharge_percent)
        if on_saturday(index, minute):
            percent = max(percent, rules.saturday_surcharge_percent)
        add(OVERTIME, max(percent, floor))

    normal = min(worked_minutes, base_minutes) if overtime else worked_minutes
    for i in range(normal):
        minute = first + i
        what, percent = None, Decimal(0)
        if night and rules.night_surcharge_percent is not None and is_night(rules, minute):
            what, percent = NIGHT_HOURS, rules.night_surcharge_percent
            if weekend and rules.night_weekend_surcharge_percent is not None and _weekend_night(rules, day, minute):
                percent = rules.night_weekend_surcharge_percent
        if on_saturday(i, minute) and rules.saturday_surcharge_percent > percent:
            what, percent = SATURDAY_HOURS, rules.saturday_surcharge_percent
        if what is not None and percent > 0:
            add(what, percent)

    if weekend and rest_day and rules.rest_day_rate_surcharge_percent:
        add(REST_DAY_PAY, rules.rest_day_rate_surcharge_percent, base_minutes)
    return kind, [(what, percent, minutes) for (what, percent), minutes in sorted(found.items())]
