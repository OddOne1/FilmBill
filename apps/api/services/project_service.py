"""Projects and production days: the rules, away from the HTTP layer.

What is here rather than in `routers/projects.py`: the number allocation and
its transaction boundary, the day-range expansion, the list of fields an
audit row records, and the party archive guard's project source. The router
does lookups, permissions and response shapes.

**The number is allocated inside the caller's transaction** (CLAUDE.md
rule 5). `allocate_number` holds `SELECT … FOR UPDATE` on the series row and
does not commit, so a project whose INSERT fails consumes no number and a
project that commits has both the number and the row that records it — or
neither. `create_project` therefore flushes and never commits: the router
owns the commit, and `test_projects_api.py` proves the rollback case by
failing the insert after the allocation and asserting the counter did not
move.
"""

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable, Optional, Sequence

from sqlalchemy import distinct, func
from sqlalchemy.orm import Session

from ..models.party import Party
from ..models.project import (
    PROJECT_DAY_TYPES,
    PROJECT_SERIES_TYPE,
    PROJECT_STATUSES,
    Project,
    ProjectDay,
)
from . import audit
from .number_series import (
    NumberSeriesMissing,
    allocate_number,
)
from .party_service import register_archive_blocker
from .permissions import scoped


class ProjectError(ValueError):
    """A refusal a user can act on. The router answers 409 with the sentence."""


# ─── What an audit row records ──────────────────────────────────────────────
#
# Named fields rather than the whole row, for `audit.snapshot`'s reason:
# adding a column must not silently start logging it.

#: E-fixes. The one rule that opens a project (`GET /projects/{id}` and
#: its tabs): the routes require it, and My schedule asks it to decide
#: whether a project name is a link — so a link never leads to a 404.
OPEN_PERMISSION = "projects.view"


def may_open(membership) -> bool:
    return membership.can(OPEN_PERMISSION)


PROJECT_AUDITED: tuple[str, ...] = (
    "project_number",
    "name",
    "client_party_id",
    "description",
    "status",
    "start_date",
    "end_date",
    "notes",
    "stop_label",
    "stop_label_plural",
    "language",
    "base_hours",
    "overtime_all_in",
    "default_break_minutes",
    "overtime_factor",
    "time_tracking",
)

PROJECT_DAY_AUDITED: tuple[str, ...] = (
    "date",
    "type",
    "location",
    "location_id",
    "call_time",
    "wrap_time",
    "notes",
    "is_active",
)

PROJECT_CREATED = "project.created"
PROJECT_UPDATED = "project.updated"
PROJECT_STATUS_CHANGED = "project.status_changed"
DAY_CREATED = "project_day.created"
DAY_UPDATED = "project_day.updated"
DAY_REMOVED = "project_day.removed"


# ─── Vocabulary checks ──────────────────────────────────────────────────────


def check_status(value: str) -> str:
    if value not in PROJECT_STATUSES:
        raise ProjectError(
            f"{value!r} is not a project status. The four are "
            f"{', '.join(PROJECT_STATUSES)}."
        )
    return value


def check_day_type(value: str) -> str:
    if value not in PROJECT_DAY_TYPES:
        raise ProjectError(
            f"{value!r} is not a production-day type. SCOPE §11.3 lists "
            f"{', '.join(PROJECT_DAY_TYPES)}."
        )
    return value


# ─── Creating a project ─────────────────────────────────────────────────────


def create_project(
    db: Session,
    membership,
    *,
    name: str,
    start_date: date,
    end_date: Optional[date] = None,
    client_party_id: Optional[uuid.UUID] = None,
    description: Optional[str] = None,
    status: str = "planning",
    notes: Optional[str] = None,
    language: Optional[str] = None,
    actor: Optional[audit.Actor] = None,
) -> Project:
    """A project with its number, in the CALLER's transaction. No commit.

    The number comes from the `project` series through the same
    `allocate_number` that will number invoices, so the one promise about
    numbers has one implementation. A company with no active `project`
    series — somebody switched it off — is a `ProjectError` and so a 409,
    not a 500: it names the screen that fixes it.
    """
    check_status(status)
    if end_date is not None and end_date < start_date:
        raise ProjectError(
            f"the end date ({end_date}) is before the start date "
            f"({start_date}). Leave it empty if the wrap is not booked yet."
        )

    project = Project(
        company_id=membership.company_id,
        name=name.strip(),
        client_party_id=client_party_id,
        description=description,
        status=status,
        start_date=start_date,
        end_date=end_date,
        notes=notes,
        language=language,
        # Filled in two statements down. Not nullable in the database, so the
        # flush below is the first point at which it has to be right.
        project_number="",
    )

    try:
        plan = allocate_number(
            db,
            company_id=membership.company_id,
            document_type=PROJECT_SERIES_TYPE,
            # The project's own start date decides the period, so a project
            # starting in January 2027 planned in December 2026 is numbered
            # in the year it runs. Out-of-order dates are allowed with a
            # warning (D45) and the warning is the series' business.
            document_date=start_date,
            entity_type="projects",
            entity_id=project.id,
            actor=actor,
        )
    except NumberSeriesMissing as error:
        raise ProjectError(str(error)) from None

    project.project_number = plan.number
    db.add(project)
    db.flush()
    return project


# ─── Days ───────────────────────────────────────────────────────────────────


def active_days(db: Session, project: Project) -> list[ProjectDay]:
    return (
        db.query(ProjectDay)
        .filter(
            ProjectDay.project_id == project.id,
            ProjectDay.is_active.is_(True),
        )
        .order_by(ProjectDay.date, ProjectDay.type)
        .all()
    )


def count_days_of_type(
    db: Session,
    project_id: uuid.UUID,
    day_type: str,
    block_id: Optional[uuid.UUID] = None,
) -> int:
    """How many DATES have an active day of this type. What a `days:<type>`
    global's value is.

    **Distinct dates, not rows** (B2a, [Guessing] — an open decision for
    Mathias, SCOPE D99). Two strips may cover the same date: a BTS shoot
    overlapping the main shoot on 4 March is one shoot day for the budget,
    not two. A date that is shoot in one strip and travel in another counts
    once as shoot and once as travel. Before strips existed A2's unique index
    allowed one active row per (date, type), so rows and distinct dates were
    the same number and every stored global is unchanged by this.

    Active rows only: a shoot day taken out of the plan is not a shoot day,
    and a budget that still billed for it would be wrong in the direction
    nobody checks.

    `block_id` limits the count to one strip (`days:<type>:<strip id>`).
    """
    query = db.query(func.count(distinct(ProjectDay.date))).filter(
        ProjectDay.project_id == project_id,
        ProjectDay.type == day_type,
        ProjectDay.is_active.is_(True),
    )
    if block_id is not None:
        query = query.filter(ProjectDay.block_id == block_id)
    return int(query.scalar() or 0)


def day_counts_by_type(
    db: Session, project_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, dict[str, int]]:
    """`{project_id: {type: distinct dates}}` over active days, in one query.

    The same rule as `count_days_of_type`, for every type and many projects
    at once — the project list, the day list and the calendar print these,
    and a screen whose number disagreed with the budget's global would be a
    screen nobody trusts.
    """
    if not project_ids:
        return {}
    rows = (
        db.query(
            ProjectDay.project_id,
            ProjectDay.type,
            func.count(distinct(ProjectDay.date)),
        )
        .filter(
            ProjectDay.project_id.in_(list(project_ids)),
            ProjectDay.is_active.is_(True),
        )
        .group_by(ProjectDay.project_id, ProjectDay.type)
        .all()
    )
    counts: dict[uuid.UUID, dict[str, int]] = {}
    for project_id, day_type, total in rows:
        counts.setdefault(project_id, {})[day_type] = int(total)
    return counts


def dates_in_range(
    start: date, end: date, *, skip_weekends: bool = False
) -> list[date]:
    """Every date from `start` to `end` inclusive, weekends optionally out.

    Pure, so the weekend rule is testable without a project. Saturday and
    Sunday are `weekday()` 5 and 6; nothing here knows about public
    holidays, because a holiday calendar is region-pack data that P7's
    overtime engine brings (SCOPE §11.4) and guessing one now would put
    Austrian holidays on a German shoot.
    """
    if end < start:
        raise ProjectError(
            f"the range ends ({end}) before it starts ({start})."
        )
    span = (end - start).days
    if span > 730:
        raise ProjectError(
            f"that range is {span + 1} days. A production day range is a "
            f"block of a shoot, not two years of calendar — add them in "
            f"shorter runs."
        )
    found = []
    for offset in range(span + 1):
        day = start + timedelta(days=offset)
        if skip_weekends and day.weekday() >= 5:
            continue
        found.append(day)
    return found


def create_day_range(
    db: Session,
    membership,
    project: Project,
    *,
    start: date,
    end: date,
    day_type: str,
    skip_weekends: bool = False,
) -> tuple[list[ProjectDay], list[date], list[date]]:
    """Create the days in the range. Returns `(created, existing, skipped)`.

    One transaction, and it reports what it did rather than failing on the
    first collision: adding "the 5th to the 12th as shoot days" over a block
    that already has three of them is a normal act, and refusing the whole
    range because of them would make somebody enter the gaps by hand.

    `existing` is the dates that already had an active day of this type;
    `skipped` is the weekends left out, so the screen can say "8 days added,
    2 weekend days skipped" instead of silently producing a different
    number of days than the person asked for (rule 17c — a silent screen is
    the failure mode).
    """
    check_day_type(day_type)
    wanted = dates_in_range(start, end, skip_weekends=skip_weekends)
    all_dates = dates_in_range(start, end)
    skipped = [day for day in all_dates if day not in set(wanted)]

    # Days outside any strip only: that is what `uq_project_days_loose`
    # keeps unique, and a strip's shoot day on the same date is counted once
    # with this one anyway (distinct dates).
    taken = {
        row.date
        for row in db.query(ProjectDay)
        .filter(
            ProjectDay.project_id == project.id,
            ProjectDay.type == day_type,
            ProjectDay.is_active.is_(True),
            ProjectDay.block_id.is_(None),
        )
        .all()
    }

    created: list[ProjectDay] = []
    existing: list[date] = []
    for day in wanted:
        if day in taken:
            existing.append(day)
            continue
        row = ProjectDay(
            company_id=membership.company_id,
            project_id=project.id,
            date=day,
            type=day_type,
            is_active=True,
        )
        db.add(row)
        created.append(row)
    db.flush()
    return created, existing, skipped


# ─── Projects as a reason a party cannot be archived (A2) ───────────────────
#
# Registered HERE, at the bottom of the module that owns the referring table
# — which is what `party_service`'s registration point is for, and the same
# shape `catalog_service` and `party_service` use for the tax registry.
#
# An archived client on a live project would leave that project resolving its
# recipient from a row the party list no longer shows. The refusal names the
# project, because "the party is in use" is not something anybody can act on.


def _projects_using_party(db: Session, party: Party) -> list:
    """Non-archived projects whose client is this party."""
    from .tax_references import Referrer

    rows = (
        db.query(Project)
        .filter(
            Project.company_id == party.company_id,
            Project.client_party_id == party.id,
            Project.status != "archived",
        )
        .order_by(Project.project_number)
        .all()
    )
    return [
        Referrer(kind="project", name=f"{row.project_number} {row.name}")
        for row in rows
    ]


def register_referrers() -> None:
    """Tell the party archive registry about projects.

    A function as well as the call below, matching `party_service`'s own
    shape: `main.py` can call it explicitly, and a test that imports this
    module without going through `main` still gets the guard. The registry
    is idempotent, so both happening is harmless.
    """
    register_archive_blocker(_projects_using_party)


register_referrers()


# ─── Deleting a project that never issued anything ──────────────────────────
#
# Archive is the normal way out of a project and always works. Delete exists
# for the project that was a mistake or a test: it is allowed only while
# nothing in it is a record the company has to keep, and it takes the whole
# project with it. What blocks it is data, not a rule per country: a
# finalized quote, invoice or credit note (BAO §132 keeps the invoices; a
# finalized quote is withdrawn), a released call sheet (the crew may hold a
# copy), and booked costs. Everything else — drafts, budgets, days, strips,
# crew, gear, locations, bookings — is the project's own working material
# and goes with it.

#: Every table `purge.plan` may reach from a project. A test fails when the
#: walk finds a table that is not named here, so a new table that hangs off a
#: project has to be looked at by a person before delete will remove it.
KNOWN_PROJECT_TABLES: frozenset[str] = frozenset({
    "projects", "project_blocks", "project_days", "project_locations", "location_attachments",
    "hotel_stays", "restaurant_bookings", "crew_assignments", "crew_assignment_days",
    "gear_bookings", "gear_booking_days", "call_sheets", "call_sheet_revisions", "call_sheet_events",
    "budgets", "budget_sections", "budget_lines", "budget_globals", "budget_adjustments",
    "budget_commitments", "budget_actuals",
    "documents", "document_groups", "document_lines", "document_adjustments", "document_versions",
    "document_dispatches", "document_payments", "billing_plans", "billing_plan_items",
    # Reminders hang off a finalized invoice, and a finalized document blocks the delete first.
    "dunning_notices",
    # A schedule repeats a finalized invoice (recurring_service refuses a draft), which blocks first.
    "recurring_invoices",
    # Working material of the project, no stored files: they go with it.
    "deliverables", "deliverable_rounds",
    # Stops are a grouping of the project's own rows (multi-stop projects). What is listed under one that
    # has to be kept (a finalized document, a released call sheet) blocks the delete first.
    "project_stops",
    # Hours the crew worked: working material of the project, no stored files; they go with it.
    "time_entries",
    # The overtime sheet of those hours (draft or approved); an invoice it was put on blocks the delete first if finalized.
    "overtime_sheets", "overtime_sheet_lines",
    # N2: the project's tasks are working material and go with it.
    "project_tasks",
    # Purchase orders (PO1): a draft is working material; an issued one holds a number and blocks the delete first.
    "purchase_orders", "purchase_order_lines", "purchase_order_dispatches",
    # Delivery notes (DD6): each holds a number, so any of them blocks the delete first.
    "delivery_notes",
    # Order confirmations (DD6b) hang off a finalized quote, which blocks the delete first.
    "order_confirmations",
    # Notes between team members (N1): working material of the project, no stored files; they go with it.
    "project_notes", "note_mentions",
    # An approval and its mails belong to a released call sheet revision, which blocks the delete first.
    "call_sheet_approvals", "call_sheet_deliveries",
    # The project's documents (V1): stored files in use block the delete first (`vault_service.project_blocker`);
    # folders, trashed documents and their versions go with it, and their stored objects are removed after the commit.
    "vault_folders", "vault_files", "vault_file_versions",
    # Receipts (RC1): a receipt that is not deleted blocks the delete (`receipt_service.project_blocker`); a deleted
    # one stays and only loses the project.
    "receipts",
})


@dataclass
class DeleteCheck:
    #: Why the project cannot be deleted; empty when it can.
    blockers: list[str]
    #: What deleting it would remove, one short line each.
    removes: list[str]
    #: Stored files that go with it (deleted after the commit).
    file_keys: list[str]


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def delete_check(db: Session, project: Project) -> DeleteCheck:
    from ..models.call_sheet import CallSheet, CallSheetRevision
    from ..models.document import Document
    from ..models.location import LocationAttachment
    from ..models.project import Budget, BudgetActual
    from . import purge

    blockers: list[str] = []
    docs = db.query(Document).filter(Document.project_id == project.id).all()
    done = [d for d in docs if d.status != "draft"]
    if done:
        names = ", ".join(sorted({f"{_DOC_WORDS.get(d.type, 'Document')} {d.number}" for d in done})[:4])
        blockers.append(
            f"It has finalized documents ({names}{' …' if len({d.number for d in done}) > 4 else ''}). "
            "Those have to be kept: invoices and credit notes by law, quotes as the offer the customer received."
        )
    released = (
        db.query(CallSheetRevision.id)
        .join(CallSheet, CallSheet.id == CallSheetRevision.call_sheet_id)
        .filter(CallSheet.project_id == project.id)
        .count()
    )
    if released:
        blockers.append("A call sheet of this project was released, and the crew may hold a copy.")
    actuals = (
        db.query(BudgetActual.id)
        .join(Budget, Budget.id == BudgetActual.budget_id)
        .filter(Budget.project_id == project.id, BudgetActual.voided_at.is_(None))
        .count()
    )
    if actuals:
        blockers.append(f"{_plural(actuals, 'cost is', 'costs are')} booked on its budgets.")
    from ..models.purchase_order import PurchaseOrder

    issued = (
        db.query(PurchaseOrder.number)
        .filter(PurchaseOrder.project_id == project.id, PurchaseOrder.status != "draft")
        .all()
    )
    if issued:
        names = ", ".join(sorted(n for (n,) in issued if n)[:4])
        blockers.append(
            f"It has issued purchase orders ({names}{' …' if len(issued) > 4 else ''}). "
            "An order number was given to a supplier and has to stay on record. Cancel the orders and archive the project instead."
        )

    from ..models.delivery_note import DeliveryNote

    handed = db.query(DeliveryNote.number).filter(DeliveryNote.project_id == project.id).all()
    if handed:
        names = ", ".join(sorted(n for (n,) in handed)[:4])
        blockers.append(
            f"It has delivery notes ({names}{' …' if len(handed) > 4 else ''}). "
            "Their numbers were given out and have to stay on record. Archive the project instead."
        )

    found = purge.plan(db, Project.__table__, [project.id])
    unknown = sorted(set(found) - KNOWN_PROJECT_TABLES)
    if unknown:  # pragma: no cover - the test above names it first
        blockers.append("This project holds data the delete does not know yet. Archive it instead.")
    own = set(found.get("documents", set()))
    stray = [
        d for d in db.query(Document).filter(Document.id.in_(own - {d.id for d in docs})).all()
    ] if own else []
    if stray:
        blockers.append(
            f"{_DOC_WORDS.get(stray[0].type, 'A document')} {stray[0].number or '(draft)'} of another project is built on this project's budget. "
            "Delete or move that one first."
        )

    def n(table: str) -> int:
        return len(found.get(table, ()))

    removes = []
    for label, one, many, count in (
        ("drafts", "draft document", "draft documents", len([d for d in docs if d.status == "draft"])),
        ("budgets", "budget", "budgets", n("budgets")),
        ("call sheets", "unreleased call sheet", "unreleased call sheets", n("call_sheets")),
        ("days", "calendar day", "calendar days", n("project_days")),
        ("crew", "crew booking", "crew bookings", n("crew_assignments")),
        ("gear", "gear booking", "gear bookings", n("gear_bookings")),
        ("deliverables", "deliverable", "deliverables", n("deliverables")),
        ("stops", "stop", "stops", n("project_stops")),
    ):
        if count:
            removes.append(_plural(count, one, many))
    keys = [
        k for (k,) in db.query(LocationAttachment.s3_key).filter(
            LocationAttachment.project_id == project.id, LocationAttachment.s3_key.isnot(None)
        )
    ]
    from . import vault_service

    vault_blocker = vault_service.project_blocker(db, project)
    if vault_blocker:
        blockers.append(vault_blocker)
    keys += vault_service.project_file_keys(db, project)
    from . import receipt_service

    receipts_blocker = receipt_service.project_blocker(db, project)
    if receipts_blocker:
        blockers.append(receipts_blocker)
    return DeleteCheck(blockers=blockers, removes=removes, file_keys=keys)


_DOC_WORDS = {"quote": "Quote", "invoice": "Invoice", "credit_note": "Credit note"}

PROJECT_DELETED = "project.deleted"


def delete_project(db: Session, project: Project, *, actor: audit.Actor) -> DeleteCheck:
    """Delete the project and everything in it, or raise `ProjectError` with
    what stands in the way. Rows are removed in the caller's transaction; the
    stored files are the caller's to delete after the commit."""
    from . import purge

    db.query(Project).filter(Project.id == project.id).with_for_update().one()
    check = delete_check(db, project)
    if check.blockers:
        raise ProjectError(
            f"“{project.name}” cannot be deleted. {' '.join(check.blockers)} Archive it instead: it leaves the lists and keeps its records."
        )
    before = audit.snapshot(project, PROJECT_AUDITED)
    audit.record(
        db, actor, project, PROJECT_DELETED, before, None,
        reason="Deleted with " + (", ".join(check.removes) if check.removes else "nothing else in it"),
        fields=PROJECT_AUDITED,
    )
    purge.execute(db, purge.plan(db, Project.__table__, [project.id]))
    db.expunge(project)
    return check
