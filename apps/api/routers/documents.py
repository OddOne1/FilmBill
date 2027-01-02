"""Document design (D1): themes, sheet layouts, images, preview and PDF preview.

**Permissions.** Reading — the lists, the catalog, the preview — needs
`design.view` (everybody but the tax advisor). Writing needs `design.edit`
(owner, admin, producer). A missing permission is a 404 (rule 6), as is a
theme, layout or image of another company, named in a path or in a body.

**One renderer.** `POST /documents/preview` returns the HTML the engine
renders for an UNSAVED layout; `POST /documents/preview/pdf` sends that same
string to Gotenberg (`_rendered` is the one place both get it from). The web
app shows the HTML in a sandboxed iframe and never draws a sheet itself.

**No DELETE route.** Themes and layouts are archived and restored; an image
is removed (soft), and not while an active layout uses it.
"""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..billing import documents as engine
from ..billing.documents import letter as letter_engine
from ..billing.documents import mail as mail_engine
from ..core.i18n import translate
from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL, Membership, require
from ..models.document_design import DocumentAsset, DocumentLayout, DocumentTheme
from ..schemas.document_design import (
    AssetList,
    AssetResponse,
    CompanyLogoResponse,
    BlockTypeInfo,
    DesignCatalog,
    FontInfo,
    LayoutCheck,
    LayoutContent,
    LayoutCreate,
    LayoutDuplicate,
    LayoutList,
    LayoutPage,
    LayoutProblem,
    LayoutResponse,
    LayoutSummary,
    LayoutUpdate,
    LetterAssignment,
    LetterAssignmentList,
    LetterBlockInfo,
    LetterCatalog,
    LetterDocTypeInfo,
    LetterGrid,
    LetterLayoutCreate,
    LetterLayoutList,
    LetterLayoutResponse,
    LetterLayoutUpdate,
    LetterPreviewRequest,
    LetterUse,
    MailAssignment,
    MailAssignmentList,
    MailBlockInfo,
    MailCatalog,
    MailLayoutCreate,
    MailLayoutList,
    MailLayoutResponse,
    MailLayoutUpdate,
    MailPreviewRequest,
    MailPreviewResponse,
    MailUse,
    NamedToken,
    ThemeFavourite,
    PreviewRequest,
    PreviewResponse,
    ThemeContent,
    ThemeCreate,
    ThemeDuplicate,
    ThemeList,
    ThemeResponse,
    ThemeUpdate,
)
from ..services import audit, document_design_service as service, document_images, letter_layout_service as letters, mail_layout_service as mails
from ..services.document_pdf import pdf_from_rendered
from ..services.pdf_service import PdfRenderError
from .files import proxy_url_for

router = APIRouter(tags=["documents"])

#: A preview request is bounded work: the engine caps rows and blocks, and
#: this caps the body before it is parsed.
MAX_PREVIEW_BODY = 1024 * 1024
PDF_FAILED = (
    "The PDF preview could not be made because the PDF service did not answer. "
    "Try again in a minute; if it keeps failing, tell your administrator."
)


def _not_found():
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)


def _run(db: Session, call):
    try:
        result = call()
    except service.DesignConflict as error:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from None
    except service.DesignError as error:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None
    except LookupError:
        db.rollback()
        _not_found()
    db.commit()
    return result


def _bounded(request: Request) -> None:
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_PREVIEW_BODY:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="This layout is too large to preview. Remove some blocks or shorten the free text.",
        )


# ─── responses ──────────────────────────────────────────────────────────────


def _themes(db: Session, membership: Membership, rows: list[DocumentTheme]) -> list[ThemeResponse]:
    users = service.theme_users(db, membership.company_id, [r.id for r in rows])
    favourites = service.favourite_types(db, membership.company_id, [r.id for r in rows])
    return [
        ThemeResponse(
            id=row.id,
            name=row.name,
            palette=row.palette or {},
            fonts=row.fonts or {},
            text_styles=row.text_styles or {},
            is_default=row.is_default,
            is_active=row.is_active,
            schema_version=row.schema_version,
            used_by=users.get(row.id, []),
            favourite_for=favourites.get(row.id, []),
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


def _theme_names(db: Session, membership: Membership, ids) -> dict:
    ids = [i for i in ids if i]
    if not ids:
        return {}
    return dict(db.query(DocumentTheme.id, DocumentTheme.name).filter(DocumentTheme.company_id == membership.company_id, DocumentTheme.id.in_(ids)).all())


def _summary(row: DocumentLayout, names: dict) -> dict:
    return dict(
        id=row.id,
        name=row.name,
        kind=row.kind,
        theme_id=row.theme_id,
        theme_name=names.get(row.theme_id),
        version=row.version,
        is_active=row.is_active,
        block_count=service.block_count(row.rows or []),
        updated_at=row.updated_at,
    )


def _layout(db: Session, membership: Membership, row: DocumentLayout) -> LayoutResponse:
    db.refresh(row)
    names = _theme_names(db, membership, [row.theme_id])
    return LayoutResponse(
        **_summary(row, names),
        page=row.page or {},
        rows=row.rows or [],
        schema_version=row.schema_version,
        created_at=row.created_at,
    )


def _assets(db: Session, membership: Membership, rows: list[DocumentAsset]) -> list[AssetResponse]:
    users = service.asset_users(db, membership.company_id)
    out = []
    for row in rows:
        try:
            url = proxy_url_for(row.s3_key)
        except Exception:  # noqa: BLE001 - a URL that cannot be minted shows no thumbnail
            url = None
        out.append(
            AssetResponse(
                id=row.id,
                content_type=row.content_type,
                bytes=row.bytes,
                width=row.width,
                height=row.height,
                alt_text=row.alt_text,
                original_name=row.original_name,
                url=url,
                is_active=row.is_active,
                used_by=users.get(str(row.id), []),
                created_at=row.created_at,
            )
        )
    return out


def _theme_or_404(db, membership, theme_id) -> DocumentTheme:
    row = service.theme(db, membership, theme_id)
    if row is None:
        _not_found()
    return row


def _layout_or_404(db, membership, layout_id) -> DocumentLayout:
    row = service.layout(db, membership, layout_id)
    # A letter layout is not a sheet: the sheet routes do not know its shape.
    if row is None or row.kind != "sheet":
        _not_found()
    return row


# ─── the catalog ────────────────────────────────────────────────────────────


@router.get("/documents/catalog", response_model=DesignCatalog)
def catalog(membership: Membership = Depends(require("design.view"))):
    """What the editor offers: the block types (fixed or growing, with a
    ready-made block of each), the bundled fonts, the theme's colour names
    and text styles, the defaults and the sample sizes."""
    blocks = []
    for kind in engine.BLOCK_TYPES.values():
        behaviour = "depends" if kind.type == "container" else ("flowing" if kind.flowing else "fixed")
        blocks.append(
            BlockTypeInfo(
                type=kind.type,
                label=kind.label,
                description=kind.description,
                behaviour=behaviour,
                default_block=engine.new_block(kind.type, "new"),
            )
        )
    from ..billing.documents.theme import PALETTE_LABELS, TEXT_STYLE_LABELS

    return DesignCatalog(
        blocks=blocks,
        fonts=[FontInfo(id=f.id, label=f.label, category=f.category) for f in engine.FONT_FAMILIES.values()],
        palette_tokens=[NamedToken(name=t, label=PALETTE_LABELS[t]) for t in engine.PALETTE_TOKENS],
        text_styles=[NamedToken(name=s, label=TEXT_STYLE_LABELS[s]) for s in engine.TEXT_STYLES],
        default_theme=ThemeContent(**engine.default_theme()),
        default_page=LayoutPage(**engine.normalise_layout({})["page"]),
        sample_sizes=list(engine.SAMPLE_SIZES),
        max_depth=engine.MAX_DEPTH,
    )


# ─── themes ─────────────────────────────────────────────────────────────────


@router.get("/documents/themes", response_model=ThemeList)
def list_themes(
    include_archived: bool = Query(default=False),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.view")),
):
    return ThemeList(themes=_themes(db, membership, service.themes(db, membership, include_archived=include_archived)))


@router.post("/documents/themes", response_model=ThemeResponse, status_code=status.HTTP_201_CREATED)
def create_theme(
    body: ThemeCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    actor = audit.actor_from(request, membership=membership)
    row = _run(db, lambda: service.create_theme(db, membership, body.model_dump(exclude_unset=True), actor=actor))
    db.refresh(row)
    return _themes(db, membership, [row])[0]


@router.get("/documents/themes/{theme_id}", response_model=ThemeResponse)
def read_theme(theme_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(require("design.view"))):
    return _themes(db, membership, [_theme_or_404(db, membership, theme_id)])[0]


@router.patch("/documents/themes/{theme_id}", response_model=ThemeResponse)
def update_theme(
    theme_id: uuid.UUID,
    body: ThemeUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    row = _theme_or_404(db, membership, theme_id)
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: service.update_theme(db, membership, row, body.model_dump(exclude_unset=True), actor=actor))
    db.refresh(row)
    return _themes(db, membership, [row])[0]


@router.post("/documents/themes/{theme_id}/duplicate", response_model=ThemeResponse, status_code=status.HTTP_201_CREATED)
def duplicate_theme(
    theme_id: uuid.UUID,
    body: ThemeDuplicate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    row = _theme_or_404(db, membership, theme_id)
    actor = audit.actor_from(request, membership=membership)
    copy = _run(db, lambda: service.duplicate_theme(db, membership, row, body.name, actor=actor))
    db.refresh(copy)
    return _themes(db, membership, [copy])[0]


@router.post("/documents/themes/{theme_id}/default", response_model=ThemeResponse)
def make_default_theme(
    theme_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    """The theme a layout without its own theme uses. One per company."""
    row = _theme_or_404(db, membership, theme_id)
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: service.make_default(db, membership, row, actor=actor))
    db.refresh(row)
    return _themes(db, membership, [row])[0]


@router.post("/documents/themes/{theme_id}/favourite", response_model=ThemeResponse)
def make_favourite_theme(
    theme_id: uuid.UUID,
    body: ThemeFavourite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    """The theme this document type is printed with, unless its layout names
    its own. One per company and type."""
    row = _theme_or_404(db, membership, theme_id)
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: service.set_favourite(db, membership, row, body.doc_type, actor=actor))
    db.refresh(row)
    return _themes(db, membership, [row])[0]


@router.post("/documents/theme-favourites/clear", response_model=ThemeList)
def clear_favourite_theme(
    body: ThemeFavourite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    """Back to the company's default theme for this document type."""
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: service.clear_favourite(db, membership, body.doc_type, actor=actor))
    return ThemeList(themes=_themes(db, membership, service.themes(db, membership)))


@router.post("/documents/themes/{theme_id}/archive", response_model=ThemeResponse)
def archive_theme(
    theme_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    row = _theme_or_404(db, membership, theme_id)
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: service.archive_theme(db, membership, row, actor=actor))
    db.refresh(row)
    return _themes(db, membership, [row])[0]


@router.post("/documents/themes/{theme_id}/restore", response_model=ThemeResponse)
def restore_theme(
    theme_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    row = _theme_or_404(db, membership, theme_id)
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: service.restore_theme(db, membership, row, actor=actor))
    db.refresh(row)
    return _themes(db, membership, [row])[0]


# ─── layouts ────────────────────────────────────────────────────────────────


@router.get("/documents/layouts", response_model=LayoutList)
def list_layouts(
    include_archived: bool = Query(default=False),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.view")),
):
    rows = service.layouts(db, membership, include_archived=include_archived)
    names = _theme_names(db, membership, {r.theme_id for r in rows})
    return LayoutList(layouts=[LayoutSummary(**_summary(r, names)) for r in rows])


@router.post("/documents/layouts/check", response_model=LayoutCheck)
def check_layout(
    body: LayoutContent,
    request: Request,
    membership: Membership = Depends(require("design.view")),
):
    """The engine's verdict on a layout, without saving it: what the editor
    asks before it applies a drag or a keyboard move, so the rules have one
    home (the engine) and the sentence is the engine's."""
    _bounded(request)
    result = service.check(body.model_dump(mode="json"))
    return LayoutCheck(
        ok=result.ok,
        problems=[LayoutProblem(block_id=p.block_id, message=p.message) for p in result.problems],
        content_width_mm=result.content_width_mm,
        widths_mm=result.widths,
        flowing=result.flowing,
        levels=result.levels,
    )


@router.post("/documents/layouts", response_model=LayoutResponse, status_code=status.HTTP_201_CREATED)
def create_layout(
    body: LayoutCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    _bounded(request)
    actor = audit.actor_from(request, membership=membership)
    payload = body.model_dump(mode="json")
    payload["theme_id"] = body.theme_id
    row = _run(db, lambda: service.create_layout(db, membership, payload, actor=actor))
    return _layout(db, membership, row)


@router.get("/documents/layouts/{layout_id}", response_model=LayoutResponse)
def read_layout(layout_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(require("design.view"))):
    return _layout(db, membership, _layout_or_404(db, membership, layout_id))


@router.patch("/documents/layouts/{layout_id}", response_model=LayoutResponse)
def update_layout(
    layout_id: uuid.UUID,
    body: LayoutUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    """Every save is checked by the engine and counts as a new `version`.
    `expected_version` refuses a save over somebody else's newer one."""
    _bounded(request)
    row = _layout_or_404(db, membership, layout_id)
    actor = audit.actor_from(request, membership=membership)
    changes = body.model_dump(mode="json", exclude_unset=True)
    if "theme_id" in changes and changes["theme_id"] is not None:
        changes["theme_id"] = uuid.UUID(changes["theme_id"])
    _run(db, lambda: service.update_layout(db, membership, row, changes, actor=actor))
    return _layout(db, membership, row)


@router.post("/documents/layouts/{layout_id}/duplicate", response_model=LayoutResponse, status_code=status.HTTP_201_CREATED)
def duplicate_layout(
    layout_id: uuid.UUID,
    body: LayoutDuplicate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    row = _layout_or_404(db, membership, layout_id)
    actor = audit.actor_from(request, membership=membership)
    copy = _run(db, lambda: service.duplicate_layout(db, membership, row, body.name, actor=actor))
    return _layout(db, membership, copy)


@router.post("/documents/layouts/{layout_id}/archive", response_model=LayoutResponse)
def archive_layout(
    layout_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    row = _layout_or_404(db, membership, layout_id)
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: service.archive_layout(db, membership, row, actor=actor))
    return _layout(db, membership, row)


@router.post("/documents/layouts/{layout_id}/restore", response_model=LayoutResponse)
def restore_layout(
    layout_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    row = _layout_or_404(db, membership, layout_id)
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: service.restore_layout(db, membership, row, actor=actor))
    return _layout(db, membership, row)


# ─── images ─────────────────────────────────────────────────────────────────


@router.get("/documents/assets", response_model=AssetList)
def list_assets(db: Session = Depends(get_db), membership: Membership = Depends(require("design.view"))):
    return AssetList(assets=_assets(db, membership, service.assets(db, membership)))


@router.get("/documents/assets/company-logo", response_model=CompanyLogoResponse)
def company_logo(db: Session = Depends(get_db), membership: Membership = Depends(require("design.view"))):
    """The picture the letterhead prints when a layout names none, so that the
    editor can show what is being cut."""
    key = service.branding_logo_key(db, membership.company_id)
    return CompanyLogoResponse(url=proxy_url_for(key) if key else None)


@router.post("/documents/assets", response_model=AssetResponse, status_code=status.HTTP_201_CREATED)
async def upload_asset(
    request: Request,
    file: UploadFile = File(...),
    alt_text: Optional[str] = Form(default=None, max_length=255),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    """PNG, JPEG or WebP by CONTENT, at most 2 MB, decoded and re-encoded.
    An SVG is refused with its own sentence."""
    payload = await file.read(document_images.MAX_BYTES + 1)
    actor = audit.actor_from(request, membership=membership)
    row = _run(
        db,
        lambda: service.upload_asset(
            db,
            membership,
            payload,
            filename=file.filename,
            content_type=file.content_type,
            alt=alt_text,
            actor=actor,
        ),
    )
    db.refresh(row)
    return _assets(db, membership, [row])[0]


@router.post("/documents/assets/{asset_id}/remove", response_model=AssetResponse)
def remove_asset(
    asset_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    """Refused while an active layout uses the image, naming the layout."""
    row = service.asset(db, membership, asset_id)
    if row is None:
        _not_found()
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: service.remove_asset(db, membership, row, actor=actor))
    db.refresh(row)
    return _assets(db, membership, [row])[0]


# ─── the preview ────────────────────────────────────────────────────────────


def _rendered(db: Session, membership: Membership, body: PreviewRequest) -> engine.Rendered:
    """The ONE place both preview routes get their page from."""
    payload = body.model_dump(mode="json")
    payload["theme_id"] = body.theme_id
    # Only what the editor sent: a style it left out keeps the theme
    # default's values, not the schema's.
    payload["theme"] = body.theme.model_dump(exclude_unset=True) if body.theme is not None else None
    try:
        return service.preview(db, membership, payload)
    except service.DesignError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None
    except LookupError:
        _not_found()


@router.post("/documents/preview", response_model=PreviewResponse)
def preview(
    body: PreviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.view")),
):
    """The HTML the engine renders for an unsaved layout, with `sample_size`
    people in every growing block. This string IS the PDF's page."""
    _bounded(request)
    rendered = _rendered(db, membership, body)
    return PreviewResponse(html=rendered.html, warnings=rendered.warnings)


@router.post("/documents/preview/pdf", responses={200: {"content": {"application/pdf": {}}}})
def preview_pdf(
    body: PreviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.view")),
):
    """The same page through Gotenberg. Page breaks are exact only here."""
    _bounded(request)
    rendered = _rendered(db, membership, body)
    try:
        pdf = pdf_from_rendered(rendered)
    except PdfRenderError:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=PDF_FAILED) from None
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="sheet-preview.pdf"', "Cache-Control": "no-store"},
    )


# ─── letter layouts: quotes, invoices, credit notes (DD2) ───────────────────


def _letter_or_404(db, membership, letter_id) -> DocumentLayout:
    row = letters.layout(db, membership, letter_id)
    if row is None:
        _not_found()
    return row


def _letter_responses(db: Session, membership: Membership, rows: list[DocumentLayout]) -> list[LetterLayoutResponse]:
    names = _theme_names(db, membership, {r.theme_id for r in rows})
    used = letters.assignments(db, membership)
    return [
        LetterLayoutResponse(
            id=row.id,
            name=row.name,
            theme_id=row.theme_id,
            theme_name=names.get(row.theme_id),
            version=row.version,
            is_active=row.is_active,
            page=row.page,
            blocks=row.rows,
            used_for=[
                LetterAssignment(doc_type=a.doc_type, language=a.language, layout_id=a.layout_id)
                for a in used
                if a.layout_id == row.id
            ],
            updated_at=row.updated_at,
        )
        for row in rows
    ]


def _letter(db: Session, membership: Membership, row: DocumentLayout) -> LetterLayoutResponse:
    db.refresh(row)
    return _letter_responses(db, membership, [row])[0]


@router.get("/documents/letter/catalog", response_model=LetterCatalog)
def letter_catalog(membership: Membership = Depends(require("design.view"))):
    """The blocks a quote, invoice or credit note can be made of, which of
    them each document cannot do without, and the standard page."""
    return LetterCatalog(
        grid=LetterGrid(columns=letter_engine.grid.COLUMNS, row_mm=letter_engine.grid.ROW_MM),
        blocks=[
            LetterBlockInfo(type=b.type, label=b.label, zone=b.zone, movable=b.type not in letter_engine.grid.FIXED)
            for b in letter_engine.BLOCKS.values()
        ],
        doc_types=[
            LetterDocTypeInfo(
                doc_type=doc_type,
                required=list(letter_engine.required_blocks(doc_type)),
                locked_columns=list(letter_engine.model.LOCKED_COLUMNS[doc_type]),
                absent_columns=list(letter_engine.model.ABSENT_COLUMNS.get(doc_type, ())),
                standard_blocks=letter_engine.default_layout(doc_type)["blocks"],
                absent_blocks=list(letter_engine.model.ABSENT_BLOCKS.get(doc_type, ())),
            )
            for doc_type in letter_engine.model.DOC_TYPES
        ],
        item_columns=list(letter_engine.model.ITEM_COLUMNS),
        languages=list(letter_engine.model.LANGUAGES),
        presets=list(letter_engine.PRESETS),
    )


@router.get("/documents/letter/layouts", response_model=LetterLayoutList)
def list_letter_layouts(
    include_archived: bool = Query(default=False),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.view")),
):
    rows = letters.layouts(db, membership, include_archived=include_archived)
    return LetterLayoutList(layouts=_letter_responses(db, membership, rows))


@router.post("/documents/letter/layouts", response_model=LetterLayoutResponse, status_code=status.HTTP_201_CREATED)
def create_letter_layout(
    body: LetterLayoutCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    _bounded(request)
    actor = audit.actor_from(request, membership=membership)
    payload = body.model_dump(mode="json")
    payload["theme_id"] = body.theme_id
    row = _run(db, lambda: letters.create(db, membership, payload, actor=actor))
    return _letter(db, membership, row)


@router.get("/documents/letter/layouts/{letter_id}", response_model=LetterLayoutResponse)
def read_letter_layout(
    letter_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(require("design.view"))
):
    return _letter(db, membership, _letter_or_404(db, membership, letter_id))


@router.patch("/documents/letter/layouts/{letter_id}", response_model=LetterLayoutResponse)
def update_letter_layout(
    letter_id: uuid.UUID,
    body: LetterLayoutUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    _bounded(request)
    row = _letter_or_404(db, membership, letter_id)
    actor = audit.actor_from(request, membership=membership)
    changes = body.model_dump(mode="json", exclude_unset=True)
    if changes.get("theme_id") is not None:
        changes["theme_id"] = body.theme_id
    _run(db, lambda: letters.update(db, membership, row, changes, actor=actor))
    return _letter(db, membership, row)


@router.post(
    "/documents/letter/layouts/{letter_id}/duplicate",
    response_model=LetterLayoutResponse,
    status_code=status.HTTP_201_CREATED,
)
def duplicate_letter_layout(
    letter_id: uuid.UUID,
    body: LayoutDuplicate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    row = _letter_or_404(db, membership, letter_id)
    actor = audit.actor_from(request, membership=membership)
    copy = _run(db, lambda: letters.duplicate(db, membership, row, body.name, actor=actor))
    return _letter(db, membership, copy)


@router.post("/documents/letter/layouts/{letter_id}/archive", response_model=LetterLayoutResponse)
def archive_letter_layout(
    letter_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    row = _letter_or_404(db, membership, letter_id)
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: letters.archive(db, membership, row, actor=actor))
    return _letter(db, membership, row)


@router.post("/documents/letter/layouts/{letter_id}/restore", response_model=LetterLayoutResponse)
def restore_letter_layout(
    letter_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    row = _letter_or_404(db, membership, letter_id)
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: letters.restore(db, membership, row, actor=actor))
    return _letter(db, membership, row)


@router.post("/documents/letter/layouts/{letter_id}/use", response_model=LetterLayoutResponse)
def use_letter_layout(
    letter_id: uuid.UUID,
    body: LetterUse,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    """Print this document type with this layout from now on."""
    row = _letter_or_404(db, membership, letter_id)
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: letters.use(db, membership, row, body.doc_type, body.language, actor=actor))
    return _letter(db, membership, row)


def _assignment_list(db: Session, membership: Membership) -> LetterAssignmentList:
    return LetterAssignmentList(
        assignments=[
            LetterAssignment(doc_type=a.doc_type, language=a.language, layout_id=a.layout_id)
            for a in letters.assignments(db, membership)
        ]
    )


@router.get("/documents/letter/assignments", response_model=LetterAssignmentList)
def list_letter_assignments(
    db: Session = Depends(get_db), membership: Membership = Depends(require("design.view"))
):
    return _assignment_list(db, membership)


@router.post("/documents/letter/assignments/standard", response_model=LetterAssignmentList)
def use_standard_letter_layout(
    body: LetterUse,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    """Back to the standard page for this document type and language."""
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: letters.use_standard(db, membership, body.doc_type, body.language, actor=actor))
    return _assignment_list(db, membership)


def _letter_rendered(
    db: Session, membership: Membership, body: LetterPreviewRequest, *, on_screen: bool = False
) -> engine.Rendered:
    payload = body.model_dump(mode="json")
    payload["theme_id"] = body.theme_id
    try:
        return letters.preview(db, membership, payload, on_screen=on_screen)
    except service.DesignError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None
    except LookupError:
        _not_found()


@router.post("/documents/letter/preview", response_model=PreviewResponse)
def letter_preview(
    body: LetterPreviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.view")),
):
    """An unsaved layout over an invented document, as the PDF would be made,
    with the footer drawn on the page."""
    _bounded(request)
    rendered = _letter_rendered(db, membership, body, on_screen=True)
    return PreviewResponse(html=rendered.html, warnings=rendered.warnings)


@router.post("/documents/letter/preview/pdf", responses={200: {"content": {"application/pdf": {}}}})
def letter_preview_pdf(
    body: LetterPreviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.view")),
):
    _bounded(request)
    rendered = _letter_rendered(db, membership, body)
    try:
        pdf = pdf_from_rendered(rendered)
    except PdfRenderError:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=PDF_FAILED) from None
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="layout-preview.pdf"', "Cache-Control": "no-store"},
    )


# ─── email layouts (DD4) ─────────────────────────────────────────────────────


def _mail_or_404(db, membership, mail_id) -> DocumentLayout:
    row = mails.layout(db, membership, mail_id)
    if row is None:
        _not_found()
    return row


def _mail_assignment(assignment) -> MailAssignment:
    return MailAssignment(
        doc_type=mails.doc_type_of(assignment), language=assignment.language, layout_id=assignment.layout_id
    )


def _mail_responses(db: Session, membership: Membership, rows: list[DocumentLayout]) -> list[MailLayoutResponse]:
    names = _theme_names(db, membership, {r.theme_id for r in rows})
    used = mails.assignments(db, membership)
    return [
        MailLayoutResponse(
            id=row.id,
            name=row.name,
            theme_id=row.theme_id,
            theme_name=names.get(row.theme_id),
            version=row.version,
            is_active=row.is_active,
            blocks=row.rows,
            used_for=[_mail_assignment(a) for a in used if a.layout_id == row.id],
            updated_at=row.updated_at,
        )
        for row in rows
    ]


def _mail(db: Session, membership: Membership, row: DocumentLayout) -> MailLayoutResponse:
    db.refresh(row)
    return _mail_responses(db, membership, [row])[0]


def _mail_blocks(blocks) -> Optional[list[dict]]:
    return None if blocks is None else [b.model_dump(mode="json", exclude_none=True) for b in blocks]


@router.get("/documents/mail/catalog", response_model=MailCatalog)
def mail_catalog(membership: Membership = Depends(require("design.view"))):
    """The blocks an email layout can be made of."""
    return MailCatalog(
        blocks=[
            MailBlockInfo(
                type=kind, label=label, required=kind in mail_engine.REQUIRED, single=kind in mail_engine.model.SINGLE
            )
            for kind, label in mail_engine.BLOCK_LABELS.items()
        ],
        default_blocks=mail_engine.default_blocks(),
        logo_width=mail_engine.model.LOGO_WIDTH,
        default_logo_width=mail_engine.model.DEFAULT_LOGO_WIDTH,
        image_width=mail_engine.model.IMAGE_WIDTH,
    )


@router.get("/documents/mail/layouts", response_model=MailLayoutList)
def list_mail_layouts(
    include_archived: bool = Query(default=False),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.view")),
):
    return MailLayoutList(
        layouts=_mail_responses(db, membership, mails.layouts(db, membership, include_archived=include_archived))
    )


@router.post("/documents/mail/layouts", response_model=MailLayoutResponse, status_code=status.HTTP_201_CREATED)
def create_mail_layout(
    body: MailLayoutCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    _bounded(request)
    actor = audit.actor_from(request, membership=membership)
    payload = {"name": body.name, "theme_id": body.theme_id, "blocks": _mail_blocks(body.blocks)}
    row = _run(db, lambda: mails.create(db, membership, payload, actor=actor))
    return _mail(db, membership, row)


@router.get("/documents/mail/layouts/{mail_id}", response_model=MailLayoutResponse)
def read_mail_layout(
    mail_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(require("design.view"))
):
    return _mail(db, membership, _mail_or_404(db, membership, mail_id))


@router.patch("/documents/mail/layouts/{mail_id}", response_model=MailLayoutResponse)
def update_mail_layout(
    mail_id: uuid.UUID,
    body: MailLayoutUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    _bounded(request)
    row = _mail_or_404(db, membership, mail_id)
    actor = audit.actor_from(request, membership=membership)
    changes = body.model_dump(mode="json", exclude_unset=True)
    if "theme_id" in changes:
        changes["theme_id"] = body.theme_id
    if "blocks" in changes:
        changes["blocks"] = _mail_blocks(body.blocks)
    _run(db, lambda: mails.update(db, membership, row, changes, actor=actor))
    return _mail(db, membership, row)


@router.post(
    "/documents/mail/layouts/{mail_id}/duplicate",
    response_model=MailLayoutResponse,
    status_code=status.HTTP_201_CREATED,
)
def duplicate_mail_layout(
    mail_id: uuid.UUID,
    body: LayoutDuplicate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    row = _mail_or_404(db, membership, mail_id)
    actor = audit.actor_from(request, membership=membership)
    copy = _run(db, lambda: mails.duplicate(db, membership, row, body.name, actor=actor))
    return _mail(db, membership, copy)


@router.post("/documents/mail/layouts/{mail_id}/archive", response_model=MailLayoutResponse)
def archive_mail_layout(
    mail_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    row = _mail_or_404(db, membership, mail_id)
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: mails.archive(db, membership, row, actor=actor))
    return _mail(db, membership, row)


@router.post("/documents/mail/layouts/{mail_id}/restore", response_model=MailLayoutResponse)
def restore_mail_layout(
    mail_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    row = _mail_or_404(db, membership, mail_id)
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: mails.restore(db, membership, row, actor=actor))
    return _mail(db, membership, row)


@router.post("/documents/mail/layouts/{mail_id}/use", response_model=MailLayoutResponse)
def use_mail_layout(
    mail_id: uuid.UUID,
    body: MailUse,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    """Send this document type's mails with this layout from now on."""
    row = _mail_or_404(db, membership, mail_id)
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: mails.use(db, membership, row, body.doc_type, body.language, actor=actor))
    return _mail(db, membership, row)


def _mail_assignment_list(db: Session, membership: Membership) -> MailAssignmentList:
    return MailAssignmentList(assignments=[_mail_assignment(a) for a in mails.assignments(db, membership)])


@router.get("/documents/mail/assignments", response_model=MailAssignmentList)
def list_mail_assignments(db: Session = Depends(get_db), membership: Membership = Depends(require("design.view"))):
    return _mail_assignment_list(db, membership)


@router.post("/documents/mail/assignments/standard", response_model=MailAssignmentList)
def use_plain_mail(
    body: MailUse,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.edit")),
):
    """Back to the plain mail for this document type and language."""
    actor = audit.actor_from(request, membership=membership)
    _run(db, lambda: mails.use_standard(db, membership, body.doc_type, body.language, actor=actor))
    return _mail_assignment_list(db, membership)


@router.post("/documents/mail/preview", response_model=MailPreviewResponse)
def mail_preview(
    body: MailPreviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("design.view")),
):
    """An unsaved layout over an invented document, as the mail would be made."""
    _bounded(request)
    payload = {
        "doc_type": body.doc_type, "language": body.language, "theme_id": body.theme_id,
        "blocks": _mail_blocks(body.blocks),
    }
    try:
        subject, rendered = mails.preview(db, membership, payload)
    except service.DesignError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None
    except LookupError:
        _not_found()
    return MailPreviewResponse(
        subject=subject, html=rendered.html, text=rendered.text, warnings=[translate(w) for w in rendered.warnings]
    )
