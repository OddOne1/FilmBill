"""Liveness and dependency smoke checks."""

import time
from datetime import datetime, timedelta, timezone
from html import escape
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from ..database import get_db
from ..schemas.email_settings import MailLogEntry, MailStatus, MailWorkerState

from ..middleware.auth import get_current_user
from ..models.user import User, UserGlobalRole
from ..services import osm_hospitals, s3_service
from ..services.pdf_service import PdfRenderError, render_html_to_pdf

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    return {"status": "ok"}


#: How long one storage check's answer is reused. `/health/storage` needs no
#: login (it is what you open when uploads fail), so without this anybody
#: could make the server write to its bucket as often as they liked; with
#: it, at most one tiny object per this many seconds, written and deleted.
STORAGE_CHECK_SECONDS = 30.0
_storage_cache: dict = {}


@router.get("/health/storage")
def health_storage():
    """Write, read back and delete a tiny object in the configured bucket
    (UI-2). 200 `{"status": "ok"}` or 503 with a sentence naming the step
    that failed and what to check. `/health` itself stays a liveness probe
    with no dependencies: the container healthcheck calls it every few
    seconds, and a storage outage must not restart the API."""
    now = time.monotonic()
    if not _storage_cache or now - _storage_cache["at"] >= STORAGE_CHECK_SECONDS:
        try:
            s3_service.check_storage()
            problem = None
        except s3_service.StorageCheckFailed as error:
            problem = str(error)
        _storage_cache.update(
            at=now,
            problem=problem,
            checked_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        )
    if _storage_cache["problem"]:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "failed", "detail": _storage_cache["problem"], "checked_at": _storage_cache["checked_at"]},
        )
    return {"status": "ok", "checked_at": _storage_cache["checked_at"]}


@router.get("/health/services")
def health_services():
    """E-fixes. The outside map services, from the last REAL attempt in this
    API process — nothing is sent to fill this answer. `state` is
    `reachable`, `not_reachable` or `not_tried`; `detail` says what the last
    attempt met (busy, unreadable). No login, like `/health/storage`: it
    causes no traffic and names only public hosts."""
    last = osm_hospitals.last_attempt()
    if last is None:
        state, detail, at = "not_tried", None, None
    else:
        state = "reachable" if last["reachable"] else "not_reachable"
        detail = osm_hospitals.SENTENCES[last["kind"]] if last["kind"] else None
        at = last["at"]
    return {
        "services": [
            {
                "key": "hospitals",
                "name": "Map services: hospitals (Overpass)",
                "state": state,
                "detail": detail,
                "checked_at": at,
                "hosts": [urlsplit(u).hostname for u in osm_hospitals.urls()],
            }
        ]
    }


def _smoke_page(now: str) -> str:
    """A self-contained A4 page. No external CSS, no images, by design —
    Gotenberg has no route back to this API (see services/pdf_service.py).
    """
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <title>FilmBill PDF OK</title>
    <style>
      @page {{ size: A4; }}
      body {{ font-family: Helvetica, Arial, sans-serif; margin: 0; }}
      h1 {{ font-size: 28pt; margin: 0 0 12pt; }}
      p {{ font-size: 12pt; color: #333; margin: 0 0 6pt; }}
    </style>
  </head>
  <body>
    <h1>FilmBill PDF OK</h1>
    <p>Rendered at {escape(now)}</p>
    <p>Gotenberg Chromium HTML route, A4.</p>
  </body>
</html>"""


@router.get("/health/pdf")
def health_pdf(current_user: User = Depends(get_current_user)):
    """Render a fixed page through Gotenberg and return the PDF.

    Superadmin-only: it is a deployment check, and an unauthenticated one
    would be a free way to make this instance do CPU work on demand.

    This is the only PDF code in P0a. Real document rendering arrives in P2
    and goes through the same services/pdf_service.py.
    """
    if current_user.role != UserGlobalRole.superadmin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only admins can run the PDF smoke check",
        )

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    try:
        pdf = render_html_to_pdf(_smoke_page(now))
    except PdfRenderError as exc:
        # 502: this endpoint is fine, its dependency is not. A 500 would
        # point the reader at the wrong container.
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'inline; filename="filmbill-pdf-smoke.pdf"',
            "Cache-Control": "no-store",
        },
    )


# ─── M1: mail ───────────────────────────────────────────────────────────────

#: How far back "Last failure" looks.
MAIL_FAILURE_WINDOW_DAYS = 7

#: The queue the login codes go through. A worker that consumes it is the
#: mail worker, whatever it is called.
MAIL_QUEUE = "email_high"


def mail_worker_state():
    """Ask Celery which workers are up and what they consume.

    `inspect().active_queues()` rather than `ping()`: every worker answers a
    ping, and a document worker that is up says nothing about the mail
    worker. One second's timeout — this is a status screen, not a probe.
    Returns `(alive, worker_names, detail)`.
    """
    from ..tasks.celery_app import celery_app

    try:
        replies = celery_app.control.inspect(timeout=1.0).active_queues() or {}
    except Exception as exc:  # broker unreachable
        return False, [], f"The queue (Redis) could not be reached: {exc}"
    names = sorted(
        name
        for name, queues in replies.items()
        if any((q or {}).get("name") == MAIL_QUEUE for q in (queues or []))
    )
    if not names:
        return False, [], "No worker answered for the mail queue."
    return True, names, None


@router.get("/health/mail", response_model=MailStatus)
def health_mail(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Is mail working: the worker, the last mail, the last failure (M1).

    Admin only, and 404 for anyone else — like the other M1 routes.
    """
    if current_user.role != UserGlobalRole.superadmin:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    from ..models.email_settings import EmailSettings
    from ..models.mail_log import MailLog
    from ..services.email_config import resolve_mail_config
    from ..services.mail_log import transport_label

    alive, names, detail = mail_worker_state()
    now = datetime.now(timezone.utc)

    last_mail = db.query(MailLog).order_by(MailLog.created_at.desc(), MailLog.id.desc()).first()
    last_failure = (
        db.query(MailLog)
        .filter(
            MailLog.status == "failed",
            MailLog.updated_at >= now - timedelta(days=MAIL_FAILURE_WINDOW_DAYS),
        )
        .order_by(MailLog.updated_at.desc(), MailLog.id.desc())
        .first()
    )
    # The worker writes `sent`/`failed` on rows that carry a task id; the
    # newest of those is the last moment it was seen doing work.
    seen = (
        db.query(MailLog.updated_at)
        .filter(MailLog.task_id.isnot(None), MailLog.status.in_(("sent", "failed")))
        .order_by(MailLog.updated_at.desc())
        .first()
    )
    config = resolve_mail_config(db.query(EmailSettings).first())
    return MailStatus(
        worker=MailWorkerState(alive=alive, workers=names, detail=detail, checked_at=now),
        worker_last_seen_at=seen[0] if seen else None,
        last_mail=MailLogEntry.model_validate(last_mail) if last_mail else None,
        last_failure=MailLogEntry.model_validate(last_failure) if last_failure else None,
        transport=transport_label(config),
        effective_smtp_host=config.smtp_host if config.provider == "smtp" else None,
    )
