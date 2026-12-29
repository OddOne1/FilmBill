"""The entries of a person's calendar feed, and the feed itself (CAL1).

`collect()` builds the entries from the database every time (nothing is stored,
like My schedule); `calendar_scope.Scope` decides which of them a person wants,
and the permissions behind each category decide which they may have. `render()`
writes them as ICS.

**What an entry holds.** A title, a place, a link back into FilmBill and, for a
booking, the call and wrap times. **Never** rates, prices, budgets, notes, or
another person's name: a calendar entry is a copy that leaves the permission
system, and a calendar app may forward it anywhere.

**Times** are the company's timezone, written as UTC. A day or booking with a
call and a wrap is a timed event (wrap before call = past midnight); anything
else is an all-day event, with the call time in the text when there is one.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from ..config import settings
from ..models.catalog import Item
from ..models.crew import OCCUPYING_STATUSES, CrewAssignment, CrewAssignmentDay
from ..models.device import Device
from ..models.gear import HOLDING_STATUSES, GearBooking, GearBookingDay
from ..models.location import Location
from ..models.party import Party
from ..models.project import Project, ProjectBlock, ProjectDay, ProjectStop
from . import calendar_scope as scope_service
from . import company_entry_service
from . import dashboard_calendar, item_names, project_service, team_crew_service
from .ics import UID_SUFFIX, IcsEvent, render
from .permissions import scoped
from .schedule_window import resolve_zone

PAST_DAYS = 14
FUTURE_DAYS = 400
MAX_EVENTS = 5000
_OFF = "off"

LANGUAGES = ("en", "de")

WORDS = {
    "en": {
        "prep": "Prep", "shoot": "Shoot", "travel": "Travel", "wrap": "Wrap", "post": "Post", "office": "Office",
        "off": "Off", "invoice_due": "Invoice {number} due", "quote_expires": "Quote {number} expires",
        "call": "Call {time}", "wrap_time": "Wrap {time}", "scheduled": "Scheduled (not yet booked)",
        "booked": "Booked", "calendar": "FilmBill",
    },
    "de": {
        "prep": "Vorbereitung", "shoot": "Dreh", "travel": "Reise", "wrap": "Abbau", "post": "Postproduktion",
        "office": "Büro", "off": "Frei", "invoice_due": "Rechnung {number} fällig",
        "quote_expires": "Angebot {number} läuft ab", "call": "Call {time}", "wrap_time": "Wrap {time}",
        "scheduled": "Vorgemerkt (noch nicht gebucht)", "booked": "Gebucht", "calendar": "FilmBill",
    },
}


def words(language: str) -> dict:
    return WORDS.get(language) or WORDS["en"]


def normal_language(language: Optional[str]) -> str:
    return language if language in LANGUAGES else "en"


@dataclass
class _Context:
    db: Session
    membership: object
    scope: scope_service.Scope
    zone: object
    language: str
    start: date
    end: date
    today: date

    @property
    def w(self) -> dict:
        return words(self.language)

    def link(self, path: str) -> str:
        return f"{settings.frontend_url}{path}"


def _hhmm(value: time) -> str:
    return f"{value:%H:%M}"


def _when(ctx: _Context, day: date, call: Optional[time], wrap: Optional[time]):
    """(start, end, extra description line). Timed only when both times exist."""
    if call is not None and wrap is not None:
        start = datetime.combine(day, call, tzinfo=ctx.zone)  # type: ignore[arg-type]
        finish_day = day if wrap > call else day + timedelta(days=1)
        end = datetime.combine(finish_day, wrap, tzinfo=ctx.zone)  # type: ignore[arg-type]
        return start.astimezone(timezone.utc), end.astimezone(timezone.utc), None
    line = ctx.w["call"].format(time=_hhmm(call)) if call is not None else None
    return day, day, line


def _places(db: Session, membership, ids) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    out = {}
    for loc in scoped(db.query(Location), membership).filter(Location.id.in_(ids)):
        town = " ".join(part for part in (loc.zip, loc.city) if part)
        out[loc.id] = ", ".join(part for part in (loc.name, loc.street, town) if part)
    return out


def _join(*parts: Optional[str], sep: str = " · ") -> str:
    return sep.join(p for p in parts if p)


def _stop_names(ctx: _Context, ids) -> dict[uuid.UUID, str]:
    """Stop names by id. A separate scoped query: `scoped()` filters EVERY
    selected entity by company, and a left-joined entity that is filtered in
    the WHERE clause silently turns the join into an inner one."""
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict(
        scoped(ctx.db.query(ProjectStop.id, ProjectStop.name), ctx.membership).filter(ProjectStop.id.in_(ids)).all()
    )


def _strips(ctx: _Context) -> list[IcsEvent]:
    rows = (
        scoped(ctx.db.query(ProjectBlock, Project.name), ctx.membership)
        .join(Project, Project.id == ProjectBlock.project_id)
        .filter(
            ProjectBlock.is_active.is_(True),
            Project.status != "archived",
            ProjectBlock.type != _OFF,
            ProjectBlock.end_date >= ctx.start,
            ProjectBlock.start_date <= ctx.end,
        )
        .all()
    )
    rows = [r for r in rows if ctx.scope.allows(scope_service.STRIPS, r[0].project_id)]
    places = _places(ctx.db, ctx.membership, [r[0].location_id for r in rows])
    stops = _stop_names(ctx, [r[0].stop_id for r in rows])
    out = []
    for block, project_name in rows:
        kind = ctx.w.get(block.type, block.type)
        url = ctx.link(f"/projects/{block.project_id}?tab=calendar&strip={block.id}")
        out.append(
            IcsEvent(
                uid=f"strip-{block.id}{UID_SUFFIX}",
                summary=_join(project_name, stops.get(block.stop_id), block.label or kind),
                start=block.start_date,
                end=block.end_date,
                description=_join(kind, url, sep="\n"),
                location=places.get(block.location_id) or block.location,
                url=url,
                category=scope_service.STRIPS,
                project_id=block.project_id,
            )
        )
    return out


def _days(ctx: _Context) -> list[IcsEvent]:
    rows = (
        scoped(ctx.db.query(ProjectDay, Project.name), ctx.membership)
        .join(Project, Project.id == ProjectDay.project_id)
        .filter(
            ProjectDay.is_active.is_(True),
            Project.status != "archived",
            ProjectDay.type != _OFF,
            ProjectDay.date >= ctx.start,
            ProjectDay.date <= ctx.end,
        )
        .all()
    )
    rows = [r for r in rows if ctx.scope.allows(scope_service.DAYS, r[0].project_id)]
    block_ids = {r[0].block_id for r in rows if r[0].block_id}
    blocks = (
        {b.id: b for b in scoped(ctx.db.query(ProjectBlock), ctx.membership).filter(ProjectBlock.id.in_(block_ids))}
        if block_ids
        else {}
    )
    places = _places(
        ctx.db,
        ctx.membership,
        [r[0].location_id or (blocks[r[0].block_id].location_id if r[0].block_id in blocks else None) for r in rows],
    )
    stops = _stop_names(ctx, [b.stop_id for b in blocks.values()])
    out = []
    for day, project_name in rows:
        block = blocks.get(day.block_id)
        kind = ctx.w.get(day.type, day.type)
        call = day.call_time or (block.default_call_time if block else None)
        wrap = day.wrap_time or (block.default_wrap_time if block else None)
        start, end, extra = _when(ctx, day.date, call, wrap)
        url = ctx.link(f"/projects/{day.project_id}?tab=calendar" + (f"&strip={block.id}" if block else ""))
        text_place = day.location or (block.location if block else None)
        place_id = day.location_id or (block.location_id if block else None)
        out.append(
            IcsEvent(
                uid=f"day-{day.id}{UID_SUFFIX}",
                summary=_join(project_name, stops.get(block.stop_id) if block else None, kind),
                start=start,
                end=end,
                description=_join(kind, extra, url, sep="\n"),
                location=places.get(place_id) or text_place,
                url=url,
                category=scope_service.DAYS,
                project_id=day.project_id,
            )
        )
    return out


def _bookings(ctx: _Context) -> list[IcsEvent]:
    party = team_crew_service.linked_contact(ctx.db, ctx.membership.company_id, ctx.membership.user.id)
    if party is None or not party.is_crew:
        return []
    can_open = project_service.may_open(ctx.membership)
    out = []
    for entry in team_crew_service.my_schedule(ctx.db, ctx.membership.company_id, party.id):
        project_id = entry.assignment.project_id
        if not ctx.scope.allows(scope_service.MY_BOOKINGS, project_id):
            continue
        status = entry.assignment.status
        for day in entry.days:
            if day.day_type == _OFF or not (ctx.start <= day.date <= ctx.end):
                continue
            start, end, extra = _when(ctx, day.date, day.call_time, day.wrap_time)
            url = ctx.link(
                f"/projects/{project_id}?tab=calendar&strip={entry.block.id}" if can_open else "/my/schedule"
            )
            kind = ctx.w.get(day.day_type, day.day_type)
            out.append(
                IcsEvent(
                    uid=f"booking-{entry.assignment.id}-{day.date:%Y%m%d}{UID_SUFFIX}",
                    summary=_join(entry.project_name, entry.role_name or kind),
                    start=start,
                    end=end,
                    description=_join(kind, ctx.w["booked"] if status == "booked" else ctx.w["scheduled"], extra, url, sep="\n"),
                    location=day.location,
                    url=url,
                    status="CONFIRMED" if status == "booked" else "TENTATIVE",
                    category=scope_service.MY_BOOKINGS,
                    project_id=project_id,
                )
            )
    return out


def _crew(ctx: _Context) -> list[IcsEvent]:
    """Everybody's scheduled and booked days, with the person's name: the
    People calendar as a feed (COMP2). Needs `parties.view`, which is what
    puts `crew` in `scope.allowed`; the names are what that person sees in
    the app anyway. Declined and cancelled bookings are left out."""
    rows = (
        scoped(ctx.db.query(CrewAssignmentDay, CrewAssignment, Project.name), ctx.membership)
        .join(CrewAssignment, CrewAssignment.id == CrewAssignmentDay.assignment_id)
        .join(Project, Project.id == CrewAssignment.project_id)
        .filter(
            CrewAssignmentDay.is_active.is_(True),
            CrewAssignmentDay.date >= ctx.start,
            CrewAssignmentDay.date <= ctx.end,
            CrewAssignment.status.in_(OCCUPYING_STATUSES),
            Project.status != "archived",
        )
        .all()
    )
    rows = [r for r in rows if ctx.scope.allows(scope_service.CREW, r[1].project_id)]
    if not rows:
        return []
    cid = ctx.membership.company_id
    block_ids = {a.block_id for _, a, _ in rows}
    blocks = {
        b.id: b
        for b in ctx.db.query(ProjectBlock).filter(
            ProjectBlock.company_id == cid, ProjectBlock.id.in_(block_ids), ProjectBlock.is_active.is_(True)
        )
    }
    pdays = {
        (d.block_id, d.date): d
        for d in ctx.db.query(ProjectDay).filter(
            ProjectDay.company_id == cid, ProjectDay.block_id.in_(block_ids), ProjectDay.is_active.is_(True)
        )
    }
    names = dict(
        ctx.db.query(Party.id, Party.name).filter(Party.company_id == cid, Party.id.in_({a.party_id for _, a, _ in rows}))
    )
    role_ids = {a.role_item_id for _, a, _ in rows if a.role_item_id}
    roles = (
        dict(
            ctx.db.query(Item.id, item_names.display_name_sql(Item.name_en, Item.name_de, ctx.language))
            .filter(Item.company_id == cid, Item.id.in_(role_ids))
            .all()
        )
        if role_ids
        else {}
    )
    places = _places(
        ctx.db,
        ctx.membership,
        [
            (pdays.get((a.block_id, day.date)).location_id if pdays.get((a.block_id, day.date)) else None)
            or (blocks[a.block_id].location_id if a.block_id in blocks else None)
            for day, a, _ in rows
        ],
    )
    out = []
    for day, assignment, project_name in rows:
        block = blocks.get(assignment.block_id)
        if block is None:
            continue
        pday = pdays.get((block.id, day.date))
        day_type = pday.type if pday else block.type
        if day_type == _OFF:
            continue
        call = day.call_time or (pday.call_time if pday else None) or block.default_call_time
        wrap = day.wrap_time or (pday.wrap_time if pday else None) or block.default_wrap_time
        start, end, extra = _when(ctx, day.date, call, wrap)
        kind = ctx.w.get(day_type, day_type)
        url = ctx.link(f"/projects/{assignment.project_id}?tab=calendar&strip={block.id}")
        place_id = (pday.location_id if pday else None) or block.location_id
        booked = assignment.status == "booked"
        out.append(
            IcsEvent(
                uid=f"crew-{assignment.id}-{day.date:%Y%m%d}{UID_SUFFIX}",
                summary=_join(names.get(assignment.party_id), roles.get(assignment.role_item_id), project_name),
                start=start,
                end=end,
                description=_join(kind, ctx.w["booked"] if booked else ctx.w["scheduled"], extra, url, sep="\n"),
                location=places.get(place_id) or (pday.location if pday else None) or block.location,
                url=url,
                status="CONFIRMED" if booked else "TENTATIVE",
                category=scope_service.CREW,
                project_id=assignment.project_id,
            )
        )
    return out


def _gear(ctx: _Context) -> list[IcsEvent]:
    """Equipment bookings: one all-day entry per booking and run of
    consecutive days, with the item, how many and the project (the
    Equipment calendar as a feed, COMP2). Needs `devices.view`. Cancelled
    bookings and unticked days are left out."""
    query = (
        ctx.db.query(GearBookingDay.date, GearBooking, Project.name)
        .select_from(GearBookingDay)
        .join(GearBooking, GearBooking.id == GearBookingDay.booking_id)
        .join(Project, Project.id == GearBooking.project_id)
    )
    rows = (
        scoped(query, ctx.membership)
        .filter(
            GearBookingDay.is_active.is_(True),
            GearBookingDay.date >= ctx.start,
            GearBookingDay.date <= ctx.end,
            GearBooking.status.in_(HOLDING_STATUSES),
            Project.status != "archived",
        )
        .order_by(GearBooking.id, GearBookingDay.date)
        .all()
    )
    rows = [r for r in rows if ctx.scope.allows(scope_service.EQUIPMENT, r[1].project_id)]
    if not rows:
        return []
    devices = dict(
        ctx.db.query(Device.id, Device.name).filter(
            Device.company_id == ctx.membership.company_id, Device.id.in_({b.device_id for _, b, _ in rows})
        )
    )
    runs: list[list] = []  # [booking, project name, first day, last day]
    for day, booking, project_name in rows:
        last = runs[-1] if runs else None
        if last and last[0].id == booking.id and (day - last[3]).days == 1:
            last[3] = day
        else:
            runs.append([booking, project_name, day, day])
    out = []
    for booking, project_name, first, last in runs:
        item = devices.get(booking.device_id) or ""
        url = ctx.link(f"/projects/{booking.project_id}?tab=calendar&strip={booking.block_id}")
        booked = booking.status == "booked"
        out.append(
            IcsEvent(
                uid=f"gear-{booking.id}-{first:%Y%m%d}{UID_SUFFIX}",
                summary=_join(f"{item} ×{booking.quantity}" if booking.quantity > 1 else item, project_name),
                start=first,
                end=last,
                description=_join(ctx.w["booked"] if booked else ctx.w["scheduled"], url, sep="\n"),
                url=url,
                status="CONFIRMED" if booked else "TENTATIVE",
                category=scope_service.EQUIPMENT,
                project_id=booking.project_id,
            )
        )
    return out


def _entries(ctx: _Context) -> list[IcsEvent]:
    """Company entries (PL4b): one all-day entry each, with its title. Never
    who or what is on it, and never its note: a calendar entry is a copy that
    leaves the permission system."""
    if not ctx.scope.allows(scope_service.ENTRIES, None):
        return []
    out = []
    for row in company_entry_service.between(ctx.db, ctx.membership.company_id, ctx.start, ctx.end):
        url = ctx.link(f"/planner?entry={row.id}")
        out.append(
            IcsEvent(
                uid=f"entry-{row.id}{UID_SUFFIX}",
                summary=row.title,
                start=row.start_date,
                end=row.end_date,
                description=url,
                url=url,
                category=scope_service.ENTRIES,
                project_id=None,
            )
        )
    return out


def _due(ctx: _Context) -> list[IcsEvent]:
    out = []
    for event in dashboard_calendar._due(ctx.db, ctx.membership, ctx.start, ctx.end, None, ctx.today):
        if not ctx.scope.allows(scope_service.DUE_DATES, event.project_id):
            continue
        key = "invoice_due" if event.kind == "invoice_due" else "quote_expires"
        url = ctx.link(event.link or "/")
        out.append(
            IcsEvent(
                uid=f"{event.kind}-{event.link.rsplit('/', 1)[-1] if event.link else event.label}{UID_SUFFIX}",
                summary=_join(ctx.w[key].format(number=event.label), event.detail),
                start=event.date,
                end=event.date,
                description=url,
                url=url,
                category=scope_service.DUE_DATES,
                project_id=event.project_id,
            )
        )
    return out


def collect(
    db: Session,
    membership,
    *,
    language: str = "en",
    today: Optional[date] = None,
    calendar: str = scope_service.CHOICE,
) -> list[IcsEvent]:
    """The entries of a person's feed. `calendar` is `choice` (what the person
    chose in Settings → Calendars) or one of the dashboard's calendars, whose
    address shows what that calendar shows."""
    today = today or date.today()
    scope = scope_service.for_calendar(scope_service.load(db, membership), calendar)
    ctx = _Context(
        db=db,
        membership=membership,
        scope=scope,
        zone=resolve_zone(membership.company.timezone),
        language=normal_language(language),
        start=today - timedelta(days=PAST_DAYS),
        end=today + timedelta(days=FUTURE_DAYS),
        today=today,
    )
    events: list[IcsEvent] = []
    if scope_service.STRIPS in scope.allowed:
        events += _strips(ctx)
    if scope_service.DAYS in scope.allowed:
        events += _days(ctx)
    if scope_service.MY_BOOKINGS in scope.allowed:
        events += _bookings(ctx)
    if scope_service.CREW in scope.allowed:
        events += _crew(ctx)
    if scope_service.EQUIPMENT in scope.allowed:
        events += _gear(ctx)
    if scope_service.ENTRIES in scope.allowed:
        events += _entries(ctx)
    if scope_service.DUE_DATES in scope.allowed:
        events += _due(ctx)

    def order(e: IcsEvent):
        first = e.start if isinstance(e.start, datetime) else datetime.combine(e.start, time.min, tzinfo=timezone.utc)
        return (first, e.uid)

    events.sort(key=order)
    return events[:MAX_EVENTS]


def counts(events: list[IcsEvent]) -> dict[str, int]:
    out = {category: 0 for category in scope_service.CATEGORIES}
    for event in events:
        out[event.category] = out.get(event.category, 0) + 1
    return out


def render_feed(events: list[IcsEvent], *, language: str, today: date) -> str:
    # The stamp is the start of today (UTC), so the same feed read twice a day
    # is byte-for-byte the same and the ETag holds.
    stamp = datetime.combine(today, time.min, tzinfo=timezone.utc)
    return render(events, name=words(language)["calendar"], stamp=stamp)


def membership_for(db: Session, user_id: uuid.UUID, company_id: uuid.UUID):
    """The person's live context in one company, or None when they may not see it.

    One answer for the feed address and for the pushed calendars: no user, a
    revoked or expired membership, a login that is switched off or an archived
    company all mean "nothing may leave". None, never a reason, so a caller
    cannot tell the cases apart (same rule as `active_membership_in`).
    """
    from ..middleware.company import Membership
    from ..models.company import Company
    from ..models.user import User
    from .permissions import active_membership_in

    user = db.get(User, user_id)
    record = active_membership_in(db, user, company_id) if user is not None else None
    company = db.get(Company, company_id)
    if (
        user is None
        or record is None
        or not team_crew_service.login_is_active(user)
        or company is None
        or company.archived_at is not None
    ):
        return None
    return Membership(user=user, company=company, record=record)
