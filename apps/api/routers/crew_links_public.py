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

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL
from ..models.crew_link import CrewLink
from ..schemas.crew_links import (
    CrewLinkAnswer,
    CrewLinkChangeRequest,
    CrewLinkDay,
    CrewLinkPage,
    CrewLinkUpdates,
)
from ..services import crew_assignment_service, crew_link_service as service, redis_service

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
    return f"https://www.openstreetmap.org/search?query={quote(place)}" if place else None


def page(view: service.View) -> CrewLinkPage:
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
    )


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
    return page(view)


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
    return page(service.view(db, link, language=lang) if lang else view)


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
    return page(service.view(db, link, language=lang))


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
        service.set_updates(db, link, on=body.on)
    except service.LinkError as error:
        db.rollback()
        _refuse(error)
    db.commit()
    return page(service.view(db, link, language=lang))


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
