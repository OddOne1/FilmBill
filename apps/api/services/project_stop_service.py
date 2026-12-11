"""Stops of a project: the rules, away from the HTTP layer (multi-stop projects).

A stop is a thin grouping (`models/project.py::ProjectStop`). What lives here:
creating and retiring one, its derived dates, and **moving** strips, budgets
and documents between stops, in every direction, with the same plan used for
the preview and for the move so the two cannot disagree.

**A move changes a link and nothing else.** A finalized quote or invoice keeps
its content, number, totals and stored PDF (CLAUDE.md rule 3); only the stop it
is *listed under* changes, and every moved row gets an audit event with the
stop before and after. A credit note always travels with its invoice, and every
version of a quote travels together, because listing one half of such a pair
under another stop would split a thing that is one subject.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models.call_sheet import CallSheet
from ..models.document import Document
from ..models.project import (
    STOP_STATUSES,
    Budget,
    Project,
    ProjectBlock,
    ProjectStop,
)
from . import audit, invoice_service
from .permissions import scoped


class StopError(ValueError):
    """A refusal a user can act on. The router answers 409 (or 404/422) with the sentence."""


STOP_CREATED = "project_stop.created"
STOP_UPDATED = "project_stop.updated"
STOP_RETIRED = "project_stop.retired"
STOP_RESTORED = "project_stop.restored"
#: One event per moved row, on the row itself, so a document's own history
#: shows where it was listed and who moved it.
MOVED = "stop.moved"

STOP_AUDITED: tuple[str, ...] = (
    "name",
    "position",
    "status",
    "client_party_id",
    "notes",
    "is_active",
)

#: What the move endpoint can move.
MOVE_KINDS: tuple[str, ...] = ("strip", "budget", "document")

#: The words a project may call its stops, offered as a choice by the screen.
#: The field itself is free text; this list is a convenience and is not a
#: vocabulary the server enforces.
LABEL_SUGGESTIONS: tuple[tuple[str, str], ...] = (
    ("Stop", "Stops"),
    ("Episode", "Episodes"),
    ("Event", "Events"),
    ("Week", "Weeks"),
    ("Leg", "Legs"),
    ("Drehblock", "Drehblöcke"),
    ("Halt", "Halte"),
    ("Folge", "Folgen"),
    ("Veranstaltung", "Veranstaltungen"),
)


def check_status(value: str) -> str:
    if value not in STOP_STATUSES:
        raise StopError(
            f"{value!r} is not a status a stop can have. The four are {', '.join(STOP_STATUSES)}."
        )
    return value


# ─── Reading ────────────────────────────────────────────────────────────────


def get_stop(db: Session, membership, project: Project, stop_id: uuid.UUID) -> Optional[ProjectStop]:
    return (
        scoped(db.query(ProjectStop), membership)
        .filter(ProjectStop.id == stop_id, ProjectStop.project_id == project.id)
        .first()
    )


def usable_stop(db: Session, membership, project: Project, stop_id: Optional[uuid.UUID]) -> Optional[ProjectStop]:
    """The stop a new row is created in. None for None (project level).
    Raises `LookupError` for a stop that is not this project's (the router
    answers 404) and `StopError` for a retired one."""
    if stop_id is None:
        return None
    row = get_stop(db, membership, project, stop_id)
    if row is None:
        raise LookupError("stop")
    if not row.is_active:
        raise StopError(f"{row.name} is retired. Restore it first, or choose another place.")
    return row


def list_stops(db: Session, membership, project: Project, *, include_retired: bool = False) -> list[ProjectStop]:
    query = scoped(db.query(ProjectStop), membership).filter(ProjectStop.project_id == project.id)
    if not include_retired:
        query = query.filter(ProjectStop.is_active.is_(True))
    return query.order_by(ProjectStop.position, ProjectStop.created_at).all()


def stop_dates(db: Session, stop_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, tuple[date, date]]:
    """`{stop_id: (first day, last day)}` from the stop's active strips. A stop
    with no strip has no entry: its dates are not known, and nothing invents
    them."""
    ids = list(stop_ids)
    if not ids:
        return {}
    rows = (
        db.query(ProjectBlock.stop_id, func.min(ProjectBlock.start_date), func.max(ProjectBlock.end_date))
        .filter(ProjectBlock.stop_id.in_(ids), ProjectBlock.is_active.is_(True))
        .group_by(ProjectBlock.stop_id)
        .all()
    )
    return {stop_id: (first, last) for stop_id, first, last in rows}


def stop_counts(db: Session, stop_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, dict[str, int]]:
    """How many strips, budgets, quotes, invoices (credit notes included) and
    call sheets are listed under each stop."""
    ids = list(stop_ids)
    out = {i: {"strips": 0, "budgets": 0, "quotes": 0, "invoices": 0, "call_sheets": 0} for i in ids}
    if not ids:
        return out
    for stop_id, total in (
        db.query(ProjectBlock.stop_id, func.count())
        .filter(ProjectBlock.stop_id.in_(ids), ProjectBlock.is_active.is_(True))
        .group_by(ProjectBlock.stop_id)
    ):
        out[stop_id]["strips"] = int(total)
    for stop_id, total in (
        db.query(Budget.stop_id, func.count())
        .filter(Budget.stop_id.in_(ids), Budget.is_active.is_(True))
        .group_by(Budget.stop_id)
    ):
        out[stop_id]["budgets"] = int(total)
    for stop_id, kind, total in (
        db.query(Document.stop_id, Document.type, func.count())
        .filter(Document.stop_id.in_(ids), Document.is_active.is_(True))
        .group_by(Document.stop_id, Document.type)
    ):
        out[stop_id]["quotes" if kind == "quote" else "invoices"] += int(total)
    for stop_id, total in (
        db.query(ProjectBlock.stop_id, func.count(CallSheet.id))
        .join(CallSheet, CallSheet.block_id == ProjectBlock.id)
        .filter(ProjectBlock.stop_id.in_(ids), ProjectBlock.is_active.is_(True))
        .group_by(ProjectBlock.stop_id)
    ):
        out[stop_id]["call_sheets"] = int(total)
    return out


# ─── Creating, changing, retiring ───────────────────────────────────────────


def create_stop(
    db: Session,
    membership,
    project: Project,
    *,
    name: str,
    status: str = "planning",
    client_party_id: Optional[uuid.UUID] = None,
    notes: Optional[str] = None,
) -> ProjectStop:
    """A stop at the end of the project's list. In the caller's transaction."""
    check_status(status)
    name = (name or "").strip()
    if not name:
        raise StopError("The name of the stop is empty. Give it a name, for example the city.")
    last = (
        scoped(db.query(func.max(ProjectStop.position)), membership)
        .filter(ProjectStop.project_id == project.id)
        .scalar()
    )
    row = ProjectStop(
        company_id=membership.company_id,
        project_id=project.id,
        name=name,
        position=(last + 1) if last is not None else 1,
        status=status,
        client_party_id=client_party_id,
        notes=notes,
    )
    db.add(row)
    db.flush()
    return row


def open_documents(db: Session, stop: ProjectStop) -> list[Document]:
    """What would still need somebody: every draft listed under the stop, and
    every finalized invoice that is not paid or cancelled."""
    rows = (
        db.query(Document)
        .filter(Document.stop_id == stop.id, Document.is_active.is_(True))
        .order_by(Document.created_at)
        .all()
    )
    invoices = [d for d in rows if d.type == "invoice" and d.status != "draft"]
    amounts = invoice_service.amounts_for(db, invoices)
    out = []
    for doc in rows:
        if doc.status == "draft":
            out.append(doc)
        elif doc.type == "invoice" and invoice_service.derived_status(doc, amounts.get(doc.id)) not in (
            "paid",
            "cancelled",
        ):
            out.append(doc)
    return out


def retire_refusal(db: Session, stop: ProjectStop) -> Optional[str]:
    """A sentence saying why the stop cannot be retired, or None."""
    open_ = open_documents(db, stop)
    if not open_:
        return None
    names = ", ".join((d.number or d.title or "a draft") for d in open_[:5])
    more = f" and {len(open_) - 5} more" if len(open_) > 5 else ""
    return (
        f"{stop.name} still has {len(open_)} open document(s): {names}{more}. "
        "Finalize or discard the drafts, get unpaid invoices paid or credited, "
        "or move them to another stop, then retire it."
    )


# ─── Moving ─────────────────────────────────────────────────────────────────


@dataclass
class MoveItem:
    kind: str
    id: uuid.UUID
    label: str
    from_stop_id: Optional[uuid.UUID]
    #: A finalized document: the window says that its content is not touched.
    finalized: bool = False
    #: True for rows added because they travel with a requested one.
    follows: bool = False


@dataclass
class MovePlan:
    to_stop_id: Optional[uuid.UUID]
    items: list[MoveItem] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def changes(self) -> list[MoveItem]:
        """The rows that are not already where they are going."""
        return [i for i in self.items if i.from_stop_id != self.to_stop_id]


def _doc_label(doc: Document) -> str:
    kind = {"quote": "Quote", "invoice": "Invoice", "credit_note": "Credit note"}.get(doc.type, doc.type)
    ident = doc.number or doc.title or "draft"
    suffix = f" V{doc.version}" if doc.type == "quote" and doc.version and doc.version > 1 else ""
    return f"{kind} {ident}{suffix}"


def _document_group(db: Session, membership, project: Project, start: list[Document]) -> list[Document]:
    """The requested documents plus everything that must travel with them: all
    versions of a quote, a credit note with its invoice. Walked to a fixed point."""
    seen: dict[uuid.UUID, Document] = {d.id: d for d in start}
    queue = list(start)
    while queue:
        doc = queue.pop()
        related: list[Document] = []
        related += (
            scoped(db.query(Document), membership)
            .filter(Document.chain_id == doc.chain_id, Document.project_id == project.id)
            .all()
        )
        if doc.type == "invoice":
            related += (
                scoped(db.query(Document), membership)
                .filter(Document.source_document_id == doc.id, Document.type == "credit_note")
                .all()
            )
        if doc.type == "credit_note" and doc.source_document_id is not None:
            source = scoped(db.query(Document), membership).filter(Document.id == doc.source_document_id).first()
            if source is not None:
                related.append(source)
        for other in related:
            if other.id not in seen:
                seen[other.id] = other
                queue.append(other)
    return list(seen.values())


def plan_move(
    db: Session,
    membership,
    project: Project,
    *,
    kind: str,
    ids: list[uuid.UUID],
    to_stop: Optional[ProjectStop],
) -> MovePlan:
    """What a move would touch. Raises `LookupError` for an id that is not in
    this project (the router answers 404), `StopError` for a refusal."""
    if kind not in MOVE_KINDS:
        raise StopError(f"{kind!r} cannot be moved. Strips, budgets and documents can.")
    if not ids:
        raise StopError("Nothing was chosen to move.")
    if to_stop is not None:
        if not to_stop.is_active:
            raise StopError(f"{to_stop.name} is retired. Restore it first, or choose another place.")
    plan = MovePlan(to_stop_id=to_stop.id if to_stop else None)

    if kind == "strip":
        rows = (
            scoped(db.query(ProjectBlock), membership)
            .filter(
                ProjectBlock.id.in_(ids),
                ProjectBlock.project_id == project.id,
                ProjectBlock.is_active.is_(True),
            )
            .all()
        )
        if len(rows) != len(set(ids)):
            raise LookupError("strip")
        sheet_counts = dict(
            db.query(CallSheet.block_id, func.count())
            .filter(CallSheet.block_id.in_([r.id for r in rows]))
            .group_by(CallSheet.block_id)
            .all()
        )
        for row in sorted(rows, key=lambda r: r.start_date):
            label = f"{(row.label or row.type).strip()} {row.start_date.isoformat()} to {row.end_date.isoformat()}"
            plan.items.append(MoveItem("strip", row.id, label, row.stop_id))
        sheets = sum(sheet_counts.values())
        plan.notes.append(
            "A strip takes its crew, equipment, hotel stays"
            + (f" and its {sheets} call sheet(s)" if sheets else " and call sheets")
            + " with it."
        )
    elif kind == "budget":
        rows = (
            scoped(db.query(Budget), membership)
            .filter(Budget.id.in_(ids), Budget.project_id == project.id, Budget.is_active.is_(True))
            .all()
        )
        if len(rows) != len(set(ids)):
            raise LookupError("budget")
        for row in sorted(rows, key=lambda r: r.name):
            plan.items.append(MoveItem("budget", row.id, f"Budget {row.name}", row.stop_id))
    else:
        rows = (
            scoped(db.query(Document), membership)
            .filter(Document.id.in_(ids), Document.project_id == project.id, Document.is_active.is_(True))
            .all()
        )
        if len(rows) != len(set(ids)):
            raise LookupError("document")
        requested = {r.id for r in rows}
        group = _document_group(db, membership, project, rows)
        for doc in sorted(group, key=lambda d: (d.type, d.created_at)):
            plan.items.append(
                MoveItem(
                    "document",
                    doc.id,
                    _doc_label(doc),
                    doc.stop_id,
                    finalized=doc.status != "draft",
                    follows=doc.id not in requested,
                )
            )
        moved_ids = {d.id for d in group}
        derived = (
            scoped(db.query(func.count(Document.id)), membership)
            .filter(
                Document.source_document_id.in_(moved_ids),
                Document.type == "invoice",
                Document.id.notin_(moved_ids),
                Document.is_active.is_(True),
            )
            .scalar()
        )
        if derived:
            plan.notes.append(
                f"{derived} invoice(s) made from these quotes stay where they are. Move them separately if they belong with the quote."
            )
        if any(i.finalized for i in plan.items):
            plan.notes.append(
                "Finalized documents keep their content, number and PDF. Only the place they are listed under changes, and it is recorded in the audit log."
            )
    return plan


def apply_move(db: Session, membership, plan: MovePlan, *, actor: audit.Actor, reason: Optional[str] = None) -> int:
    """Carry out a plan; one audit event per row that actually changes. No commit.
    Returns how many rows changed."""
    model = {"strip": ProjectBlock, "budget": Budget, "document": Document}
    changed = 0
    for item in plan.changes:
        row = db.get(model[item.kind], item.id)
        before = {"stop_id": row.stop_id}
        row.stop_id = plan.to_stop_id
        db.flush()
        audit.record(
            db,
            actor,
            row,
            MOVED,
            before,
            {"stop_id": row.stop_id},
            reason=reason,
            fields=("stop_id",),
        )
        changed += 1
    return changed


# ─── Duplicate a stop ───────────────────────────────────────────────────────

STOP_DUPLICATED = "project_stop.duplicated"


@dataclass
class DuplicateResult:
    stop: ProjectStop
    strips: int
    budgets: int
    notes: list[str] = field(default_factory=list)


def duplicate_stop(
    db: Session,
    membership,
    project: Project,
    source: ProjectStop,
    *,
    name: str,
    start_date: Optional[date],
    actor: audit.Actor,
    copy_budget: bool,
) -> DuplicateResult:
    """A new stop that starts from `source`: its strips and their days shifted
    so the first one starts on `start_date`, and a copy of its newest budget.

    Not copied, and the result says so: crew bookings (a person is booked for
    dates, and the new dates are somebody else's question), gear bookings,
    hotel stays and call sheets, and the documents, which belong to the stop
    they were made in. The copy of the budget is unlocked and has no extras
    (`budget_service.duplicate`).
    """
    from . import budget_service, calendar_service

    strips = (
        scoped(db.query(ProjectBlock), membership)
        .filter(
            ProjectBlock.project_id == project.id,
            ProjectBlock.stop_id == source.id,
            ProjectBlock.is_active.is_(True),
        )
        .order_by(ProjectBlock.start_date, ProjectBlock.position)
        .all()
    )
    if strips and start_date is None:
        raise StopError(
            f"{source.name} has strips, so the copy needs a start date. Choose the day its first strip should start."
        )
    new = create_stop(
        db, membership, project, name=name, status="planning", client_party_id=source.client_party_id, notes=source.notes
    )
    audit.record(
        db, actor, new, STOP_CREATED, None, audit.snapshot(new, STOP_AUDITED), fields=STOP_AUDITED,
        reason=f"Copied from {source.name}",
    )
    first = strips[0].start_date if strips else None
    for strip in strips:
        # `duplicate_block` shifts every strip by the same offset: the new start of
        # this strip is its old start plus the distance between the first strips.
        shifted = strip.start_date + (start_date - first)
        copy, _ = calendar_service.duplicate_block(db, membership, project, strip, shifted, actor=actor)
        copy.stop_id = new.id
    db.flush()

    budgets = 0
    notes: list[str] = []
    if copy_budget:
        newest = (
            scoped(db.query(Budget), membership)
            .filter(Budget.project_id == project.id, Budget.stop_id == source.id, Budget.is_active.is_(True))
            .order_by(Budget.created_at.desc())
            .first()
        )
        if newest is not None:
            clone = budget_service.duplicate(db, membership, newest, name=newest.name)
            clone.stop_id = new.id
            db.flush()
            audit.record(
                db, actor, clone, budget_service.BUDGET_DUPLICATED, None,
                {"copied_from": str(newest.id), "copied_from_name": newest.name, "name": clone.name},
            )
            budgets = 1
    else:
        notes.append("The budget was not copied: you may not edit budgets.")
    notes.append("Crew, gear, hotel stays and call sheets were not copied. Book them for the new dates.")
    audit.record(
        db, actor, new, STOP_DUPLICATED, None,
        {"copied_from": str(source.id), "copied_from_name": source.name, "strips": len(strips), "budgets": budgets},
        reason=f"Copied from {source.name}",
    )
    return DuplicateResult(stop=new, strips=len(strips), budgets=budgets, notes=notes)


# ─── Names that carry the stop ──────────────────────────────────────────────


def display_name(project_name: str, stop_name: Optional[str]) -> str:
    """"Series – Stop 3 – Köln" for a document or sheet that belongs to a stop,
    the project's own name otherwise. One place, so a subject line, a default
    title and a call sheet title always say the same thing."""
    stop_name = (stop_name or "").strip()
    return f"{project_name} – {stop_name}" if stop_name else project_name
