"""The document vault (V1, docs/design/document-vault.md).

**Permissions.** `vault.view` (every role) opens the routes; what a person
sees and may change is decided **per folder** by `vault_service.Access`: owner
and admin open everything, a restricted folder only its list, and staff and the
tax advisor only what is shared with them by name. A folder the caller may not
open answers 404, like a folder of another company, a missing permission and a
document in such a folder (rule 6). Writes need `vault.edit` and edit rights on
the folder; who may open a restricted folder, and the trash, need
`vault.manage` (owner and admin).

**No DELETE of a stored document.** `DELETE /vault/files/{id}` moves it to the
trash; the bytes stay in the store.
"""

from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from botocore.exceptions import BotoCoreError, ClientError
from fastapi.concurrency import run_in_threadpool
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL, Membership, require
from ..models.audit import AuditEvent
from ..models.company import CompanyMembership, CompanyRole
from ..models.party import Party
from ..models.project import Project, ProjectStop
from ..models.user import User
from ..models.vault import DEFAULT_REMINDER_DAYS, VaultFile, VaultFileVersion, VaultFolder, VaultKind
from ..schemas.vault import (
    AccessEntryOut,
    AccessPut,
    DuplicateOut,
    FileDetail,
    FileOut,
    FileUpdate,
    FolderCreate,
    FolderDetail,
    FolderList,
    FolderOut,
    FolderUpdate,
    KindCreate,
    KindList,
    KindOut,
    KindUpdate,
    LinkOut,
    PathItem,
    PeopleOut,
    PersonOut,
    ScannerStatus,
    SearchOut,
    TrashOut,
    UploadOut,
    FileVersionOut,
    VersionUpdate,
)
from ..services import audit
from ..services import vault_expiry_service, vault_kind_service, virus_scan_service
from ..services import vault_service as service
from ..services.permissions import VAULT_BASELINE_ROLES, scoped
from ..schemas.quote import EmailDraft, SendEmailRequest
from ..services import page_email_service as pages
from . import page_email_common as mail
from . import quotes as base

router = APIRouter(tags=["vault"])

can_view = require("vault.view")
can_edit = require("vault.edit")
can_manage = require("vault.manage")

STORE_DOWN = "The document store did not answer. Try again in a moment; nothing was saved."
log = logging.getLogger(__name__)


def _404():
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)


def _run(db: Session, call):
    """`base._run`, plus a sentence when the object store itself fails."""
    try:
        return base._run(db, call)
    except (BotoCoreError, ClientError):
        db.rollback()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=STORE_DOWN) from None


# ─── Looking things up (every one answers 404 for what the caller may not open) ───


def _access(db: Session, membership: Membership) -> service.Access:
    return service.Access.build(db, membership)


def _folder(access: service.Access, folder_id: uuid.UUID, *, edit: bool = False) -> VaultFolder:
    folder = access.by_id.get(folder_id)
    level = access.level(folder)
    if folder is None or level is None or (edit and not access.can_edit(folder)):
        _404()
    return folder


def _file(db: Session, membership: Membership, access: service.Access, file_id: uuid.UUID, *, edit: bool = False, trashed_ok: bool = False) -> VaultFile:
    row = service.get_file(db, membership, file_id)
    if row is None or (row.deleted_at is not None and not trashed_ok):
        _404()
    folder = access.by_id.get(row.folder_id)
    # A trashed document's folder may have been archived since; owner and admin still see it in the trash.
    if folder is None:
        if not (trashed_ok and membership.role in (CompanyRole.owner, CompanyRole.admin)):
            _404()
    elif access.level(folder) is None or (edit and not access.can_edit(folder)):
        _404()
    return row


# ─── Response builders ──────────────────────────────────────────────────────


def _names(db: Session, membership: Membership, folders: list[VaultFolder]) -> dict[uuid.UUID, str]:
    """Current names of the folders the system names itself (a project root follows its project)."""
    out: dict[uuid.UUID, str] = {}
    project_ids = {f.project_id for f in folders if f.kind == "project_root" and f.project_id}
    stop_ids = {f.stop_id for f in folders if f.kind == "stop_root" and f.stop_id}
    projects = {p.id: p for p in scoped(db.query(Project), membership).filter(Project.id.in_(project_ids))} if project_ids else {}
    stops = {s.id: s for s in scoped(db.query(ProjectStop), membership).filter(ProjectStop.id.in_(stop_ids))} if stop_ids else {}
    for f in folders:
        if f.kind == "project_root" and f.project_id in projects:
            out[f.id] = service.project_root_name(projects[f.project_id])
        elif f.kind == "stop_root" and f.stop_id in stops:
            out[f.id] = stops[f.stop_id].name
        else:
            out[f.id] = f.name
    return out


def _folder_outs(db: Session, membership: Membership, access: service.Access, folders: list[VaultFolder]) -> list[FolderOut]:
    counts = service.file_counts(db, membership)
    expiry = service.expiry_counts(db, membership, {f.id for f in folders})
    names = _names(db, membership, folders)
    out = []
    for f in folders:
        level = access.level(f)
        if level is None:
            continue
        parent_open = f.parent_id is not None and access.level_of(f.parent_id) is not None
        e = expiry.get(f.id, {})
        out.append(
            FolderOut(
                id=f.id, parent_id=f.parent_id, kind=f.kind, name=names[f.id], template_key=f.template_key, project_id=f.project_id,
                stop_id=f.stop_id, restricted=f.restricted, level=level, entry_point=not parent_open,
                file_count=counts.get(f.id, 0), expired_count=e.get("expired", 0), soon_count=e.get("soon", 0), position=f.position,
            )
        )
    return out


def _sorted(folders: list[VaultFolder]) -> list[VaultFolder]:
    return sorted(folders, key=lambda f: (f.position, f.name.lower()))


def _people_names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return {u.id: u.name for u in db.query(User).filter(User.id.in_(ids))}


def _file_outs(
    db: Session, membership: Membership, access: service.Access, files: list[VaultFile], *, with_where: bool = False
) -> list[FileOut]:
    versions = service.versions_of(db, [f.id for f in files])
    people = _people_names(db, {v.uploaded_by for vs in versions.values() for v in vs if v.uploaded_by})
    owners = _people_names(db, {f.owner_user_id for f in files if f.owner_user_id})
    party_ids = {f.party_id for f in files if f.party_id}
    parties = {p.id: p.name for p in scoped(db.query(Party), membership).filter(Party.id.in_(party_ids))} if party_ids else {}
    project_ids = {access.by_id[f.folder_id].project_id for f in files if f.folder_id in access.by_id and access.by_id[f.folder_id].project_id}
    by_project, by_stop = vault_expiry_service.last_shoot_days(db, membership.company_id, project_ids)
    out = []
    for f in files:
        vs = versions[f.id]
        if not vs:  # pragma: no cover - a file is made with its first version
            continue
        v = vs[-1]
        folder = access.by_id.get(f.folder_id)
        ext = v.s3_key.rsplit(".", 1)[-1]
        out.append(
            FileOut(
                id=f.id, folder_id=f.folder_id, name=f.name, kind=f.kind, party_id=f.party_id, party_name=parties.get(f.party_id),
                tags=list(f.tags or []), notes=f.notes, version_no=v.version_no, size_bytes=v.size_bytes, content_type=v.content_type,
                valid_from=v.valid_from, expires_on=v.expires_on, expiry_state=service.expiry_state(v, file=f),
                no_longer_needed=f.no_longer_needed, owner_user_id=f.owner_user_id, owner_name=owners.get(f.owner_user_id),
                ends_before_shoot=None if f.no_longer_needed else vault_expiry_service.ends_before_shoot(v.expires_on, folder, by_project, by_stop),
                thumb_url=service.link_for(v, download=False, thumb=True) if v.thumb_key and f.deleted_at is None else None,
                previewable=ext in service.INLINE_EXTS, uploaded_by=people.get(v.uploaded_by), created_at=f.created_at,
                updated_at=f.updated_at, deleted_at=f.deleted_at, folder_name=folder.name if (with_where and folder) else None,
                project_id=folder.project_id if folder else None, can_edit=bool(folder and access.can_edit(folder) and f.deleted_at is None),
                can_download=bool(folder and access.can_edit(folder)),
            )
        )
    return out


def _path(db: Session, membership: Membership, access: service.Access, folder: VaultFolder) -> list[PathItem]:
    chain = access.chain(folder)
    names = _names(db, membership, chain)
    return [
        PathItem(id=n.id, name=names[n.id], kind=n.kind, template_key=n.template_key, openable=access.level(n) is not None)
        for n in chain
    ]


def _file_detail(db: Session, membership: Membership, access: service.Access, file: VaultFile) -> FileDetail:
    base_out = _file_outs(db, membership, access, [file], with_where=True)[0]
    versions = service.versions_of(db, [file.id])[file.id]
    people = _people_names(db, {v.uploaded_by for v in versions if v.uploaded_by})
    folder = access.by_id.get(file.folder_id)
    sends = pages.history(db, file.company_id, pages.VAULT, [file.id]).get(file.id, [])
    return FileDetail(
        **base_out.model_dump(),
        emails=pages.emails_out(sends),
        attached_notes=service.attached_note_count(db, membership, file.id),
        versions=[
            FileVersionOut(
                version_no=v.version_no, size_bytes=v.size_bytes, content_type=v.content_type, original_name=v.original_name,
                valid_from=v.valid_from, expires_on=v.expires_on, note=v.note, uploaded_by=people.get(v.uploaded_by), uploaded_at=v.uploaded_at,
                previewable=v.s3_key.rsplit(".", 1)[-1] in service.INLINE_EXTS,
            )
            for v in reversed(versions)
        ],
        path=_path(db, membership, access, folder) if folder else [],
    )


def _set_up_allowed(membership: Membership) -> bool:
    return membership.can("vault.edit") and membership.role in VAULT_BASELINE_ROLES


def _list(db: Session, membership: Membership, access: service.Access, *, project_id: Optional[uuid.UUID], root_exists: bool) -> FolderList:
    folders = [f for f in _sorted(list(access.by_id.values())) if (project_id is None or f.project_id == project_id) and access.level(f) is not None]
    return FolderList(folders=_folder_outs(db, membership, access, folders), needs_setup=not root_exists, can_set_up=_set_up_allowed(membership))


# ─── Folders ────────────────────────────────────────────────────────────────


@router.get("/vault/folders", response_model=FolderList)
def list_folders(db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    """Every folder the caller may open, flat; the screen builds the tree."""
    access = _access(db, membership)
    root = scoped(db.query(VaultFolder.id), membership).filter(VaultFolder.kind == "company_root").first()
    return _list(db, membership, access, project_id=None, root_exists=root is not None)


@router.post("/vault/open", response_model=FolderList)
def open_company_vault(request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    """Make the company's own folder if it does not exist yet. Idempotent."""
    if not _set_up_allowed(membership):
        _404()
    _run(db, lambda: service.ensure_company_root(db, membership, actor=base._actor(request, membership)))
    return _list(db, membership, _access(db, membership), project_id=None, root_exists=True)


def _project_or_404(db: Session, membership: Membership, project_id: uuid.UUID) -> Project:
    project = scoped(db.query(Project), membership).filter(Project.id == project_id).first()
    if project is None:
        _404()
    return project


@router.get("/projects/{project_id}/vault", response_model=FolderList)
def project_folders(project_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    """The folders of one project that the caller may open."""
    project = _project_or_404(db, membership, project_id)
    access = _access(db, membership)
    root = scoped(db.query(VaultFolder.id), membership).filter(VaultFolder.kind == "project_root", VaultFolder.project_id == project.id).first()
    return _list(db, membership, access, project_id=project.id, root_exists=root is not None)


@router.post("/projects/{project_id}/vault/open", response_model=FolderList)
def open_project_vault(project_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    """Make the project's folders (and one set per stop) if they are missing. Idempotent."""
    if not _set_up_allowed(membership):
        _404()
    project = _project_or_404(db, membership, project_id)
    _run(db, lambda: service.ensure_project(db, membership, project, actor=base._actor(request, membership)))
    return _list(db, membership, _access(db, membership), project_id=project.id, root_exists=True)


def _opened_by_admin(db: Session, membership: Membership, access: service.Access, folder: VaultFolder, request: Request) -> None:
    """Owner and admin may open every restricted folder; opening one they are not listed on is audited (once an hour)."""
    if membership.role not in (CompanyRole.owner, CompanyRole.admin) or not access.is_restricted_path(folder):
        return
    me, role = membership.user.id, membership.role
    listed = all(access._grant_on(n.id, role, me) is not None for n in access.chain(folder) if n.restricted)
    if listed:
        return
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    recent = (
        audit.company_events(db, membership)
        .filter(AuditEvent.action == "vault.folder_opened_unlisted", AuditEvent.entity_id == folder.id, AuditEvent.user_id == me, AuditEvent.created_at >= since)
        .first()
    )
    if recent is None:
        audit.record(db, base._actor(request, membership), folder, "vault.folder_opened_unlisted", after={"name": folder.name})
        db.commit()


@router.get("/vault/folders/{folder_id}", response_model=FolderDetail)
def folder_detail(folder_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    access = _access(db, membership)
    folder = _folder(access, folder_id)
    _opened_by_admin(db, membership, access, folder, request)
    children = _sorted([c for c in access.by_id.values() if c.parent_id == folder.id and access.level(c) is not None])
    files = service.files_in(db, membership, [folder.id])
    manage = access.level(folder) == "manage"
    entries = None
    if manage:
        rows = service.access_entries(db, membership, folder)
        names = _people_names(db, {r.user_id for r in rows if r.user_id})
        entries = [AccessEntryOut(id=r.id, user_id=r.user_id, user_name=names.get(r.user_id), role=r.role, level=r.level) for r in rows]
    return FolderDetail(
        folder=_folder_outs(db, membership, access, [folder])[0],
        path=_path(db, membership, access, folder),
        children=_folder_outs(db, membership, access, children),
        files=_file_outs(db, membership, access, files),
        audience=access.audience(db, folder),
        access=entries,
        can_edit=access.can_edit(folder),
        can_manage=manage,
    )


@router.post("/vault/folders", response_model=FolderOut, status_code=status.HTTP_201_CREATED)
def create_folder(body: FolderCreate, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    access = _access(db, membership)
    parent = _folder(access, body.parent_id, edit=True)
    folder = _run(db, lambda: service.create_folder(db, membership, parent, body.name, actor=base._actor(request, membership)))
    return _folder_outs(db, membership, _access(db, membership), [folder])[0]


@router.patch("/vault/folders/{folder_id}", response_model=FolderOut)
def rename_folder(folder_id: uuid.UUID, body: FolderUpdate, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    access = _access(db, membership)
    folder = _folder(access, folder_id, edit=True)
    _run(db, lambda: service.rename_folder(db, membership, folder, body.name, actor=base._actor(request, membership)))
    return _folder_outs(db, membership, _access(db, membership), [folder])[0]


@router.delete("/vault/folders/{folder_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_folder(folder_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    """Archive an empty folder. A folder with documents in it answers 409."""
    access = _access(db, membership)
    folder = _folder(access, folder_id, edit=True)
    _run(db, lambda: service.archive_folder(db, membership, folder, actor=base._actor(request, membership)))


@router.put("/vault/folders/{folder_id}/access", response_model=FolderDetail)
def put_access(folder_id: uuid.UUID, body: AccessPut, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_manage)):
    access = _access(db, membership)
    folder = _folder(access, folder_id)
    entries = [service.AccessEntryInput(level=e.level, user_id=e.user_id, role=e.role) for e in body.entries]
    _run(db, lambda: service.set_access(db, membership, folder, restricted=body.restricted, entries=entries, actor=base._actor(request, membership)))
    return folder_detail(folder_id, request, db, membership)


@router.get("/vault/people", response_model=PeopleOut)
def people(db: Session = Depends(get_db), membership: Membership = Depends(can_manage)):
    """Who a folder can be shared with: the company's active members, and the roles."""
    rows = [m for m in scoped(db.query(CompanyMembership), membership).filter(CompanyMembership.revoked_at.is_(None)).all() if m.is_active()]
    names = _people_names(db, {m.user_id for m in rows})
    return PeopleOut(
        people=sorted(
            [PersonOut(user_id=m.user_id, name=names.get(m.user_id, "?"), role=m.role.value) for m in rows], key=lambda p: p.name.lower()
        ),
        roles=[r.value for r in CompanyRole],
    )


def _kind_out(row: VaultKind, in_use: int, in_use_dated: int = 0) -> KindOut:
    return KindOut(
        id=row.id, key=row.key, name=row.name, is_system=row.is_system, has_expiry=row.has_expiry, reminder_days=list(row.reminder_days),
        remind_after=row.remind_after, notify_admins=row.notify_admins, is_active=row.is_active, in_use=in_use, in_use_dated=in_use_dated,
    )


def _kind_list(db: Session, membership: Membership, *, include_inactive: bool) -> KindList:
    rows = vault_kind_service.kinds_for(db, membership, include_inactive=include_inactive)
    counts = dict(
        scoped(db.query(VaultFile.kind, func.count(VaultFile.id)), membership).filter(VaultFile.deleted_at.is_(None)).group_by(VaultFile.kind).all()
    )
    dated = vault_kind_service.dated_counts(db, membership)
    return KindList(
        kinds=[_kind_out(r, counts.get(r.key, 0), dated.get(r.key, 0)) for r in rows],
        default_reminder_days=list(DEFAULT_REMINDER_DAYS),
    )


@router.get("/vault/kinds", response_model=KindList)
def kinds(
    all: bool = Query(default=False, description="Include kinds that were put away (Settings)."),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    """The kinds a company keeps. Seeded on first use. Everybody who may use Documents reads them."""
    result = _kind_list(db, membership, include_inactive=all)
    db.commit()  # the seed, when this was the first look
    return result


@router.post("/vault/kinds", response_model=KindOut, status_code=status.HTTP_201_CREATED)
def create_kind(body: KindCreate, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_manage)):
    row = _run(
        db,
        lambda: vault_kind_service.create_kind(
            db, membership, name=body.name, has_expiry=body.has_expiry, reminder_days=body.reminder_days,
            remind_after=body.remind_after, notify_admins=body.notify_admins, actor=base._actor(request, membership),
        ),
    )
    return _kind_out(row, 0)


@router.patch("/vault/kinds/{kind_id}", response_model=KindOut)
def update_kind(kind_id: uuid.UUID, body: KindUpdate, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_manage)):
    row = vault_kind_service.get_kind(db, membership, kind_id)
    if row is None:
        _404()
    fields = set(body.model_fields_set)
    _run(
        db,
        lambda: vault_kind_service.update_kind(
            db, row, fields=fields, name=body.name, has_expiry=body.has_expiry, reminder_days=body.reminder_days,
            remind_after=body.remind_after, notify_admins=body.notify_admins, is_active=body.is_active,
            actor=base._actor(request, membership),
        ),
    )
    return _kind_out(row, vault_kind_service.files_using(db, membership, row.key), vault_kind_service.dated_counts(db, membership).get(row.key, 0))


@router.delete("/vault/kinds/{kind_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_kind(
    kind_id: uuid.UUID,
    request: Request,
    confirm_in_use: bool = Query(default=False, description="Yes, delete it although documents use it; they stay without a kind."),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_manage),
):
    """Delete a kind of document, a built-in one too (D386). Documents are never deleted: they lose only the kind."""
    row = vault_kind_service.get_kind(db, membership, kind_id)
    if row is None:
        _404()
    _run(db, lambda: vault_kind_service.delete_kind(db, membership, row, confirm_in_use=confirm_in_use, actor=base._actor(request, membership)))


# ─── Documents ──────────────────────────────────────────────────────────────


def _date(value: Optional[str], what: str) -> Optional[date]:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=422, detail=f"The {what} date is not a valid date. Use the date picker.") from None


def _party(value: Optional[str]) -> Optional[uuid.UUID]:
    if not value:
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        raise HTTPException(status_code=422, detail="That contact was not found. Choose a contact from the list, or leave it empty.") from None


async def _read(upload: UploadFile) -> bytes:
    """Read an upload, refusing one over the limit without keeping all of it."""
    limit = service.MAX_FILE_BYTES
    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = await upload.read(1024 * 1024)
        if not chunk:
            break
        size += len(chunk)
        if size > limit:
            raise HTTPException(
                status_code=422,
                detail=f"That file is larger than {limit // (1024 * 1024)} MB. Send a smaller file.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


async def _scan(db: Session, membership: Membership, request: Request, folder, filename: str, body: bytes) -> None:
    """D369: with the scan on, nothing is stored before the scanner has said it is clean. A scanner that does not
    answer refuses the upload too: a file that was not checked must not look as if it was."""
    if not virus_scan_service.enabled():
        return
    try:
        result = await run_in_threadpool(virus_scan_service.scan, body)
    except virus_scan_service.ScanUnavailable as error:
        log.error("virus scan unavailable, upload of %r refused: %s", filename, error)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"“{filename}” was not saved because the virus scanner is not answering. Nothing was stored. "
            "Try again in a minute; if it keeps happening, ask an admin to check the scanner.",
        ) from None
    if not result.clean:
        audit.record(
            db, base._actor(request, membership), folder, "vault.upload_blocked",
            after={"name": filename, "signature": result.signature, "size_bytes": len(body)},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"“{filename}” was not saved: the virus scanner found {result.signature} in it. Nothing was stored. "
            "Check the file on the computer it came from, and ask an admin if you are unsure.",
        )


@router.get("/vault/scanner", response_model=ScannerStatus)
def scanner_status(membership: Membership = Depends(can_manage)):
    """Whether uploads are scanned and the scanner answers now, for Settings → Documents. Sends no file."""
    return ScannerStatus(**virus_scan_service.status())


@router.post("/vault/folders/{folder_id}/files", response_model=UploadOut, status_code=status.HTTP_201_CREATED)
async def upload_file(
    folder_id: uuid.UUID,
    request: Request,
    file: UploadFile = File(...),
    kind: str = Form(default="other"),
    name: Optional[str] = Form(default=None),
    party_id: Optional[str] = Form(default=None),
    notes: Optional[str] = Form(default=None),
    tags: Optional[str] = Form(default=None, description="Comma-separated."),
    valid_from: Optional[str] = Form(default=None),
    expires_on: Optional[str] = Form(default=None),
    note: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    access = _access(db, membership)
    folder = _folder(access, folder_id, edit=True)
    body = await _read(file)
    await _scan(db, membership, request, folder, file.filename or "document", body)
    tag_list = [t for t in (tags or "").split(",") if t.strip()]
    created = _run(
        db,
        lambda: service.add_file(
            db, membership, folder, filename=file.filename or "document", body=body, kind=kind, party_id=_party(party_id), notes=notes,
            tags=tag_list, valid_from=_date(valid_from, "valid from"), expires_on=_date(expires_on, "valid until"), note=note,
            display_name=name, actor=base._actor(request, membership),
        ),
    )
    row, _version, duplicates = created
    access = _access(db, membership)
    folders = {d.folder_id: access.by_id[d.folder_id].name for d in duplicates if d.folder_id in access.by_id}
    return UploadOut(
        file=_file_detail(db, membership, access, row),
        duplicates=[DuplicateOut(file_id=d.id, name=d.name, folder_id=d.folder_id, folder_name=folders.get(d.folder_id, "")) for d in duplicates],
    )


@router.get("/vault/files/{file_id}", response_model=FileDetail)
def file_detail(file_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    access = _access(db, membership)
    row = _file(db, membership, access, file_id)
    return _file_detail(db, membership, access, row)


@router.patch("/vault/files/{file_id}", response_model=FileDetail)
def update_file(file_id: uuid.UUID, body: FileUpdate, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    access = _access(db, membership)
    row = _file(db, membership, access, file_id, edit=True)
    fields = set(body.model_fields_set)
    if "owner_user_id" in fields and not membership.can("vault.manage"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Only an owner or admin can change who is told when this document runs out."
        )
    _run(
        db,
        lambda: service.update_file(
            db, membership, access, row, fields=fields, name=body.name, kind=body.kind, party_id=body.party_id, notes=body.notes,
            tags=body.tags, folder_id=body.folder_id, actor=base._actor(request, membership),
            no_longer_needed=body.no_longer_needed, owner_user_id=body.owner_user_id,
        ),
    )
    return _file_detail(db, membership, _access(db, membership), row)


@router.post("/vault/files/{file_id}/versions", response_model=FileDetail, status_code=status.HTTP_201_CREATED)
async def add_version(
    file_id: uuid.UUID,
    request: Request,
    file: UploadFile = File(...),
    valid_from: Optional[str] = Form(default=None),
    expires_on: Optional[str] = Form(default=None),
    note: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    access = _access(db, membership)
    row = _file(db, membership, access, file_id, edit=True)
    body = await _read(file)
    await _scan(db, membership, request, access.by_id.get(row.folder_id), file.filename or row.name, body)
    _run(
        db,
        lambda: service.add_version(
            db, membership, row, filename=file.filename or row.name, body=body, valid_from=_date(valid_from, "valid from"),
            expires_on=_date(expires_on, "valid until"), note=note, actor=base._actor(request, membership),
        ),
    )
    return _file_detail(db, membership, _access(db, membership), row)


@router.patch("/vault/files/{file_id}/versions/{version_no}", response_model=FileDetail)
def update_version(
    file_id: uuid.UUID, version_no: int, body: VersionUpdate, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)
):
    access = _access(db, membership)
    row = _file(db, membership, access, file_id, edit=True)
    version = db.query(VaultFileVersion).filter(VaultFileVersion.file_id == row.id, VaultFileVersion.version_no == version_no).first()
    if version is None:
        _404()
    fields = set(body.model_fields_set)
    _run(
        db,
        lambda: service.update_version(
            db, version, row, valid_from=body.valid_from, expires_on=body.expires_on, note=body.note, fields=fields,
            actor=base._actor(request, membership),
        ),
    )
    return _file_detail(db, membership, _access(db, membership), row)


@router.get("/vault/files/{file_id}/link", response_model=LinkOut)
def file_link(
    file_id: uuid.UUID,
    request: Request,
    version: Optional[int] = Query(default=None, description="A version number; the current one by default."),
    download: bool = Query(default=False),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    """A link that works for five minutes, made only after the folder's access was checked just now."""
    access = _access(db, membership)
    row = _file(db, membership, access, file_id)
    versions = service.versions_of(db, [row.id])[row.id]
    chosen = next((v for v in versions if v.version_no == version), None) if version else (versions[-1] if versions else None)
    if chosen is None:
        _404()
    folder = access.by_id[row.folder_id]
    if not access.can_edit(folder):
        # D366 (Mathias, 2026-12-29): view-only people "can neither email nor download". They can look at it in the app.
        # A type the app cannot show would come through the proxy as a download, so it is refused the same way.
        if download:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your access to this folder lets you look at documents but not download them. Ask an owner or admin for edit access to this folder.",
            )
        if chosen.s3_key.rsplit(".", 1)[-1] not in service.INLINE_EXTS:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This type of file can only be opened by downloading it, and your access to this folder does not include downloads. Ask an owner or admin for edit access to this folder.",
            )
    if access.is_restricted_path(folder):
        audit.record(
            db, base._actor(request, membership), row, "vault.file_downloaded" if download else "vault.file_viewed",
            after={"name": row.name, "version": chosen.version_no},
        )
        db.commit()
    return LinkOut(
        url=service.link_for(chosen, download=download), expires_in_seconds=service.LINK_MINUTES * 60,
        inline=chosen.s3_key.rsplit(".", 1)[-1] in service.INLINE_EXTS,
    )


def _page(db: Session, membership: Membership, access: service.Access, file_id: uuid.UUID):
    """The document as it would be mailed now: its current version. Sending needs edit rights on the folder."""
    row = _file(db, membership, access, file_id, edit=True)
    versions = service.versions_of(db, [row.id])[row.id]
    if not versions:
        _404()
    return row, lambda: pages.of_vault_file(db, membership.company, row, versions[-1])


@router.get("/vault/files/{file_id}/email-draft", response_model=EmailDraft)
def file_email_draft(file_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    """The send window's starting point: nothing is sent or stored."""
    access = _access(db, membership)
    _, page = _page(db, membership, access, file_id)
    return mail.draft(db, membership, page)


@router.post("/vault/files/{file_id}/send-email", response_model=FileDetail, status_code=status.HTTP_202_ACCEPTED)
def send_file_email(
    file_id: uuid.UUID, body: SendEmailRequest, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Queue the current version for sending; the mail worker sends it and records what happened."""
    access = _access(db, membership)
    row, page = _page(db, membership, access, file_id)
    mail.send(db, membership, request, body, page)
    db.refresh(row)
    return _file_detail(db, membership, access, row)


@router.delete("/vault/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def trash_file(
    file_id: uuid.UUID,
    request: Request,
    confirm_attached: bool = Query(default=False, description="Yes, move it even though notes carry it."),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    access = _access(db, membership)
    row = _file(db, membership, access, file_id, edit=True)
    _run(db, lambda: service.trash_file(db, membership, row, actor=base._actor(request, membership), confirmed=confirm_attached))


@router.post("/vault/files/{file_id}/restore", response_model=FileDetail)
def restore_file(file_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_manage)):
    access = _access(db, membership)
    row = _file(db, membership, access, file_id, trashed_ok=True)
    _run(db, lambda: service.restore_file(db, membership, access, row, actor=base._actor(request, membership)))
    return _file_detail(db, membership, _access(db, membership), row)


@router.get("/vault/trash", response_model=TrashOut)
def trash(db: Session = Depends(get_db), membership: Membership = Depends(can_manage)):
    access = _access(db, membership)
    folder_ids = {f.id for f in access.by_id.values()}
    rows = service.files_in(db, membership, folder_ids, trashed=True)
    return TrashOut(files=_file_outs(db, membership, access, rows, with_where=True))


@router.get("/vault/search", response_model=SearchOut)
def search(
    q: Optional[str] = Query(default=None, max_length=200),
    project_id: Optional[uuid.UUID] = None,
    kind: Optional[str] = None,
    expiring: bool = False,
    party_id: Optional[uuid.UUID] = Query(default=None, description="Only the documents of this contact (its Documents tab)."),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    """Documents by name, notes, tags, kind or contact, only among the folders the caller may open."""
    access = _access(db, membership)
    if party_id is not None and scoped(db.query(Party.id), membership).filter(Party.id == party_id).first() is None:
        _404()
    rows = service.search(db, membership, access, q=q, project_id=project_id, kind=kind, expiring=expiring, party_id=party_id)
    return SearchOut(files=_file_outs(db, membership, access, rows, with_where=True))
