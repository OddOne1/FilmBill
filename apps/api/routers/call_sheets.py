"""Call sheets (C1): a project's sheets, the editor's data, release and log.

**Permissions.** `callsheets.view` (owner, admin, producer) reads a sheet,
its resolved data, its preview, its revisions and their PDFs and the log;
`callsheets.edit` (the same roles today) changes it, releases a revision and
marks one sent. A missing permission is a 404 (rule 6), and so is a sheet,
project, strip, layout or theme of another company.

**One renderer.** `POST /call-sheets/{id}/preview` returns the HTML the
engine renders for what is on the editor's screen, with the production's
REAL data; `POST …/preview/pdf` sends that same string to Gotenberg (both get
it from `_rendering`). Both carry a DRAFT mark; a released PDF does not.

**No DELETE route, and none for revisions at all.** A sheet is archived; a
revision is append-only (a database trigger refuses UPDATE and DELETE), and
there is no route that could change one: its PDF link always serves the
bytes stored at release.
"""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL, Membership, require
from ..models.call_sheet import CallSheet, CallSheetRevision
from ..schemas.call_sheet import (
    ApprovalPerson,
    ApprovalPreview,
    ApprovalRequest,
    ApprovalSummary,
    CallSheetCreate,
    CallSheetEmailRequest,
    CallSheetDuplicate,
    CallSheetEventResponse,
    CallSheetDeleted,
    CallSheetList,
    CallSheetPreviewRequest,
    CallSheetPreviewResponse,
    CallSheetResponse,
    CallSheetRows,
    CallSheetSummary,
    CallSheetUpdate,
    ChangesResponse,
    EmailQueued,
    EventList,
    HideRequest,
    MarkSentRequest,
    OverrideReset,
    OverrideSet,
    PdfLink,
    ReleaseRequest,
    ResolvedResponse,
    ResolvedWarning,
    RevisionDetail,
    RevisionList,
    RevisionSummary,
    StripDay,
    WeatherRefresh,
    WeatherSettings,
    ProjectWeatherResponse,
    ProjectWeatherUpdate,
)
from ..schemas.quote import EarlierSend, EmailDraft, EmailSuggestion
from ..models.call_sheet_approval import CallSheetApproval, CallSheetDelivery
from ..billing.documents.callsheet import weather as wx
from ..services import audit, callsheet_approval_service as approvals, callsheet_email_service as email_service, callsheet_service as service, weather_client, weather_service
from ..services.document_pdf import pdf_from_rendered
from ..services.pdf_service import PdfRenderError
from .files import proxy_url_for

router = APIRouter(tags=["call-sheets"])

can_view = require("callsheets.view")
can_edit = require("callsheets.edit")
can_approve = require("callsheets.approve")

MAX_BODY = 1024 * 1024
PDF_FAILED = (
    "The PDF could not be made because the PDF service did not answer. "
    "Try again in a minute; if it keeps failing, tell your administrator."
)


def _not_found():
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)


def _bounded(request: Request) -> None:
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_BODY:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="This call sheet is too large to save. Remove some blocks or shorten the free text.",
        )


def _run(db: Session, call):
    try:
        result = call()
    except service.CallSheetConflict as error:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from None
    except service.CallSheetError as error:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None
    except PdfRenderError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=PDF_FAILED) from None
    except LookupError:
        db.rollback()
        _not_found()
    db.commit()
    return result


def _actor(request: Request, membership: Membership) -> audit.Actor:
    return audit.actor_from(request, membership=membership)


def _sheet(db: Session, membership: Membership, sheet_id: uuid.UUID) -> CallSheet:
    row = service.sheet(db, membership, sheet_id)
    if row is None:
        _not_found()
    return row


def _revision(db: Session, row: CallSheet, number: int) -> CallSheetRevision:
    found = service.revision(db, row, number)
    if found is None:
        _not_found()
    return found


def _approval_summary(db: Session, approval: Optional[CallSheetApproval], names: dict) -> Optional[ApprovalSummary]:
    if approval is None or approval.stopped_at is not None:
        return None
    counts = {"queued": 0, "sent": 0, "failed": 0}
    for state, in db.query(CallSheetDelivery.state).filter(CallSheetDelivery.approval_id == approval.id):
        counts[state] = counts.get(state, 0) + 1
    return ApprovalSummary(
        state=approvals.state_of(approval),
        send_mode=approval.send_mode,
        approved_at=approval.approved_at,
        approved_by_name=names.get(approval.approved_by),
        due_at=approval.due_at if approval.queued_at is None else None,
        mails_queued=counts["queued"],
        mails_sent=counts["sent"],
        mails_failed=counts["failed"],
    )


def _revision_summary(rev: CallSheetRevision, names: dict, approval: Optional[ApprovalSummary] = None) -> RevisionSummary:
    return RevisionSummary(
        number=rev.number,
        released_at=rev.released_at,
        released_by_name=names.get(rev.released_by),
        note=rev.note,
        changes=list(rev.changes or []),
        pdf_bytes=rev.pdf_bytes,
        pdf_sha256=rev.pdf_sha256,
        approval=approval,
    )


def _approval_of(db: Session, row: CallSheet, rev: CallSheetRevision, names: dict) -> Optional[ApprovalSummary]:
    return _approval_summary(db, approvals.live_approval(db, rev), names)


def _summaries(db: Session, membership: Membership, rows: list[CallSheet]) -> list[CallSheetSummary]:
    latest = service.latest_revisions(db, membership.company_id, [r.id for r in rows])
    names = service.user_names(db, [r.released_by for r in latest.values()])
    live = {
        a.revision_id: a
        for a in db.query(CallSheetApproval).filter(
            CallSheetApproval.company_id == membership.company_id,
            CallSheetApproval.call_sheet_id.in_([r.id for r in rows] or [uuid.uuid4()]),
            CallSheetApproval.stopped_at.is_(None),
        )
    }
    names.update(service.user_names(db, [a.approved_by for a in live.values()]))
    strips = {}
    for row in rows:
        if row.block_id not in strips:
            strips[row.block_id] = service.strip_name(service.strip_of(db, row))
    out = []
    for row in rows:
        rev = latest.get(row.id)
        published = approvals.published(db, row)
        out.append(
            CallSheetSummary(
                id=row.id,
                project_id=row.project_id,
                block_id=row.block_id,
                strip_name=strips[row.block_id],
                name=row.name,
                language=row.language,
                days=row.days or [],
                include_scheduled=row.include_scheduled,
                is_active=row.is_active,
                draft_version=row.draft_version,
                latest_revision=_revision_summary(rev, names, _approval_summary(db, live.get(rev.id), names)) if rev else None,
                approved_revision=published[0].number if published else None,
                draft_changed=bool(rev) and rev.draft_version != row.draft_version,
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
        )
    return out


def _response(db: Session, membership: Membership, row: CallSheet) -> CallSheetResponse:
    db.refresh(row)
    summary = _summaries(db, membership, [row])[0]
    days = service.strip_days(db, service.strip_of(db, row))
    return CallSheetResponse(
        **summary.model_dump(),
        page=row.page or {},
        rows=row.rows or [],
        overrides=row.overrides or {},
        theme_id=row.theme_id,
        source_layout_id=row.source_layout_id,
        schema_version=row.schema_version,
        strip_days=[StripDay(date=d.date, type=d.type) for d in days],
        weather_settings=row.weather_settings,
        weather_effective=wx.effective_settings(
            row.weather_settings, service.project(db, membership, row.project_id).weather_settings
        ),
    )


# ─── a project's sheets ─────────────────────────────────────────────────────


@router.get("/projects/{project_id}/call-sheets", response_model=CallSheetList)
def list_call_sheets(
    project_id: uuid.UUID,
    include_archived: bool = Query(default=False),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    project = service.project(db, membership, project_id)
    if project is None:
        _not_found()
    rows = service.sheets(db, membership, project, include_archived=include_archived)
    return CallSheetList(call_sheets=_summaries(db, membership, rows))


@router.post("/projects/{project_id}/call-sheets", response_model=CallSheetResponse, status_code=status.HTTP_201_CREATED)
def create_call_sheet(
    project_id: uuid.UUID,
    body: CallSheetCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """A new sheet for one strip and its days (all working days when none
    are given), from a company sheet layout or the standard call sheet."""
    project = service.project(db, membership, project_id)
    if project is None:
        _not_found()
    payload = body.model_dump()
    row = _run(db, lambda: service.create_sheet(db, membership, project, payload, actor=_actor(request, membership)))
    return _response(db, membership, row)


def _project_weather(row) -> ProjectWeatherResponse:
    return ProjectWeatherResponse(
        own=row.weather_settings,
        effective=wx.effective_settings(None, row.weather_settings),
        configured=weather_client.configured(),
    )


@router.get("/projects/{project_id}/weather-settings", response_model=ProjectWeatherResponse)
def read_project_weather(project_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    """What the weather on this project's call sheets shows."""
    project = service.project(db, membership, project_id)
    if project is None:
        _not_found()
    return _project_weather(project)


@router.put("/projects/{project_id}/weather-settings", response_model=ProjectWeatherResponse)
def set_project_weather(
    project_id: uuid.UUID,
    body: ProjectWeatherUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """The project's default; a call sheet with its own settings keeps them."""
    project = service.project(db, membership, project_id)
    if project is None:
        _not_found()
    value = body.settings.model_dump() if body.settings is not None else None
    _run(db, lambda: service.set_project_weather(db, project, value, actor=_actor(request, membership)))
    return _project_weather(project)


@router.post("/call-sheets/{sheet_id}/weather/refresh", response_model=WeatherRefresh)
def refresh_weather(sheet_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    """Fetch a newer forecast for the sheet if the stored one is old. The
    editor calls this while it is open; nothing else fetches weather."""
    row = _sheet(db, membership, sheet_id)
    if not row.is_active:
        return WeatherRefresh(configured=weather_client.configured(), updated=False, failed=False)
    result = weather_service.refresh(db, row, wanted=service.weather_wanted)
    return WeatherRefresh(configured=result.configured, updated=result.updated, failed=result.failed)


# ─── one sheet ──────────────────────────────────────────────────────────────


@router.get("/call-sheets/{sheet_id}", response_model=CallSheetResponse)
def read_call_sheet(sheet_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    return _response(db, membership, _sheet(db, membership, sheet_id))


@router.patch("/call-sheets/{sheet_id}", response_model=CallSheetResponse)
def update_call_sheet(
    sheet_id: uuid.UUID,
    body: CallSheetUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    row = _sheet(db, membership, sheet_id)
    changes = body.model_dump(exclude_unset=True)
    _run(db, lambda: service.update_sheet(db, membership, row, changes, actor=_actor(request, membership)))
    return _response(db, membership, row)


@router.put("/call-sheets/{sheet_id}/rows", response_model=CallSheetResponse)
def put_call_sheet_rows(
    sheet_id: uuid.UUID,
    body: CallSheetRows,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """The sheet's own layout, checked by D1's engine (R1, widths, depth)."""
    _bounded(request)
    row = _sheet(db, membership, sheet_id)
    payload = body.model_dump(mode="json")
    _run(
        db,
        lambda: service.put_rows(
            db, membership, row, payload.get("page"), payload["rows"],
            expected=body.expected_version, actor=_actor(request, membership),
        ),
    )
    return _response(db, membership, row)


@router.post("/call-sheets/{sheet_id}/duplicate", response_model=CallSheetResponse, status_code=status.HTTP_201_CREATED)
def duplicate_call_sheet(
    sheet_id: uuid.UUID,
    body: CallSheetDuplicate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    row = _sheet(db, membership, sheet_id)
    copy = _run(db, lambda: service.duplicate_sheet(db, membership, row, body.name, actor=_actor(request, membership)))
    return _response(db, membership, copy)


@router.post("/call-sheets/{sheet_id}/archive", response_model=CallSheetResponse)
def archive_call_sheet(sheet_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    row = _sheet(db, membership, sheet_id)
    _run(db, lambda: service.archive_sheet(db, row, actor=_actor(request, membership)))
    return _response(db, membership, row)


@router.post("/call-sheets/{sheet_id}/discard", response_model=CallSheetDeleted)
def discard_call_sheet(sheet_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    """Delete a call sheet that was never released. A released one is a 409:
    the crew may hold a copy, so it is archived instead."""
    row = _sheet(db, membership, sheet_id)
    gone = CallSheetDeleted(id=row.id, project_id=row.project_id)
    _run(db, lambda: service.discard_sheet(db, row, actor=_actor(request, membership)))
    return gone


@router.post("/call-sheets/{sheet_id}/restore", response_model=CallSheetResponse)
def restore_call_sheet(sheet_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    row = _sheet(db, membership, sheet_id)
    _run(db, lambda: service.restore_sheet(db, row, actor=_actor(request, membership)))
    return _response(db, membership, row)


# ─── overrides ──────────────────────────────────────────────────────────────


@router.post("/call-sheets/{sheet_id}/overrides", response_model=CallSheetResponse)
def set_override(
    sheet_id: uuid.UUID,
    body: OverrideSet,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Type over a bound value. It wins on every resolve and is marked."""
    row = _sheet(db, membership, sheet_id)
    _run(
        db,
        lambda: service.set_override(
            db, row, body.block_id, body.key, body.field, body.value,
            expected=body.expected_version, actor=_actor(request, membership),
        ),
    )
    return _response(db, membership, row)


@router.post("/call-sheets/{sheet_id}/overrides/reset", response_model=CallSheetResponse)
def reset_override(
    sheet_id: uuid.UUID,
    body: OverrideReset,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Reset: the bound value comes back."""
    row = _sheet(db, membership, sheet_id)
    _run(
        db,
        lambda: service.reset_override(
            db, row, body.block_id, body.key, body.field, expected=body.expected_version, actor=_actor(request, membership)
        ),
    )
    return _response(db, membership, row)


@router.post("/call-sheets/{sheet_id}/hide", response_model=CallSheetResponse)
def hide(
    sheet_id: uuid.UUID,
    body: HideRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Hide (or show again) a person, their phone or their email. Hidden
    means removed from the data: not in the HTML, the PDF or a revision."""
    row = _sheet(db, membership, sheet_id)
    _run(
        db,
        lambda: service.hide(
            db, row, body.block_id, body.key, body.what, body.hidden,
            expected=body.expected_version, actor=_actor(request, membership),
        ),
    )
    return _response(db, membership, row)


# ─── the data and the preview ───────────────────────────────────────────────


@router.get("/call-sheets/{sheet_id}/resolved", response_model=ResolvedResponse)
def resolved(sheet_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    """What every block shows, from the system, with the overrides applied
    and marked, and the warnings (never refusals)."""
    row = _sheet(db, membership, sheet_id)
    result = service.resolve_call_sheet(db, row)
    return ResolvedResponse(
        language=result.language,
        days=result.days,
        data=result.data,
        warnings=[ResolvedWarning(message=w.message, block_id=w.block_id) for w in result.warnings],
    )


def _rendering(db: Session, membership: Membership, row: CallSheet, body: CallSheetPreviewRequest) -> service.Rendering:
    """The ONE place both preview routes get their page from."""
    payload = body.model_dump(mode="json")
    try:
        return service.render(
            db, membership, row,
            page=payload.get("page"), rows=payload.get("rows"), theme_id=body.theme_id, draft=True,
        )
    except service.CallSheetError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None
    except LookupError:
        _not_found()


@router.post("/call-sheets/{sheet_id}/preview", response_model=CallSheetPreviewResponse)
def preview(
    sheet_id: uuid.UUID,
    body: CallSheetPreviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    """The HTML for what is on screen, with the real data. This string IS
    the preview PDF's page."""
    _bounded(request)
    row = _sheet(db, membership, sheet_id)
    rendering = _rendering(db, membership, row, body)
    warnings = list(dict.fromkeys([w.message for w in rendering.resolved.warnings] + rendering.rendered.warnings))
    return CallSheetPreviewResponse(html=rendering.rendered.html, warnings=warnings)


@router.post("/call-sheets/{sheet_id}/preview/pdf", responses={200: {"content": {"application/pdf": {}}}})
def preview_pdf(
    sheet_id: uuid.UUID,
    body: CallSheetPreviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    _bounded(request)
    row = _sheet(db, membership, sheet_id)
    rendering = _rendering(db, membership, row, body)
    try:
        pdf = pdf_from_rendered(rendering.rendered)
    except PdfRenderError:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=PDF_FAILED) from None
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="call-sheet-draft.pdf"', "Cache-Control": "no-store"},
    )


# ─── release, revisions, the log ────────────────────────────────────────────


@router.get("/call-sheets/{sheet_id}/changes", response_model=ChangesResponse)
def changes(sheet_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    """The live draft against the last released revision, as sentences."""
    row = _sheet(db, membership, sheet_id)
    try:
        base, changed = service.changes(db, membership, row)
    except service.CallSheetError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None
    except LookupError:
        _not_found()
    return ChangesResponse(
        base_revision=base,
        sentences=[sentence for _block, sentence in changed],
        changed_blocks=list(dict.fromkeys(block for block, _sentence in changed)),
    )


@router.post("/call-sheets/{sheet_id}/release", response_model=RevisionDetail, status_code=status.HTTP_201_CREATED)
def release(
    sheet_id: uuid.UUID,
    body: ReleaseRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Revision n: the PDF is made and stored, the resolved document is
    kept as it was printed, and the sheet stays editable as the next draft."""
    row = _sheet(db, membership, sheet_id)
    rev = _run(
        db,
        lambda: service.release(db, membership, row, body.note, expected=body.expected_version, actor=_actor(request, membership)),
    )
    names = service.user_names(db, [rev.released_by])
    return RevisionDetail(**_revision_summary(rev, names).model_dump(), snapshot=rev.snapshot)


@router.get("/call-sheets/{sheet_id}/revisions", response_model=RevisionList)
def list_revisions(sheet_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    row = _sheet(db, membership, sheet_id)
    revs = service.revisions(db, row)
    live = approvals.approvals_by_revision(db, row)
    names = service.user_names(db, [r.released_by for r in revs] + [a.approved_by for a in live.values()])
    return RevisionList(revisions=[_revision_summary(r, names, _approval_summary(db, live.get(r.id), names)) for r in revs])


@router.get("/call-sheets/{sheet_id}/revisions/{number}", response_model=RevisionDetail)
def read_revision(sheet_id: uuid.UUID, number: int, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    """Revision n as it was printed: the stored snapshot, never re-resolved."""
    row = _sheet(db, membership, sheet_id)
    rev = _revision(db, row, number)
    live = approvals.live_approval(db, rev)
    names = service.user_names(db, [rev.released_by, live.approved_by if live else None])
    return RevisionDetail(**_revision_summary(rev, names, _approval_summary(db, live, names)).model_dump(), snapshot=rev.snapshot)


@router.get("/call-sheets/{sheet_id}/revisions/{number}/pdf", response_model=PdfLink)
def revision_pdf(
    sheet_id: uuid.UUID,
    number: int,
    request: Request,
    log_download: bool = True,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    """A 10-minute link to the PDF stored at release. Logged as downloaded
    (the review window passes `log_download=false` to look without logging)."""
    # The link is a path on this API (`/files/object`), not a presigned bucket
    # address: that is the LAN's, and the Cloudflare Tunnel's https page cannot
    # use it. (Not in the docstring: it is the OpenAPI description, and the
    # generated types would change with it.)
    row = _sheet(db, membership, sheet_id)
    rev = _revision(db, row, number)
    key, filename = _run(db, lambda: service.download_target(db, row, rev, actor=_actor(request, membership), log_download=log_download))
    return PdfLink(url=proxy_url_for(key, expires_hours=10 / 60, download_filename=filename))


@router.post("/call-sheets/{sheet_id}/revisions/{number}/mark-sent", response_model=CallSheetEventResponse, status_code=status.HTTP_201_CREATED)
def mark_sent(
    sheet_id: uuid.UUID,
    number: int,
    body: MarkSentRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Confirmation by hand (no e-mail is sent): who it went to, and how."""
    row = _sheet(db, membership, sheet_id)
    rev = _revision(db, row, number)
    entry = _run(db, lambda: service.mark_sent(db, row, rev, body.model_dump(), actor=_actor(request, membership)))
    names = service.user_names(db, [entry.actor])
    return CallSheetEventResponse(
        kind=entry.kind, at=entry.at, actor_name=names.get(entry.actor), revision_number=rev.number, payload=entry.payload or {}
    )


@router.get("/call-sheets/{sheet_id}/revisions/{number}/email-draft", response_model=EmailDraft)
def email_draft(sheet_id: uuid.UUID, number: int, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    """The review window's starting point: the strip's booked crew with an
    email, the wording, the attachment. Sends nothing, writes nothing."""
    row = _sheet(db, membership, sheet_id)
    rev = _revision(db, row, number)
    data = _run(db, lambda: email_service.compose(db, membership, row, rev))
    return EmailDraft(
        **{**data, "suggestions": [EmailSuggestion(**s) for s in data["suggestions"]],
           "earlier": [EarlierSend(**e) for e in data["earlier"]]},
    )


@router.post("/call-sheets/{sheet_id}/revisions/{number}/send-email", response_model=EmailQueued, status_code=status.HTTP_202_ACCEPTED)
def send_email(
    sheet_id: uuid.UUID,
    number: int,
    body: CallSheetEmailRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Queue revision n's stored PDF, one message per address. Answers at
    once; the release log gets a "sent via email" line when the mail server
    takes each message."""
    from ..tasks.celery_app import send_task_safe
    from ..tasks.email_tasks import send_call_sheet_email

    row = _sheet(db, membership, sheet_id)
    rev = _revision(db, row, number)
    if body.cc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A call sheet is sent to each address on its own, so there is no Cc. Add the address to To instead.",
        )
    jobs = _run(
        db,
        lambda: email_service.queue(
            db, membership, row, rev, to=body.to, subject=body.subject, body=body.body,
            copy_to_me=body.copy_to_me, send_again=body.send_again, actor=_actor(request, membership),
        ),
    )
    # After the commit: the worker must find the revision as it was checked.
    for job in jobs:
        send_task_safe(send_call_sheet_email, job["to"], **job)
    return EmailQueued(queued=len(jobs))


def _person(entry: dict) -> ApprovalPerson:
    return ApprovalPerson(
        assignment_id=entry["assignment_id"], party_id=entry["party_id"], name=entry["name"],
        role_name=entry["role_name"], address=entry["address"], reason=entry["reason"],
    )


def _schedule(approval_id: uuid.UUID, delay_seconds: float) -> None:
    """Hand the approval to the worker for its time. If the broker is down the beat net picks it up."""
    from ..tasks.callsheet_tasks import run_approval_task

    try:
        run_approval_task.apply_async(args=[str(approval_id)], countdown=max(0, int(delay_seconds)))
    except Exception:  # noqa: BLE001 - the five-minute net runs it anyway
        import logging

        logging.getLogger(__name__).warning("Could not schedule call sheet approval %s", approval_id, exc_info=True)


@router.get("/call-sheets/{sheet_id}/revisions/{number}/approve/preview", response_model=ApprovalPreview)
def approve_preview(
    sheet_id: uuid.UUID, number: int, db: Session = Depends(get_db), membership: Membership = Depends(can_approve)
):
    """The Approve window's starting point: who will be mailed, who will not and why, what changed, the wording. Writes nothing."""
    row = _sheet(db, membership, sheet_id)
    rev = _revision(db, row, number)
    data = _run(db, lambda: approvals.compose(db, membership, row, rev))
    who = data["recipients"]
    names = service.user_names(db, [data["existing"].approved_by] if data["existing"] else [])
    return ApprovalPreview(
        to=[_person(e) for e in who.to],
        no_email=[_person(e) for e in who.no_email],
        no_updates=[_person(e) for e in who.no_updates],
        subject=data["subject"], body=data["body"], language=data["language"], grace_minutes=data["grace_minutes"],
        changes=data["changes"], attachment_name=data["attachment_name"], attachment_bytes=data["attachment_bytes"],
        approval=_approval_summary(db, data["existing"], names),
    )


@router.post("/call-sheets/{sheet_id}/revisions/{number}/approve", response_model=ApprovalSummary, status_code=status.HTTP_201_CREATED)
def approve(
    sheet_id: uuid.UUID,
    number: int,
    body: ApprovalRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_approve),
):
    """Approve revision n: its stored PDF may now go to the crew who said yes by link, after the grace
    period, at a chosen time, or not at all (approve only)."""
    from datetime import datetime, timezone

    row = _sheet(db, membership, sheet_id)
    rev = _revision(db, row, number)
    approval = _run(
        db,
        lambda: approvals.approve(
            db, membership, row, rev, mode=body.send, send_at=body.send_at, subject=body.subject, body=body.body,
            actor=_actor(request, membership),
        ),
    )
    if approval.send_mode != "none":
        _schedule(approval.id, (approval.due_at - datetime.now(timezone.utc)).total_seconds())
    names = service.user_names(db, [approval.approved_by])
    return _approval_summary(db, approval, names)


@router.post("/call-sheets/{sheet_id}/revisions/{number}/approve/stop", response_model=CallSheetEventResponse)
def approve_stop(
    sheet_id: uuid.UUID,
    number: int,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_approve),
):
    """Take the approval back while it still waits. After the mails are queued there is no stop."""
    row = _sheet(db, membership, sheet_id)
    rev = _revision(db, row, number)
    _run(db, lambda: approvals.stop(db, row, rev, actor=_actor(request, membership)))
    entry = service.events(db, row)[0]
    names = service.user_names(db, [entry.actor])
    return CallSheetEventResponse(
        kind=entry.kind, at=entry.at, actor_name=names.get(entry.actor), revision_number=rev.number, payload=entry.payload or {}
    )


@router.get("/call-sheets/{sheet_id}/events", response_model=EventList)
def list_events(sheet_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    row = _sheet(db, membership, sheet_id)
    entries = service.events(db, row)
    names = service.user_names(db, [e.actor for e in entries])
    numbers = {r.id: r.number for r in service.revisions(db, row)}
    return EventList(
        events=[
            CallSheetEventResponse(
                kind=e.kind,
                at=e.at,
                actor_name=names.get(e.actor),
                revision_number=numbers.get(e.revision_id) if e.revision_id else None,
                payload=e.payload or {},
            )
            for e in entries
        ]
    )
