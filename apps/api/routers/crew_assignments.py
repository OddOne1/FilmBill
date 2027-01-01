"""Crew on the calendar (B2c-1 part 2): assignments to strips, unavailability
and the availability grid.

**Permissions.** Reading an assignment needs `projects.view` AND
`parties.view` — so staff, who hold the first and not the second, see no
crew names on the calendar (D111, open). Changing one needs `projects.edit`
(and `parties.view`). Unavailability is part of the person: `parties.view`
reads it, `parties.edit` changes it. Any missing permission is a 404, like
everywhere. Every `day_rate` and rate is null without `budgets.view`, and
writing one, or filtering by one, is a 404 without it.

**Clashes warn and never block.** Every response that can produce one lists
them with a sentence; nothing here is refused because of one.

**No DELETE route.** Removing somebody from a strip sets `cancelled`; an
unavailability period is retired with `.../remove`.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, true
from sqlalchemy.orm import Session

from ..billing.documents.callsheet import times
from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL, Membership, require
from ..models.company_entry import CompanyEntry, CompanyEntryPerson
from ..models.catalog import Item
from ..models.crew import (
    ASSIGNMENT_BOOKED,
    ASSIGNMENT_CANCELLED,
    ASSIGNMENT_DECLINED,
    ASSIGNMENT_SCHEDULED,
    OCCUPYING_STATUSES,
    CrewAssignment,
    CrewUnavailability,
    PartyCrewRole,
)
from ..models.location import HotelStay
from ..models.party import Party
from ..models.project import Project, ProjectBlock, ProjectDay
from ..models.user import User
from ..schemas.crew_assignments import (
    AvailabilityDay,
    AvailabilityEntry,
    AvailabilityPerson,
    AvailabilityResponse,
    CrewAssignmentDayResponse,
    CrewAssignmentResponse,
    CrewAssignmentsCreate,
    CrewAssignmentsCreated,
    CrewAssignmentUpdate,
    CrewBookingResponse,
    CrewBulkSkipped,
    CrewBulkStatusChange,
    CrewBulkStatusResult,
    CrewClashResponse,
    CrewHotelStay,
    CrewStatusChange,
    CrewStripCounts,
    PartyBookingsResponse,
    RoleAvailabilityDay,
    RoleAvailabilityResponse,
    RoleAvailabilityRow,
    RoleBookingsResponse,
    RolePerson,
    ProjectCrewResponse,
    ProjectCrewStrip,
    UnavailabilityCreate,
    UnavailabilityList,
    UnavailabilityResponse,
    UnavailabilityUpdate,
)
from ..services import audit, callsheet_approval_service, crew_assignment_service as service, crew_roles_service, item_names, location_service, party_service
from ..services.permissions import scoped
from .locations import ref as location_ref


def _mail_call_sheets(deliveries: list) -> None:
    """After the commit: booking somebody can owe them the approved call sheet (CL1)."""
    if deliveries:
        from ..tasks.callsheet_tasks import dispatch_deliveries

        dispatch_deliveries(deliveries)


router = APIRouter()


# ─── Permissions ────────────────────────────────────────────────────────────


def _not_found():
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)


def can_view(membership: Membership = Depends(require("projects.view"))) -> Membership:
    """`projects.view` and `parties.view`: staff see no crew names (D111)."""
    if not membership.can("parties.view"):
        _not_found()
    return membership


def can_change(membership: Membership = Depends(require("projects.edit"))) -> Membership:
    if not membership.can("parties.view"):
        _not_found()
    return membership


def rates_visible(membership: Membership) -> bool:
    return membership.can(crew_roles_service.RATE_PERMISSION)


def _unprocessable(error: Exception):
    code = (
        status.HTTP_409_CONFLICT
        if isinstance(error, service.AlreadyOnStrip)
        else status.HTTP_422_UNPROCESSABLE_ENTITY
    )
    raise HTTPException(status_code=code, detail=str(error)) from None


# ─── Lookups ────────────────────────────────────────────────────────────────


def _project(db: Session, membership: Membership, project_id: uuid.UUID) -> Project:
    row = scoped(db.query(Project), membership).filter(Project.id == project_id).first()
    if row is None:
        _not_found()
    return row


def _block(db: Session, membership: Membership, project: Project, block_id: uuid.UUID) -> ProjectBlock:
    row = (
        scoped(db.query(ProjectBlock), membership)
        .filter(
            ProjectBlock.id == block_id,
            ProjectBlock.project_id == project.id,
            ProjectBlock.is_active.is_(True),
        )
        .first()
    )
    if row is None:
        _not_found()
    return row


def _assignment(db: Session, membership: Membership, project: Project, assignment_id: uuid.UUID) -> CrewAssignment:
    row = (
        scoped(db.query(CrewAssignment), membership)
        .filter(CrewAssignment.id == assignment_id, CrewAssignment.project_id == project.id)
        .first()
    )
    if row is None:
        _not_found()
    return row


def _labor_item(db: Session, membership: Membership, item_id: Optional[uuid.UUID]) -> Optional[Item]:
    if item_id is None:
        return None
    item = crew_roles_service.labor_item(db, membership.company_id, item_id)
    if item is None:
        _not_found()
    return item


def _party(db: Session, membership: Membership, party_id: uuid.UUID) -> Party:
    row = scoped(db.query(Party), membership).filter(Party.id == party_id).first()
    if row is None:
        _not_found()
    return row


# ─── Response building ──────────────────────────────────────────────────────


def _clash(clash: service.Clash) -> CrewClashResponse:
    return CrewClashResponse(
        kind=clash.kind,
        party_id=clash.party_id,
        party_name=clash.party_name,
        dates=sorted(clash.dates),
        message=clash.message,
        assignment_id=clash.assignment_id,
        project_id=clash.project_id,
        project_name=clash.project_name,
        project_number=clash.project_number,
        block_id=clash.block_id,
        strip_name=clash.strip_name,
        status=clash.status,
        unavailability_id=clash.unavailability_id,
        reason=clash.reason,
        start_date=clash.start_date,
        end_date=clash.end_date,
    )


def responses(db: Session, membership: Membership, rows: list[CrewAssignment]) -> list[CrewAssignmentResponse]:
    """Assignments with names, days (own, else the day's, else the strip's
    call and wrap) and clashes, in a fixed number of queries."""
    if not rows:
        return []
    company_id = membership.company_id
    visible = rates_visible(membership)
    people = {
        pid: (name, user_id is not None)
        for pid, name, user_id in db.query(Party.id, Party.name, Party.user_id).filter(
            Party.id.in_({r.party_id for r in rows})
        )
    }
    names = {pid: entry[0] for pid, entry in people.items()}
    role_ids = {r.role_item_id for r in rows if r.role_item_id}
    role_names = dict(db.query(Item.id, item_names.display_name_sql(Item.name_en, Item.name_de)).filter(Item.id.in_(role_ids)).all()) if role_ids else {}
    users = {r.booked_by for r in rows if r.booked_by}
    user_names = {u.id: u.name for u in db.query(User).filter(User.id.in_(users)).all()} if users else {}
    days = service.active_days(db, [r.id for r in rows])
    blocks = {b.id: b for b in db.query(ProjectBlock).filter(ProjectBlock.id.in_({r.block_id for r in rows}))}
    project_days = {
        (d.block_id, d.date): d
        for d in db.query(ProjectDay).filter(
            ProjectDay.company_id == company_id,
            ProjectDay.block_id.in_(set(blocks)),
            ProjectDay.is_active.is_(True),
        )
    }
    # L1b. Each person's hotel stays in the project that overlap this
    # strip's days, and for each the Route: hotel → the location of the
    # person's first day on the strip inside the stay (the day's own, else
    # the strip's).
    hotels_visible = location_service.can_see_hotels(membership)
    stays_by_person: dict[tuple, list[HotelStay]] = {}
    if hotels_visible:
        for stay in db.query(HotelStay).filter(
            HotelStay.company_id == company_id,
            HotelStay.project_id.in_({r.project_id for r in rows}),
            HotelStay.party_id.in_({r.party_id for r in rows}),
            HotelStay.is_active.is_(True),
        ).order_by(HotelStay.check_in, HotelStay.id):
            stays_by_person.setdefault((stay.project_id, stay.party_id), []).append(stay)

    def place_of(r, when) -> Optional[uuid.UUID]:
        block = blocks.get(r.block_id)
        pday = project_days.get((r.block_id, when))
        return (pday.location_id if pday else None) or (block.location_id if block else None)

    wanted_places: set = set()
    for r in rows:
        for stay in stays_by_person.get((r.project_id, r.party_id), []):
            wanted_places.add(stay.location_id)
        wanted_places.update(place_of(r, d.date) for d in days[r.id])
    places = location_service.by_id(db, company_id, wanted_places)
    map_provider = location_service.company_map_provider(db, company_id)

    def crew_stays(r) -> list[CrewHotelStay]:
        out = []
        dates = [d.date for d in days[r.id]]
        for stay in stays_by_person.get((r.project_id, r.party_id), []):
            inside = [d for d in dates if stay.check_in <= d < stay.check_out]
            if dates and not inside:
                continue
            target = places.get(place_of(r, inside[0])) if inside else None
            hotel = places.get(stay.location_id)
            route = location_service.stay_route(
                hotel, target, has_day=bool(inside), person=names.get(r.party_id, "This person"), provider=map_provider
            )
            out.append(
                CrewHotelStay(
                    stay_id=stay.id,
                    hotel=location_ref(hotel),
                    check_in=stay.check_in,
                    check_out=stay.check_out,
                    nights=(stay.check_out - stay.check_in).days,
                    route_link=route.to_location,
                    route_back_link=route.to_hotel,
                    route_missing=route.missing,
                )
            )
        return out

    clashes = service.clashes_for(
        db,
        company_id,
        [
            (r.id, r.party_id, names.get(r.party_id, ""), [d.date for d in days[r.id]])
            for r in rows
            if r.status in OCCUPYING_STATUSES
        ],
    )
    out = []
    for row in rows:
        block = blocks.get(row.block_id)
        day_rows = []
        for day in days[row.id]:
            pday = project_days.get((row.block_id, day.date))
            call, call_from = times.inherited_call(pday, block)
            wrap, wrap_from = times.inherited_wrap(pday, block)
            day_rows.append(
                CrewAssignmentDayResponse(
                    date=day.date,
                    call_time=day.call_time,
                    wrap_time=day.wrap_time,
                    effective_call_time=times.resolve_call(day, pday, block),
                    effective_wrap_time=times.resolve_wrap(day, pday, block),
                    inherited_call_time=call,
                    inherited_call_source=call_from,
                    inherited_wrap_time=wrap,
                    inherited_wrap_source=wrap_from,
                    day_type=pday.type if pday else None,
                )
            )
        out.append(
            CrewAssignmentResponse(
                id=row.id,
                project_id=row.project_id,
                block_id=row.block_id,
                party_id=row.party_id,
                party_name=names.get(row.party_id, ""),
                is_team_member=people.get(row.party_id, ("", False))[1],
                role_item_id=row.role_item_id,
                role_name=role_names.get(row.role_item_id) if row.role_item_id else None,
                status=row.status,
                rates_visible=visible,
                day_rate=row.day_rate if visible else None,
                status_note=row.status_note,
                booked_on=row.booked_on,
                booked_by_name=user_names.get(row.booked_by) if row.booked_by else None,
                days=day_rows,
                clashes=[_clash(c) for c in clashes.get(row.id, [])],
                hotel_visible=hotels_visible,
                hotel_stays=crew_stays(row) if hotels_visible else [],
                created_at=row.created_at,
            )
        )
    return out


def _one(db: Session, membership: Membership, row: CrewAssignment) -> CrewAssignmentResponse:
    db.refresh(row)
    return responses(db, membership, [row])[0]


def counts(assignments: list[CrewAssignmentResponse]) -> CrewStripCounts:
    return CrewStripCounts(
        scheduled=sum(1 for a in assignments if a.status == ASSIGNMENT_SCHEDULED),
        booked=sum(1 for a in assignments if a.status == ASSIGNMENT_BOOKED),
        declined=sum(1 for a in assignments if a.status == ASSIGNMENT_DECLINED),
        with_clashes=sum(1 for a in assignments if a.clashes and a.status != ASSIGNMENT_CANCELLED),
    )


def booking_responses(db: Session, membership: Membership, rows: list[CrewAssignment]) -> list[CrewBookingResponse]:
    """Bookings for the Bookings views (a person's, a role's): names, days,
    each day's production type and the clashes, in a fixed number of queries.
    Sorted by first day, then project and strip. Never any rate."""
    if not rows:
        return []
    company_id = membership.company_id
    names = dict(db.query(Party.id, Party.name).filter(Party.id.in_({r.party_id for r in rows})).all())
    projects = {p.id: p for p in db.query(Project).filter(Project.id.in_({r.project_id for r in rows}))}
    blocks = {b.id: b for b in db.query(ProjectBlock).filter(ProjectBlock.id.in_({r.block_id for r in rows}))}
    role_ids = {r.role_item_id for r in rows if r.role_item_id}
    role_names = (
        dict(db.query(Item.id, item_names.display_name_sql(Item.name_en, Item.name_de)).filter(Item.id.in_(role_ids)).all())
        if role_ids
        else {}
    )
    days = service.active_days(db, [r.id for r in rows])
    types = {
        (d.block_id, d.date): d.type
        for d in db.query(ProjectDay).filter(
            ProjectDay.company_id == company_id,
            ProjectDay.block_id.in_(set(blocks)),
            ProjectDay.is_active.is_(True),
        )
    }
    clashes = service.clashes_for(
        db,
        company_id,
        [(r.id, r.party_id, names.get(r.party_id, ""), [d.date for d in days[r.id]]) for r in rows if r.status in OCCUPYING_STATUSES],
    )
    out = [
        CrewBookingResponse(
            id=row.id,
            party_id=row.party_id,
            party_name=names.get(row.party_id, ""),
            project_id=row.project_id,
            project_name=projects[row.project_id].name,
            project_number=projects[row.project_id].project_number,
            block_id=row.block_id,
            strip_name=service.strip_name(blocks[row.block_id]),
            role_item_id=row.role_item_id,
            role_name=role_names.get(row.role_item_id) if row.role_item_id else None,
            status=row.status,
            status_note=row.status_note,
            dates=[d.date for d in days[row.id]],
            day_types=[types.get((row.block_id, d.date)) for d in days[row.id]],
            clashes=[_clash(c) for c in clashes.get(row.id, [])],
        )
        for row in rows
    ]
    out.sort(key=lambda b: (b.dates[0] if b.dates else date.max, b.project_name.lower(), b.strip_name.lower(), b.party_name.lower()))
    return out


def open_assignments(query):
    """The assignments a Bookings view lists: scheduled and booked, on a strip
    that still exists."""
    return query.join(ProjectBlock, ProjectBlock.id == CrewAssignment.block_id).filter(
        CrewAssignment.status.in_(OCCUPYING_STATUSES), ProjectBlock.is_active.is_(True)
    )


@router.get("/parties/{party_id}/bookings", response_model=PartyBookingsResponse, tags=["parties"])
def party_bookings(
    party_id: uuid.UUID,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    """A crew person's open bookings in date order, with their own "not
    available" periods. Needs `projects.view` and `parties.view` (D111)."""
    party = _party(db, membership, party_id)
    rows = open_assignments(scoped(db.query(CrewAssignment), membership)).filter(CrewAssignment.party_id == party.id).all()
    return PartyBookingsResponse(
        party_id=party.id,
        bookings=booking_responses(db, membership, rows),
        unavailability=_periods(db, membership, party).periods + _entry_periods(db, membership, [party.id]),
    )


@router.get("/catalog/items/{item_id}/bookings", response_model=RoleBookingsResponse, tags=["catalog"])
def role_bookings(
    item_id: uuid.UUID,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    """A crew role's Bookings tab: everyone who holds the role, all their open
    bookings, and their "not available" periods. Needs `catalog.view`,
    `projects.view` and `parties.view`; 404 for anything but a crew role."""
    if not membership.can("catalog.view"):
        _not_found()
    item = _labor_item(db, membership, item_id)
    holders = (
        db.query(Party.id, Party.name)
        .join(PartyCrewRole, PartyCrewRole.party_id == Party.id)
        .filter(
            PartyCrewRole.company_id == membership.company_id,
            PartyCrewRole.item_id == item.id,
            PartyCrewRole.is_active.is_(True),
            Party.company_id == membership.company_id,
            Party.is_crew.is_(True),
            Party.is_active.is_(True),
        )
        .order_by(func.lower(Party.name), Party.id)
        .all()
    )
    ids = [pid for pid, _ in holders]
    rows = (
        open_assignments(scoped(db.query(CrewAssignment), membership)).filter(CrewAssignment.party_id.in_(ids)).all()
        if ids
        else []
    )
    periods = (
        scoped(db.query(CrewUnavailability), membership)
        .filter(CrewUnavailability.party_id.in_(ids), CrewUnavailability.is_active.is_(True))
        .order_by(CrewUnavailability.start_date)
        .all()
        if ids
        else []
    )
    return RoleBookingsResponse(
        item_id=item.id,
        people=[RolePerson(party_id=pid, name=name) for pid, name in holders],
        bookings=booking_responses(db, membership, rows),
        unavailability=[_period(p) for p in periods] + _entry_periods(db, membership, ids),
    )


# ─── Reading ────────────────────────────────────────────────────────────────


@router.get("/projects/{project_id}/crew", response_model=ProjectCrewResponse, tags=["projects"])
def project_crew(
    project_id: uuid.UUID,
    include_cancelled: bool = Query(
        default=False,
        description="UI-2: also list cancelled entries (the strip's \"Not on this strip\" fold, with Restore).",
    ),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    """Per strip: who is scheduled, booked or declined, with counts and
    clashes. Cancelled entries only with `include_cancelled`; they are never
    counted."""
    project = _project(db, membership, project_id)
    blocks = (
        scoped(db.query(ProjectBlock), membership)
        .filter(ProjectBlock.project_id == project.id, ProjectBlock.is_active.is_(True))
        .order_by(ProjectBlock.start_date, ProjectBlock.created_at)
        .all()
    )
    rows = (
        scoped(db.query(CrewAssignment), membership)
        .filter(
            CrewAssignment.project_id == project.id,
            true() if include_cancelled else CrewAssignment.status != ASSIGNMENT_CANCELLED,
        )
        .order_by(CrewAssignment.created_at, CrewAssignment.id)
        .all()
    )
    built = responses(db, membership, rows)
    by_block: dict[uuid.UUID, list[CrewAssignmentResponse]] = {}
    for item in built:
        by_block.setdefault(item.block_id, []).append(item)
    return ProjectCrewResponse(
        project_id=project.id,
        rates_visible=rates_visible(membership),
        strips=[
            ProjectCrewStrip(
                block_id=block.id,
                strip_name=service.strip_name(block),
                type=block.type,
                start_date=block.start_date,
                end_date=block.end_date,
                counts=counts(by_block.get(block.id, [])),
                assignments=by_block.get(block.id, []),
            )
            for block in blocks
        ],
    )


# ─── Writing ────────────────────────────────────────────────────────────────


@router.post(
    "/projects/{project_id}/blocks/{block_id}/crew",
    response_model=CrewAssignmentsCreated,
    status_code=status.HTTP_201_CREATED,
    tags=["projects"],
)
def add_crew(
    project_id: uuid.UUID,
    block_id: uuid.UUID,
    body: CrewAssignmentsCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_change),
):
    """Several people on a strip at once, `scheduled`, each with an optional
    role and days (default: every day of the strip that is not `off`).
    All or none. Clashes are listed, never refused."""
    project = _project(db, membership, project_id)
    block = _block(db, membership, project, block_id)
    people = []
    for entry in body.people:
        people.append(
            service.NewAssignment(
                party=_party(db, membership, entry.party_id),
                role=_labor_item(db, membership, entry.role_item_id),
                days=[service.DayWish(date=d) for d in entry.dates] if entry.dates is not None else None,
            )
        )
    try:
        made = service.create_assignments(
            db,
            project=project,
            block=block,
            people=people,
            actor=audit.actor_from(request, membership=membership),
        )
    except service.AssignmentError as error:
        db.rollback()
        _unprocessable(error)
    db.commit()
    built = responses(db, membership, made)
    return CrewAssignmentsCreated(
        assignments=built, clashes=[clash for item in built for clash in item.clashes]
    )


@router.patch(
    "/projects/{project_id}/crew/{assignment_id}",
    response_model=CrewAssignmentResponse,
    tags=["projects"],
)
def update_crew(
    project_id: uuid.UUID,
    assignment_id: uuid.UUID,
    body: CrewAssignmentUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_change),
):
    """Role, day rate (needs `budgets.view`) and days with call and wrap. A
    new role without a rate copies the person's effective rate in it."""
    project = _project(db, membership, project_id)
    row = _assignment(db, membership, project, assignment_id)
    block = db.get(ProjectBlock, row.block_id)
    changes = body.model_dump(exclude_unset=True)
    if "day_rate" in changes and not rates_visible(membership):
        _not_found()
    role = _labor_item(db, membership, changes.get("role_item_id")) if "role_item_id" in changes else None
    if "days" in changes:
        changes["days"] = [
            service.DayWish(date=d["date"], call_time=d.get("call_time"), wrap_time=d.get("wrap_time"))
            for d in changes["days"] or []
        ]
    try:
        if "day_rate" in changes:
            changes["day_rate"] = crew_roles_service.clean_rate(changes["day_rate"])
        elif "role_item_id" in changes:
            party = db.get(Party, row.party_id)
            changes["day_rate"] = service._rate_for(db, party, role)
        service.update_assignment(
            db,
            row=row,
            block=block,
            changes=changes,
            role=role,
            actor=audit.actor_from(request, membership=membership),
        )
    except (service.AssignmentError, crew_roles_service.CrewRoleError) as error:
        db.rollback()
        _unprocessable(error)
    db.commit()
    return _one(db, membership, row)


@router.post(
    "/projects/{project_id}/crew/{assignment_id}/status",
    response_model=CrewAssignmentResponse,
    tags=["projects"],
)
def set_crew_status(
    project_id: uuid.UUID,
    assignment_id: uuid.UUID,
    body: CrewStatusChange,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_change),
):
    """scheduled → booked (by hand, the note says how) or declined; booked
    → cancelled, or back to scheduled with a note."""
    project = _project(db, membership, project_id)
    row = _assignment(db, membership, project, assignment_id)
    name = db.get(Party, row.party_id).name
    try:
        service.set_status(
            db,
            row=row,
            name=name,
            wanted=body.status,
            note=body.note,
            actor=audit.actor_from(request, membership=membership),
        )
    except service.AssignmentError as error:
        db.rollback()
        _unprocessable(error)
    late = callsheet_approval_service.catch_up_booked(db, [row] if body.status == ASSIGNMENT_BOOKED else [])
    db.commit()
    _mail_call_sheets(late)
    return _one(db, membership, row)


@router.post(
    "/projects/{project_id}/crew/status",
    response_model=CrewBulkStatusResult,
    tags=["projects"],
)
def set_crew_status_bulk(
    project_id: uuid.UUID,
    body: CrewBulkStatusChange,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_change),
):
    """"Mark selected as booked" (or another status) for several people.
    The ones that cannot take the change are listed and left alone."""
    project = _project(db, membership, project_id)
    rows = (
        scoped(db.query(CrewAssignment, Party.name), membership)
        .join(Party, Party.id == CrewAssignment.party_id)
        .filter(
            CrewAssignment.project_id == project.id,
            CrewAssignment.id.in_(set(body.assignment_ids)),
        )
        .all()
    )
    if len(rows) != len(set(body.assignment_ids)):
        _not_found()
    result = service.set_status_bulk(
        db,
        rows=[(row, name) for row, name in rows],
        wanted=body.status,
        note=body.note,
        actor=audit.actor_from(request, membership=membership),
        project=project,
    )
    late = callsheet_approval_service.catch_up_booked(db, result.changed if body.status == ASSIGNMENT_BOOKED else [])
    db.commit()
    _mail_call_sheets(late)
    names = {row.id: name for row, name in rows}
    return CrewBulkStatusResult(
        changed=len(result.changed),
        skipped=[
            CrewBulkSkipped(assignment_id=row.id, party_name=names[row.id], reason=reason)
            for row, reason in result.skipped
        ],
        assignments=responses(db, membership, [row for row, _ in rows]),
    )


@router.post(
    "/projects/{project_id}/crew/{assignment_id}/remove",
    response_model=CrewAssignmentResponse,
    tags=["projects"],
)
def remove_crew(
    project_id: uuid.UUID,
    assignment_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_change),
):
    """Take the person off the strip: `cancelled`, never deleted."""
    project = _project(db, membership, project_id)
    row = _assignment(db, membership, project, assignment_id)
    service.remove_assignment(db, row=row, actor=audit.actor_from(request, membership=membership))
    db.commit()
    return _one(db, membership, row)


# ─── Availability ───────────────────────────────────────────────────────────


@router.get("/crew/role-availability", response_model=RoleAvailabilityResponse, tags=["parties"])
def role_availability(
    from_: date = Query(alias="from"),
    to: date = Query(),
    search: Optional[str] = Query(default=None, max_length=255, description="Only roles whose name contains this."),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    """The roles planner: per role title and day, how many people are booked
    or scheduled as that role out of how many hold it, and how many holders
    are free. Built from the same grid as the people planner, so the two can
    never disagree. Roles nobody holds and nobody is booked as in the range
    are left out. At most 92 days."""
    try:
        service.check_range(from_, to)
    except service.AssignmentError as error:
        _unprocessable(error)
    company_id = membership.company_id
    people = scoped(db.query(Party.id), membership).filter(Party.is_crew.is_(True), Party.is_active.is_(True)).all()
    ids = [pid for (pid,) in people]
    cells = service.grid(db, company_id, ids, from_, to)
    dates = service._dates(from_, to)

    holders: dict[uuid.UUID, set[uuid.UUID]] = {}
    if ids:
        for item_id, party_id in db.query(PartyCrewRole.item_id, PartyCrewRole.party_id).filter(
            PartyCrewRole.company_id == company_id,
            PartyCrewRole.is_active.is_(True),
            PartyCrewRole.party_id.in_(ids),
        ):
            holders.setdefault(item_id, set()).add(party_id)

    # Who is booked or scheduled as which role on which day, and on what kind of day.
    booked: dict[tuple, set] = {}
    scheduled: dict[tuple, set] = {}
    kinds: dict[tuple, dict[str, int]] = {}
    for party_id, by_day in cells.items():
        for day, entries in by_day.items():
            for e in entries:
                if e.kind != "assignment":
                    continue
                key = (e.role_item_id, day)
                (booked if e.status == ASSIGNMENT_BOOKED else scheduled).setdefault(key, set()).add(party_id)
                if e.day_type:
                    kinds.setdefault(key, {})
                    kinds[key][e.day_type] = kinds[key].get(e.day_type, 0) + 1

    items = (
        db.query(Item.id, item_names.display_name_sql(Item.name_en, Item.name_de))
        .filter(Item.company_id == company_id, Item.kind == "labor", Item.is_active.is_(True))
        .order_by(func.lower(item_names.display_name_sql(Item.name_en, Item.name_de)), Item.id)
        .all()
    )
    needle = search.strip().lower() if search and search.strip() else None

    def row_for(item_id: Optional[uuid.UUID], name: str) -> RoleAvailabilityRow:
        who = holders.get(item_id, set()) if item_id else set()
        days = []
        for day in dates:
            key = (item_id, day)
            counts = kinds.get(key)
            days.append(
                RoleAvailabilityDay(
                    date=day,
                    booked=len(booked.get(key, ())),
                    scheduled=len(scheduled.get(key, ())),
                    available=sum(1 for pid in who if not cells[pid].get(day)),
                    # The most common type; a tie goes to the type that sorts first.
                    day_type=min(counts, key=lambda k: (-counts[k], k)) if counts else None,
                )
            )
        free_all = sum(1 for pid in who if not any(cells[pid].get(day) for day in dates))
        return RoleAvailabilityRow(item_id=item_id, name=name, capacity=len(who), free_throughout=free_all, days=days)

    out = []
    for item_id, name in items:
        if needle and needle not in name.lower():
            continue
        row = row_for(item_id, name)
        if row.capacity == 0 and not any(d.booked or d.scheduled for d in row.days):
            continue
        out.append(row)
    if not needle:
        none_row = row_for(None, "")
        if any(d.booked or d.scheduled for d in none_row.days):
            out.append(none_row)
    return RoleAvailabilityResponse(range_start=from_, range_end=to, days_in_range=len(dates), roles=out)


@router.get("/crew/availability", response_model=AvailabilityResponse, tags=["parties"])
def availability(
    from_: date = Query(alias="from"),
    to: date = Query(),
    role_item_id: Optional[uuid.UUID] = Query(default=None, description="Only holders of this labor item."),
    max_rate: Optional[Decimal] = Query(default=None, ge=0, description="Effective day rate at most. Needs budgets.view."),
    project_id: Optional[uuid.UUID] = Query(default=None, description="Only people on this project."),
    search: Optional[str] = Query(default=None, max_length=255),
    party_id: Optional[uuid.UUID] = Query(default=None, description="CAT-1: one person (a role's People tab links here)."),
    available_only: bool = Query(default=False, description="Only people free on every day of the range."),
    sort: str = Query(
        default="name",
        pattern="^(name|free_first|rate|booked_first)$",
        description=(
            "UI-2, the picker: `free_first` (most free days first), `name` (A–Z), `rate` "
            "(lowest effective day rate first; needs budgets.view), `booked_first` (fewest "
            "free days first). Ties by name."
        ),
    ),
    limit: Optional[int] = Query(default=None, ge=1, le=500, description="UI-2: at most this many people; `total` says how many matched."),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    """For each crew person, per day: free, scheduled, booked or unavailable,
    with what it is. At most 92 days. `search` matches the name, a role and
    a tag."""
    if (max_rate is not None or sort == "rate") and not rates_visible(membership):
        _not_found()
    try:
        service.check_range(from_, to)
    except service.AssignmentError as error:
        _unprocessable(error)
    company_id = membership.company_id
    query = scoped(db.query(Party), membership).filter(Party.is_crew.is_(True), Party.is_active.is_(True))
    if role_item_id is not None:
        query = query.filter(crew_roles_service.has_role(company_id, Party.id, role_item_id))
    if max_rate is not None:
        query = query.filter(
            crew_roles_service.in_rate_range(company_id, Party.id, item_id=role_item_id, low=None, high=max_rate)
        )
    if project_id is not None:
        on_project = (
            db.query(CrewAssignment.party_id)
            .filter(
                CrewAssignment.company_id == company_id,
                CrewAssignment.project_id == project_id,
                CrewAssignment.status != ASSIGNMENT_CANCELLED,
            )
        )
        query = query.filter(Party.id.in_(on_project))
    if search and search.strip():
        needle = f"%{search.strip().lower()}%"
        # UI-2: typing "gaffer" finds the gaffers — by their crew role (either
        # of the item's names) or a free-text tag — not only by name.
        with_role = (
            db.query(PartyCrewRole.party_id)
            .join(Item, Item.id == PartyCrewRole.item_id)
            .filter(
                PartyCrewRole.company_id == company_id,
                PartyCrewRole.is_active.is_(True),
                or_(func.lower(Item.name_en).like(needle), func.lower(Item.name_de).like(needle)),
            )
        )
        query = query.filter(
            or_(
                Party.name.ilike(needle),
                Party.first_name.ilike(needle),
                Party.last_name.ilike(needle),
                func.lower(func.array_to_string(Party.tags, "|")).like(needle),
                Party.id.in_(with_role),
            )
        )
    if party_id is not None:
        query = query.filter(Party.id == party_id)
    people = query.order_by(*party_service.sort_key_columns()).limit(500).all()
    ids = [p.id for p in people]
    cells = service.grid(db, company_id, ids, from_, to)
    roles = crew_roles_service.roles_of(db, company_id, ids)
    visible = rates_visible(membership)
    dates = service._dates(from_, to)
    # UI-3 part 6: the role each booking is for, named once per item.
    role_ids = {e.role_item_id for by_day in cells.values() for entries in by_day.values() for e in entries if e.role_item_id}
    role_names = (
        dict(
            db.query(Item.id, item_names.display_name_sql(Item.name_en, Item.name_de))
            .filter(Item.company_id == company_id, Item.id.in_(role_ids))
            .all()
        )
        if role_ids
        else {}
    )
    out = []
    for person in people:
        days = []
        for day in dates:
            entries = cells[person.id].get(day, [])
            days.append(
                AvailabilityDay(
                    date=day,
                    state=service.day_state(entries),
                    clash=len(entries) > 1,
                    entries=[
                        AvailabilityEntry(
                            kind=e.kind,
                            status=e.status,
                            assignment_id=e.assignment_id,
                            project_id=e.project_id,
                            project_name=e.project_name,
                            block_id=e.block_id,
                            strip_name=e.strip_name,
                            unavailability_id=e.unavailability_id,
                            reason=e.reason,
                            day_type=e.day_type,
                            role_name=role_names.get(e.role_item_id) if e.role_item_id else None,
                        )
                        for e in entries
                    ],
                )
            )
        free = sum(1 for d in days if d.state == "free")
        if available_only and free != len(days):
            continue
        views = roles[person.id]
        considered = [v for v in views if role_item_id is None or v.row.item_id == role_item_id]
        rates = [v.rate.effective for v in considered if v.rate.effective is not None]
        out.append(
            AvailabilityPerson(
                party_id=person.id,
                name=person.name,
                roles=[v.name for v in views],
                rate=min(rates) if visible and rates else None,
                days=days,
                free_days=free,
                is_team_member=person.user_id is not None,
            )
        )
    # The names are already in the order `sort_key_columns` gives (A–Z);
    # Python's sort is stable, so every other order keeps it as the tie-break.
    total_days = len(dates)
    if sort == "free_first":
        out.sort(key=lambda p: -p.free_days)
    elif sort == "booked_first":
        out.sort(key=lambda p: p.free_days)
    elif sort == "rate":
        out.sort(key=lambda p: (p.rate is None, p.rate if p.rate is not None else 0))
    total = len(out)
    if limit is not None:
        out = out[:limit]
    return AvailabilityResponse(
        range_start=from_, range_end=to, rates_visible=visible, people=out, total=total, days_in_range=total_days
    )


# ─── Unavailability ─────────────────────────────────────────────────────────


def _period(row: CrewUnavailability) -> UnavailabilityResponse:
    return UnavailabilityResponse(
        id=row.id,
        party_id=row.party_id,
        start_date=row.start_date,
        end_date=row.end_date,
        reason=row.reason,
        note=row.note,
        created_at=row.created_at,
    )


def _entry_periods(db: Session, membership: Membership, party_ids: list[uuid.UUID]) -> list[UnavailabilityResponse]:
    """PL4: the company entries these people are on, shown with their days
    away. Changed in the Planner, not here."""
    if not party_ids:
        return []
    rows = (
        db.query(CompanyEntryPerson.party_id, CompanyEntry)
        .join(CompanyEntry, CompanyEntry.id == CompanyEntryPerson.entry_id)
        .filter(
            CompanyEntryPerson.company_id == membership.company_id,
            CompanyEntry.company_id == membership.company_id,
            CompanyEntryPerson.party_id.in_(party_ids),
            CompanyEntry.is_active.is_(True),
        )
        .order_by(CompanyEntry.start_date)
        .all()
    )
    return [
        UnavailabilityResponse(
            id=entry.id, party_id=party_id, start_date=entry.start_date, end_date=entry.end_date,
            reason=entry.title, note=None, created_at=entry.created_at,
        )
        for party_id, entry in rows
    ]


def _periods(db: Session, membership: Membership, party: Party) -> UnavailabilityList:
    rows = (
        scoped(db.query(CrewUnavailability), membership)
        .filter(CrewUnavailability.party_id == party.id, CrewUnavailability.is_active.is_(True))
        .order_by(CrewUnavailability.start_date)
        .all()
    )
    return UnavailabilityList(party_id=party.id, periods=[_period(r) for r in rows])


def _period_or_404(db: Session, membership: Membership, party: Party, period_id: uuid.UUID) -> CrewUnavailability:
    row = (
        scoped(db.query(CrewUnavailability), membership)
        .filter(
            CrewUnavailability.id == period_id,
            CrewUnavailability.party_id == party.id,
            CrewUnavailability.is_active.is_(True),
        )
        .first()
    )
    if row is None:
        _not_found()
    return row


@router.get("/parties/{party_id}/unavailability", response_model=UnavailabilityList, tags=["parties"])
def list_unavailability(
    party_id: uuid.UUID,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("parties.view")),
):
    """The person's own "not available" periods."""
    return _periods(db, membership, _party(db, membership, party_id))


@router.post(
    "/parties/{party_id}/unavailability",
    response_model=UnavailabilityList,
    status_code=status.HTTP_201_CREATED,
    tags=["parties"],
)
def add_unavailability(
    party_id: uuid.UUID,
    body: UnavailabilityCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("parties.edit")),
):
    """A vacation, another job elsewhere. Warns on the calendar, never blocks."""
    party = _party(db, membership, party_id)
    try:
        service.add_unavailability(
            db,
            party=party,
            start=body.start_date,
            end=body.end_date,
            reason=body.reason,
            note=body.note,
            actor=audit.actor_from(request, membership=membership),
        )
    except service.AssignmentError as error:
        db.rollback()
        _unprocessable(error)
    db.commit()
    return _periods(db, membership, party)


@router.patch(
    "/parties/{party_id}/unavailability/{unavailability_id}",
    response_model=UnavailabilityList,
    tags=["parties"],
)
def update_unavailability(
    party_id: uuid.UUID,
    unavailability_id: uuid.UUID,
    body: UnavailabilityUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("parties.edit")),
):
    party = _party(db, membership, party_id)
    row = _period_or_404(db, membership, party, unavailability_id)
    try:
        service.update_unavailability(
            db, row=row, changes=body.model_dump(exclude_unset=True),
            actor=audit.actor_from(request, membership=membership),
        )
    except service.AssignmentError as error:
        db.rollback()
        _unprocessable(error)
    db.commit()
    return _periods(db, membership, party)


@router.post(
    "/parties/{party_id}/unavailability/{unavailability_id}/remove",
    response_model=UnavailabilityList,
    tags=["parties"],
)
def remove_unavailability(
    party_id: uuid.UUID,
    unavailability_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("parties.edit")),
):
    """Retire the period; the row is kept."""
    party = _party(db, membership, party_id)
    row = _period_or_404(db, membership, party, unavailability_id)
    service.remove_unavailability(db, row=row, actor=audit.actor_from(request, membership=membership))
    db.commit()
    return _periods(db, membership, party)
