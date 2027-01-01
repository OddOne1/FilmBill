"""Crew confirm links (CL1): the public side, no login.

The address IS the credential, like the calendar feed's. Nothing here takes a
person from the request: the company and the job come from the link row.

* `GET  /confirm/{token}`              — the page's data. **Never changes anything**
  (mail scanners open links), apart from a diagnostic timestamp.
* `POST /confirm/{token}/answer`       — yes or no, bound to the terms the person saw.
* `POST /confirm/{token}/change-request` — after an answer: tell the producer.
* `POST /confirm/{token}/updates`      — stop or restart the emails about this job.
* `GET  /confirm/{token}/job.ics`      — the job as calendar entries.

An unknown or replaced address is a 404, and 30 of them from one address in
ten minutes is a 429. Every answer route is also limited per link.
"""

from __future__ import annotations

import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from ..billing.planning import PlaceData, map_links
from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL
from ..models.crew_link import CrewLink
from ..schemas.crew_links import (
    CrewLinkAnswer,
    CrewLinkChangeRequest,
    CrewLinkDay,
    CrewLinkPage,
    CrewLinkSheet,
    CrewLinkUpdates,
)
from ..services import callsheet_approval_service as approvals, crew_assignment_service, crew_link_service as service, redis_service

router = APIRouter(tags=["projects"])

#: Wrong addresses per client: 30 in ten minutes. The same limit as the calendar feed.
_MISS_LIMIT = 30
_MISS_WINDOW = 600
#: Answers per link: 10 an hour, so a forwarded link cannot flood the producer's notifications.
_ANSWER_LIMIT = 10
_ANSWER_WINDOW = 3600


def _private(response: Response) -> None:
    """The address must not travel in a referrer, a cache or a search index."""
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"


def _client(request: Request) -> str:
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown")


def _link(db: Session, token: str, request: Request) -> CrewLink:
    link = service.find(db, token)
    if link is None:
        allowed, _ = redis_service.check_rate_limit(_client(request), "crew_link_miss", _MISS_LIMIT, _MISS_WINDOW)
        if not allowed:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many requests.")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)
    return link


def _limit_answers(link: CrewLink) -> None:
    allowed, _ = redis_service.check_rate_limit(str(link.id), "crew_link_answer", _ANSWER_LIMIT, _ANSWER_WINDOW)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many answers from this link. Please try again later, or call your producer.",
        )


def _map_url(place: str | None) -> str | None:
    """The terms carry the place as text only, so both maps search for it."""
    return map_links.map_link(PlaceData(street=place))


def _google_map_url(place: str | None) -> str | None:
    return map_links.google_map_link(PlaceData(street=place))


def page(view: service.View, db: Session | None = None) -> CrewLinkPage:
    terms = view.terms
    if terms is None:
        extra = view.extra
        return CrewLinkPage(
            state=view.state, language=extra["language"], person_name=extra["person_name"],
            company_name=extra["company_name"], company_phone=extra["company_phone"], contact_name=extra["contact_name"],
        )
    return CrewLinkPage(
        state=view.state,
        language=terms.language,
        person_name=terms.person_name,
        company_name=terms.company_name,
        company_phone=terms.company_phone,
        contact_name=terms.contact_name,
        project_name=terms.project_name,
        strip_name=terms.strip_name,
        role_name=terms.role_name,
        location=terms.location,
        map_url=_map_url(terms.location),
        google_map_url=_google_map_url(terms.location),
        days=[
            CrewLinkDay(date=d.date, call_time=d.call_time, wrap_time=d.wrap_time, location=d.location, day_type=d.day_type)
            for d in terms.days
        ],
        terms_hash=terms.hash,
        changed=view.changed,
        answered_at=view.answered_at,
        reason=view.reason,
        change_requested=view.change_requested,
        updates_on=view.link.updates_on,
        # Approved call sheets only, and only after a yes: a revision nobody approved is not here.
        call_sheets=(
            [
                CrewLinkSheet(
                    sheet_id=s.sheet_id, name=s.name, revision=s.revision, released_at=s.released_at,
                    approved_at=s.approved_at, acknowledged=s.acknowledged,
                )
                for s in approvals.sheets_on_page(db, view.link, view.assignment)
            ]
            if db is not None and view.state == "yes"
            else []
        ),
    )


def _mail(deliveries: list) -> None:
    """After the commit: hand each queued call sheet mail to the worker."""
    if deliveries:
        from ..tasks.callsheet_tasks import dispatch_deliveries

        dispatch_deliveries(deliveries)


def _refuse(error: Exception):
    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from None


@router.get("/confirm/{token}", response_model=CrewLinkPage)
def read_page(
    token: str,
    request: Request,
    response: Response,
    lang: str | None = Query(default=None, max_length=5),
    db: Session = Depends(get_db),
):
    _private(response)
    link = _link(db, token, request)
    view = service.view(db, link, language=lang)
    before = link.last_opened_at
    service.touch(db, link)
    if link.last_opened_at != before:
        db.commit()
    return page(view, db)


@router.post("/confirm/{token}/answer", response_model=CrewLinkPage)
def post_answer(
    token: str,
    body: CrewLinkAnswer,
    request: Request,
    response: Response,
    lang: str | None = Query(default=None, max_length=5),
    db: Session = Depends(get_db),
):
    _private(response)
    link = _link(db, token, request)
    _limit_answers(link)
    try:
        view = service.answer(
            db, link, yes=body.answer == "yes", seen_hash=body.terms_hash, reason=body.reason,
            ip=_client(request), user_agent=request.headers.get("user-agent"),
        )
    except (service.LinkError, crew_assignment_service.AssignmentError) as error:
        db.rollback()
        _refuse(error)
    db.commit()
    return page(service.view(db, link, language=lang) if lang else view, db)


@router.post("/confirm/{token}/change-request", response_model=CrewLinkPage)
def post_change_request(
    token: str,
    body: CrewLinkChangeRequest,
    request: Request,
    response: Response,
    lang: str | None = Query(default=None, max_length=5),
    db: Session = Depends(get_db),
):
    _private(response)
    link = _link(db, token, request)
    _limit_answers(link)
    try:
        service.request_change(db, link, note=body.note, ip=_client(request))
    except service.LinkError as error:
        db.rollback()
        _refuse(error)
    db.commit()
    return page(service.view(db, link, language=lang), db)


@router.post("/confirm/{token}/updates", response_model=CrewLinkPage)
def post_updates(
    token: str,
    body: CrewLinkUpdates,
    request: Request,
    response: Response,
    lang: str | None = Query(default=None, max_length=5),
    db: Session = Depends(get_db),
):
    _private(response)
    link = _link(db, token, request)
    _limit_answers(link)
    try:
        current = service.set_updates(db, link, on=body.on)
        late = approvals.catch_up(db, link) if body.on and current.state == "yes" else []
    except service.LinkError as error:
        db.rollback()
        _refuse(error)
    db.commit()
    _mail(late)
    return page(service.view(db, link, language=lang), db)


def _yes(db: Session, link: CrewLink, language: str | None) -> service.View:
    current = service.view(db, link, language=language)
    if current.state != "yes":
        # The PDF and "Got it" belong to a booked person; for everybody else it is as if they do not exist.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)
    return current


@router.post("/confirm/{token}/call-sheets/{sheet_id}/{number}/got-it", response_model=CrewLinkPage)
def post_got_it(
    token: str,
    sheet_id: uuid.UUID,
    number: int,
    request: Request,
    response: Response,
    lang: str | None = Query(default=None, max_length=5),
    db: Session = Depends(get_db),
):
    """"Got it" for the latest approved revision: the producer sees it on the crew tab."""
    _private(response)
    link = _link(db, token, request)
    _limit_answers(link)
    current = _yes(db, link, lang)
    try:
        approvals.acknowledge(db, link, current.assignment, sheet_id, number)
    except service.LinkError as error:
        db.rollback()
        _refuse(error)
    db.commit()
    return page(service.view(db, link, language=lang), db)


@router.get("/confirm/{token}/call-sheets/{sheet_id}/{number}.pdf", responses={200: {"content": {"application/pdf": {}}}})
def read_sheet_pdf(
    token: str,
    sheet_id: uuid.UUID,
    number: int,
    request: Request,
    db: Session = Depends(get_db),
):
    """The stored PDF of the latest approved revision, for a booked person. Hash-checked."""
    from ..services.quote_email_service import StoredPdfMismatch

    link = _link(db, token, request)
    current = _yes(db, link, None)
    try:
        body, filename = approvals.sheet_pdf(db, link, current.assignment, sheet_id, number)
    except LookupError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL) from None
    except StoredPdfMismatch:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="This call sheet cannot be shown right now. Please ask your producer to send it to you.",
        ) from None
    return Response(
        content=body,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{quote(filename)}"',
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Robots-Tag": "noindex, nofollow",
        },
    )


@router.get("/confirm/{token}/job.ics")
def read_ics(token: str, request: Request, lang: str | None = Query(default=None, max_length=5), db: Session = Depends(get_db)):
    link = _link(db, token, request)
    try:
        body = service.ics(service.view(db, link, language=lang))
    except service.LinkError as error:
        _refuse(error)
    return Response(
        content=body,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="job.ics"',
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Robots-Tag": "noindex, nofollow",
        },
    )
