"""Liveness and dependency smoke checks."""

import time
from datetime import datetime, timezone
from html import escape
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse, Response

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
