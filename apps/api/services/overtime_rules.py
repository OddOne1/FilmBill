"""Overtime rules as data (TT2, SCOPE D299): one YAML file per country.

`region_packs/overtime/<country>.yaml` holds the numbers the law (or a
collective agreement) sets: daily limit, surcharges, rest day, public
holidays. **No `if country == "AT"` anywhere**: a company's country picks the
file whose `countries:` lists it. A sheet keeps `RuleSet.as_dict()` as it was
when the sheet was made, so editing a file never changes an approved sheet.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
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

    def as_dict(self) -> dict[str, Any]:
        return {
            "pack": self.pack, "name": self.name, "countries": list(self.countries), "confirmed": self.confirmed,
            "normal_daily_minutes": self.normal_daily_minutes, "max_daily_minutes": self.max_daily_minutes,
            "overtime_surcharge_percent": str(self.overtime_surcharge_percent),
            "rest_day_surcharge_percent": str(self.rest_day_surcharge_percent),
            "rest_weekday": self.rest_weekday, "source": self.source,
        }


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


def surcharge_percent(rules: RuleSet, day: date, agreed_factor: Decimal) -> tuple[str, Decimal]:
    """(day kind, surcharge in percent): the larger of the law's and the agreed one."""
    kind = day_kind(rules, day)
    law = rules.overtime_surcharge_percent if kind == NORMAL else max(
        rules.overtime_surcharge_percent, rules.rest_day_surcharge_percent
    )
    agreed = (Decimal(agreed_factor) - 1) * 100
    return kind, max(law, agreed, Decimal(0))
