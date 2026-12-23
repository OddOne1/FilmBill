"""Crew confirm links (CL1): the producer's side.

Everything here needs a login and a company, like the rest of the crew
surface: reading the chips needs `projects.view` and `parties.view`; making,
copying, replacing and sending a link needs `projects.edit` and `parties.view`
(so staff, who see no crew, see no links). **No rate is ever read or returned.**
Any missing permission, and any assignment of another company, is a 404.
"""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import Membership
from ..models.crew import CrewAssignment
from ..models.party import Party
from ..schemas.crew_links import (
    AskCompose,
    AskQueued,
    AskRequest,
    CrewLinkChip,
    CrewLinkChips,
    CrewLinkInfo,
)
from ..services import audit, callsheet_approval_service as approvals, crew_assignment_service, crew_link_email_service as email_service, crew_link_service as service
from ..services.permissions import scoped
from .crew_assignments import _not_found, _project, can_change, can_view

router = APIRouter(tags=["projects"])


def _assignment(db: Session, membership: Membership, project_id: uuid.UUID, assignment_id: uuid.UUID) -> CrewAssignment:
    project = _project(db, membership, project_id)
    row = (
        scoped(db.query(CrewAssignment), membership)
        .filter(CrewAssignment.id == assignment_id, CrewAssignment.project_id == project.id)
        .first()
    )
    if row is None:
        _not_found()
    return row


def _refuse(error: Exception):
    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None


def _info(db: Session, assignment: CrewAssignment, link, token: str, membership: Membership) -> CrewLinkInfo:
    terms = service.terms_for(db, assignment, creator=membership.user)
    url = service.address(token)
    return CrewLinkInfo(url=url, expires_at=link.expires_at, message=email_service.copy_message(terms, url))


@router.get("/projects/{project_id}/crew-links", response_model=CrewLinkChips)
def list_chips(
    project_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)
):
    """Who was asked, how, and what they answered. Reads only."""
    project = _project(db, membership, project_id)
    raw = service.chips(db, membership.company_id, project.id)
    return CrewLinkChips(chips=[CrewLinkChip(**c) for c in approvals.decorate_chips(db, membership.company_id, project.id, raw)])


@router.post("/projects/{project_id}/crew/{assignment_id}/link", response_model=CrewLinkInfo)
def make_link(
    project_id: uuid.UUID,
    assignment_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_change),
):
    """The live link for this person on this strip (made when there is none), the
    address and a ready message to paste. Making a link tells nobody anything."""
    assignment = _assignment(db, membership, project_id, assignment_id)
    try:
        link, token = service.ensure_link(db, assignment, user_id=membership.user.id)
    except service.LinkError as error:
        db.rollback()
        _refuse(error)
    db.commit()
    return _info(db, assignment, link, token, membership)


class UpdatesBody(BaseModel):
    on: bool


@router.post("/projects/{project_id}/crew/{assignment_id}/link/updates", response_model=CrewLinkChip)
def set_updates(
    project_id: uuid.UUID,
    assignment_id: uuid.UUID,
    body: UpdatesBody,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_change),
):
    """Switch the automatic call sheet emails on or off for one person (the choice for people booked by
    phone, who never said yes by link). Turning them on sends the latest approved call sheet once."""
    from ..tasks.callsheet_tasks import dispatch_deliveries

    assignment = _assignment(db, membership, project_id, assignment_id)
    late: list = []
    try:
        link, _ = service.ensure_link(db, assignment, user_id=membership.user.id)
        if link.updates_on != body.on:
            link.updates_on = body.on
            service.record_event(
                db, link, "updates_on" if body.on else "updates_off", actor=membership.user.id, payload={"how": "by the producer"}
            )
        if body.on:
            late = approvals.catch_up(db, link)
    except service.LinkError as error:
        db.rollback()
        _refuse(error)
    db.commit()
    dispatch_deliveries(late)
    chip = next(c for c in service.chips(db, membership.company_id, assignment.project_id) if c["assignment_id"] == assignment.id)
    return CrewLinkChip(**approvals.decorate_chips(db, membership.company_id, assignment.project_id, [chip])[0])


class CopiedBody(BaseModel):
    what: Literal["link", "message"] = "link"


@router.post("/projects/{project_id}/crew/{assignment_id}/link/copied", status_code=status.HTTP_204_NO_CONTENT)
def link_copied(
    project_id: uuid.UUID,
    assignment_id: uuid.UUID,
    body: CopiedBody,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_change),
):
    """The producer copied the link or the message: the history says so (FilmBill cannot see it arrive)."""
    assignment = _assignment(db, membership, project_id, assignment_id)
    link = service.live_link(db, assignment)
    if link is None:
        _not_found()
    service.record_event(
        db, link, "copied", actor=membership.user.id, terms_hash=service.terms_for(db, assignment).hash,
        payload={"what": body.what},
    )
    db.commit()


@router.post("/projects/{project_id}/crew/{assignment_id}/link/rotate", response_model=CrewLinkInfo)
def rotate_link(
    project_id: uuid.UUID,
    assignment_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_change),
):
    """A new address; the old one stops working at once."""
    assignment = _assignment(db, membership, project_id, assignment_id)
    link = service.live_link(db, assignment)
    try:
        if link is None:
            link, token = service.ensure_link(db, assignment, user_id=membership.user.id)
        else:
            link, token = service.rotate(db, link, assignment, user_id=membership.user.id)
    except service.LinkError as error:
        db.rollback()
        _refuse(error)
    audit.record(
        db, audit.actor_from(request, membership=membership), link, "crew_link.rotated", None,
        {"assignment_id": str(assignment.id)}, entity_type="crew_links",
    )
    db.commit()
    return _info(db, assignment, link, token, membership)


@router.post("/projects/{project_id}/crew/{assignment_id}/ask/compose", response_model=AskCompose)
def compose_ask(
    project_id: uuid.UUID,
    assignment_id: uuid.UUID,
    kind: Literal["ask", "remind", "booked", "filled"] = "ask",
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_change),
):
    """What the review window shows. A POST because it makes the link when there is none."""
    assignment = _assignment(db, membership, project_id, assignment_id)
    try:
        email_service.check_kind(db, assignment, kind)
        link, token = service.ensure_link(db, assignment, user_id=membership.user.id)
    except service.LinkError as error:
        db.rollback()
        _refuse(error)
    db.commit()
    return AskCompose(**email_service.compose(db, membership, assignment, link, token, kind=kind))


@router.post("/projects/{project_id}/crew/{assignment_id}/ask", response_model=AskQueued, status_code=status.HTTP_202_ACCEPTED)
def send_ask(
    project_id: uuid.UUID,
    assignment_id: uuid.UUID,
    body: AskRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_change),
):
    """Queue the message, one email per address. The link's history gets its
    "asked by email" line when the mail server takes each message."""
    from ..tasks.celery_app import send_task_safe
    from ..tasks.email_tasks import send_crew_link_email

    assignment = _assignment(db, membership, project_id, assignment_id)
    try:
        link, token = service.ensure_link(db, assignment, user_id=membership.user.id)
        jobs = email_service.queue(
            db, membership, assignment, link, token, to=body.to, subject=body.subject, body=body.body,
            kind=body.kind, actor=audit.actor_from(request, membership=membership),
        )
    except (service.LinkError, crew_assignment_service.AssignmentError) as error:
        db.rollback()
        _refuse(error)
    db.commit()
    # After the commit: the worker must find the link as it was checked.
    for job in jobs:
        send_task_safe(send_crew_link_email, job["to"], **job)
    return AskQueued(queued=len(jobs))
