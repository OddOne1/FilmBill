"""Projects and their production days.

Every handler takes its context from `require("projects.view")` or
`require("projects.edit")`, so there is no path to the company context that
skips the check, and another company's row is a 404 (rule 6) — including
another company's PARTY offered as a client, which is checked here rather
than left to the foreign key.

**No DELETE route, anywhere.** A project is retired by setting its status to
`archived`, a day by `POST .../remove`, which sets `is_active = False` and
writes a `project_day.removed` event. A project that never issued a finalized
document can also be deleted with `POST .../discard` (after `GET
.../delete-check` told the screen what goes with it); a verb on a POST, like
the others, and audited as `project.deleted`. `test_openapi_surface.py` asserts the
absence on the OpenAPI document rather than on a handler's behaviour — the
same shape parties' and the catalog's use, and the only version of this check
that a new route cannot quietly escape.

**The number is allocated inside the create transaction** (rule 5), in
`project_service.create_project`. The handler's only job around it is to
commit once, at the end, so that a refused day range or a rejected client
leaves nothing behind.
"""

import uuid
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..billing.documents.callsheet import times
from ..database import get_db
from ..middleware.company import Membership, require
from ..models.party import Party
from ..models.project import Budget, Project, ProjectBlock, ProjectDay, ProjectStop
from ..schemas.project import (
    ProjectCreate,
    ProjectDeleteCheck,
    ProjectDeleted,
    ProjectDayList,
    ProjectDayRangeRequest,
    ProjectDayRangeResponse,
    ProjectDayResponse,
    ProjectDayUpdate,
    ProjectDayWrite,
    ProjectPage,
    ProjectResponse,
    ProjectStatusRequest,
    ProjectUpdate,
)
from ..services import audit, location_service, project_service
from ..services.permissions import scoped

router = APIRouter(tags=["projects"])


# ─── Lookups and refusals ───────────────────────────────────────────────────


def _project_or_404(
    db: Session, membership: Membership, project_id: uuid.UUID
) -> Project:
    row = (
        scoped(db.query(Project), membership)
        .filter(Project.id == project_id)
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Project not found"
        )
    return row


def _day_or_404(
    db: Session, membership: Membership, project: Project, day_id: uuid.UUID
) -> ProjectDay:
    row = (
        scoped(db.query(ProjectDay), membership)
        .filter(ProjectDay.id == day_id, ProjectDay.project_id == project.id)
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Production day not found"
        )
    return row


def _refuse(error: Exception, code: int = status.HTTP_409_CONFLICT):
    raise HTTPException(status_code=code, detail=str(error)) from None


def _check_client(
    db: Session, membership: Membership, client_party_id: Optional[uuid.UUID]
) -> None:
    """A client must be a party of THIS company, or there is no such client.

    404 and not 422: a 422 naming the field would confirm that the id exists
    somewhere, and "the id you sent belongs to another company" is exactly
    the sentence rule 6 exists to stop us writing. The foreign key would
    reject it too, but as a 500 with a constraint name in it.
    """
    if client_party_id is None:
        return
    found = (
        scoped(db.query(Party), membership)
        .filter(Party.id == client_party_id)
        .first()
    )
    if found is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Client not found"
        )


# ─── Response building ──────────────────────────────────────────────────────


def _day_counts(db: Session, project_ids: list[uuid.UUID]) -> dict:
    """`{project_id: {type: count}}` over active days, in one query.

    Distinct dates per type — the same rule the budget's `days:<type>`
    globals use (`project_service.day_counts_by_type`). One query for the
    whole page rather than one per row.
    """
    return project_service.day_counts_by_type(db, project_ids)


def _budget_counts(db: Session, project_ids: list[uuid.UUID]) -> dict:
    if not project_ids:
        return {}
    rows = (
        db.query(Budget.project_id, func.count())
        .filter(Budget.project_id.in_(project_ids), Budget.is_active.is_(True))
        .group_by(Budget.project_id)
        .all()
    )
    return {project_id: int(total) for project_id, total in rows}


def _stop_counts(db: Session, project_ids: list[uuid.UUID]) -> dict:
    if not project_ids:
        return {}
    rows = (
        db.query(ProjectStop.project_id, func.count())
        .filter(ProjectStop.project_id.in_(project_ids), ProjectStop.is_active.is_(True))
        .group_by(ProjectStop.project_id)
        .all()
    )
    return {project_id: int(total) for project_id, total in rows}


def _client_names(db: Session, projects: list[Project]) -> dict:
    ids = [p.client_party_id for p in projects if p.client_party_id is not None]
    if not ids:
        return {}
    return {
        row.id: row.name
        for row in db.query(Party).filter(Party.id.in_(ids)).all()
    }


def _project_response(
    project: Project,
    *,
    client_name: Optional[str] = None,
    day_counts: Optional[dict] = None,
    budget_count: int = 0,
    stop_count: int = 0,
) -> ProjectResponse:
    return ProjectResponse(
        id=project.id,
        project_number=project.project_number,
        name=project.name,
        client_party_id=project.client_party_id,
        client_name=client_name,
        description=project.description,
        status=project.status,
        start_date=project.start_date,
        end_date=project.end_date,
        notes=project.notes,
        stop_label=project.stop_label,
        stop_label_plural=project.stop_label_plural,
        language=project.language,
        base_hours=project.base_hours,
        overtime_all_in=project.overtime_all_in,
        charge_night=project.charge_night,
        charge_weekend=project.charge_weekend,
        time_tracking=project.time_tracking,
        default_break_minutes=project.default_break_minutes,
        overtime_factor=project.overtime_factor,
        stop_count=stop_count,
        day_counts=day_counts or {},
        budget_count=budget_count,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


def _one(db: Session, project: Project) -> ProjectResponse:
    names = _client_names(db, [project])
    return _project_response(
        project,
        client_name=names.get(project.client_party_id),
        day_counts=_day_counts(db, [project.id]).get(project.id, {}),
        budget_count=_budget_counts(db, [project.id]).get(project.id, 0),
        stop_count=_stop_counts(db, [project.id]).get(project.id, 0),
    )


# ─── The list ───────────────────────────────────────────────────────────────


@router.get("/projects", response_model=ProjectPage)
def list_projects(
    search: Optional[str] = Query(default=None, max_length=255),
    status_filter: Optional[str] = Query(
        default=None,
        alias="status",
        description="planning | active | wrapped | archived",
    ),
    client_party_id: Optional[uuid.UUID] = Query(default=None),
    include_archived: bool = Query(
        default=False,
        description=(
            "Archived projects are left out unless asked for. They are never "
            "deleted, so the list would otherwise fill up with them."
        ),
    ),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.view")),
):
    """Search by name or project number; filter by status and by client."""
    query = scoped(db.query(Project), membership)
    if status_filter:
        query = query.filter(Project.status == status_filter)
    elif not include_archived:
        query = query.filter(Project.status != "archived")
    if client_party_id is not None:
        query = query.filter(Project.client_party_id == client_party_id)
    if search and search.strip():
        needle = f"%{search.strip().lower()}%"
        query = query.filter(
            func.lower(Project.name).like(needle)
            | func.lower(Project.project_number).like(needle)
        )

    total = query.count()
    rows = (
        query.order_by(Project.start_date.desc(), Project.project_number.desc())
        .limit(limit)
        .offset(offset)
        .all()
    )
    ids = [row.id for row in rows]
    names = _client_names(db, rows)
    days = _day_counts(db, ids)
    budgets = _budget_counts(db, ids)
    stops = _stop_counts(db, ids)
    return ProjectPage(
        projects=[
            _project_response(
                row,
                client_name=names.get(row.client_party_id),
                day_counts=days.get(row.id, {}),
                budget_count=budgets.get(row.id, 0),
                stop_count=stops.get(row.id, 0),
            )
            for row in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/projects", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED
)
def create_project(
    body: ProjectCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    """Add a project. The number is allocated in this transaction (rule 5)."""
    _check_client(db, membership, body.client_party_id)
    try:
        project = project_service.create_project(
            db,
            membership,
            name=body.name,
            start_date=body.start_date,
            end_date=body.end_date,
            client_party_id=body.client_party_id,
            description=body.description,
            status=body.status,
            notes=body.notes,
            language=body.language,
            actor=audit.actor_from(request, membership=membership),
        )
    except project_service.ProjectError as error:
        _refuse(error)

    audit.record(
        db,
        audit.actor_from(request, membership=membership),
        project,
        project_service.PROJECT_CREATED,
        None,
        audit.snapshot(project, project_service.PROJECT_AUDITED),
        fields=project_service.PROJECT_AUDITED,
    )
    db.commit()
    db.refresh(project)
    return _one(db, project)


@router.get("/projects/{project_id}", response_model=ProjectResponse)
def read_project(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require(project_service.OPEN_PERMISSION)),
):
    return _one(db, _project_or_404(db, membership, project_id))


@router.patch("/projects/{project_id}", response_model=ProjectResponse)
def update_project(
    project_id: uuid.UUID,
    body: ProjectUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    project = _project_or_404(db, membership, project_id)
    changes = body.model_dump(exclude_unset=True)
    if "client_party_id" in changes:
        _check_client(db, membership, changes["client_party_id"])

    for required in ("base_hours", "overtime_all_in", "charge_night", "charge_weekend", "default_break_minutes", "overtime_factor", "time_tracking"):
        # These columns cannot be empty; a null from the screen means "leave as it is".
        if required in changes and changes[required] is None:
            del changes[required]

    for label_field in ("stop_label", "stop_label_plural"):
        # An emptied field goes back to the app's default word.
        if label_field in changes and changes[label_field] is not None:
            changes[label_field] = changes[label_field].strip() or None

    # Going all-in switches the night and weekend surcharges off with the overtime, and leaving
    # all-in switches them back on; either can still be set on its own (Mathias, 2027-01-01).
    all_in = changes.get("overtime_all_in")
    if all_in is not None and all_in != project.overtime_all_in:
        changes.setdefault("charge_night", not all_in)
        changes.setdefault("charge_weekend", not all_in)

    before = audit.snapshot(project, project_service.PROJECT_AUDITED)
    for field_name, value in changes.items():
        setattr(project, field_name, value)

    start = project.start_date
    end = project.end_date
    if end is not None and start is not None and end < start:
        _refuse(
            project_service.ProjectError(
                f"the end date ({end}) would be before the start date "
                f"({start}). Move the start first, or leave the end empty."
            )
        )

    db.flush()
    audit.record(
        db,
        audit.actor_from(request, membership=membership),
        project,
        project_service.PROJECT_UPDATED,
        before,
        audit.snapshot(project, project_service.PROJECT_AUDITED),
        fields=project_service.PROJECT_AUDITED,
    )
    db.commit()
    db.refresh(project)
    return _one(db, project)


@router.post("/projects/{project_id}/status", response_model=ProjectResponse)
def change_status(
    project_id: uuid.UUID,
    body: ProjectStatusRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    """Move a project between planning, active, wrapped and archived.

    Its own endpoint and its own audit action, so that "when did this go
    active" and "when was it archived" are answerable from the log without
    diffing every `project.updated` event.
    """
    project = _project_or_404(db, membership, project_id)
    try:
        project_service.check_status(body.status)
    except project_service.ProjectError as error:
        _refuse(error, status.HTTP_422_UNPROCESSABLE_ENTITY)

    before = audit.snapshot(project, project_service.PROJECT_AUDITED)
    project.status = body.status
    db.flush()
    audit.record(
        db,
        audit.actor_from(request, membership=membership),
        project,
        project_service.PROJECT_STATUS_CHANGED,
        before,
        audit.snapshot(project, project_service.PROJECT_AUDITED),
        reason=body.reason,
        fields=project_service.PROJECT_AUDITED,
    )
    db.commit()
    db.refresh(project)
    return _one(db, project)


@router.get("/projects/{project_id}/delete-check", response_model=ProjectDeleteCheck)
def delete_check(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    """Whether this project can be deleted and what would go with it: the
    Delete dialog's text. Reads only."""
    project = _project_or_404(db, membership, project_id)
    check = project_service.delete_check(db, project)
    return ProjectDeleteCheck(can_delete=not check.blockers, blockers=check.blockers, removes=check.removes)


@router.post("/projects/{project_id}/discard", response_model=ProjectDeleted)
def discard_project(
    project_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    """Delete a project and its working material, while nothing in it has to
    be kept (no finalized document, no released call sheet, no booked cost).
    Otherwise a 409 that says what stands in the way; the answer is to archive
    it. Its project number is not given out again."""
    project = _project_or_404(db, membership, project_id)
    gone = ProjectDeleted(id=project.id, name=project.name)
    try:
        check = project_service.delete_project(db, project, actor=audit.actor_from(request, membership=membership))
    except project_service.ProjectError as error:
        db.rollback()
        _refuse(error, status.HTTP_409_CONFLICT)
    db.commit()
    _delete_stored_files(check.file_keys)
    return gone


def _delete_stored_files(keys: list[str]) -> None:
    """Best effort, after the commit: a file that cannot be deleted now is an
    orphan in the bucket, never a reason to bring a deleted project back."""
    from ..services import s3_service

    for key in keys:
        try:
            s3_service.delete_object(key)
        except Exception:  # pragma: no cover - the store being down
            pass


# ─── Days ───────────────────────────────────────────────────────────────────


@router.get("/projects/{project_id}/days", response_model=ProjectDayList)
def list_days(
    project_id: uuid.UUID,
    include_removed: bool = Query(
        default=False,
        description=(
            "Removed days are kept and audited, but a schedule shows the "
            "plan as it stands."
        ),
    ),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.view")),
):
    project = _project_or_404(db, membership, project_id)
    query = scoped(db.query(ProjectDay), membership).filter(
        ProjectDay.project_id == project.id
    )
    if not include_removed:
        query = query.filter(ProjectDay.is_active.is_(True))
    rows = query.order_by(ProjectDay.date, ProjectDay.type).all()
    return ProjectDayList(
        days=[ProjectDayResponse.model_validate(row) for row in rows],
        counts=_day_counts(db, [project.id]).get(project.id, {}),
    )


def _day_conflict(
    db: Session,
    membership: Membership,
    project: Project,
    *,
    day: date,
    day_type: str,
    exclude_id: Optional[uuid.UUID] = None,
) -> None:
    """One active day per (date, type) OUTSIDE any strip, checked before
    the index does it.

    `uq_project_days_loose` is the authority; this is so the answer is a 409
    with a sentence instead of an `IntegrityError` with a constraint name in
    it. A strip's day on the same date is not a conflict (B2a): two strips
    may cover one date, and the count is of distinct dates.
    """
    query = scoped(db.query(ProjectDay), membership).filter(
        ProjectDay.project_id == project.id,
        ProjectDay.date == day,
        ProjectDay.type == day_type,
        ProjectDay.is_active.is_(True),
        ProjectDay.block_id.is_(None),
    )
    if exclude_id is not None:
        query = query.filter(ProjectDay.id != exclude_id)
    if query.first() is not None:
        _refuse(
            project_service.ProjectError(
                f"{project.name} already has a {day_type} day on "
                f"{day.isoformat()}. Edit that one instead of adding a "
                f"second."
            )
        )


@router.post(
    "/projects/{project_id}/days",
    response_model=ProjectDayResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_day(
    project_id: uuid.UUID,
    body: ProjectDayWrite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    project = _project_or_404(db, membership, project_id)
    _day_conflict(db, membership, project, day=body.date, day_type=body.type)

    row = ProjectDay(
        company_id=membership.company_id,
        project_id=project.id,
        **body.model_dump(),
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        audit.actor_from(request, membership=membership),
        row,
        project_service.DAY_CREATED,
        None,
        audit.snapshot(row, project_service.PROJECT_DAY_AUDITED),
        fields=project_service.PROJECT_DAY_AUDITED,
    )
    db.commit()
    db.refresh(row)
    return ProjectDayResponse.model_validate(row)


@router.post(
    "/projects/{project_id}/days/range",
    response_model=ProjectDayRangeResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_day_range(
    project_id: uuid.UUID,
    body: ProjectDayRangeRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    """"The 5th to the 12th, shoot days, no weekends" — one transaction.

    Days that already exist are reported rather than refused: adding a block
    over three days that are already in the plan is a normal act, and
    refusing the whole range because of them would make somebody enter the
    gaps by hand.

    **One audit event with counts**, not one per day. Fifteen rows in the log
    for one action is how a log stops being read.
    """
    project = _project_or_404(db, membership, project_id)
    try:
        created, existing, skipped = project_service.create_day_range(
            db,
            membership,
            project,
            start=body.from_,
            end=body.to,
            day_type=body.type,
            skip_weekends=body.skip_weekends,
        )
    except project_service.ProjectError as error:
        _refuse(error, status.HTTP_422_UNPROCESSABLE_ENTITY)

    parts = [f"{len(created)} {body.type} day(s) added"]
    if existing:
        parts.append(f"{len(existing)} already there")
    if skipped:
        parts.append(f"{len(skipped)} weekend day(s) skipped")
    detail = ", ".join(parts) + "."

    audit.record(
        db,
        audit.actor_from(request, membership=membership),
        project,
        project_service.DAY_CREATED,
        None,
        {
            "from": body.from_.isoformat(),
            "to": body.to.isoformat(),
            "type": body.type,
            "skip_weekends": body.skip_weekends,
            "created": len(created),
            "already_present": len(existing),
            "weekend_days_skipped": len(skipped),
        },
        reason=detail,
    )
    db.commit()
    return ProjectDayRangeResponse(
        created=[ProjectDayResponse.model_validate(row) for row in created],
        existing=existing,
        skipped=skipped,
        detail=detail,
    )


@router.patch(
    "/projects/{project_id}/days/{day_id}", response_model=ProjectDayResponse
)
def update_day(
    project_id: uuid.UUID,
    day_id: uuid.UUID,
    body: ProjectDayUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    project = _project_or_404(db, membership, project_id)
    row = _day_or_404(db, membership, project, day_id)
    changes = body.model_dump(exclude_unset=True)

    moved_date = changes.get("date", row.date)
    moved_type = changes.get("type", row.type)
    if row.block_id is not None:
        # A strip's day moves with its strip (`.../blocks/{id}/move`); moved
        # on its own it could leave the strip's range or land on a date the
        # strip already has. Its type is an override and can change here.
        if moved_date != row.date:
            _refuse(
                project_service.ProjectError(
                    f"This day belongs to a strip, so its date cannot be "
                    f"changed on its own. Move or resize the strip in the "
                    f"calendar instead."
                )
            )
    elif moved_date != row.date or moved_type != row.type:
        _day_conflict(
            db,
            membership,
            project,
            day=moved_date,
            day_type=moved_type,
            exclude_id=row.id,
        )

    if changes.get("location_id") is not None:
        # L1. A day's own location: `locations.view`, a shooting location, active
        # (or the one it already has). Not visible: 404.
        if not membership.can("locations.view"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found")
        try:
            place = location_service.place_for_day(db, membership, changes["location_id"], current=row.location_id)
            location_service.ensure_in_project(
                db, project, place, actor=audit.actor_from(request, membership=membership)
            )
        except LookupError:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found") from None
        except location_service.LocationError as error:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None

    if row.block_id is not None:
        # E-fixes: the strip's default time saved on the day is not the day's
        # own — stored, a later change to the strip would stop reaching it.
        block = db.get(ProjectBlock, row.block_id)
        if "call_time" in changes:
            changes["call_time"] = times.own_or_none(changes["call_time"], block.default_call_time if block else None)
        if "wrap_time" in changes:
            changes["wrap_time"] = times.own_or_none(changes["wrap_time"], block.default_wrap_time if block else None)

    before = audit.snapshot(row, project_service.PROJECT_DAY_AUDITED)
    for field_name, value in changes.items():
        setattr(row, field_name, value)
    db.flush()
    audit.record(
        db,
        audit.actor_from(request, membership=membership),
        row,
        project_service.DAY_UPDATED,
        before,
        audit.snapshot(row, project_service.PROJECT_DAY_AUDITED),
        fields=project_service.PROJECT_DAY_AUDITED,
    )
    db.commit()
    db.refresh(row)
    return ProjectDayResponse.model_validate(row)


@router.post(
    "/projects/{project_id}/days/{day_id}/remove", response_model=ProjectDayResponse
)
def remove_day(
    project_id: uuid.UUID,
    day_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    """Take a day out of the plan. The row stays; `is_active` goes false.

    Not a DELETE, and not only for the reason the other tables have one:
    anything that counts days — the budget's `days:<type>` globals above all
    — needs the row to stop counting without the record of who took it out
    disappearing with it.
    """
    project = _project_or_404(db, membership, project_id)
    row = _day_or_404(db, membership, project, day_id)
    if not row.is_active:
        return ProjectDayResponse.model_validate(row)

    before = audit.snapshot(row, project_service.PROJECT_DAY_AUDITED)
    row.is_active = False
    db.flush()
    audit.record(
        db,
        audit.actor_from(request, membership=membership),
        row,
        project_service.DAY_REMOVED,
        before,
        audit.snapshot(row, project_service.PROJECT_DAY_AUDITED),
        fields=project_service.PROJECT_DAY_AUDITED,
    )
    db.commit()
    db.refresh(row)
    return ProjectDayResponse.model_validate(row)
