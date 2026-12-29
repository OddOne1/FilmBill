"""The dashboard layout of the person asking, in the company they act in.

`GET /dashboard` the layout (or the role's default) and the widgets this
person may add. `PUT /dashboard` stores a whole layout on *Done*.
`DELETE /dashboard` resets to the default. There is no way to name another
person: the person and the company are the caller's own, so one person's
layout is never another's and one company's never another's.

Everybody who is a member of the company may have a dashboard
(`company.view`, held by every role). What a widget shows is decided by the
widget's own endpoint.
"""

import uuid
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL, Membership, require
from ..schemas.dashboard import (
    CatalogueEntry,
    BudgetOverviewResponse,
    BudgetOverviewRow,
    BudgetOverviewTotal,
    CalendarEvent,
    CalendarName,
    CalendarResponse,
    CatalogueSetting,
    DashboardResponse,
    DashboardSave,
    TodoHide,
    TodoItem,
    TodoList,
)
from ..services import dashboard_service as service
from ..services import dashboard_budget as budget_service
from ..services import dashboard_calendar as calendar_service
from ..services import dashboard_todos as todo_service
from ..services.permissions import scoped
from ..models.project import Project

router = APIRouter(tags=["dashboard"])


def _response(db: Session, membership: Membership) -> DashboardResponse:
    layout, is_default = service.read_layout(db, membership)
    catalogue = [
        CatalogueEntry(
            type=w.type,
            sizes=list(service.SIZES),
            default_size=w.default_size,
            settings=[
                CatalogueSetting(key=s.key, kind=s.kind, choices=list(s.choices_for(membership)), default=s.default) for s in w.settings
            ],
        )
        for w in service.available(membership)
    ]
    return DashboardResponse(widgets=layout["widgets"], is_default=is_default, catalogue=catalogue)


@router.get("/dashboard", response_model=DashboardResponse, operation_id="get_dashboard")
def get_dashboard(db: Session = Depends(get_db), membership: Membership = Depends(require("company.view"))):
    return _response(db, membership)


@router.put("/dashboard", response_model=DashboardResponse, operation_id="save_dashboard")
def save_dashboard(
    body: DashboardSave,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("company.view")),
):
    try:
        service.save_layout(db, membership, [w.model_dump() for w in body.widgets])
    except service.DashboardError as error:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None
    db.commit()
    return _response(db, membership)


@router.delete("/dashboard", response_model=DashboardResponse, operation_id="reset_dashboard")
def reset_dashboard(db: Session = Depends(get_db), membership: Membership = Depends(require("company.view"))):
    service.reset_layout(db, membership)
    db.commit()
    return _response(db, membership)


def _require_visible_project(db: Session, membership: Membership, project_id: Optional[uuid.UUID]) -> None:
    """A project of another company, one that does not exist and one this
    person may not open all answer the same 404."""
    if project_id is None:
        return
    visible = membership.can("projects.view") and (
        scoped(db.query(Project.id), membership).filter(Project.id == project_id).first() is not None
    )
    if not visible:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)


# ─── To-dos ("Needs attention") ─────────────────────────────────────────────


@router.get("/dashboard/todos", response_model=TodoList, operation_id="get_dashboard_todos")
def get_todos(
    project_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("company.view")),
):
    """What needs this person, most urgent first, worked out from the
    documents and bookings they may see. `project_id` limits it to one
    project; a project this person may not see answers 404 like any other."""
    _require_visible_project(db, membership, project_id)
    result = todo_service.todos(db, membership, project_id=project_id)
    return TodoList(
        items=[
            TodoItem(
                key=i.key, kind=i.kind, link=i.link, subject=i.subject, detail=i.detail, days=i.days,
                project_id=i.project_id, project_name=i.project_name, doc_type=i.doc_type,
            )
            for i in result.items
        ],
        hidden=result.hidden,
    )


@router.post("/dashboard/todos/hide", status_code=status.HTTP_204_NO_CONTENT, operation_id="hide_dashboard_todo")
def hide_todo(
    body: TodoHide,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("company.view")),
):
    """Hide one item for a week. It comes back by itself."""
    todo_service.hide(db, membership, body.key)
    db.commit()


@router.post("/dashboard/todos/show-hidden", status_code=status.HTTP_204_NO_CONTENT, operation_id="show_hidden_dashboard_todos")
def show_hidden_todos(db: Session = Depends(get_db), membership: Membership = Depends(require("company.view"))):
    """Bring every hidden item back at once."""
    todo_service.show_hidden_again(db, membership)
    db.commit()


# ─── Calendar ───────────────────────────────────────────────────────────────


@router.get("/dashboard/calendar", response_model=CalendarResponse, operation_id="get_dashboard_calendar")
def get_calendar(
    start: date = Query(),
    end: date = Query(),
    project_id: Optional[uuid.UUID] = Query(default=None),
    days: bool = Query(default=True, description="Shoot, prep, travel … days"),
    due: bool = Query(default=True, description="Invoice due dates and quote expiry dates"),
    calendar: CalendarName = Query(default="projects", description="Which calendar: company, projects, people, equipment or mine"),
    names: bool = Query(default=True, description="Show crew names (true) or only their roles (false)"),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("company.view")),
):
    """What happens between two dates (at most 62 days apart): project days
    for planners, a person's own days for everybody else, and the due and
    expiry dates of open documents the person may see."""
    if end < start or (end - start).days > calendar_service.MAX_RANGE_DAYS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The calendar shows at most two months at a time. Choose a shorter period.",
        )
    _require_visible_project(db, membership, project_id)
    try:
        found = calendar_service.events(
            db, membership, start, end, project_id=project_id, days=days, due=due, calendar=calendar, show_names=names
        )
    except calendar_service.CalendarNotAllowed:
        # Same answer as every crew and gear endpoint gives a person who may
        # not open them (D134).
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This calendar is not available to you.")
    return CalendarResponse(
        events=[
            CalendarEvent(
                date=e.date,
                kind=e.kind,
                label=e.label,
                link=e.link,
                detail=e.detail,
                day_type=e.day_type,
                project_id=e.project_id,
                status=e.status,
                person=e.person,
                quantity=e.quantity,
                subject_id=e.subject_id,
            )
            for e in found
        ]
    )


# ─── Budget overview ────────────────────────────────────────────────────────


@router.get("/dashboard/budget-overview", response_model=BudgetOverviewResponse, operation_id="get_dashboard_budget_overview")
def get_budget_overview(
    project_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("budgets.view")),
):
    """How the budgets of one project, or of the whole company, stand against
    their estimates. The figures are the budgets' own cost view; totals are
    per currency."""
    _require_visible_project(db, membership, project_id)
    found = budget_service.overview(db, membership, project_id=project_id)
    return BudgetOverviewResponse(
        totals=[BudgetOverviewTotal(**vars(t)) for t in found.totals],
        rows=[BudgetOverviewRow(**vars(r)) for r in found.rows],
        truncated=found.truncated,
        unavailable=found.unavailable,
    )
