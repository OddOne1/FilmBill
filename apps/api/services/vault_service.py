"""The document vault (V1, docs/design/document-vault.md).

Three things live here and they are kept apart on purpose:

**Who may open what** (`Access`). One class, one answer, used by every list,
count, search and download of the vault. The rules, from the design:

* owner and admin open every folder and manage it, always;
* a folder is *open* or *restricted*. An open folder follows the role
  baseline: owner, admin, accountant and producer may edit, staff and the tax
  advisor open nothing on their own;
* a restricted folder lists the people (or whole roles) who may open it, each
  with `view` or `edit`; nobody else, whatever their role;
* **the nearest restriction decides, and a subfolder can only restrict
  further**: the level of a folder is the lowest level granted along the whole
  path from its root, and a single denial on the path is a denial;
* the tax advisor never gets more than `view`.

A folder a person may not open does not exist for them: it is not listed,
counted or searched, and its address answers 404.

**What a file is** (`sniff`, `store_version`). The server looks at the bytes,
not at the extension the browser sent. Only a short list of document and image
types is stored; HTML, SVG and scripts are refused, so a stored file can never
run in a logged-in session. The stored key's extension comes from the sniffed
type, never from the person's file name, because the file proxy chooses the
content type from the key.

**What happens to it** (folders, versions, trash, search), each write audited
in the caller's transaction.
"""

from __future__ import annotations

import hashlib
import io
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Iterable, Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..config import settings
from ..models.company import CompanyMembership, CompanyRole
from ..models.party import Party
from ..models.project import Project, ProjectStop
from ..models.user import User
from ..models.vault import (
    KIND_KEYS,
    ROOT_KINDS,
    VaultFile,
    VaultFileVersion,
    VaultFolder,
    VaultFolderAccess,
)
from . import audit, s3_service, vault_kind_service
from .permissions import VAULT_BASELINE_ROLES, scoped
from .quote_service import QuoteConflict, QuoteError

# ─── Limits and the project template ────────────────────────────────────────

MAX_FILE_BYTES = int(getattr(settings, "vault_max_file_mb", 50)) * 1024 * 1024

#: (template key, English name, restricted). The set a project (and each stop)
#: starts with. Permits, Contracts and Insurance start restricted to the
#: producers (owner and admin always open everything): Mathias, 2026-12-18.
PROJECT_TEMPLATE: tuple[tuple[str, str, bool], ...] = (
    ("permits", "Permits", True),
    ("contracts", "Contracts", True),
    ("insurance", "Insurance", True),
    ("quotes_received", "Quotes received", False),
    ("images", "Images", False),
)
COMPANY_ROOT_NAME = "Company documents"

_RANK = {"view": 1, "edit": 2, "manage": 3}


def _lowest(levels: Iterable[str]) -> str:
    return min(levels, key=lambda lv: _RANK[lv])


# ─── Who may open what ──────────────────────────────────────────────────────


@dataclass
class Access:
    """Every folder of one company and what one member may do with each.

    Built once per request (a company has tens to a few hundred folders), so a
    list, a count and a search all ask the same object the same question.
    """

    membership: object
    by_id: dict[uuid.UUID, VaultFolder]
    grants: dict[uuid.UUID, list[VaultFolderAccess]]
    _memo: dict[uuid.UUID, Optional[str]] = field(default_factory=dict)

    @classmethod
    def build(cls, db: Session, membership) -> "Access":
        folders = scoped(db.query(VaultFolder), membership).filter(VaultFolder.is_active.is_(True)).all()
        grants: dict[uuid.UUID, list[VaultFolderAccess]] = {}
        for row in scoped(db.query(VaultFolderAccess), membership):
            grants.setdefault(row.folder_id, []).append(row)
        return cls(membership=membership, by_id={f.id: f for f in folders}, grants=grants)

    @property
    def _role(self) -> CompanyRole:
        return self.membership.role

    @property
    def _user_id(self) -> uuid.UUID:
        return self.membership.user.id

    def chain(self, folder: VaultFolder) -> list[VaultFolder]:
        """The path from the root down to `folder`; empty if a link is missing."""
        path: list[VaultFolder] = []
        node: Optional[VaultFolder] = folder
        seen: set[uuid.UUID] = set()
        while node is not None:
            if node.id in seen:  # pragma: no cover - the tree has no cycles
                return []
            seen.add(node.id)
            path.append(node)
            node = self.by_id.get(node.parent_id) if node.parent_id else None
        path.reverse()
        return path

    def _level_for(self, role: CompanyRole, user_id: uuid.UUID, folder: VaultFolder) -> Optional[str]:
        if role in (CompanyRole.owner, CompanyRole.admin):
            return "manage"
        path = self.chain(folder)
        if not path:
            return None
        granted: list[str] = []
        for node in path:
            if not node.restricted:
                continue
            level = self._grant_on(node.id, role, user_id)
            if level is None:
                return None
            granted.append(level)
        if granted:
            level = _lowest(granted)
        elif role in VAULT_BASELINE_ROLES:
            level = "edit"
        else:
            return None
        if role == CompanyRole.tax_advisor and _RANK[level] > _RANK["view"]:
            level = "view"
        return level

    def _grant_on(self, folder_id: uuid.UUID, role: CompanyRole, user_id: uuid.UUID) -> Optional[str]:
        best: Optional[str] = None
        for entry in self.grants.get(folder_id, ()):
            if entry.user_id == user_id or (entry.role is not None and entry.role == role.value):
                best = entry.level if best is None else max(best, entry.level, key=lambda lv: _RANK[lv])
        return best

    def level(self, folder: Optional[VaultFolder]) -> Optional[str]:
        """`view`, `edit`, `manage` or None (the folder does not exist for this person)."""
        if folder is None or folder.id not in self.by_id:
            return None
        if folder.id not in self._memo:
            self._memo[folder.id] = self._level_for(self._role, self._user_id, folder)
        return self._memo[folder.id]

    def level_of(self, folder_id: Optional[uuid.UUID]) -> Optional[str]:
        return self.level(self.by_id.get(folder_id)) if folder_id else None

    def can_edit(self, folder: Optional[VaultFolder]) -> bool:
        level = self.level(folder)
        return level is not None and _RANK[level] >= _RANK["edit"]

    def openable_ids(self) -> set[uuid.UUID]:
        return {fid for fid, folder in self.by_id.items() if self.level(folder) is not None}

    def audience(self, db: Session, folder: VaultFolder) -> int:
        """How many active members can open `folder`, owner and admin included."""
        return len(self.audience_members(db, folder))

    def audience_members(self, db: Session, folder: VaultFolder) -> list[CompanyMembership]:
        rows = (
            scoped(db.query(CompanyMembership), self.membership)
            .filter(CompanyMembership.revoked_at.is_(None))
            .all()
        )
        return [m for m in rows if m.is_active() and self._level_for(m.role, m.user_id, folder) is not None]

    def is_restricted_path(self, folder: VaultFolder) -> bool:
        return any(node.restricted for node in self.chain(folder))


# ─── Reading the tree ───────────────────────────────────────────────────────


def get_folder(db: Session, membership, folder_id: uuid.UUID) -> Optional[VaultFolder]:
    return scoped(db.query(VaultFolder), membership).filter(VaultFolder.id == folder_id, VaultFolder.is_active.is_(True)).first()


def get_file(db: Session, membership, file_id: uuid.UUID) -> Optional[VaultFile]:
    return scoped(db.query(VaultFile), membership).filter(VaultFile.id == file_id).first()


def versions_of(db: Session, file_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[VaultFileVersion]]:
    out: dict[uuid.UUID, list[VaultFileVersion]] = {f: [] for f in file_ids}
    if file_ids:
        for row in db.query(VaultFileVersion).filter(VaultFileVersion.file_id.in_(file_ids)).order_by(VaultFileVersion.version_no):
            out[row.file_id].append(row)
    return out


def files_in(db: Session, membership, folder_ids: Iterable[uuid.UUID], *, trashed: bool = False) -> list[VaultFile]:
    ids = list(folder_ids)
    if not ids:
        return []
    query = scoped(db.query(VaultFile), membership).filter(VaultFile.folder_id.in_(ids))
    query = query.filter(VaultFile.deleted_at.isnot(None) if trashed else VaultFile.deleted_at.is_(None))
    return query.order_by(func.lower(VaultFile.name)).all()


def file_counts(db: Session, membership) -> dict[uuid.UUID, int]:
    rows = (
        scoped(db.query(VaultFile.folder_id, func.count(VaultFile.id)), membership)
        .filter(VaultFile.deleted_at.is_(None))
        .group_by(VaultFile.folder_id)
        .all()
    )
    return {folder_id: n for folder_id, n in rows}


EXPIRY_SOON_DAYS = 30


def expiry_state(version: Optional[VaultFileVersion], today: Optional[date] = None, file: Optional[VaultFile] = None) -> str:
    """`none`, `ok`, `soon` (within 30 days) or `expired`. A document marked no longer needed is `none`."""
    if version is None or version.expires_on is None or (file is not None and file.no_longer_needed):
        return "none"
    today = today or date.today()
    if version.expires_on < today:
        return "expired"
    if version.expires_on <= today + timedelta(days=EXPIRY_SOON_DAYS):
        return "soon"
    return "ok"


def expiry_counts(db: Session, membership, folder_ids: set[uuid.UUID]) -> dict[uuid.UUID, dict[str, int]]:
    """Per folder, how many files are expired and how many expire soon."""
    out: dict[uuid.UUID, dict[str, int]] = {}
    files = files_in(db, membership, folder_ids)
    versions = versions_of(db, [f.id for f in files])
    for f in files:
        vs = versions[f.id]
        state = expiry_state(vs[-1] if vs else None, file=f)
        if state in ("expired", "soon"):
            out.setdefault(f.folder_id, {"expired": 0, "soon": 0})[state] += 1
    return out


# ─── Folders ────────────────────────────────────────────────────────────────


def _clean_name(name: Optional[str], what: str) -> str:
    cleaned = re.sub(r"[\x00-\x1f\x7f/\\]", " ", name or "").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        raise QuoteError(f"This {what} has no name. Type a name.")
    if len(cleaned) > 200:
        raise QuoteError(f"This {what} name is longer than 200 characters. Shorten it.")
    return cleaned


def _folder_snapshot(folder: VaultFolder) -> dict:
    return {"name": folder.name, "kind": folder.kind, "restricted": folder.restricted, "parent_id": str(folder.parent_id) if folder.parent_id else None}


def _new_folder(
    db: Session, company_id: uuid.UUID, *, parent: Optional[VaultFolder], kind: str, name: str, actor: audit.Actor,
    template_key: Optional[str] = None, project_id: Optional[uuid.UUID] = None, stop_id: Optional[uuid.UUID] = None,
    restricted: bool = False, position: int = 0,
) -> VaultFolder:
    folder = VaultFolder(
        company_id=company_id, parent_id=parent.id if parent else None, kind=kind, name=name, template_key=template_key,
        project_id=project_id, stop_id=stop_id, restricted=restricted, position=position, created_by=actor.user_id,
    )
    db.add(folder)
    db.flush()
    if restricted:
        # Producers open and edit what the template restricts; owner and admin always can.
        db.add(VaultFolderAccess(company_id=company_id, folder_id=folder.id, role=CompanyRole.producer.value, level="edit", granted_by=actor.user_id))
        db.flush()
    audit.record(db, actor, folder, "vault.folder_created", after=_folder_snapshot(folder))
    return folder


def ensure_company_root(db: Session, membership, *, actor: audit.Actor) -> VaultFolder:
    root = scoped(db.query(VaultFolder), membership).filter(VaultFolder.kind == "company_root").first()
    if root is None:
        root = _new_folder(db, membership.company_id, parent=None, kind="company_root", name=COMPANY_ROOT_NAME, actor=actor)
    return root


def _apply_template(db: Session, company_id, root: VaultFolder, *, actor, project_id, stop_id) -> None:
    for position, (key, name, restricted) in enumerate(PROJECT_TEMPLATE):
        _new_folder(
            db, company_id, parent=root, kind="folder", name=name, template_key=key, project_id=project_id, stop_id=stop_id,
            restricted=restricted, position=position, actor=actor,
        )


def project_root_name(project: Project) -> str:
    return f"{project.project_number} {project.name}".strip()


def ensure_project(db: Session, membership, project: Project, *, actor: audit.Actor) -> VaultFolder:
    """The project's folders: its root and one folder per active stop, each with the template.

    Idempotent. The template is applied to a root **when the root is made**, never
    again, so a folder somebody renamed or archived does not come back.
    """
    root = scoped(db.query(VaultFolder), membership).filter(VaultFolder.kind == "project_root", VaultFolder.project_id == project.id).first()
    if root is None:
        company_root = ensure_company_root(db, membership, actor=actor)  # noqa: F841 - the company's tree exists first
        root = _new_folder(
            db, project.company_id, parent=None, kind="project_root", name=project_root_name(project), project_id=project.id, actor=actor
        )
        _apply_template(db, project.company_id, root, actor=actor, project_id=project.id, stop_id=None)
    elif root.name != project_root_name(project):
        root.name = project_root_name(project)
    stops = (
        scoped(db.query(ProjectStop), membership)
        .filter(ProjectStop.project_id == project.id, ProjectStop.is_active.is_(True))
        .order_by(ProjectStop.position)
        .all()
    )
    have = {
        f.stop_id: f
        for f in scoped(db.query(VaultFolder), membership).filter(VaultFolder.kind == "stop_root", VaultFolder.project_id == project.id)
    }
    for stop in stops:
        existing = have.get(stop.id)
        if existing is None:
            made = _new_folder(
                db, project.company_id, parent=root, kind="stop_root", name=stop.name, project_id=project.id, stop_id=stop.id,
                position=stop.position, actor=actor,
            )
            _apply_template(db, project.company_id, made, actor=actor, project_id=project.id, stop_id=stop.id)
        elif existing.name != stop.name:
            existing.name = stop.name
    db.flush()
    return root


def create_folder(db: Session, membership, parent: VaultFolder, name: str, *, actor: audit.Actor) -> VaultFolder:
    clean = _clean_name(name, "folder")
    _refuse_duplicate_folder(db, membership, parent.id, clean)
    return _new_folder(
        db, parent.company_id, parent=parent, kind="folder", name=clean, project_id=parent.project_id, stop_id=parent.stop_id, actor=actor,
    )


def _refuse_duplicate_folder(db: Session, membership, parent_id: uuid.UUID, name: str, *, except_id: Optional[uuid.UUID] = None) -> None:
    query = scoped(db.query(VaultFolder), membership).filter(
        VaultFolder.parent_id == parent_id, VaultFolder.is_active.is_(True), func.lower(VaultFolder.name) == name.lower()
    )
    if except_id:
        query = query.filter(VaultFolder.id != except_id)
    if query.first() is not None:
        raise QuoteConflict(f"There is already a folder called “{name}” here. Choose another name.")


def rename_folder(db: Session, membership, folder: VaultFolder, name: str, *, actor: audit.Actor) -> VaultFolder:
    if folder.kind in ROOT_KINDS:
        raise QuoteConflict("This folder is made by FilmBill and keeps its name. Rename a folder inside it instead.")
    clean = _clean_name(name, "folder")
    before = _folder_snapshot(folder)
    _refuse_duplicate_folder(db, membership, folder.parent_id, clean, except_id=folder.id)
    folder.name = clean
    folder.template_key = None
    audit.record(db, actor, folder, "vault.folder_renamed", before=before, after=_folder_snapshot(folder))
    return folder


def archive_folder(db: Session, membership, folder: VaultFolder, *, actor: audit.Actor) -> None:
    if folder.kind in ROOT_KINDS:
        raise QuoteConflict("This folder is made by FilmBill and stays. Archive a folder inside it instead.")
    has_children = scoped(db.query(VaultFolder.id), membership).filter(VaultFolder.parent_id == folder.id, VaultFolder.is_active.is_(True)).first()
    has_files = scoped(db.query(VaultFile.id), membership).filter(VaultFile.folder_id == folder.id, VaultFile.deleted_at.is_(None)).first()
    if has_children or has_files:
        raise QuoteConflict("This folder is not empty. Move or delete what is in it first.")
    before = _folder_snapshot(folder)
    folder.is_active = False
    audit.record(db, actor, folder, "vault.folder_archived", before=before)


def access_entries(db: Session, membership, folder: VaultFolder) -> list[VaultFolderAccess]:
    return scoped(db.query(VaultFolderAccess), membership).filter(VaultFolderAccess.folder_id == folder.id).order_by(VaultFolderAccess.created_at).all()


@dataclass
class AccessEntryInput:
    level: str
    user_id: Optional[uuid.UUID] = None
    role: Optional[str] = None


def set_access(
    db: Session, membership, folder: VaultFolder, *, restricted: bool, entries: list[AccessEntryInput], actor: audit.Actor
) -> VaultFolder:
    """Open the folder to the role baseline, or share it with exactly these people and roles."""
    if folder.kind == "company_root" and restricted:
        raise QuoteConflict("Company documents is the company's own folder. Restrict a folder inside it instead.")
    member_ids = {
        m.user_id
        for m in scoped(db.query(CompanyMembership), membership).filter(CompanyMembership.revoked_at.is_(None)).all()
        if m.is_active()
    }
    role_values = {r.value for r in CompanyRole}
    seen: set[tuple[str, str]] = set()
    clean: list[AccessEntryInput] = []
    for entry in entries:
        if (entry.user_id is None) == (entry.role is None):
            raise QuoteError("Each entry names either one person or one role.")
        if entry.level not in ("view", "edit"):
            raise QuoteError("Choose view or edit for each entry.")
        if entry.user_id is not None:
            if entry.user_id not in member_ids:
                raise QuoteError("One of the people is not a member of this company. Choose a team member.")
            key = ("user", str(entry.user_id))
        else:
            if entry.role not in role_values:
                raise QuoteError("One of the roles is not known. Choose a role from the list.")
            key = ("role", entry.role)
        if key in seen:
            raise QuoteError("A person or role is listed twice. List each one once.")
        seen.add(key)
        clean.append(entry)
    before = {"restricted": folder.restricted, "entries": _entries_snapshot(access_entries(db, membership, folder))}
    folder.restricted = restricted
    for old in access_entries(db, membership, folder):
        db.delete(old)
    db.flush()
    if restricted:
        for entry in clean:
            db.add(
                VaultFolderAccess(
                    company_id=folder.company_id, folder_id=folder.id, user_id=entry.user_id, role=entry.role, level=entry.level,
                    granted_by=actor.user_id,
                )
            )
    db.flush()
    after = {"restricted": folder.restricted, "entries": _entries_snapshot(access_entries(db, membership, folder))}
    audit.record(db, actor, folder, "vault.access_changed", before=before, after=after)
    return folder


def _entries_snapshot(rows: list[VaultFolderAccess]) -> list[str]:
    return sorted(f"{'user:' + str(r.user_id) if r.user_id else 'role:' + str(r.role)}={r.level}" for r in rows)


# ─── What a file is: sniffing ───────────────────────────────────────────────

#: Stored extension and content type by sniffed kind of content.
_STORED = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "heic": "image/heic",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "odt": "application/vnd.oasis.opendocument.text",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "zip": "application/zip",
    "txt": "text/plain",
    "csv": "text/csv",
    "eml": "message/rfc822",
}
_ZIP_EXTS = ("docx", "xlsx", "odt", "ods", "zip")
_TEXT_EXTS = ("txt", "csv", "eml")
IMAGE_EXTS = ("jpg", "png", "webp")
#: What a browser may show inside a page (the file proxy sends no
#: `Content-Disposition` for these when no download is asked).
INLINE_EXTS = ("pdf", "jpg", "png", "webp")

ALLOWED_WORDS = "PDF, JPG, PNG, WebP, HEIC, Word (.docx), Excel (.xlsx), OpenDocument (.odt, .ods), text, CSV, email (.eml) and ZIP"

_HEIC_BRANDS = (b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1")
_ACTIVE_TEXT = re.compile(rb"^\s*(<\s*!doctype\s+html|<\s*html|<\s*svg|<\s*script|<\?xml|<\s*iframe|<\s*body)", re.IGNORECASE)


def _ext_of(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def sniff(name: str, body: bytes) -> tuple[str, str]:
    """(stored extension, content type) from the bytes themselves, or QuoteError.

    The name only decides between types that look the same on the inside (a
    docx and a zip are both a zip archive; a csv, a txt and an eml are all text).
    """
    head = body[:4096]
    ext = _ext_of(name)
    if head.lstrip(b"\xef\xbb\xbf")[:1024].find(b"%PDF-") != -1 and head.lstrip()[:5] == b"%PDF-":
        kind = "pdf"
    elif head[:3] == b"\xff\xd8\xff":
        kind = "jpg"
    elif head[:8] == b"\x89PNG\r\n\x1a\n":
        kind = "png"
    elif head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        kind = "webp"
    elif head[4:8] == b"ftyp" and head[8:12] in _HEIC_BRANDS:
        kind = "heic"
    elif head[:4] in (b"PK\x03\x04", b"PK\x05\x06"):
        kind = ext if ext in _ZIP_EXTS else "zip"
        if ext in ("pdf", "jpg", "jpeg", "png", "webp", "txt", "csv", "eml", "html", "htm", "svg", "js", "exe"):
            kind = "zip"
    elif _looks_like_text(head):
        if _ACTIVE_TEXT.match(head) or ext in ("html", "htm", "svg", "xml", "js", "xhtml", "php"):
            raise QuoteError(f"This file could run in a web page, so it is not stored. Allowed: {ALLOWED_WORDS}.")
        kind = ext if ext in _TEXT_EXTS else "txt"
        if kind == "txt" and ext not in ("txt", ""):
            raise QuoteError(f"This type of file (.{ext}) is not stored here. Allowed: {ALLOWED_WORDS}.")
    else:
        shown = f" (.{ext})" if ext else ""
        raise QuoteError(f"This type of file{shown} is not stored here. Allowed: {ALLOWED_WORDS}.")
    return kind, _STORED[kind]


def _looks_like_text(head: bytes) -> bool:
    if not head or b"\x00" in head:
        return False
    try:
        head.decode("utf-8")
        return True
    except UnicodeDecodeError:
        # A text file cut in the middle of a multi-byte character is still text.
        try:
            head[:-3].decode("utf-8")
            return True
        except UnicodeDecodeError:
            try:
                head.decode("cp1252")
                return True
            except UnicodeDecodeError:
                return False


def make_thumbnail(kind: str, body: bytes) -> Optional[bytes]:
    """A 480 px WebP thumbnail of a picture, or None. Never raises: a picture
    Pillow cannot read is stored without a thumbnail, it is not refused."""
    if kind not in IMAGE_EXTS:
        return None
    try:
        from PIL import Image, ImageOps

        Image.MAX_IMAGE_PIXELS = 80_000_000
        with Image.open(io.BytesIO(body)) as image:
            image = ImageOps.exif_transpose(image)
            image.thumbnail((480, 480))
            if image.mode not in ("RGB", "RGBA"):
                image = image.convert("RGB")
            out = io.BytesIO()
            image.save(out, "WEBP", quality=78)
            return out.getvalue()
    except Exception:  # noqa: BLE001 - a thumbnail is a convenience
        return None


# ─── Files and versions ─────────────────────────────────────────────────────


def _clean_file_name(name: Optional[str], fallback: str) -> str:
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    base = re.sub(r"[\x00-\x1f\x7f]", "", base).strip()
    base = base or fallback
    return base[:255]


def _unique_name(db: Session, membership, folder_id: uuid.UUID, name: str, *, except_id: Optional[uuid.UUID] = None) -> str:
    taken = {
        n.lower()
        for (n,) in scoped(db.query(VaultFile.name), membership)
        .filter(VaultFile.folder_id == folder_id, VaultFile.deleted_at.is_(None), *( [VaultFile.id != except_id] if except_id else []))
    }
    if name.lower() not in taken:
        return name
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    n = 2
    while True:
        candidate = f"{stem} ({n}){'.' + ext if ext else ''}"
        if candidate.lower() not in taken:
            return candidate[:255]
        n += 1


def _version_prefix(company_id: uuid.UUID, file_id: uuid.UUID, version_no: int) -> str:
    return f"vault/{company_id}/{file_id}/{version_no}"


def _store(db: Session, file: VaultFile, version_no: int, name: str, body: bytes, *, actor, valid_from, expires_on, note) -> VaultFileVersion:
    if not body:
        raise QuoteError("That file is empty. Choose a file with content.")
    if len(body) > MAX_FILE_BYTES:
        raise QuoteError(
            f"That file is {len(body) // (1024 * 1024)} MB and the limit is {MAX_FILE_BYTES // (1024 * 1024)} MB. Send a smaller file."
        )
    if valid_from and expires_on and expires_on < valid_from:
        raise QuoteError("The “valid until” date is before the “valid from” date. Check both dates.")
    ext, content_type = sniff(name, body)
    prefix = _version_prefix(file.company_id, file.id, version_no)
    key = f"{prefix}/file.{ext}"
    thumb = make_thumbnail(ext, body)
    thumb_key = f"{prefix}/thumb.webp" if thumb else None
    s3_service.put_object(key, body, content_type=content_type)
    if thumb and thumb_key:
        s3_service.put_object(thumb_key, thumb, content_type="image/webp")
    version = VaultFileVersion(
        company_id=file.company_id, file_id=file.id, version_no=version_no, s3_key=key, thumb_key=thumb_key,
        sha256=hashlib.sha256(body).hexdigest(), size_bytes=len(body), content_type=content_type,
        original_name=_clean_file_name(name, f"file.{ext}"), valid_from=valid_from, expires_on=expires_on,
        note=(note or "").strip() or None, uploaded_by=actor.user_id,
    )
    db.add(version)
    db.flush()
    return version


def add_file(
    db: Session, membership, folder: VaultFolder, *, filename: str, body: bytes, kind: str, party_id: Optional[uuid.UUID],
    notes: Optional[str], tags: Optional[list[str]], valid_from: Optional[date], expires_on: Optional[date], note: Optional[str],
    display_name: Optional[str], actor: audit.Actor,
) -> tuple[VaultFile, VaultFileVersion, list[VaultFile]]:
    """Store a new document: its row and its first version. Also returns the
    files of the same content that this person may already open elsewhere."""
    if kind not in vault_kind_service.active_keys(db, membership):
        # The app files some things under a standard kind by itself (the Photo button, the default "other"). If the
        # company deleted that kind, the document is filed without a kind: it is never refused for that (D383).
        if kind != vault_kind_service.UNTAGGED and kind not in KIND_KEYS:
            raise QuoteError("Choose what kind of document this is, for example Permit or Contract.")
        kind = vault_kind_service.UNTAGGED
    _check_party(db, membership, party_id)
    name = _unique_name(db, membership, folder.id, _clean_file_name(display_name or filename, "document"))
    file = VaultFile(
        company_id=folder.company_id, folder_id=folder.id, name=name, kind=kind, party_id=party_id, tags=_clean_tags(tags),
        notes=(notes or "").strip() or None, owner_user_id=actor.user_id, created_by=actor.user_id,
    )
    db.add(file)
    db.flush()
    version = _store(db, file, 1, filename, body, actor=actor, valid_from=valid_from, expires_on=expires_on, note=note)
    duplicates = same_content(db, membership, version.sha256, exclude_file=file.id)
    audit.record(
        db, actor, file, "vault.file_added",
        after={"name": file.name, "kind": file.kind, "folder_id": str(folder.id), "size_bytes": version.size_bytes},
    )
    return file, version, duplicates


def add_version(
    db: Session, membership, file: VaultFile, *, filename: str, body: bytes, valid_from: Optional[date], expires_on: Optional[date],
    note: Optional[str], actor: audit.Actor,
) -> VaultFileVersion:
    if file.deleted_at is not None:
        raise QuoteConflict("This document is in the trash. Restore it before adding a new version.")
    latest = db.query(func.max(VaultFileVersion.version_no)).filter(VaultFileVersion.file_id == file.id).scalar() or 0
    version = _store(db, file, latest + 1, filename, body, actor=actor, valid_from=valid_from, expires_on=expires_on, note=note)
    file.updated_at = datetime.now(timezone.utc)
    audit.record(
        db, actor, file, "vault.version_added",
        after={"name": file.name, "version": version.version_no, "size_bytes": version.size_bytes},
    )
    return version


def update_version(
    db: Session, version: VaultFileVersion, file: VaultFile, *, valid_from, expires_on, note, fields: set[str], actor: audit.Actor
) -> VaultFileVersion:
    """Correct a version's dates and note. Its stored bytes never change."""
    before = {"valid_from": _iso(version.valid_from), "expires_on": _iso(version.expires_on), "note": version.note}
    new_from = valid_from if "valid_from" in fields else version.valid_from
    new_to = expires_on if "expires_on" in fields else version.expires_on
    if new_from and new_to and new_to < new_from:
        raise QuoteError("The “valid until” date is before the “valid from” date. Check both dates.")
    version.valid_from, version.expires_on = new_from, new_to
    if "note" in fields:
        version.note = (note or "").strip() or None
    file.updated_at = datetime.now(timezone.utc)
    audit.record(
        db, actor, file, "vault.version_updated", before=before,
        after={"valid_from": _iso(version.valid_from), "expires_on": _iso(version.expires_on), "note": version.note},
    )
    return version


def _iso(d: Optional[date]) -> Optional[str]:
    return d.isoformat() if d else None


def _clean_tags(tags: Optional[list[str]]) -> Optional[list[str]]:
    out: list[str] = []
    for tag in tags or []:
        t = re.sub(r"\s+", " ", (tag or "").strip())[:40]
        if t and t.lower() not in {x.lower() for x in out}:
            out.append(t)
    return out[:20] or None


def _check_party(db: Session, membership, party_id: Optional[uuid.UUID]) -> None:
    if party_id is None:
        return
    if scoped(db.query(Party.id), membership).filter(Party.id == party_id).first() is None:
        raise QuoteError("That contact was not found. Choose a contact from the list, or leave it empty.")


def same_content(db: Session, membership, sha256: str, *, exclude_file: Optional[uuid.UUID] = None) -> list[VaultFile]:
    """Files already holding exactly these bytes, among the folders this person may open."""
    access = Access.build(db, membership)
    rows = (
        scoped(db.query(VaultFile), membership)
        .join(VaultFileVersion, VaultFileVersion.file_id == VaultFile.id)
        .filter(VaultFileVersion.sha256 == sha256, VaultFile.deleted_at.is_(None))
        .all()
    )
    openable = access.openable_ids()
    seen: set[uuid.UUID] = set()
    out = []
    for row in rows:
        if row.id != exclude_file and row.id not in seen and row.folder_id in openable:
            seen.add(row.id)
            out.append(row)
    return out


def _file_snapshot(file: VaultFile) -> dict:
    return {
        "name": file.name, "kind": file.kind, "folder_id": str(file.folder_id), "party_id": str(file.party_id) if file.party_id else None,
        "no_longer_needed": file.no_longer_needed, "owner_user_id": str(file.owner_user_id) if file.owner_user_id else None,
    }


def update_file(
    db: Session, membership, access: Access, file: VaultFile, *, fields: set[str], name, kind, party_id, notes, tags, folder_id,
    actor: audit.Actor, no_longer_needed=None, owner_user_id=None,
) -> VaultFile:
    before = _file_snapshot(file)
    if "kind" in fields:
        if kind != file.kind and kind not in vault_kind_service.active_keys(db, membership):
            raise QuoteError("Choose what kind of document this is, for example Permit or Contract.")
        file.kind = kind
    if "party_id" in fields:
        _check_party(db, membership, party_id)
        file.party_id = party_id
    if "notes" in fields:
        file.notes = (notes or "").strip() or None
    if "tags" in fields:
        file.tags = _clean_tags(tags)
    if "no_longer_needed" in fields:
        file.no_longer_needed = bool(no_longer_needed)
    if "owner_user_id" in fields:
        if owner_user_id is None:
            file.owner_user_id = None
        else:
            member = (
                scoped(db.query(CompanyMembership), membership)
                .filter(CompanyMembership.user_id == owner_user_id, CompanyMembership.revoked_at.is_(None))
                .first()
            )
            if member is None or not member.is_active():
                raise QuoteError("This person is not a member of your company. Choose someone from the list.")
            file.owner_user_id = owner_user_id
    target = access.by_id.get(file.folder_id)
    moved = False
    if "folder_id" in fields and folder_id != file.folder_id:
        destination = access.by_id.get(folder_id)
        if destination is None or not access.can_edit(destination):
            raise QuoteError("That folder was not found, or you may not add documents to it. Choose another folder.")
        target = destination
        file.folder_id = destination.id
        moved = True
    if "name" in fields:
        file.name = _unique_name(db, membership, file.folder_id, _clean_file_name(name, file.name), except_id=file.id)
    elif moved:
        file.name = _unique_name(db, membership, file.folder_id, file.name, except_id=file.id)
    file.updated_at = datetime.now(timezone.utc)
    audit.record(db, actor, file, "vault.file_moved" if moved else "vault.file_updated", before=before, after=_file_snapshot(file))
    return file


def attached_note_count(db: Session, membership, file_id: uuid.UUID) -> int:
    """How many notes (that this person can read, not removed) carry the document."""
    from ..models.note import NoteAttachment, ProjectNote
    from .note_service import sees_management_notes

    query = (
        scoped(db.query(func.count(NoteAttachment.id)), membership)
        .join(ProjectNote, ProjectNote.id == NoteAttachment.note_id)
        .filter(NoteAttachment.file_id == file_id, ProjectNote.deleted_at.is_(None))
    )
    if not sees_management_notes(membership.role):
        query = query.filter(ProjectNote.management_only.is_(False))
    return int(query.scalar() or 0)


def trash_file(db: Session, membership, file: VaultFile, *, actor: audit.Actor, confirmed: bool = False) -> None:
    if file.deleted_at is not None:
        return
    n = attached_note_count(db, membership, file.id)
    if n and not confirmed:
        raise QuoteConflict(
            f"This document is attached to {n} note{'s' if n != 1 else ''}. Those notes will show “File removed”. "
            "Move it to the trash anyway?"
        )
    file.deleted_at = datetime.now(timezone.utc)
    file.deleted_by = actor.user_id
    audit.record(db, actor, file, "vault.file_deleted", before={"name": file.name})


def restore_file(db: Session, membership, access: Access, file: VaultFile, *, actor: audit.Actor) -> VaultFile:
    if file.deleted_at is None:
        return file
    if file.folder_id not in access.by_id:
        raise QuoteConflict("The folder this document was in is archived. Restore it into another folder after un-archiving, or ask an admin.")
    file.deleted_at = None
    file.deleted_by = None
    file.name = _unique_name(db, membership, file.folder_id, file.name, except_id=file.id)
    audit.record(db, actor, file, "vault.file_restored", after={"name": file.name})
    return file


# ─── Links the browser may follow ───────────────────────────────────────────

#: A download or view link lives minutes, not the 24 hours of the other file
#: links: access is checked again every time one is made, and a person removed
#: from a folder must not keep a link that still works for a day.
LINK_MINUTES = 5


def link_for(version: VaultFileVersion, *, download: bool, thumb: bool = False, minutes: float = LINK_MINUTES) -> str:
    from ..routers.files import proxy_url_for

    key = version.thumb_key if thumb and version.thumb_key else version.s3_key
    return proxy_url_for(key, expires_hours=minutes / 60.0, download_filename=version.original_name if download else None)


# ─── Search ─────────────────────────────────────────────────────────────────


def search(
    db: Session, membership, access: Access, *, q: Optional[str], project_id: Optional[uuid.UUID], kind: Optional[str],
    expiring: bool, party_id: Optional[uuid.UUID] = None, limit: int = 200,
) -> list[VaultFile]:
    """Documents by name, notes, tags, kind or contact, among folders the person may open.

    `party_id` is the contact's own Documents tab: only the files that concern that contact.
    """
    ids = {
        fid for fid in access.openable_ids()
        if project_id is None or access.by_id[fid].project_id == project_id
    }
    if not ids:
        return []
    query = scoped(db.query(VaultFile), membership).filter(VaultFile.folder_id.in_(ids), VaultFile.deleted_at.is_(None))
    if kind:
        query = query.filter(VaultFile.kind == kind)
    if party_id is not None:
        query = query.filter(VaultFile.party_id == party_id)
    text = (q or "").strip()
    if text:
        like = f"%{text.replace('%', '').replace('_', ' ')}%"
        party_ids = [
            pid for (pid,) in scoped(db.query(Party.id), membership).filter(Party.name.ilike(like)).limit(200).all()
        ]
        query = query.filter(
            or_(
                VaultFile.name.ilike(like),
                VaultFile.notes.ilike(like),
                VaultFile.kind.ilike(like),
                func.array_to_string(VaultFile.tags, " ").ilike(like),
                VaultFile.party_id.in_(party_ids) if party_ids else False,
            )
        )
    files = query.order_by(func.lower(VaultFile.name)).limit(limit * 3 if expiring else limit).all()
    if expiring:
        versions = versions_of(db, [f.id for f in files])
        files = [f for f in files if expiry_state(versions[f.id][-1] if versions[f.id] else None, file=f) in ("expired", "soon")][:limit]
    return files


# ─── Project delete ─────────────────────────────────────────────────────────


def project_blocker(db: Session, project: Project) -> Optional[str]:
    """A sentence if the project still holds stored documents, else None.

    Documents in the trash go with the project; documents somebody still uses do not.
    """
    n = (
        db.query(func.count(VaultFile.id))
        .join(VaultFolder, VaultFolder.id == VaultFile.folder_id)
        .filter(VaultFolder.project_id == project.id, VaultFile.deleted_at.is_(None))
        .scalar()
    )
    if n:
        return (
            f"This project has {n} stored document{'s' if n != 1 else ''} in Documents. "
            "Move or delete them first, or archive the project instead."
        )
    return None


def project_file_keys(db: Session, project: Project) -> list[str]:
    """Every stored object (file and thumbnail) of the project's documents, for removal after the delete."""
    keys: list[str] = []
    rows = (
        db.query(VaultFileVersion.s3_key, VaultFileVersion.thumb_key)
        .join(VaultFile, VaultFile.id == VaultFileVersion.file_id)
        .join(VaultFolder, VaultFolder.id == VaultFile.folder_id)
        .filter(VaultFolder.project_id == project.id)
        .all()
    )
    for key, thumb in rows:
        keys.append(key)
        if thumb:
            keys.append(thumb)
    return keys
