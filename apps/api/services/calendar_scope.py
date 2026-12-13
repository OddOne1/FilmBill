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
#: In the order the screen shows them.
CATEGORIES = (STRIPS, DAYS, MY_BOOKINGS, DUE_DATES)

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
    global_categories = list(allowed) if prefs is None else clean(prefs.categories or [], allowed)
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
