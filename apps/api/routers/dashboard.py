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

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import Membership, require
from ..schemas.dashboard import CatalogueEntry, CatalogueSetting, DashboardResponse, DashboardSave
from ..services import dashboard_service as service

router = APIRouter(tags=["dashboard"])


def _response(db: Session, membership: Membership) -> DashboardResponse:
    layout, is_default = service.read_layout(db, membership)
    catalogue = [
        CatalogueEntry(
            type=w.type,
            sizes=list(service.SIZES),
            default_size=w.default_size,
            settings=[CatalogueSetting(key=s.key, choices=list(s.choices), default=s.default) for s in w.settings],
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
