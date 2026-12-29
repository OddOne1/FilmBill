"""Company entries (PL4): what happens outside every project.

`entries.view` reads (everybody but the tax advisor), `entries.edit` writes
(whoever books crew and equipment). A missing permission is a 404, and so is
another company's entry, person or item (rule 6).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL, Membership, require
from ..schemas.planner import (
    EntryDevice,
    EntryItem,
    EntryMove,
    EntryOptions,
    EntryPerson,
    EntryResponse,
    EntrySaved,
    EntryWrite,
)
from ..services import audit
from ..services import company_entry_service as service

router = APIRouter(tags=["planner"])

can_view = require("entries.view")
can_edit = require("entries.edit")


def _404():
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)


def _refuse(error: Exception):
    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None


def _find(db: Session, membership: Membership, company_entry_id: uuid.UUID):
    try:
        return service.get(db, membership, company_entry_id)
    except service.EntryNotFound:
        _404()


def _response(db: Session, membership: Membership, row) -> EntryResponse:
    cid = membership.company_id
    people = service.people_of(db, cid, [row.id])[row.id] if membership.can("parties.view") else []
    gear = service.gear_of(db, cid, [row.id])[row.id] if membership.can("devices.view") else []
    return EntryResponse(
        id=row.id,
        title=row.title,
        start_date=row.start_date,
        end_date=row.end_date,
        note=row.note,
        people=[EntryPerson(id=pid, name=name) for pid, name in people],
        equipment=[
            EntryItem(device_id=d.id, name=d.name, quantity=q, owned=d.quantity_owned) for d, q in gear
        ],
    )


def _values(body: EntryWrite) -> dict:
    return {
        "title": body.title,
        "start": body.start_date,
        "end": body.end_date,
        "note": body.note,
        "people": body.people,
        "gear": [service.GearWish(g.device_id, g.quantity) for g in body.equipment],
    }


def _save(db: Session, membership: Membership, write) -> EntrySaved:
    try:
        row = write()
        db.commit()
    except service.EntryNotFound:
        db.rollback()
        _404()
    except service.EntryError as error:
        db.rollback()
        _refuse(error)
    db.refresh(row)
    return EntrySaved(entry=_response(db, membership, row), warnings=service.warnings(db, row))


@router.get("/planner/entries/options", response_model=EntryOptions, operation_id="get_entry_options")
def get_options(db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    cid = membership.company_id
    return EntryOptions(
        people=[EntryPerson(id=p.id, name=p.name) for p in service.crew_options(db, cid)],
        equipment=[EntryDevice(id=d.id, name=d.name, owned=d.quantity_owned) for d in service.gear_options(db, cid)],
    )


@router.get("/planner/entries/{company_entry_id}", response_model=EntryResponse, operation_id="get_entry")
def get_entry(company_entry_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    return _response(db, membership, _find(db, membership, company_entry_id))


@router.post(
    "/planner/entries", response_model=EntrySaved, status_code=status.HTTP_201_CREATED, operation_id="create_entry"
)
def create_entry(
    body: EntryWrite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    actor = audit.actor_from(request, membership=membership)
    return _save(db, membership, lambda: service.create(db, membership, actor=actor, **_values(body)))


@router.patch("/planner/entries/{company_entry_id}", response_model=EntrySaved, operation_id="update_entry")
def update_entry(
    company_entry_id: uuid.UUID,
    body: EntryWrite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    row = _find(db, membership, company_entry_id)
    actor = audit.actor_from(request, membership=membership)
    return _save(db, membership, lambda: service.update(db, membership, row, actor=actor, **_values(body)))


@router.post("/planner/entries/{company_entry_id}/move", response_model=EntrySaved, operation_id="move_entry")
def move_entry(
    company_entry_id: uuid.UUID,
    body: EntryMove,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    row = _find(db, membership, company_entry_id)
    actor = audit.actor_from(request, membership=membership)
    return _save(db, membership, lambda: service.move(db, row, body.days, actor=actor))


@router.post(
    "/planner/entries/{company_entry_id}/remove", status_code=status.HTTP_204_NO_CONTENT, operation_id="remove_entry"
)
def remove_entry(
    company_entry_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    row = _find(db, membership, company_entry_id)
    service.remove(db, row, actor=audit.actor_from(request, membership=membership))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
