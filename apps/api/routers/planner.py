"""The planner page (PL1, `docs/design/planner.md`)."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import Membership, require
from ..schemas.dashboard import CalendarEvent
from ..schemas.planner import PlannerEvents, PlannerLayer, PlannerProject, PlannerSetup
from ..services import planner_service as service
from ..services.dashboard_calendar import MAX_RANGE_DAYS

router = APIRouter(tags=["planner"])


@router.get("/planner", response_model=PlannerSetup, operation_id="get_planner")
def get_planner(db: Session = Depends(get_db), membership: Membership = Depends(require("projects.view"))):
    """The projects and layers this person can switch on and off."""
    return PlannerSetup(
        projects=[
            PlannerProject(id=p.id, name=p.name, project_number=p.project_number, status=p.status)
            for p in service.projects(db, membership)
        ],
        layers=service.allowed_layers(membership),
        can_edit_entries=membership.can("entries.edit"),
    )


@router.get("/planner/events", response_model=PlannerEvents, operation_id="get_planner_events")
def get_planner_events(
    start: date = Query(),
    end: date = Query(),
    layer: Optional[list[PlannerLayer]] = Query(default=None, description="The layers to show; all when left out"),
    hide: list[uuid.UUID] = Query(default=[], description="Projects that are switched off"),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.view")),
):
    """What happens between two dates (at most 62 days apart) over every
    project that is not switched off. A layer the person may not open stays
    out, whatever is asked for."""
    if end < start or (end - start).days > MAX_RANGE_DAYS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The calendar shows at most two months at a time. Choose a shorter period.",
        )
    found, truncated = service.events(db, membership, start, end, layers=layer, hidden=hide)
    return PlannerEvents(events=[CalendarEvent(**asdict(e)) for e in found], truncated=truncated)
