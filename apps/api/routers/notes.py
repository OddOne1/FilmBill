"""Notes on a project, a stop or a day, with @mentions (N1).

**Permissions.** `notes.view` reads and `notes.edit` writes: everybody who may
open the project (staff included). A missing permission is a 404, and so is
another company's project or note, and a management-only note the caller may
not read (rule 6). Writing is posting, replying and changing or removing your
own; an owner or admin may remove any. Removing is soft: the thread keeps its
shape and the text is gone.
"""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL, Membership, require
from ..schemas.note import NoteCreate, NoteList, NotePeople, NoteResponse, NoteUpdate
from ..services import note_service as service
from .projects import _project_or_404

router = APIRouter(tags=["projects"])

can_view = require("notes.view")
can_edit = require("notes.edit")


def _404():
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)


def _refuse(error: Exception):
    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None


@router.get("/projects/{project_id}/notes", response_model=NoteList)
def list_notes(
    project_id: uuid.UUID,
    stop_id: Optional[uuid.UUID] = Query(default=None, description="Notes of this stop, including its days' notes."),
    day_id: Optional[uuid.UUID] = Query(default=None, description="Notes of this day."),
    project_level: bool = Query(default=False, description="Only notes on the whole project."),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    project = _project_or_404(db, membership, project_id)
    rows = service.list_notes(db, membership, project.id, stop_id=stop_id, day_id=day_id, project_level=project_level)
    return NoteList(notes=service.responses(db, membership, project.id, rows))


@router.get("/projects/{project_id}/notes/people", response_model=NotePeople)
def note_people(
    project_id: uuid.UUID,
    management_only: bool = Query(default=False, description="Only people who can read a management-only note."),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    _project_or_404(db, membership, project_id)
    return NotePeople(people=service.people(db, membership, management_only=management_only))


@router.post("/projects/{project_id}/notes", response_model=NoteResponse, status_code=status.HTTP_201_CREATED)
def create_note(
    project_id: uuid.UUID,
    body: NoteCreate,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    project = _project_or_404(db, membership, project_id)
    try:
        row, outbox = service.create_note(
            db, membership, project, body=body.body, stop_id=body.stop_id, day_id=body.day_id,
            parent_id=body.parent_id, management_only=body.management_only, attachment_ids=body.attachment_ids,
        )
        db.commit()
    except service.NoteNotFound:
        db.rollback()
        _404()
    except service.NoteError as error:
        db.rollback()
        _refuse(error)
    service.dispatch(outbox)
    db.refresh(row)
    return service.responses(db, membership, project.id, [row])[0]


@router.patch("/projects/{project_id}/notes/{note_id}", response_model=NoteResponse)
def update_note(
    project_id: uuid.UUID,
    note_id: uuid.UUID,
    body: NoteUpdate,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    project = _project_or_404(db, membership, project_id)
    try:
        row = service.get_note(db, membership, project.id, note_id)
        row, outbox = service.update_note(db, membership, project, row, body=body.body, attachment_ids=body.attachment_ids)
        db.commit()
    except service.NoteNotFound:
        db.rollback()
        _404()
    except service.NoteError as error:
        db.rollback()
        _refuse(error)
    service.dispatch(outbox)
    db.refresh(row)
    return service.responses(db, membership, project.id, [row])[0]


# A POST and not a DELETE: nothing under /projects has a DELETE route (a project and
# its days are retired, never deleted; `test_projects_api`), and a note is only
# soft-removed anyway.
@router.post("/projects/{project_id}/notes/{note_id}/remove", status_code=status.HTTP_204_NO_CONTENT)
def remove_note(
    project_id: uuid.UUID,
    note_id: uuid.UUID,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    project = _project_or_404(db, membership, project_id)
    try:
        row = service.get_note(db, membership, project.id, note_id)
        service.remove_note(db, membership, row)
        db.commit()
    except service.NoteNotFound:
        db.rollback()
        _404()
    except service.NoteError as error:
        db.rollback()
        _refuse(error)
