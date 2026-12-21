"""The stops of a project (multi-stop projects, SCOPE §16).

A stop is a thin grouping inside one project; see `models/project.py::ProjectStop`.
This router lists, adds, changes, retires and restores stops, and **moves**
strips, budgets and documents between stops (or back to the project level).

**No DELETE route.** A stop is retired (`POST .../retire`), which is refused
while an open document is listed under it, and can be restored.

**A move is two requests.** `POST .../stops/move` without `confirm: true`
changes nothing and returns exactly what would move, including what travels
with the rows asked for; the same request with `confirm: true` moves it. The
screen's confirmation window is built on the first and sends the second.

**Who may do what.** Reading stops needs `projects.view`; adding, changing,
retiring and moving need `projects.edit`, and a move also needs the edit
permission of what it moves (`budgets.edit`, `quotes.edit`, `invoices.edit`),
so nobody can re-list a document they could not edit.
"""

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import Membership, require
from ..models.document import Document
from ..models.party import Party
from ..models.project import Budget, Project, ProjectBlock, ProjectStop
from ..schemas.project_numbers import ProjectNumbers
from ..schemas.project_stop import (
    ProjectFigures,
    StopDuplicate,
    StopDuplicateResponse,
    StopMoveItem,
    StopMoveRequest,
    StopMoveResponse,
    StopCounts,
    StopCreate,
    StopList,
    StopResponse,
    StopUpdate,
)
from ..services import audit, project_numbers_service as numbers, project_stop_figures as figures, project_stop_service as stops
from ..services.permissions import scoped
from .projects import _project_or_404

router = APIRouter(tags=["projects"])


def _stop_or_404(db: Session, membership: Membership, project: Project, stop_id: uuid.UUID) -> ProjectStop:
    row = stops.get_stop(db, membership, project, stop_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stop not found")
    return row


def _refuse(error: Exception, code: int = status.HTTP_409_CONFLICT):
    raise HTTPException(status_code=code, detail=str(error)) from None


def _check_client(db: Session, membership: Membership, party_id: Optional[uuid.UUID]) -> None:
    """Another company's party is "not found", never "not allowed" (rule 6)."""
    if party_id is None:
        return
    if scoped(db.query(Party), membership).filter(Party.id == party_id).first() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")


def _responses(db: Session, membership: Membership, rows: list[ProjectStop]) -> list[StopResponse]:
    ids = [r.id for r in rows]
    dates = stops.stop_dates(db, ids)
    counts = stops.stop_counts(db, ids)
    party_ids = [r.client_party_id for r in rows if r.client_party_id is not None]
    names = {}
    if party_ids:
        names = {p.id: p.name for p in scoped(db.query(Party), membership).filter(Party.id.in_(party_ids)).all()}
    out = []
    for row in rows:
        first, last = dates.get(row.id, (None, None))
        out.append(
            StopResponse(
                id=row.id,
                project_id=row.project_id,
                name=row.name,
                position=row.position,
                status=row.status,
                client_party_id=row.client_party_id,
                client_name=names.get(row.client_party_id),
                notes=row.notes,
                is_active=row.is_active,
                start_date=first,
                end_date=last,
                counts=StopCounts(**counts[row.id]),
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
        )
    return out


def _project_level(db: Session, membership: Membership, project: Project) -> StopCounts:
    strips = (
        scoped(db.query(ProjectBlock), membership)
        .filter(ProjectBlock.project_id == project.id, ProjectBlock.stop_id.is_(None), ProjectBlock.is_active.is_(True))
        .count()
    )
    budgets = (
        scoped(db.query(Budget), membership)
        .filter(Budget.project_id == project.id, Budget.stop_id.is_(None), Budget.is_active.is_(True))
        .count()
    )
    docs = (
        scoped(db.query(Document.type), membership)
        .filter(Document.project_id == project.id, Document.stop_id.is_(None), Document.is_active.is_(True))
        .all()
    )
    quotes = sum(1 for (kind,) in docs if kind == "quote")
    return StopCounts(strips=strips, budgets=budgets, quotes=quotes, invoices=len(docs) - quotes, call_sheets=0)


def _check_move_permissions(membership: Membership, plan: stops.MovePlan, kind: str, db: Session) -> None:
    """Moving needs the edit right of what is moved. A refusal is a 404, like
    every permission refusal (`middleware/company.py`)."""
    needed = {"budget": {"budgets.edit"}, "strip": set()}.get(kind)
    if kind == "document":
        types = {
            d.type
            for d in db.query(Document.type, Document.id).filter(Document.id.in_([i.id for i in plan.items])).all()
        }
        needed = set()
        if "quote" in types:
            needed.add("quotes.edit")
        if types & {"invoice", "credit_note"}:
            needed.add("invoices.edit")
    for permission in needed or ():
        if not membership.can(permission):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


def _move_response(plan: stops.MovePlan, to_stop: Optional[ProjectStop], moved: bool, changed: int) -> StopMoveResponse:
    return StopMoveResponse(
        moved=moved,
        to_stop_id=plan.to_stop_id,
        to_stop_name=to_stop.name if to_stop else None,
        items=[
            StopMoveItem(
                kind=i.kind,
                id=i.id,
                label=i.label,
                from_stop_id=i.from_stop_id,
                to_stop_id=plan.to_stop_id,
                finalized=i.finalized,
                follows=i.follows,
                unchanged=i.from_stop_id == plan.to_stop_id,
            )
            for i in plan.items
        ],
        notes=plan.notes,
        changed=changed,
    )


# ─── Reading ────────────────────────────────────────────────────────────────


@router.get("/projects/{project_id}/stops", response_model=StopList)
def list_stops(
    project_id: uuid.UUID,
    include_retired: bool = Query(default=False),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.view")),
):
    project = _project_or_404(db, membership, project_id)
    rows = stops.list_stops(db, membership, project, include_retired=include_retired)
    return StopList(
        stops=_responses(db, membership, rows),
        stop_label=project.stop_label,
        stop_label_plural=project.stop_label_plural,
        project_level=_project_level(db, membership, project),
    )


# ─── Adding, changing, retiring ─────────────────────────────────────────────


@router.post("/projects/{project_id}/stops", response_model=StopResponse, status_code=status.HTTP_201_CREATED)
def create_stop(
    project_id: uuid.UUID,
    body: StopCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    """Add a stop. With `move`, what already hangs on the project at project
    level moves into it in the same transaction (the first-stop dialog)."""
    project = _project_or_404(db, membership, project_id)
    _check_client(db, membership, body.client_party_id)
    actor = audit.actor_from(request, membership=membership)
    try:
        row = stops.create_stop(
            db,
            membership,
            project,
            name=body.name,
            status=body.status,
            client_party_id=body.client_party_id,
            notes=body.notes,
        )
        audit.record(
            db, actor, row, stops.STOP_CREATED, None,
            audit.snapshot(row, stops.STOP_AUDITED), fields=stops.STOP_AUDITED,
        )
        if body.move is not None:
            _move_project_level_into(db, membership, project, row, body.move, actor)
    except stops.StopError as error:
        db.rollback()
        _refuse(error)
    db.commit()
    db.refresh(row)
    return _responses(db, membership, [row])[0]


def _move_project_level_into(
    db: Session, membership: Membership, project: Project, stop: ProjectStop, choice, actor: audit.Actor
) -> None:
    """Move every project-level strip / budget / quote / invoice the choice
    names into `stop`. Each kind needs its own edit right."""
    picks: list[tuple[str, list[uuid.UUID], str]] = []
    if choice.strips:
        picks.append((
            "strip",
            [r.id for r in scoped(db.query(ProjectBlock.id), membership).filter(
                ProjectBlock.project_id == project.id, ProjectBlock.stop_id.is_(None), ProjectBlock.is_active.is_(True))],
            "projects.edit",
        ))
    if choice.budgets:
        picks.append((
            "budget",
            [r.id for r in scoped(db.query(Budget.id), membership).filter(
                Budget.project_id == project.id, Budget.stop_id.is_(None), Budget.is_active.is_(True))],
            "budgets.edit",
        ))
    for flag, types, permission in (
        (choice.quotes, ("quote",), "quotes.edit"),
        (choice.invoices, ("invoice", "credit_note"), "invoices.edit"),
    ):
        if flag:
            picks.append((
                "document",
                [r.id for r in scoped(db.query(Document.id), membership).filter(
                    Document.project_id == project.id, Document.stop_id.is_(None),
                    Document.type.in_(types), Document.is_active.is_(True))],
                permission,
            ))
    for kind, ids, permission in picks:
        if not ids:
            continue
        if not membership.can(permission):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
        plan = stops.plan_move(db, membership, project, kind=kind, ids=ids, to_stop=stop)
        stops.apply_move(db, membership, plan, actor=actor, reason="First stop added")


@router.patch("/projects/{project_id}/stops/{stop_id}", response_model=StopResponse)
def update_stop(
    project_id: uuid.UUID,
    stop_id: uuid.UUID,
    body: StopUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    project = _project_or_404(db, membership, project_id)
    row = _stop_or_404(db, membership, project, stop_id)
    changes = body.model_dump(exclude_unset=True)
    if "client_party_id" in changes:
        _check_client(db, membership, changes["client_party_id"])
    try:
        if "status" in changes:
            stops.check_status(changes["status"])
        if "name" in changes:
            changes["name"] = (changes["name"] or "").strip()
            if not changes["name"]:
                raise stops.StopError("The name of the stop is empty. Give it a name, for example the city.")
    except stops.StopError as error:
        _refuse(error, status.HTTP_422_UNPROCESSABLE_ENTITY)
    before = audit.snapshot(row, stops.STOP_AUDITED)
    for field_name, value in changes.items():
        setattr(row, field_name, value)
    db.flush()
    audit.record(
        db, audit.actor_from(request, membership=membership), row, stops.STOP_UPDATED,
        before, audit.snapshot(row, stops.STOP_AUDITED), fields=stops.STOP_AUDITED,
    )
    db.commit()
    db.refresh(row)
    return _responses(db, membership, [row])[0]


@router.post("/projects/{project_id}/stops/{stop_id}/retire", response_model=StopResponse)
def retire_stop(
    project_id: uuid.UUID,
    stop_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    """Take a stop out of use. Refused, with the documents named, while an
    open one is listed under it. Its rows stay; they are not deleted."""
    project = _project_or_404(db, membership, project_id)
    row = _stop_or_404(db, membership, project, stop_id)
    if not row.is_active:
        return _responses(db, membership, [row])[0]
    refusal = stops.retire_refusal(db, row)
    if refusal:
        _refuse(stops.StopError(refusal))
    before = audit.snapshot(row, stops.STOP_AUDITED)
    row.is_active = False
    db.flush()
    audit.record(
        db, audit.actor_from(request, membership=membership), row, stops.STOP_RETIRED,
        before, audit.snapshot(row, stops.STOP_AUDITED), fields=stops.STOP_AUDITED,
    )
    db.commit()
    db.refresh(row)
    return _responses(db, membership, [row])[0]


@router.post("/projects/{project_id}/stops/{stop_id}/restore", response_model=StopResponse)
def restore_stop(
    project_id: uuid.UUID,
    stop_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    project = _project_or_404(db, membership, project_id)
    row = _stop_or_404(db, membership, project, stop_id)
    if row.is_active:
        return _responses(db, membership, [row])[0]
    before = audit.snapshot(row, stops.STOP_AUDITED)
    row.is_active = True
    db.flush()
    audit.record(
        db, audit.actor_from(request, membership=membership), row, stops.STOP_RESTORED,
        before, audit.snapshot(row, stops.STOP_AUDITED), fields=stops.STOP_AUDITED,
    )
    db.commit()
    db.refresh(row)
    return _responses(db, membership, [row])[0]


# ─── Moving ─────────────────────────────────────────────────────────────────


@router.post("/projects/{project_id}/stops/move", response_model=StopMoveResponse)
def move_to_stop(
    project_id: uuid.UUID,
    body: StopMoveRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    """Preview (default) or carry out a move, in any direction: project level
    into a stop, a stop into the project level, stop to stop."""
    project = _project_or_404(db, membership, project_id)
    to_stop = None
    if body.to_stop_id is not None:
        to_stop = _stop_or_404(db, membership, project, body.to_stop_id)
    try:
        plan = stops.plan_move(db, membership, project, kind=body.kind, ids=body.ids, to_stop=to_stop)
    except LookupError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found") from None
    except stops.StopError as error:
        _refuse(error)
    _check_move_permissions(membership, plan, body.kind, db)
    if not body.confirm:
        return _move_response(plan, to_stop, moved=False, changed=len(plan.changes))
    changed = stops.apply_move(
        db, membership, plan, actor=audit.actor_from(request, membership=membership), reason=body.reason
    )
    db.commit()
    return _move_response(plan, to_stop, moved=True, changed=changed)


@router.get("/projects/{project_id}/stops/figures", response_model=ProjectFigures)
def project_figures(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.view")),
):
    """Budget, quote and invoice figures per stop, for the project level and
    for everything together. A part the caller has no right to see is null."""
    project = _project_or_404(db, membership, project_id)
    return figures.project_figures(db, membership, project)
@router.get("/projects/{project_id}/numbers", response_model=ProjectNumbers)
def project_numbers(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.view")),
):
    """How many shoot days, travel days, stops, people, items of gear and
    places the project has, and the caller's own days. A part the caller has no
    right to see is null."""
    project = _project_or_404(db, membership, project_id)
    return numbers.project_numbers(db, membership, project)


@router.post(
    "/projects/{project_id}/stops/{stop_id}/duplicate",
    response_model=StopDuplicateResponse,
    status_code=status.HTTP_201_CREATED,
)
def duplicate_stop(
    project_id: uuid.UUID,
    stop_id: uuid.UUID,
    body: StopDuplicate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    """A new stop that starts from this one: its strips shifted to the new
    start date and a copy of its newest budget (only when the caller may edit
    budgets). Crew, gear, hotel stays, call sheets and documents stay behind."""
    project = _project_or_404(db, membership, project_id)
    source = _stop_or_404(db, membership, project, stop_id)
    actor = audit.actor_from(request, membership=membership)
    try:
        result = stops.duplicate_stop(
            db, membership, project, source, name=body.name, start_date=body.start_date,
            actor=actor, copy_budget=membership.can("budgets.edit"),
        )
    except stops.StopError as error:
        db.rollback()
        _refuse(error)
    db.commit()
    db.refresh(result.stop)
    return StopDuplicateResponse(
        stop=_responses(db, membership, [result.stop])[0],
        strips=result.strips,
        budgets=result.budgets,
        notes=result.notes,
    )
