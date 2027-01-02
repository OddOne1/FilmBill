"""Document themes, layouts and images: the rules, the writes, the preview (D1).

Every query goes through `permissions.scoped`, so a theme, a layout or an
image of another company is not found — the router answers 404. Every write
is audited in the caller's transaction (`audit.record` flushes, never
commits); the router commits.

**A layout is checked by the engine on every write** (`billing/documents`):
the same `plan()` that the preview and the PDF use, so a layout that saves is
a layout that renders. Free text is sanitised on the way IN, so what is
stored is what is printed; the renderer sanitises again on the way out.

**The preview renders an UNSAVED layout** — what is on the editor's screen —
with sample data, the company's images and the bundled fonts, and the PDF
preview sends that very string to Gotenberg (`document_pdf`).
"""

from __future__ import annotations

import copy
import uuid
from dataclasses import dataclass
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..billing import documents as engine
from ..billing.documents import letter as letter_engine
from ..billing.documents import mail as mail_engine
from ..config import settings as app_settings
from ..models.company import Company
from ..core.i18n import tr
from ..models.document_design import (
    FAVOURITE_TYPES,
    DocumentAsset,
    DocumentLayout,
    DocumentLayoutAssignment,
    DocumentTheme,
    DocumentThemeFavourite,
)
from ..models.site_settings import SiteSettings
from . import audit, document_images, s3_service
from .document_fonts import bundled_fonts
from .permissions import scoped

THEME_FIELDS = ("name", "palette", "fonts", "text_styles", "is_default", "is_active")
LAYOUT_FIELDS = ("name", "kind", "theme_id", "version", "is_active", "block_count")
FAVOURITE_FIELDS = ("doc_type", "theme_id", "is_active")
ASSET_FIELDS = ("s3_key", "content_type", "bytes", "width", "height", "sha256", "alt_text", "is_active")


class DesignError(ValueError):
    """A refusal with a sentence (422)."""


class DesignConflict(DesignError):
    """A name in use, or a save over a newer version (409)."""


def name_key(name: str) -> str:
    return " ".join(name.split()).lower()


def _clean_name(name: str, what: str) -> str:
    cleaned = " ".join((name or "").split())
    if not cleaned:
        raise DesignError(f"The {what} needs a name. Type one.")
    return cleaned


# ─── themes ─────────────────────────────────────────────────────────────────


def themes(db: Session, membership, *, include_archived: bool = False) -> list[DocumentTheme]:
    query = scoped(db.query(DocumentTheme), membership)
    if not include_archived:
        query = query.filter(DocumentTheme.is_active.is_(True))
    return query.order_by(DocumentTheme.is_active.desc(), DocumentTheme.name_key, DocumentTheme.id).all()


def theme(db: Session, membership, theme_id: uuid.UUID) -> Optional[DocumentTheme]:
    return scoped(db.query(DocumentTheme), membership).filter(DocumentTheme.id == theme_id).first()


def default_theme_row(db: Session, company_id: uuid.UUID) -> Optional[DocumentTheme]:
    return (
        db.query(DocumentTheme)
        .filter(
            DocumentTheme.company_id == company_id,
            DocumentTheme.is_default.is_(True),
            DocumentTheme.is_active.is_(True),
        )
        .first()
    )


def active_theme(db: Session, company_id: uuid.UUID, theme_id: Optional[uuid.UUID]) -> Optional[DocumentTheme]:
    if theme_id is None:
        return None
    return (
        db.query(DocumentTheme)
        .filter(DocumentTheme.id == theme_id, DocumentTheme.company_id == company_id, DocumentTheme.is_active.is_(True))
        .first()
    )


def theme_row_for(db: Session, company_id: uuid.UUID, doc_type: str) -> Optional[DocumentTheme]:
    """The theme a document of this type is printed with when its layout
    names none: the company's favourite for the type, else its default."""
    favourite = (
        db.query(DocumentTheme)
        .join(DocumentThemeFavourite, DocumentThemeFavourite.theme_id == DocumentTheme.id)
        .filter(
            DocumentThemeFavourite.company_id == company_id,
            DocumentThemeFavourite.doc_type == doc_type,
            DocumentThemeFavourite.is_active.is_(True),
            DocumentTheme.company_id == company_id,
            DocumentTheme.is_active.is_(True),
        )
        .first()
    )
    return favourite or default_theme_row(db, company_id)


def favourite_types(db: Session, company_id: uuid.UUID, theme_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    """Which document types each of these themes is the favourite for."""
    if not theme_ids:
        return {}
    rows = (
        db.query(DocumentThemeFavourite.theme_id, DocumentThemeFavourite.doc_type)
        .filter(
            DocumentThemeFavourite.company_id == company_id,
            DocumentThemeFavourite.theme_id.in_(theme_ids),
            DocumentThemeFavourite.is_active.is_(True),
        )
        .all()
    )
    found: dict[uuid.UUID, list[str]] = {}
    for theme_id, doc_type in rows:
        found.setdefault(theme_id, []).append(doc_type)
    return {key: sorted(value, key=FAVOURITE_TYPES.index) for key, value in found.items()}


def _current_favourite(db: Session, company_id, doc_type: str) -> Optional[DocumentThemeFavourite]:
    return (
        db.query(DocumentThemeFavourite)
        .filter(
            DocumentThemeFavourite.company_id == company_id,
            DocumentThemeFavourite.doc_type == doc_type,
            DocumentThemeFavourite.is_active.is_(True),
        )
        .first()
    )


def clear_favourite(db: Session, membership, doc_type: str, *, actor) -> None:
    """Back to the company's default theme for this document type."""
    current = _current_favourite(db, membership.company_id, doc_type)
    if current is None:
        return
    before = audit.snapshot(current, FAVOURITE_FIELDS)
    current.is_active = False
    db.flush()
    audit.record(
        db, actor, current, "design_theme.favourite_cleared", before, audit.snapshot(current, FAVOURITE_FIELDS),
        fields=FAVOURITE_FIELDS,
    )


def set_favourite(db: Session, membership, row: DocumentTheme, doc_type: str, *, actor) -> None:
    if not row.is_active:
        raise DesignError("This theme is archived. Restore it before making it a favourite.")
    current = _current_favourite(db, membership.company_id, doc_type)
    if current is not None and current.theme_id == row.id:
        return
    clear_favourite(db, membership, doc_type, actor=actor)
    new = DocumentThemeFavourite(company_id=membership.company_id, doc_type=doc_type, theme_id=row.id)
    db.add(new)
    try:
        db.flush()
    except IntegrityError:
        raise DesignConflict(
            "Someone else chose a favourite for this document type at the same moment. Reload and look again."
        ) from None
    audit.record(
        db, actor, new, "design_theme.favourite_set", None, audit.snapshot(new, FAVOURITE_FIELDS),
        fields=FAVOURITE_FIELDS,
    )


def theme_content(row: DocumentTheme | None) -> dict:
    if row is None:
        return engine.default_theme()
    return {"palette": dict(row.palette or {}), "fonts": dict(row.fonts or {}), "text_styles": copy.deepcopy(row.text_styles or {})}


def _theme_values(content: dict) -> dict:
    """The stored form: the defaults completed, then checked."""
    base = engine.default_theme()
    base["palette"].update(content.get("palette") or {})
    base["fonts"].update(content.get("fonts") or {})
    for name, style in (content.get("text_styles") or {}).items():
        if name in base["text_styles"]:
            base["text_styles"][name].update(style or {})
    unknown = [k for k in (content.get("palette") or {}) if k not in engine.PALETTE_TOKENS]
    if unknown:
        raise DesignError(f"The theme has a colour named “{unknown[0]}”, which is not one of its colours. Remove it.")
    unknown = [k for k in (content.get("text_styles") or {}) if k not in engine.TEXT_STYLES]
    if unknown:
        raise DesignError(f"The theme has a text style named “{unknown[0]}”. Use H1–H3, P1–P3 or Caption.")
    problems = engine.theme_problems(base)
    if problems:
        raise DesignError(problems[0])
    base["palette"] = {k: v.upper() for k, v in base["palette"].items()}
    return base


def _ensure_theme_name_free(db: Session, company_id, key: str, except_id) -> None:
    query = db.query(DocumentTheme.id).filter(
        DocumentTheme.company_id == company_id, DocumentTheme.name_key == key, DocumentTheme.is_active.is_(True)
    )
    if except_id is not None:
        query = query.filter(DocumentTheme.id != except_id)
    if query.first():
        raise DesignConflict("Another theme already has this name. Choose a different name.")


def theme_users(db: Session, company_id, theme_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    if not theme_ids:
        return {}
    rows = (
        db.query(DocumentLayout.theme_id, DocumentLayout.name)
        .filter(
            DocumentLayout.company_id == company_id,
            DocumentLayout.theme_id.in_(theme_ids),
            DocumentLayout.is_active.is_(True),
        )
        .order_by(DocumentLayout.name_key)
        .all()
    )
    out: dict[uuid.UUID, list[str]] = {}
    for theme_id, name in rows:
        out.setdefault(theme_id, []).append(name)
    return out


def create_theme(db: Session, membership, body: dict, *, actor) -> DocumentTheme:
    name = _clean_name(body.get("name"), "theme")
    values = _theme_values(body)
    _ensure_theme_name_free(db, membership.company_id, name_key(name), None)
    row = DocumentTheme(
        company_id=membership.company_id,
        name=name,
        name_key=name_key(name),
        palette=values["palette"],
        fonts=values["fonts"],
        text_styles=values["text_styles"],
        # The first theme a company makes is its default: there is no
        # moment where it has themes and none of them applies.
        is_default=default_theme_row(db, membership.company_id) is None,
        schema_version=engine.SCHEMA_VERSION,
    )
    db.add(row)
    db.flush()
    audit.record(db, actor, row, "design_theme.created", None, audit.snapshot(row, THEME_FIELDS), fields=THEME_FIELDS)
    return row


def update_theme(db: Session, membership, row: DocumentTheme, changes: dict, *, actor) -> DocumentTheme:
    if not row.is_active:
        raise DesignError("This theme is archived. Restore it before changing it.")
    before = audit.snapshot(row, THEME_FIELDS)
    if "name" in changes and changes["name"] is not None:
        name = _clean_name(changes["name"], "theme")
        _ensure_theme_name_free(db, row.company_id, name_key(name), row.id)
        row.name, row.name_key = name, name_key(name)
    content = theme_content(row)
    for key in ("palette", "fonts", "text_styles"):
        if changes.get(key) is not None:
            content[key] = changes[key]
    values = _theme_values(content)
    row.palette, row.fonts, row.text_styles = values["palette"], values["fonts"], values["text_styles"]
    db.flush()
    audit.record(db, actor, row, "design_theme.updated", before, audit.snapshot(row, THEME_FIELDS), fields=THEME_FIELDS)
    return row


def _copy_name(db: Session, model, company_id, wanted: Optional[str], original: str, extra=()) -> str:
    if wanted:
        return _clean_name(wanted, "copy")
    for n in range(1, 100):
        candidate = f"{original} (copy)" if n == 1 else f"{original} (copy {n})"
        exists = (
            db.query(model.id)
            .filter(model.company_id == company_id, model.name_key == name_key(candidate), model.is_active.is_(True), *extra)
            .first()
        )
        if not exists:
            return candidate
    raise DesignConflict("There are too many copies with this name. Choose a name for the copy.")


def duplicate_theme(db: Session, membership, row: DocumentTheme, name: Optional[str], *, actor) -> DocumentTheme:
    copy_name = _copy_name(db, DocumentTheme, row.company_id, name, row.name)
    return create_theme(db, membership, {"name": copy_name, **theme_content(row)}, actor=actor)


def make_default(db: Session, membership, row: DocumentTheme, *, actor) -> DocumentTheme:
    if not row.is_active:
        raise DesignError("This theme is archived. Restore it before making it the default.")
    current = default_theme_row(db, row.company_id)
    if current is not None and current.id != row.id:
        before = audit.snapshot(current, THEME_FIELDS)
        current.is_default = False
        db.flush()
        audit.record(db, actor, current, "design_theme.updated", before, audit.snapshot(current, THEME_FIELDS), fields=THEME_FIELDS)
    if not row.is_default:
        before = audit.snapshot(row, THEME_FIELDS)
        row.is_default = True
        db.flush()
        audit.record(db, actor, row, "design_theme.updated", before, audit.snapshot(row, THEME_FIELDS), fields=THEME_FIELDS)
    return row


def archive_theme(db: Session, membership, row: DocumentTheme, *, actor) -> DocumentTheme:
    if not row.is_active:
        return row
    if row.is_default:
        raise DesignError("This is the default theme. Make another theme the default first, then archive this one.")
    users = theme_users(db, row.company_id, [row.id]).get(row.id) or []
    if users:
        raise DesignError(
            f"This theme is used by the layout “{users[0]}”. Give that layout another theme first, then archive this one."
        )
    types = favourite_types(db, row.company_id, [row.id]).get(row.id)
    if types:
        words = {
            "quote": "quotes", "invoice": "invoices", "credit_note": "credit notes", "call_sheet": "call sheets",
            "purchase_order": "purchase orders",
            "delivery_note": "delivery notes", "equipment_list": "equipment lists",
            "order_confirmation": "order confirmations",
            "dunning_letter": "reminder letters",
            "overtime_sheet": "overtime sheets",
            "letter": "letters",
        }
        raise DesignError(
            tr(
                "This theme is the favourite for {types}. Choose another favourite for them first, then archive this one.",
                types=", ".join(tr(words[t]) for t in types),
            )
        )
    before = audit.snapshot(row, THEME_FIELDS)
    row.is_active = False
    db.flush()
    audit.record(db, actor, row, "design_theme.archived", before, audit.snapshot(row, THEME_FIELDS), fields=THEME_FIELDS)
    return row


def restore_theme(db: Session, membership, row: DocumentTheme, *, actor) -> DocumentTheme:
    if row.is_active:
        return row
    _ensure_theme_name_free(db, row.company_id, row.name_key, row.id)
    before = audit.snapshot(row, THEME_FIELDS)
    row.is_active = True
    row.is_default = False
    db.flush()
    audit.record(db, actor, row, "design_theme.restored", before, audit.snapshot(row, THEME_FIELDS), fields=THEME_FIELDS)
    return row


# ─── layouts ────────────────────────────────────────────────────────────────


def layouts(db: Session, membership, *, include_archived: bool = False) -> list[DocumentLayout]:
    """The SHEET layouts; letter layouts have their own list
    (`letter_layout_service`), because their blocks are a different shape."""
    query = scoped(db.query(DocumentLayout), membership).filter(DocumentLayout.kind == "sheet")
    if not include_archived:
        query = query.filter(DocumentLayout.is_active.is_(True))
    return query.order_by(DocumentLayout.is_active.desc(), DocumentLayout.name_key, DocumentLayout.id).all()


def layout(db: Session, membership, layout_id: uuid.UUID) -> Optional[DocumentLayout]:
    return scoped(db.query(DocumentLayout), membership).filter(DocumentLayout.id == layout_id).first()


def block_count(rows: list) -> int:
    return sum(1 for _ in engine.walk(rows or []))


def _sanitised(content: dict) -> dict:
    """The normalised layout with every free text sanitised, as stored."""
    normal = engine.normalise_layout(content)
    for block, _level, _parent in engine.walk(normal["rows"]):
        if block.get("type") == "free_text":
            block["settings"]["html"] = engine.sanitize_rich_text(block["settings"].get("html"))
    return normal


def _asset_ids(rows: list) -> list[str]:
    seen: list[str] = []
    for block, _level, _parent in engine.walk(rows):
        for asset_id in engine.assets_used(block):
            if asset_id not in seen:
                seen.append(asset_id)
    return seen


def _own_assets(db: Session, membership, ids: list[str]) -> dict[str, DocumentAsset]:
    """The company's images among `ids`, removed ones included. An id that
    is not the company's raises LookupError — the router's 404 — because
    naming another company's image must look exactly like naming none."""
    parsed = []
    for value in ids:
        try:
            parsed.append(uuid.UUID(str(value)))
        except ValueError:
            raise LookupError(value) from None
    if not parsed:
        return {}
    found = {str(a.id): a for a in scoped(db.query(DocumentAsset), membership).filter(DocumentAsset.id.in_(parsed)).all()}
    if len(found) != len(set(str(p) for p in parsed)):
        raise LookupError("asset")
    return found


def check(content: dict) -> engine.Plan:
    return engine.plan(_sanitised(content))


def _validated(db: Session, membership, content: dict, kind: str) -> dict:
    if kind != "sheet":
        raise DesignError("Letter layouts come with quotes and invoices. Choose a sheet layout for now.")
    normal = _sanitised(content)
    result = engine.plan(normal)
    if not result.ok:
        raise DesignError(" ".join(result.messages()))
    _own_assets(db, membership, _asset_ids(normal["rows"]))
    return normal


def _theme_ref(db: Session, membership, theme_id) -> Optional[uuid.UUID]:
    if theme_id is None:
        return None
    row = theme(db, membership, theme_id)
    if row is None:
        raise LookupError("theme")
    if not row.is_active:
        raise DesignError(f"The theme “{row.name}” is archived. Restore it or choose another theme.")
    return row.id


def _ensure_layout_name_free(db: Session, company_id, kind: str, key: str, except_id) -> None:
    query = db.query(DocumentLayout.id).filter(
        DocumentLayout.company_id == company_id,
        DocumentLayout.kind == kind,
        DocumentLayout.name_key == key,
        DocumentLayout.is_active.is_(True),
    )
    if except_id is not None:
        query = query.filter(DocumentLayout.id != except_id)
    if query.first():
        raise DesignConflict("Another layout already has this name. Choose a different name.")


def _layout_audit(row: DocumentLayout) -> dict:
    snap = audit.snapshot(row, [f for f in LAYOUT_FIELDS if f != "block_count"])
    snap["block_count"] = block_count(row.rows or [])
    return snap


def create_layout(db: Session, membership, body: dict, *, actor) -> DocumentLayout:
    name = _clean_name(body.get("name"), "layout")
    kind = body.get("kind") or "sheet"
    normal = _validated(db, membership, {"page": body.get("page"), "rows": body.get("rows")}, kind)
    theme_id = _theme_ref(db, membership, body.get("theme_id"))
    _ensure_layout_name_free(db, membership.company_id, kind, name_key(name), None)
    row = DocumentLayout(
        company_id=membership.company_id,
        name=name,
        name_key=name_key(name),
        kind=kind,
        theme_id=theme_id,
        page=normal["page"],
        rows=normal["rows"],
        schema_version=engine.SCHEMA_VERSION,
        version=1,
    )
    db.add(row)
    db.flush()
    audit.record(db, actor, row, "design_layout.created", None, _layout_audit(row), fields=LAYOUT_FIELDS)
    return row


def update_layout(db: Session, membership, row: DocumentLayout, changes: dict, *, actor) -> DocumentLayout:
    if not row.is_active:
        raise DesignError("This layout is archived. Restore it before changing it.")
    expected = changes.get("expected_version")
    if expected is not None and expected != row.version:
        raise DesignConflict(
            "This layout was saved by someone else while you were editing it. Reload it to see their changes, then make yours again."
        )
    before = _layout_audit(row)
    if changes.get("name") is not None:
        name = _clean_name(changes["name"], "layout")
        _ensure_layout_name_free(db, row.company_id, row.kind, name_key(name), row.id)
        row.name, row.name_key = name, name_key(name)
    if "theme_id" in changes:
        row.theme_id = _theme_ref(db, membership, changes["theme_id"])
    if changes.get("page") is not None or changes.get("rows") is not None:
        content = {
            "page": changes["page"] if changes.get("page") is not None else row.page,
            "rows": changes["rows"] if changes.get("rows") is not None else row.rows,
        }
        normal = _validated(db, membership, content, row.kind)
        row.page, row.rows = normal["page"], normal["rows"]
    row.version = (row.version or 1) + 1
    db.flush()
    audit.record(db, actor, row, "design_layout.updated", before, _layout_audit(row), fields=LAYOUT_FIELDS)
    return row


def duplicate_layout(db: Session, membership, row: DocumentLayout, name: Optional[str], *, actor) -> DocumentLayout:
    copy_name = _copy_name(db, DocumentLayout, row.company_id, name, row.name, extra=(DocumentLayout.kind == row.kind,))
    return create_layout(
        db,
        membership,
        {"name": copy_name, "kind": row.kind, "theme_id": row.theme_id if row.theme_id else None, "page": row.page, "rows": row.rows},
        actor=actor,
    )


def archive_layout(db: Session, membership, row: DocumentLayout, *, actor) -> DocumentLayout:
    if not row.is_active:
        return row
    before = _layout_audit(row)
    row.is_active = False
    db.flush()
    audit.record(db, actor, row, "design_layout.archived", before, _layout_audit(row), fields=LAYOUT_FIELDS)
    return row


def restore_layout(db: Session, membership, row: DocumentLayout, *, actor) -> DocumentLayout:
    if row.is_active:
        return row
    _ensure_layout_name_free(db, row.company_id, row.kind, row.name_key, row.id)
    before = _layout_audit(row)
    row.is_active = True
    db.flush()
    audit.record(db, actor, row, "design_layout.restored", before, _layout_audit(row), fields=LAYOUT_FIELDS)
    return row


# ─── images ─────────────────────────────────────────────────────────────────


def assets(db: Session, membership) -> list[DocumentAsset]:
    return (
        scoped(db.query(DocumentAsset), membership)
        .filter(DocumentAsset.is_active.is_(True))
        .order_by(DocumentAsset.created_at.desc(), DocumentAsset.id)
        .all()
    )


def asset(db: Session, membership, asset_id: uuid.UUID) -> Optional[DocumentAsset]:
    return scoped(db.query(DocumentAsset), membership).filter(DocumentAsset.id == asset_id).first()


def asset_users(db: Session, company_id) -> dict[str, list[str]]:
    """`{asset id: [active layout names]}` for the company."""
    out: dict[str, list[str]] = {}
    rows = (
        db.query(DocumentLayout.name, DocumentLayout.rows, DocumentLayout.kind)
        .filter(DocumentLayout.company_id == company_id, DocumentLayout.is_active.is_(True))
        .order_by(DocumentLayout.name_key)
        .all()
    )
    for name, layout_rows, kind in rows:
        # A letter layout stores its blocks flat; the logo box is what uses an image.
        if kind == "letter":
            used = [i for i in [letter_engine.model.logo_asset_id({"blocks": layout_rows or []})] if i]
        elif kind == "email":
            used = mail_engine.asset_ids(layout_rows or [])
        else:
            used = _asset_ids(layout_rows or [])
        for asset_id in used:
            out.setdefault(asset_id, []).append(name)
    return out


def upload_asset(
    db: Session, membership, payload: bytes, *, filename: Optional[str], content_type: Optional[str], alt: Optional[str], actor
) -> DocumentAsset:
    try:
        processed = document_images.process(payload, filename=filename, content_type=content_type)
    except document_images.ImageRefused as error:
        raise DesignError(str(error)) from None
    asset_id = uuid.uuid4()
    extension = "png" if processed.content_type == "image/png" else "jpg"
    key = f"documents/{membership.company_id}/{asset_id}.{extension}"
    s3_service.put_object(key, processed.data, content_type=processed.content_type, cache_control="max-age=86400")
    row = DocumentAsset(
        id=asset_id,
        company_id=membership.company_id,
        kind="image",
        s3_key=key,
        content_type=processed.content_type,
        bytes=len(processed.data),
        width=processed.width,
        height=processed.height,
        sha256=processed.sha256,
        alt_text=(alt or "").strip()[:255] or None,
        original_name=(filename or "").strip()[:255] or None,
        uploaded_by=getattr(getattr(membership, "user", None), "id", None),
    )
    db.add(row)
    db.flush()
    audit.record(db, actor, row, "design_asset.uploaded", None, audit.snapshot(row, ASSET_FIELDS), fields=ASSET_FIELDS)
    return row


def remove_asset(db: Session, membership, row: DocumentAsset, *, actor) -> DocumentAsset:
    if not row.is_active:
        return row
    users = asset_users(db, row.company_id).get(str(row.id)) or []
    if users:
        raise DesignError(
            f"This image is used by the layout “{users[0]}”. Remove it from that layout first, then remove it here."
        )
    before = audit.snapshot(row, ASSET_FIELDS)
    # Soft: the object stays in the bucket and the key in the audit event,
    # like a replaced logo (nothing is hard-deleted).
    row.is_active = False
    db.flush()
    audit.record(db, actor, row, "design_asset.removed", before, audit.snapshot(row, ASSET_FIELDS), fields=ASSET_FIELDS)
    return row


def _read(key: str) -> Optional[bytes]:
    try:
        obj = s3_service.get_s3_client().get_object(Bucket=app_settings.s3_bucket, Key=key)
        return obj["Body"].read()
    except Exception:  # noqa: BLE001 - a missing object prints without it, reported
        return None


# ─── the preview ────────────────────────────────────────────────────────────


@dataclass
class Preview:
    rendered: engine.Rendered


def _branding_logo_found(db: Session, company_id) -> Optional[tuple[str, bytes, str]]:
    """The company's logo, else the installation's light logo (Branding): where
    it is stored, its bytes and what kind of picture it is."""
    company = db.get(Company, company_id)
    keys = [getattr(company, "logo_s3_key", None)]
    site = db.query(SiteSettings).first()
    keys.append(getattr(site, "logo_light_s3_key", None))
    for key in keys:
        if not key:
            continue
        data = _read(key)
        kind = document_images.sniff(data or b"")
        if data and kind:
            return key, data, kind
    return None


def _branding_logo_bytes(db: Session, company_id) -> Optional[tuple[bytes, str]]:
    found = _branding_logo_found(db, company_id)
    return None if found is None else (found[1], found[2])


def branding_logo_key(db: Session, company_id) -> Optional[str]:
    """Where the picture is that the letterhead prints when a layout names
    none. None when there is none it can print (an SVG included)."""
    found = _branding_logo_found(db, company_id)
    return None if found is None else found[0]


def _branding_logo(db: Session, company_id) -> Optional[engine.Asset]:
    logo = _branding_logo_bytes(db, company_id)
    return None if logo is None else engine.Asset(data_uri=document_images.data_uri(*logo), alt="Logo")


def letter_images(db: Session, company_id, layout: Optional[dict]) -> dict[str, str]:
    """The picture a letter layout puts in the logo box, by asset id. A removed
    one still loads: a finalized document's page names it."""
    wanted = letter_engine.model.logo_asset_id(layout or {})
    if not wanted:
        return {}
    row = (
        db.query(DocumentAsset)
        .filter(DocumentAsset.company_id == company_id, DocumentAsset.id == uuid.UUID(wanted))
        .first()
    )
    data = _read(row.s3_key) if row else None
    return {wanted: document_images.data_uri(data, row.content_type)} if data else {}


def check_letter_image(db: Session, membership, layout: dict) -> None:
    """Another company's image is a 404, a removed one is refused."""
    wanted = letter_engine.model.logo_asset_id(layout)
    if wanted and not _own_assets(db, membership, [wanted])[wanted].is_active:
        raise DesignError("The logo picture of this layout was removed. Choose another one.")


def render_assets(db: Session, membership, rows: list) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for asset_id, row in _own_assets(db, membership, _asset_ids(rows)).items():
        if not row.is_active:
            continue  # removed: printed without it, and the renderer says so
        data = _read(row.s3_key)
        if data:
            out[asset_id] = engine.Asset(
                data_uri=document_images.data_uri(data, row.content_type),
                alt=row.alt_text or "",
                width=row.width,
                height=row.height,
            )
    uses_branding = any(
        ((b.get("settings") or {}).get("logo") or {}).get("source") == "branding"
        for b, _l, _p in engine.walk(rows)
        if b.get("type") == "header"
    )
    if uses_branding:
        logo = _branding_logo(db, membership.company_id)
        if logo is not None:
            out["branding"] = logo
    return out


def preview(db: Session, membership, body: dict) -> engine.Rendered:
    """The page for an unsaved layout. Raises `DesignError` for a layout the
    engine refuses and LookupError (404) for another company's theme or image."""
    content = _sanitised({"page": body.get("page"), "rows": body.get("rows")})
    result = engine.plan(content)
    if not result.ok:
        raise DesignError(" ".join(result.messages()))
    if body.get("theme") is not None:
        theme_dict = body["theme"]
    elif body.get("theme_id") is not None:
        row = theme(db, membership, body["theme_id"])
        if row is None:
            raise LookupError("theme")
        theme_dict = theme_content(row)
    else:
        theme_dict = theme_content(theme_row_for(db, membership.company_id, "call_sheet"))
    size = body.get("sample_size") or 10
    return engine.render_document(
        content,
        theme_dict,
        engine.sample_data(content, size),
        render_assets(db, membership, content["rows"]),
        bundled_fonts(),
    )


# ─── letter mode: which layout a document is printed in (DD1) ───────────────


@dataclass
class LetterChoice:
    """The layout and theme a quote, invoice or credit note is printed with,
    and what finalize stores about it (`document_versions.layout_snapshot`)."""

    layout: dict
    theme: dict
    source: str  # "default" | "assigned"
    layout_id: Optional[str] = None
    layout_version: Optional[int] = None

    def snapshot(self) -> dict:
        return {
            "source": self.source,
            "layout_id": self.layout_id,
            "layout_version": self.layout_version,
            "layout": copy.deepcopy(self.layout),
            "theme": copy.deepcopy(self.theme),
        }


def letter_content(row: DocumentLayout) -> dict:
    """A stored letter layout as the engine reads it."""
    return {
        "schema_version": row.schema_version,
        "kind": "letter",
        "page": dict(row.page or {}),
        "blocks": copy.deepcopy(row.rows or []),
    }


def assigned_layout_row(db: Session, company_id: uuid.UUID, doc_type: str, language: Optional[str]) -> Optional[DocumentLayout]:
    """The company's layout for this type: the one for the document's own
    language first, then the one for any language, else None (the default)."""
    rows = (
        db.query(DocumentLayoutAssignment)
        .filter(
            DocumentLayoutAssignment.company_id == company_id,
            DocumentLayoutAssignment.doc_type == doc_type,
            DocumentLayoutAssignment.is_active.is_(True),
        )
        .all()
    )
    by_language = {row.language: row for row in rows}
    chosen = by_language.get(language) or by_language.get(None)
    if chosen is None:
        return None
    return (
        db.query(DocumentLayout)
        .filter(DocumentLayout.id == chosen.layout_id, DocumentLayout.company_id == company_id)
        .first()
    )


def letter_choice(db: Session, company_id: uuid.UUID, doc_type: str, language: Optional[str]) -> LetterChoice:
    """What a document of this type and language is printed with.

    Raises `DesignError` with a sentence when the company's own layout can no
    longer print this document — archived, or missing a block the law
    requires since the rules were written — so a document is never printed
    in a layout that would make it invalid. The default layout cannot fail."""
    row = assigned_layout_row(db, company_id, doc_type, language)
    if row is None:
        return LetterChoice(layout=letter_engine.default_layout(doc_type), theme=theme_content(theme_row_for(db, company_id, doc_type)), source="default")
    noun = letter_engine.model.DOC_NAMES.get(doc_type, doc_type)
    how_to = "Change the layout in Settings, Design, or take it off this document type so the standard layout is used."
    if not row.is_active or row.kind != "letter":
        raise DesignError(f"Your company's {noun} layout “{row.name}” cannot be used because it is archived. {how_to}")
    content = letter_content(row)
    problems = letter_engine.layout_problems(content, doc_type, letter_engine.BLOCK_LABELS)
    if problems:
        raise DesignError(f"Your company's {noun} layout “{row.name}” cannot print this {noun}. {problems[0]} {how_to}")
    theme_row = active_theme(db, company_id, row.theme_id)
    return LetterChoice(
        layout=content,
        theme=theme_content(theme_row or theme_row_for(db, company_id, doc_type)),
        source="assigned",
        layout_id=str(row.id),
        layout_version=row.version,
    )
