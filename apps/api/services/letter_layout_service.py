"""Letter layouts a company designs, and which documents use them (DD2).

A letter layout is a `document_layouts` row with `kind = letter` whose `rows`
are the ordered blocks (`billing/documents/letter`). "Use for" rows in
`document_layout_assignments` say which quotes, invoices or credit notes are
printed with it, per language or for any.

Two rules keep a company from finding out at finalize that a document cannot
be printed: a layout cannot be used for a type it lacks a required block for,
and one that is in use cannot be changed into that or archived. Every query
is company-scoped, every write audited in the caller's transaction.
"""

from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..billing import documents as engine
from ..billing.documents import letter as letter_engine
from ..billing.documents.letter.sample import SAMPLE_CONTACT, sample_document
from ..billing.documents.salutation import greeting
from ..billing.documents.quote import QuoteAssets
from ..billing.documents.quote import labels as quote_labels
from ..core.i18n import tr, translate
from ..models.company import Company
from ..models.document import DOCUMENT_TEXT_KINDS
from ..models.document_design import DocumentLayout, DocumentLayoutAssignment
from . import audit
from . import document_design_service as design
from .document_fonts import bundled_fonts
from .permissions import scoped

KIND = "letter"
ASSIGNMENT_FIELDS = ("doc_type", "language", "layout_id", "is_active")


def layouts(db: Session, membership, *, include_archived: bool = False) -> list[DocumentLayout]:
    query = scoped(db.query(DocumentLayout), membership).filter(DocumentLayout.kind == KIND)
    if not include_archived:
        query = query.filter(DocumentLayout.is_active.is_(True))
    return query.order_by(DocumentLayout.is_active.desc(), DocumentLayout.name_key, DocumentLayout.id).all()


def layout(db: Session, membership, layout_id: uuid.UUID) -> Optional[DocumentLayout]:
    return (
        scoped(db.query(DocumentLayout), membership)
        .filter(DocumentLayout.id == layout_id, DocumentLayout.kind == KIND)
        .first()
    )


def assignments(db: Session, membership) -> list[DocumentLayoutAssignment]:
    return (
        scoped(db.query(DocumentLayoutAssignment), membership)
        # Email layouts (DD4) keep their own rows in the same table.
        .filter(DocumentLayoutAssignment.is_active.is_(True), DocumentLayoutAssignment.doc_type.in_(letter_engine.model.DOC_TYPES))
        .order_by(DocumentLayoutAssignment.doc_type, DocumentLayoutAssignment.language.nulls_first())
        .all()
    )


def _uses(db: Session, membership, layout_id: uuid.UUID) -> list[DocumentLayoutAssignment]:
    return [a for a in assignments(db, membership) if a.layout_id == layout_id]


def _type_word(doc_type: str) -> str:
    return {"quote": tr("quotes"), "invoice": tr("invoices"), "credit_note": tr("credit notes")}.get(doc_type, doc_type)


def _type_list(rows: list[DocumentLayoutAssignment]) -> str:
    return ", ".join(dict.fromkeys(_type_word(a.doc_type) for a in rows))


def _sentences(problems: list[str]) -> str:
    """Each problem in the request's language; joined first, none would match."""
    return " ".join(translate(problem) for problem in problems)


def _content(blocks: list, page: Optional[dict]) -> dict:
    """What is stored: the preset and the blocks, each with only the settings
    the renderer reads."""
    stored = [
        {
            "id": str(b.get("id") or ""),
            "type": b.get("type"),
            "settings": letter_engine.model.block_settings(b),
            **({"place": dict(b["place"])} if b.get("place") else {}),
        }
        for b in blocks
    ]
    preset = (page or {}).get("preset") or letter_engine.model.DEFAULT_PRESET
    return {
        "schema_version": letter_engine.SCHEMA_VERSION,
        "kind": KIND,
        "page": {"preset": preset},
        "blocks": stored,
    }


def _checked(content: dict, doc_types: list[Optional[str]]) -> dict:
    for doc_type in doc_types:
        problems = letter_engine.layout_problems(content, doc_type, letter_engine.BLOCK_LABELS)
        if problems:
            raise design.DesignError(_sentences(problems))
    return content


def _audit(row: DocumentLayout) -> dict:
    snap = audit.snapshot(row, [f for f in design.LAYOUT_FIELDS if f != "block_count"])
    snap["block_count"] = len(row.rows or [])
    return snap


def create(db: Session, membership, body: dict, *, actor) -> DocumentLayout:
    """A new layout: the given blocks, or a copy of the standard page."""
    name = design._clean_name(body.get("name"), "layout")
    blocks = body.get("blocks")
    if blocks is None:
        blocks = letter_engine.default_layout("quote")["blocks"]
    content = _checked(_content(blocks, body.get("page")), [None])
    design.check_letter_image(db, membership, content)
    theme_id = design._theme_ref(db, membership, body.get("theme_id"))
    design._ensure_layout_name_free(db, membership.company_id, KIND, design.name_key(name), None)
    row = DocumentLayout(
        company_id=membership.company_id,
        name=name,
        name_key=design.name_key(name),
        kind=KIND,
        theme_id=theme_id,
        page=content["page"],
        rows=content["blocks"],
        schema_version=content["schema_version"],
        version=1,
    )
    db.add(row)
    db.flush()
    audit.record(db, actor, row, "design_layout.created", None, _audit(row), fields=design.LAYOUT_FIELDS)
    return row


def update(db: Session, membership, row: DocumentLayout, changes: dict, *, actor) -> DocumentLayout:
    if not row.is_active:
        raise design.DesignError("This layout is archived. Restore it before changing it.")
    expected = changes.get("expected_version")
    if expected is not None and expected != row.version:
        raise design.DesignConflict(
            "This layout was saved by someone else while you were editing it. Reload it to see their changes, then make yours again."
        )
    before = _audit(row)
    if changes.get("name") is not None:
        name = design._clean_name(changes["name"], "layout")
        design._ensure_layout_name_free(db, row.company_id, KIND, design.name_key(name), row.id)
        row.name, row.name_key = name, design.name_key(name)
    if "theme_id" in changes:
        row.theme_id = design._theme_ref(db, membership, changes["theme_id"])
    if changes.get("blocks") is not None or changes.get("page") is not None:
        blocks = changes["blocks"] if changes.get("blocks") is not None else row.rows
        page = changes["page"] if changes.get("page") is not None else row.page
        # Every type it is used for must still be printable after the save.
        used_for = list(dict.fromkeys(a.doc_type for a in _uses(db, membership, row.id)))
        content = _checked(_content(blocks, page), [None, *used_for])
        design.check_letter_image(db, membership, content)
        row.page, row.rows = content["page"], content["blocks"]
    row.version = (row.version or 1) + 1
    db.flush()
    audit.record(db, actor, row, "design_layout.updated", before, _audit(row), fields=design.LAYOUT_FIELDS)
    return row


def duplicate(db: Session, membership, row: DocumentLayout, name: Optional[str], *, actor) -> DocumentLayout:
    copy_name = design._copy_name(db, DocumentLayout, row.company_id, name, row.name, extra=(DocumentLayout.kind == KIND,))
    return create(
        db, membership,
        {"name": copy_name, "theme_id": row.theme_id, "page": row.page, "blocks": row.rows},
        actor=actor,
    )


def archive(db: Session, membership, row: DocumentLayout, *, actor) -> DocumentLayout:
    if not row.is_active:
        return row
    used = _uses(db, membership, row.id)
    if used:
        raise design.DesignError(
            tr(
                "The layout “{name}” is used for {types}. Choose another layout or the standard one for them first.",
                name=row.name, types=_type_list(used),
            )
        )
    before = _audit(row)
    row.is_active = False
    db.flush()
    audit.record(db, actor, row, "design_layout.archived", before, _audit(row), fields=design.LAYOUT_FIELDS)
    return row


def restore(db: Session, membership, row: DocumentLayout, *, actor) -> DocumentLayout:
    if row.is_active:
        return row
    design._ensure_layout_name_free(db, row.company_id, KIND, row.name_key, row.id)
    before = _audit(row)
    row.is_active = True
    db.flush()
    audit.record(db, actor, row, "design_layout.restored", before, _audit(row), fields=design.LAYOUT_FIELDS)
    return row


# ─── which documents use which layout ───────────────────────────────────────


def _current(db: Session, membership, doc_type: str, language: Optional[str]) -> Optional[DocumentLayoutAssignment]:
    return next(
        (a for a in assignments(db, membership) if a.doc_type == doc_type and a.language == language), None
    )


def _retire(db: Session, row: DocumentLayoutAssignment, *, actor) -> None:
    before = audit.snapshot(row, ASSIGNMENT_FIELDS)
    row.is_active = False
    db.flush()
    audit.record(
        db, actor, row, "design_layout.unassigned", before, audit.snapshot(row, ASSIGNMENT_FIELDS),
        fields=ASSIGNMENT_FIELDS,
    )


def use(db: Session, membership, row: DocumentLayout, doc_type: str, language: Optional[str], *, actor) -> DocumentLayoutAssignment:
    """Print this type (in this language, or any) with `row` from now on.
    Finalized documents keep the layout they were printed with."""
    if not row.is_active:
        raise design.DesignError("This layout is archived. Restore it before using it.")
    _checked(design.letter_content(row), [doc_type])
    current = _current(db, membership, doc_type, language)
    if current is not None and current.layout_id == row.id:
        return current
    if current is not None:
        _retire(db, current, actor=actor)
    new = DocumentLayoutAssignment(
        company_id=membership.company_id, doc_type=doc_type, language=language, layout_id=row.id
    )
    db.add(new)
    try:
        db.flush()
    except IntegrityError:
        raise design.DesignConflict(
            "Someone else chose a layout for this document type at the same moment. Reload and look again."
        ) from None
    audit.record(
        db, actor, new, "design_layout.assigned", None, audit.snapshot(new, ASSIGNMENT_FIELDS), fields=ASSIGNMENT_FIELDS
    )
    return new


def use_standard(db: Session, membership, doc_type: str, language: Optional[str], *, actor) -> None:
    """Back to the built-in layout for this type and language."""
    current = _current(db, membership, doc_type, language)
    if current is not None:
        _retire(db, current, actor=actor)


# ─── preview ────────────────────────────────────────────────────────────────


def _preset_texts(db: Session, company_id, doc_type: str, language: str, document: dict) -> dict:
    """The company's preset texts, as a new document of this
    type would start with them (Settings → Document texts), filled with the
    invented document's own names and dates."""
    from .quote_service import fill_text, text_template

    values = {
        "salutation": greeting(None, language),
        "customer_number": document["customer_no"],
        "company_name": document["company"].get("name") or "",
        "customer_name": document["recipient"]["name"],
        "supplier_name": document["recipient"]["name"],
        "project_name": document["project"],
        "valid_until": quote_labels.fmt_date(document["valid_until"], language),
        "due_date": quote_labels.fmt_date(document["due_date"], language),
        "contact_name": SAMPLE_CONTACT,
    }
    return {
        f"{kind}_text": fill_text(text_template(db, company_id, language, kind, doc_type), values, tuple(values))
        for kind in DOCUMENT_TEXT_KINDS
    }


def preview(db: Session, membership, body: dict, *, on_screen: bool = False) -> engine.Rendered:
    """An unsaved layout over an invented document, under the company's own
    letterhead, logo, theme and preset texts."""
    from .quote_service import company_block, fill_placeholders

    company = db.query(Company).filter(Company.id == membership.company_id).one()
    doc_type = body.get("doc_type") or "quote"
    language = body.get("language") or "de"
    blocks = body.get("blocks")
    if blocks is None:
        blocks = letter_engine.default_layout(doc_type)["blocks"]
    content = _content(blocks, body.get("page"))
    design.check_letter_image(db, membership, content)
    theme_id = design._theme_ref(db, membership, body.get("theme_id"))
    theme_row = design.theme(db, membership, theme_id) if theme_id else design.theme_row_for(db, company.id, doc_type)
    logo = design._branding_logo(db, company.id)
    document = sample_document(doc_type, language, company_block(db, company))
    document.update(_preset_texts(db, company.id, doc_type, language, document))
    fill_placeholders(document, {})
    if body.get("head_style") == "compact":
        document["head_style"] = "compact"
    try:
        return letter_engine.render_letter(
            content,
            document,
            design.theme_content(theme_row),
            bundled_fonts(),
            QuoteAssets(
                logo_data_uri=logo.data_uri if logo is not None else None,
                layout_images=design.letter_images(db, company.id, content),
            ),
            on_screen=on_screen,
        )
    except engine.LayoutRefused as error:
        raise design.DesignError(_sentences(error.problems)) from None
