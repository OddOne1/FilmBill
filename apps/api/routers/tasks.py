"""Tasks of a project (N2), the caller's own tasks, and the daily reminder settings.

**Permissions.** `tasks.view` reads and `tasks.edit` writes: everybody who may
open the project (staff included). A missing permission is a 404, and so is
another company's project or task (rule 6). Ticking and reopening are open to
everybody who may write; changing or deleting a task needs its creator or
`tasks.manage`.
"""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL, Membership, require
from ..schemas.task import (
    AllTasks,
    CompanyReminderResponse,
    GeneralTaskCreate,
    MyTasks,
    ProjectReminderResponse,
    ReminderSettings,
    ReminderSettingsUpdate,
    StarterResult,
    TaskCreate,
    TaskList,
    TaskPeople,
    TaskResponse,
    TaskUpdate,
)
from ..services import audit
from ..services import task_service as service
from .projects import _project_or_404

router = APIRouter(tags=["projects"])

can_view = require("tasks.view")
can_edit = require("tasks.edit")


def _404():
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)


def _refuse(error: Exception):
    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None


def _one(db: Session, membership, row) -> TaskResponse:
    return service.responses(db, membership, [row])[0]


@router.get("/projects/{project_id}/tasks", response_model=TaskList)
def list_tasks(
    project_id: uuid.UUID,
    stop_id: Optional[uuid.UUID] = Query(default=None, description="Only the tasks of this stop."),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    project = _project_or_404(db, membership, project_id)
    rows = service.list_tasks(db, membership, project.id, stop_id=stop_id)
    out = service.responses(db, membership, rows)
    return TaskList(
        tasks=out,
        open_count=sum(1 for t in out if t.status == "open"),
        overdue_count=sum(1 for t in out if t.overdue),
        done_count=sum(1 for t in out if t.status == "done"),
    )


@router.get("/projects/{project_id}/tasks/people", response_model=TaskPeople)
def task_people(project_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    _project_or_404(db, membership, project_id)
    return TaskPeople(people=service.people(db, membership))


@router.post("/projects/{project_id}/tasks", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(
    project_id: uuid.UUID,
    body: TaskCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    project = _project_or_404(db, membership, project_id)
    try:
        row = service.create_task(
            db, membership, project, title=body.title, details=body.details, owner_id=body.owner_id,
            due_date=body.due_date, stop_id=body.stop_id, actor=audit.actor_from(request, membership=membership),
        )
        db.commit()
    except service.TaskNotFound:
        db.rollback()
        _404()
    except service.TaskError as error:
        db.rollback()
        _refuse(error)
    db.refresh(row)
    return _one(db, membership, row)


@router.post("/projects/{project_id}/tasks/starter", response_model=StarterResult)
def add_starter_tasks(
    project_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    project = _project_or_404(db, membership, project_id)
    try:
        added, skipped = service.add_starter_tasks(db, membership, project, actor=audit.actor_from(request, membership=membership))
        db.commit()
    except service.TaskError as error:
        db.rollback()
        _refuse(error)
    for row in added:
        db.refresh(row)
    return StarterResult(added=service.responses(db, membership, added), skipped=skipped)


@router.patch("/projects/{project_id}/tasks/{task_id}", response_model=TaskResponse)
def update_task(
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    body: TaskUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    project = _project_or_404(db, membership, project_id)
    try:
        row = service.get_task(db, membership, project.id, task_id)
        service.update_task(db, membership, project, row, fields=body.model_dump(exclude_unset=True), actor=audit.actor_from(request, membership=membership))
        db.commit()
    except service.TaskNotFound:
        db.rollback()
        _404()
    except service.TaskError as error:
        db.rollback()
        _refuse(error)
    db.refresh(row)
    return _one(db, membership, row)


def _tick(project_id, task_id, done, request, db, membership):
    project = _project_or_404(db, membership, project_id)
    try:
        row = service.get_task(db, membership, project.id, task_id)
        service.set_done(db, membership, project, row, done=done, actor=audit.actor_from(request, membership=membership))
        db.commit()
    except service.TaskNotFound:
        db.rollback()
        _404()
    db.refresh(row)
    return _one(db, membership, row)


@router.post("/projects/{project_id}/tasks/{task_id}/done", response_model=TaskResponse)
def mark_done(project_id: uuid.UUID, task_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    return _tick(project_id, task_id, True, request, db, membership)


@router.post("/projects/{project_id}/tasks/{task_id}/reopen", response_model=TaskResponse)
def reopen(project_id: uuid.UUID, task_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    return _tick(project_id, task_id, False, request, db, membership)


# A POST, not a DELETE: nothing under /projects has a DELETE route (`test_projects_api`).
@router.post("/projects/{project_id}/tasks/{task_id}/remove", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    project = _project_or_404(db, membership, project_id)
    try:
        row = service.get_task(db, membership, project.id, task_id)
        service.delete_task(db, membership, row, actor=audit.actor_from(request, membership=membership))
        db.commit()
    except service.TaskNotFound:
        db.rollback()
        _404()
    except service.TaskError as error:
        db.rollback()
        _refuse(error)


@router.get("/tasks/mine", response_model=MyTasks)
def my_tasks(
    limit: int = Query(default=5, ge=1, le=50),
    project_id: Optional[uuid.UUID] = Query(default=None, description="Only tasks of this project."),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    """The caller's own open tasks, overdue first: the dashboard's My tasks."""
    return service.my_tasks(db, membership, limit=limit, project_id=project_id)


# ─── Over every project, and without one (PL2) ──────────────────────────────


@router.get("/tasks", response_model=AllTasks)
def all_tasks(db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    """Every open task of the company and the newest ticked-off ones, for the
    planner. Tasks of archived projects are left out."""
    rows, more_done = service.all_tasks(db, membership)
    return AllTasks(tasks=service.responses(db, membership, rows), more_done=more_done)


@router.get("/tasks/people", response_model=TaskPeople)
def all_task_people(db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    return TaskPeople(people=service.people(db, membership))


@router.post("/tasks", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_any_task(
    body: GeneralTaskCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """A new task for a project, or (without `project_id`) a general one."""
    project = _project_or_404(db, membership, body.project_id) if body.project_id else None
    try:
        row = service.create_task(
            db, membership, project, title=body.title, details=body.details, owner_id=body.owner_id,
            due_date=body.due_date, stop_id=body.stop_id, actor=audit.actor_from(request, membership=membership),
        )
        db.commit()
    except service.TaskNotFound:
        db.rollback()
        _404()
    except service.TaskError as error:
        db.rollback()
        _refuse(error)
    db.refresh(row)
    return _one(db, membership, row)


@router.patch("/tasks/{task_id}", response_model=TaskResponse)
def update_any_task(
    task_id: uuid.UUID,
    body: TaskUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    try:
        row = service.get_any_task(db, membership, task_id)
        service.update_task(
            db, membership, service.project_of(db, membership, row), row,
            fields=body.model_dump(exclude_unset=True), actor=audit.actor_from(request, membership=membership),
        )
        db.commit()
    except service.TaskNotFound:
        db.rollback()
        _404()
    except service.TaskError as error:
        db.rollback()
        _refuse(error)
    db.refresh(row)
    return _one(db, membership, row)


def _tick_any(task_id, done, request, db, membership):
    try:
        row = service.get_any_task(db, membership, task_id)
        service.set_done(
            db, membership, service.project_of(db, membership, row), row,
            done=done, actor=audit.actor_from(request, membership=membership),
        )
        db.commit()
    except service.TaskNotFound:
        db.rollback()
        _404()
    db.refresh(row)
    return _one(db, membership, row)


@router.post("/tasks/{task_id}/done", response_model=TaskResponse)
def mark_any_done(task_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    return _tick_any(task_id, True, request, db, membership)


@router.post("/tasks/{task_id}/reopen", response_model=TaskResponse)
def reopen_any(task_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    return _tick_any(task_id, False, request, db, membership)


@router.post("/tasks/{task_id}/remove", status_code=status.HTTP_204_NO_CONTENT)
def delete_any_task(
    task_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    try:
        row = service.get_any_task(db, membership, task_id)
        service.delete_task(db, membership, row, actor=audit.actor_from(request, membership=membership))
        db.commit()
    except service.TaskNotFound:
        db.rollback()
        _404()
    except service.TaskError as error:
        db.rollback()
        _refuse(error)


# ─── The daily reminder ─────────────────────────────────────────────────────


def _company_reminder(membership) -> CompanyReminderResponse:
    company = membership.company
    r = service.effective_reminder(company, None)
    return CompanyReminderResponse(time=r.time, timezone=r.timezone, lead_days=r.lead_days)


@router.get("/company/task-reminders", response_model=CompanyReminderResponse)
def get_company_reminder(membership: Membership = Depends(require("company.view"))):
    return _company_reminder(membership)


@router.put("/company/task-reminders", response_model=CompanyReminderResponse)
def put_company_reminder(
    body: ReminderSettingsUpdate,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("company.settings.edit")),
):
    """The company's daily reminder: time and days ahead. Its time zone is the
    company's own (Company settings); a project may use another."""
    if body.timezone is not None:
        _refuse(service.TaskError("The company's time zone is set in the company settings. A single project can have its own."))
    if body.time is None or body.lead_days is None:
        _refuse(service.TaskError("Give both the time of day and the days ahead."))
    try:
        service.check_lead_days(body.lead_days)
    except service.TaskError as error:
        _refuse(error)
    company = membership.company
    company.task_reminder_time = body.time.replace(second=0, microsecond=0, tzinfo=None)
    company.task_reminder_lead_days = body.lead_days
    db.commit()
    db.refresh(company)
    return _company_reminder(membership)


def _project_reminder(membership, project) -> ProjectReminderResponse:
    r = service.effective_reminder(membership.company, project)
    return ProjectReminderResponse(
        own=ReminderSettings(
            time=project.task_reminder_time, timezone=project.task_reminder_timezone, lead_days=project.task_reminder_lead_days
        ),
        effective=CompanyReminderResponse(time=r.time, timezone=r.timezone, lead_days=r.lead_days),
    )


@router.get("/projects/{project_id}/task-reminders", response_model=ProjectReminderResponse)
def get_project_reminder(project_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    return _project_reminder(membership, _project_or_404(db, membership, project_id))


@router.put("/projects/{project_id}/task-reminders", response_model=ProjectReminderResponse)
def put_project_reminder(
    project_id: uuid.UUID,
    body: ReminderSettingsUpdate,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    """A project's own reminder. A field left empty follows the company."""
    project = _project_or_404(db, membership, project_id)
    try:
        if body.timezone:
            service.valid_zone(body.timezone)
        service.check_lead_days(body.lead_days)
    except service.TaskError as error:
        _refuse(error)
    project.task_reminder_time = body.time.replace(second=0, microsecond=0, tzinfo=None) if body.time else None
    project.task_reminder_timezone = body.timezone or None
    project.task_reminder_lead_days = body.lead_days
    db.commit()
    db.refresh(project)
    return _project_reminder(membership, project)
