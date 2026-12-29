"""What goes into a person's calendar: categories, the global choice and the project override (CAL1).

**One resolver.** The ICS feed, the settings screen's preview and (later) the
push to a connected calendar all ask `Scope.allows(category, project_id)`, so
they cannot disagree about what a person chose.

**Categories** are what a person can switch on. Each needs something the
person already may see:

* `strips` and `days` — the project calendar (`projects.edit`: the people who
  plan);
* `my_bookings` — the person's own crew bookings (their login is linked to a
  crew contact);
* `crew` — everybody's scheduled and booked days, with their names
  (`parties.view`); `equipment` — equipment bookings (`devices.view`) (COMP2);
  `entries` — company entries (`entries.view`, PL4b), their titles only.
  All three are **opt-in**: a person who never chose gets neither, so a feed or a
  connected calendar that existed before does not suddenly fill up;
* `due_dates` — invoice due dates (`invoices.view`) and quote expiry
  (`quotes.view`).

A category the person's role does not allow is never offered, never stored as
chosen, and never put in the feed, even if an old choice still names it.

**Global choice.** No row = every category the person may have. **Project
override** (own row, per person): `none` = nothing from that project, `only` =
just these. Documents without a project follow the global choice.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from ..models.calendar_sync import CalendarProjectOverride, CalendarSyncPrefs
from . import team_crew_service
from .permissions import scoped

STRIPS = "strips"
DAYS = "days"
MY_BOOKINGS = "my_bookings"
DUE_DATES = "due_dates"
CREW = "crew"
EQUIPMENT = "equipment"
ENTRIES = "entries"
#: In the order the screen shows them.
CATEGORIES = (STRIPS, DAYS, MY_BOOKINGS, CREW, EQUIPMENT, ENTRIES, DUE_DATES)
#: Not on until a person switches them on (see the module text).
OPT_IN = (CREW, EQUIPMENT, ENTRIES)

#: The feed that follows the person's own choices; every other feed is one of
#: the dashboard's calendars (COMP2) and shows what that calendar shows.
CHOICE = "choice"
FEED_CALENDARS: dict[str, tuple[str, ...]] = {
    "company": (STRIPS, DAYS, CREW, EQUIPMENT, ENTRIES, DUE_DATES),
    "projects": (STRIPS, DAYS, DUE_DATES),
    "people": (CREW,),
    "equipment": (EQUIPMENT,),
    "mine": (MY_BOOKINGS,),
}

MODE_FOLLOW = "follow"
MODE_NONE = "none"
MODE_ONLY = "only"


def available(db: Session, membership) -> list[str]:
    """The categories this member may choose from, in screen order."""
    out: list[str] = []
    if membership.can("projects.edit"):
        out += [STRIPS, DAYS]
    party = team_crew_service.linked_contact(db, membership.company_id, membership.user.id)
    if party is not None and party.is_crew:
        out.append(MY_BOOKINGS)
    if membership.can("parties.view"):
        out.append(CREW)
    if membership.can("devices.view"):
        out.append(EQUIPMENT)
    if membership.can("entries.view"):
        out.append(ENTRIES)
    if membership.can("invoices.view") or membership.can("quotes.view"):
        out.append(DUE_DATES)
    return out


def clean(categories: Iterable[str], allowed: Iterable[str]) -> list[str]:
    """`categories` in screen order, only the known ones the person may have."""
    wanted = set(categories)
    allowed = set(allowed)
    return [c for c in CATEGORIES if c in wanted and c in allowed]


@dataclass
class Scope:
    allowed: list[str]
    #: The global choice (already limited to `allowed`).
    global_categories: list[str]
    #: project id -> (mode, categories)
    overrides: dict[uuid.UUID, tuple[str, list[str]]] = field(default_factory=dict)

    def categories_for(self, project_id: Optional[uuid.UUID]) -> list[str]:
        if project_id is not None and project_id in self.overrides:
            mode, categories = self.overrides[project_id]
            if mode == MODE_NONE:
                return []
            return clean(categories, self.allowed)
        return self.global_categories

    def allows(self, category: str, project_id: Optional[uuid.UUID]) -> bool:
        return category in self.categories_for(project_id)


def load(db: Session, membership) -> Scope:
    allowed = available(db, membership)
    prefs = (
        scoped(db.query(CalendarSyncPrefs), membership)
        .filter(CalendarSyncPrefs.user_id == membership.user.id)
        .first()
    )
    global_categories = (
        [c for c in allowed if c not in OPT_IN] if prefs is None else clean(prefs.categories or [], allowed)
    )
    rows = (
        scoped(db.query(CalendarProjectOverride), membership)
        .filter(CalendarProjectOverride.user_id == membership.user.id)
        .all()
    )
    return Scope(
        allowed=allowed,
        global_categories=global_categories,
        overrides={row.project_id: (row.mode, list(row.categories or [])) for row in rows},
    )


def feed_calendars(allowed: Iterable[str]) -> list[str]:
    """The calendars this person may have an address for: those that would hold
    at least one category they may have. `choice` (their own selection) is
    always possible and not listed."""
    allowed = set(allowed)
    return [name for name, categories in FEED_CALENDARS.items() if allowed & set(categories)]


def for_calendar(scope: Scope, calendar: str) -> Scope:
    """The scope of one calendar's feed: the calendar's own categories, limited
    to what the person may have, and no project choices (a calendar address
    shows what its calendar shows). `choice` returns the person's own scope."""
    if calendar == CHOICE:
        return scope
    wanted = set(FEED_CALENDARS[calendar])
    # Their own bookings and the whole crew would show the same days twice.
    if calendar == "company" and CREW in scope.allowed:
        wanted.discard(MY_BOOKINGS)
    elif calendar == "company":
        wanted.add(MY_BOOKINGS)
    return Scope(allowed=scope.allowed, global_categories=clean(wanted, scope.allowed), overrides={})
