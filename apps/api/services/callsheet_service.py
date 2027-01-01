"""Call sheets: the rules, the writes, the resolver, the release (C1).

**A sheet belongs to one strip and a chosen set of its days** and holds its
own copy of the layout (D1's `page` + `rows`). Everything it prints that the
system knows — the crew and their call times, the day's times, the places,
the hotels and their guests, the hospitals, the emergency numbers — is
**resolved from the database on every render** (`resolve_call_sheet`), never
copied into the sheet. What a person typed over a bound value lives in
`overrides` and wins, marked `overridden`; a refresh never touches it and
**Reset** removes it (D167's rule, extended from titles to values).

**Hidden is removed, not hidden** (decision 5): a hidden phone, email,
person, guest or hospital is dropped HERE, in the resolver, so it is not in
the data the renderer sees — not in the HTML, the PDF or a revision's stored
snapshot. The snapshot's copy of the layout is scrubbed the same way.

**Who is printed** (decision 6): booked crew; scheduled people only when the
sheet says so, marked tentative; declined and cancelled never. **A person who
is not on this strip's assignments is never resolved** — the assignment query
is the strip guard, and the header's crew picks and the hotel guests go
through it too.

**A release** renders the sheet, stores the PDF in the company's bucket
space, and writes revision n (append-only, D-number in SCOPE) with the full
resolved snapshot and the change sentences against revision n−1. The sheet
stays editable as the next draft.

Every query goes through `permissions.scoped` or filters on the company
explicitly; every write is audited in the caller's transaction.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import io
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core.i18n import localised
from ..billing import documents as engine
from ..billing.documents import callsheet as cs
from ..billing.documents.callsheet import weather as wx
from ..billing.documents.callsheet.labels import fmt_date, fmt_date_range, fmt_time, label, language_of
from ..billing.documents.model import MAX_TEXT
from ..billing.documents.sheet_blocks import TIME_TEXT
from ..billing.planning import map_links
from ..models.call_sheet import CALL_SHEET_LANGUAGES, SENT_VIA, CallSheet, CallSheetEvent, CallSheetRevision
from ..models.catalog import Item, ItemCategory
from ..models.company import Company
from ..models.crew import ASSIGNMENT_BOOKED, ASSIGNMENT_SCHEDULED, CrewAssignment, CrewAssignmentDay
from ..models.document_design import DocumentLayout
from ..models.location import USE_HOSPITAL, HotelStay, Location, ProjectLocation
from ..models.party import Party, PartyContactPoint
from ..models.project import Project, ProjectBlock, ProjectDay
from ..models.user import User
from . import audit, document_design_service as design, item_names, s3_service, weather_client, weather_service
from .document_fonts import bundled_fonts
from .document_pdf import pdf_from_rendered
from .permissions import scoped
from .schedule_window import resolve_zone

SHEET_FIELDS = (
    "name", "language", "days", "include_scheduled", "theme_id", "draft_version", "is_active", "block_count",
    "weather_settings",
)
MAX_NAME = 120
MAX_NOTE = 2000


class CallSheetError(ValueError):
    """A refusal with a sentence (422)."""


class CallSheetConflict(CallSheetError):
    """A save over a newer version (409)."""


# ─── Reading ────────────────────────────────────────────────────────────────


def project(db: Session, membership, project_id: uuid.UUID) -> Optional[Project]:
    return scoped(db.query(Project), membership).filter(Project.id == project_id).first()


def strip(db: Session, membership, project_row: Project, block_id: uuid.UUID) -> Optional[ProjectBlock]:
    return (
        scoped(db.query(ProjectBlock), membership)
        .filter(ProjectBlock.id == block_id, ProjectBlock.project_id == project_row.id, ProjectBlock.is_active.is_(True))
        .first()
    )


def sheets(db: Session, membership, project_row: Project, *, include_archived: bool = False) -> list[CallSheet]:
    query = scoped(db.query(CallSheet), membership).filter(CallSheet.project_id == project_row.id)
    if not include_archived:
        query = query.filter(CallSheet.is_active.is_(True))
    return query.order_by(CallSheet.is_active.desc(), CallSheet.created_at.desc(), CallSheet.id).all()


def sheet(db: Session, membership, sheet_id: uuid.UUID) -> Optional[CallSheet]:
    return scoped(db.query(CallSheet), membership).filter(CallSheet.id == sheet_id).first()


def strip_of(db: Session, row: CallSheet) -> ProjectBlock:
    return db.query(ProjectBlock).filter(ProjectBlock.id == row.block_id, ProjectBlock.company_id == row.company_id).one()


def strip_days(db: Session, block: ProjectBlock) -> list[ProjectDay]:
    return (
        db.query(ProjectDay)
        .filter(ProjectDay.company_id == block.company_id, ProjectDay.block_id == block.id, ProjectDay.is_active.is_(True))
        .order_by(ProjectDay.date)
        .all()
    )


def strip_name(block: ProjectBlock) -> str:
    return block.label or block.type.capitalize()


def revisions(db: Session, row: CallSheet) -> list[CallSheetRevision]:
    return (
        db.query(CallSheetRevision)
        .filter(CallSheetRevision.company_id == row.company_id, CallSheetRevision.call_sheet_id == row.id)
        .order_by(CallSheetRevision.number.desc())
        .all()
    )


def revision(db: Session, row: CallSheet, number: int) -> Optional[CallSheetRevision]:
    return (
        db.query(CallSheetRevision)
        .filter(
            CallSheetRevision.company_id == row.company_id,
            CallSheetRevision.call_sheet_id == row.id,
            CallSheetRevision.number == number,
        )
        .first()
    )


def latest_revisions(db: Session, company_id, sheet_ids: list[uuid.UUID]) -> dict[uuid.UUID, CallSheetRevision]:
    if not sheet_ids:
        return {}
    newest = (
        db.query(CallSheetRevision.call_sheet_id, func.max(CallSheetRevision.number).label("n"))
        .filter(CallSheetRevision.company_id == company_id, CallSheetRevision.call_sheet_id.in_(sheet_ids))
        .group_by(CallSheetRevision.call_sheet_id)
        .subquery()
    )
    rows = (
        db.query(CallSheetRevision)
        .join(newest, (CallSheetRevision.call_sheet_id == newest.c.call_sheet_id) & (CallSheetRevision.number == newest.c.n))
        .all()
    )
    return {r.call_sheet_id: r for r in rows}


def events(db: Session, row: CallSheet) -> list[CallSheetEvent]:
    return (
        db.query(CallSheetEvent)
        .filter(CallSheetEvent.company_id == row.company_id, CallSheetEvent.call_sheet_id == row.id)
        .order_by(CallSheetEvent.at.desc(), CallSheetEvent.id)
        .all()
    )


def user_names(db: Session, ids: Iterable[Optional[uuid.UUID]]) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    out = {}
    for user in db.query(User).filter(User.id.in_(wanted)):
        out[user.id] = " ".join(p for p in (user.first_name, user.last_name) if p) or user.email
    return out


def block_count(rows: list) -> int:
    return sum(1 for _ in engine.walk(rows or []))


# ─── Writing: the sheet ─────────────────────────────────────────────────────


def _snapshot_fields(row: CallSheet) -> dict:
    snap = audit.snapshot(row, [f for f in SHEET_FIELDS if f != "block_count"])
    snap["block_count"] = block_count(row.rows or [])
    return snap


def _clean_name(name: Optional[str]) -> str:
    cleaned = " ".join((name or "").split())
    if not cleaned:
        raise CallSheetError("The call sheet needs a name. Type one.")
    if len(cleaned) > MAX_NAME:
        raise CallSheetError(f"The call sheet's name is {len(cleaned)} characters long; the limit is {MAX_NAME}. Shorten it.")
    return cleaned


def _language(value: Optional[str]) -> str:
    if value not in CALL_SHEET_LANGUAGES:
        raise CallSheetError("Choose English or German for the call sheet.")
    return value


def _days(db: Session, block: ProjectBlock, wanted: Optional[list]) -> list[str]:
    """The sheet's days as ISO dates: the ones asked for, each a day of the
    strip; all of the strip's days that are not `off` when none are given."""
    rows = strip_days(db, block)
    if wanted is None:
        chosen = [d.date for d in rows if d.type != "off"]
        if not chosen:
            raise CallSheetError(
                f"The strip “{strip_name(block)}” has no working days yet. Add days to it in the calendar first."
            )
        return [d.isoformat() for d in chosen]
    available = {d.date for d in rows}
    out: list[date] = []
    for value in wanted:
        try:
            day = value if isinstance(value, date) else date.fromisoformat(str(value))
        except ValueError:
            raise CallSheetError(f"“{value}” is not a date. Choose days of the strip.") from None
        if day not in available:
            raise CallSheetError(
                f"{fmt_date(day, 'en')} is not a day of the strip “{strip_name(block)}”. Choose days of the strip."
            )
        if day not in out:
            out.append(day)
    if not out:
        raise CallSheetError("A call sheet needs at least one day. Tick the days it covers.")
    return [d.isoformat() for d in sorted(out)]


def _validated(db: Session, membership, page: Optional[dict], rows: Optional[list]) -> dict:
    """D1's checks — R1, widths, depth, every block's settings — and the
    company's own images, exactly as a design layout is checked."""
    normal = design._sanitised({"page": page, "rows": rows})
    result = engine.plan(normal)
    if not result.ok:
        raise CallSheetError(" ".join(result.messages()))
    design._own_assets(db, membership, design._asset_ids(normal["rows"]))
    return normal


def _theme_ref(db: Session, membership, theme_id) -> Optional[uuid.UUID]:
    if theme_id is None:
        return None
    try:
        return design._theme_ref(db, membership, theme_id)
    except design.DesignError as error:
        raise CallSheetError(str(error)) from None


def _event(db: Session, row: CallSheet, kind: str, actor: audit.Actor, *, revision_id=None, payload: Optional[dict] = None):
    entry = CallSheetEvent(
        company_id=row.company_id,
        call_sheet_id=row.id,
        revision_id=revision_id,
        kind=kind,
        actor=actor.user_id,
        at=datetime.now(timezone.utc),
        payload=payload or {},
    )
    db.add(entry)
    db.flush()
    return entry


def _touch(db: Session, row: CallSheet, actor: audit.Actor) -> None:
    """A draft change: count it, and the first change after a release
    reopens the draft (an event, so the log says when that happened)."""
    latest = latest_revisions(db, row.company_id, [row.id]).get(row.id)
    if latest is not None and latest.draft_version == row.draft_version:
        _event(db, row, "reopened_draft", actor, revision_id=latest.id, payload={"after_revision": latest.number})
    row.draft_version = (row.draft_version or 1) + 1


def _expect(row: CallSheet, expected: Optional[int]) -> None:
    if expected is not None and expected != row.draft_version:
        raise CallSheetConflict(
            "This call sheet was changed by someone else while you were editing it. Reload it to see their changes, then make yours again."
        )


def _editable(row: CallSheet) -> None:
    if not row.is_active:
        raise CallSheetError("This call sheet is archived. Restore it before changing it.")


def _weather_settings(value) -> Optional[dict]:
    try:
        return wx.check_settings(value)
    except ValueError as error:
        raise CallSheetError(str(error)) from None


def set_project_weather(db: Session, project_row: Project, value, *, actor: audit.Actor) -> Project:
    """The project's default for the weather on its call sheets; None goes
    back to the app's defaults."""
    before = {"weather_settings": project_row.weather_settings}
    project_row.weather_settings = _weather_settings(value)
    db.flush()
    after = {"weather_settings": project_row.weather_settings}
    audit.record(db, actor, project_row, "project.weather_settings_changed", before, after, fields=("weather_settings",))
    return project_row


def create_sheet(db: Session, membership, project_row: Project, body: dict, *, actor: audit.Actor) -> CallSheet:
    block_id = body.get("block_id")
    block = strip(db, membership, project_row, block_id) if block_id else None
    if block is None:
        raise LookupError("strip")
    language = _language(body.get("language") or project_row.language or "en")
    days = _days(db, block, body.get("days"))
    layout_id = body.get("layout_id")
    theme_id = None
    if layout_id is not None:
        template = design.layout(db, membership, layout_id)
        if template is None:
            raise LookupError("layout")
        if not template.is_active or template.kind != "sheet":
            raise CallSheetError(f"The layout “{template.name}” is archived. Restore it or choose another layout.")
        content = {"page": copy.deepcopy(template.page), "rows": copy.deepcopy(template.rows)}
        theme_id = template.theme_id
    else:
        content = {
            "page": {},
            "rows": cs.standard_layout([date.fromisoformat(d) for d in days], {"language": language}),
        }
    normal = _validated(db, membership, content["page"], content["rows"])
    name = _clean_name(body.get("name") or f"{strip_name(block)} call sheet")
    row = CallSheet(
        company_id=membership.company_id,
        project_id=project_row.id,
        block_id=block.id,
        name=name,
        language=language,
        days=days,
        theme_id=theme_id,
        page=normal["page"],
        rows=normal["rows"],
        source_layout_id=layout_id,
        include_scheduled=bool(body.get("include_scheduled")),
        overrides={},
        schema_version=engine.SCHEMA_VERSION,
        draft_version=1,
        created_by=actor.user_id,
    )
    db.add(row)
    db.flush()
    _event(db, row, "created", actor, payload={"from_layout": str(layout_id) if layout_id else "standard"})
    audit.record(db, actor, row, "call_sheet.created", None, _snapshot_fields(row), fields=SHEET_FIELDS)
    return row


def update_sheet(db: Session, membership, row: CallSheet, changes: dict, *, actor: audit.Actor) -> CallSheet:
    _editable(row)
    _expect(row, changes.get("expected_version"))
    before = _snapshot_fields(row)
    if changes.get("name") is not None:
        row.name = _clean_name(changes["name"])
    if changes.get("language") is not None:
        row.language = _language(changes["language"])
    if changes.get("days") is not None:
        previous = set(row.days or [])
        row.days = _days(db, strip_of(db, row), changes["days"])
        # A day that joins the sheet brings its own section (the editor has no
        # way to build one by hand).
        added = [d for d in row.days if d not in previous]
        rows = cs.add_day_sections(row.rows or [], added)
        if rows != (row.rows or []):
            row.rows = _validated(db, membership, row.page, rows)["rows"]
    if changes.get("include_scheduled") is not None:
        row.include_scheduled = bool(changes["include_scheduled"])
    if "theme_id" in changes:
        row.theme_id = _theme_ref(db, membership, changes["theme_id"])
    if "weather_settings" in changes:
        row.weather_settings = _weather_settings(changes["weather_settings"])
    _touch(db, row, actor)
    db.flush()
    audit.record(db, actor, row, "call_sheet.updated", before, _snapshot_fields(row), fields=SHEET_FIELDS)
    return row


def put_rows(db: Session, membership, row: CallSheet, page: Optional[dict], rows: list, *, expected: Optional[int], actor: audit.Actor) -> CallSheet:
    _editable(row)
    _expect(row, expected)
    before = _snapshot_fields(row)
    normal = _validated(db, membership, page if page is not None else row.page, rows)
    row.page, row.rows = normal["page"], normal["rows"]
    _touch(db, row, actor)
    db.flush()
    audit.record(db, actor, row, "call_sheet.rows_changed", before, _snapshot_fields(row), fields=SHEET_FIELDS)
    return row


def duplicate_sheet(db: Session, membership, row: CallSheet, name: Optional[str], *, actor: audit.Actor) -> CallSheet:
    copy_row = CallSheet(
        company_id=row.company_id,
        project_id=row.project_id,
        block_id=row.block_id,
        name=_clean_name(name or f"{row.name} (copy)"[:MAX_NAME]),
        language=row.language,
        days=list(row.days or []),
        theme_id=row.theme_id,
        page=copy.deepcopy(row.page),
        rows=copy.deepcopy(row.rows),
        source_layout_id=row.source_layout_id,
        include_scheduled=row.include_scheduled,
        weather_settings=copy.deepcopy(row.weather_settings),
        weather=copy.deepcopy(row.weather),
        overrides=copy.deepcopy(row.overrides or {}),
        schema_version=row.schema_version,
        draft_version=1,
        created_by=actor.user_id,
    )
    db.add(copy_row)
    db.flush()
    _event(db, copy_row, "duplicated", actor, payload={"from_sheet": str(row.id), "from_name": row.name})
    audit.record(
        db, actor, copy_row, "call_sheet.duplicated", None, _snapshot_fields(copy_row), fields=SHEET_FIELDS,
        reason=f"Copied from “{row.name}”",
    )
    return copy_row


def archive_sheet(db: Session, row: CallSheet, *, actor: audit.Actor) -> CallSheet:
    if not row.is_active:
        return row
    before = _snapshot_fields(row)
    row.is_active = False
    db.flush()
    audit.record(db, actor, row, "call_sheet.archived", before, _snapshot_fields(row), fields=SHEET_FIELDS)
    return row


@localised
def discard_refusal(db: Session, row: CallSheet) -> Optional[str]:
    """Why this call sheet cannot be deleted, or `None`. Once a sheet was
    released, the crew may hold a copy, so it is archived and not deleted."""
    if revisions(db, row):
        return (
            f"“{row.name}” was already released, and the crew may hold a copy, so it cannot be deleted. "
            "Archive it instead; it stays readable and can be restored."
        )
    return None


def discard_sheet(db: Session, row: CallSheet, *, actor: audit.Actor) -> None:
    """Delete a call sheet that was never released. It leaves nothing behind
    but its own small history (created, duplicated …); the audit log keeps
    what it was called and which days it covered."""
    refusal = discard_refusal(db, row)
    if refusal:
        raise CallSheetConflict(refusal)
    from . import purge

    audit.record(db, actor, row, "call_sheet.discarded", _snapshot_fields(row), None, fields=SHEET_FIELDS, reason="Unreleased sheet deleted")
    purge.execute(db, purge.plan(db, CallSheet.__table__, [row.id]))
    db.expunge(row)


def restore_sheet(db: Session, row: CallSheet, *, actor: audit.Actor) -> CallSheet:
    if row.is_active:
        return row
    before = _snapshot_fields(row)
    row.is_active = True
    db.flush()
    audit.record(db, actor, row, "call_sheet.restored", before, _snapshot_fields(row), fields=SHEET_FIELDS)
    return row


# ─── Overrides ──────────────────────────────────────────────────────────────

TIME_FIELDS = ("call", "wrap", "time")
BOOL_FIELDS = ("hidden", "hide_phone", "hide_email")
#: Which fields a person may type over, per block type. Anything else is
#: refused with a sentence: an override the resolver would never read is a
#: value the person believes is on the sheet and is not.
OVERRIDABLE: dict[str, tuple[str, ...]] = {
    "header": ("name", "role", "phone", "hidden", "hide_phone"),
    "crew_table": ("name", "position", "group", "call", "wrap", "phone", "email", "hotel", "hidden", "hide_phone", "hide_email"),
    "key_times": ("time", "label"),
    "locations": ("name", "address", "access_notes", "contact", "hidden"),
    "hotels": ("name", "address", "phone", "hidden"),
    "emergency": ("police", "fire", "ambulance", "general", "on_site", "hidden"),
    "weather": ("sky", "temp", "rain", "wind", "sunrise", "sunset", "note"),
}
HIDE_FIELDS = {"row": "hidden", "phone": "hide_phone", "email": "hide_email"}


def _block_in(rows: list, block_id: str) -> Optional[dict]:
    for block, _level, _parent in engine.walk(rows or []):
        if block.get("id") == block_id:
            return block
    return None


def _check_override(row: CallSheet, block_id: str, key: str, field_name: str, value: Any) -> Any:
    block = _block_in(row.rows, block_id)
    if block is None:
        raise CallSheetError("That block is no longer on this call sheet. Reload the sheet.")
    allowed = OVERRIDABLE.get(block.get("type"), ())
    if field_name not in allowed:
        raise CallSheetError("This value cannot be edited on the sheet. Change it where it comes from.")
    if not key or len(str(key)) > 120:
        raise CallSheetError("That line is no longer on this call sheet. Reload the sheet.")
    if field_name in BOOL_FIELDS:
        if not isinstance(value, bool):
            raise CallSheetError("Choose shown or hidden.")
        return value
    if field_name in TIME_FIELDS:
        if value is None or value == "" or (isinstance(value, str) and value.upper() == "TBD"):
            return "TBD"
        if not isinstance(value, str) or not TIME_TEXT.match(value):
            raise CallSheetError(f"“{value}” is not a time. Enter it like 07:30, or choose TBD.")
        return value
    if value is not None and not isinstance(value, str):
        raise CallSheetError("Type the value as text.")
    text = " ".join((value or "").split())
    if len(text) > MAX_TEXT:
        raise CallSheetError(f"That value is too long; the limit is {MAX_TEXT} characters. Shorten it.")
    return text


def _override_audit(block_id: str, key: str, field_name: str, value: Any) -> dict:
    # The VALUE of a phone or email typed over a bound one is not copied into
    # the audit log: the log is read by the tax advisor (D43), who must not
    # get crew contact details through it.
    shown = "(set)" if field_name in ("phone", "email") else value
    return {"block_id": block_id, "key": key, "field": field_name, "value": shown}


def set_override(db: Session, row: CallSheet, block_id: str, key: str, field_name: str, value: Any, *, expected: Optional[int], actor: audit.Actor) -> CallSheet:
    _editable(row)
    _expect(row, expected)
    clean = _check_override(row, block_id, str(key), field_name, value)
    overrides = copy.deepcopy(row.overrides or {})
    overrides.setdefault(block_id, {}).setdefault(str(key), {})[field_name] = clean
    row.overrides = overrides
    _touch(db, row, actor)
    db.flush()
    action = "call_sheet.contact_hidden" if field_name in BOOL_FIELDS else "call_sheet.override_set"
    audit.record(db, actor, row, action, None, _override_audit(block_id, str(key), field_name, clean))
    return row


def reset_override(db: Session, row: CallSheet, block_id: str, key: str, field_name: Optional[str], *, expected: Optional[int], actor: audit.Actor) -> CallSheet:
    _editable(row)
    _expect(row, expected)
    overrides = copy.deepcopy(row.overrides or {})
    entry = (overrides.get(block_id) or {}).get(str(key))
    if not entry or (field_name is not None and field_name not in entry):
        return row  # nothing typed over: the bound value is already shown
    if field_name is None:
        removed = sorted(entry)
        del overrides[block_id][str(key)]
    else:
        removed = [field_name]
        del entry[field_name]
        if not entry:
            del overrides[block_id][str(key)]
    if not overrides.get(block_id):
        overrides.pop(block_id, None)
    row.overrides = overrides
    _touch(db, row, actor)
    db.flush()
    audit.record(db, actor, row, "call_sheet.override_reset", None, {"block_id": block_id, "key": str(key), "fields": removed})
    return row


def hide(db: Session, row: CallSheet, block_id: str, key: str, what: str, hidden: bool, *, expected: Optional[int], actor: audit.Actor) -> CallSheet:
    if what not in HIDE_FIELDS:
        raise CallSheetError("Choose the person, the phone or the email to hide.")
    field_name = HIDE_FIELDS[what]
    if hidden:
        return set_override(db, row, block_id, key, field_name, True, expected=expected, actor=actor)
    return reset_override(db, row, block_id, key, field_name, expected=expected, actor=actor)


# ─── The resolver ───────────────────────────────────────────────────────────


@dataclass
class Warning_:
    message: str
    block_id: Optional[str] = None


@dataclass
class Resolved:
    language: str
    days: list[date]
    data: dict[str, dict]
    warnings: list[Warning_] = field(default_factory=list)

    def warn(self, message: str, block_id: Optional[str] = None) -> None:
        if all(w.message != message for w in self.warnings):
            self.warnings.append(Warning_(message, block_id))


@dataclass
class _Person:
    party_id: uuid.UUID
    name: str
    status: str
    role_name: Optional[str]
    group: Optional[str]
    group_order: tuple
    phone: Optional[str]
    email: Optional[str]
    days: dict[date, CrewAssignmentDay]


@dataclass
class _Context:
    sheet: CallSheet
    project: Project
    strip: ProjectBlock
    company: Company
    language: str
    days: list[date]
    day_rows: dict[date, ProjectDay]
    people: list[_Person]
    scheduled_hidden: list[_Person]
    locations: dict[uuid.UUID, Location]
    stays: list[HotelStay]
    hospitals: list[Location]
    overrides: dict
    users: dict[uuid.UUID, str]
    db: Any = None
    contacts: dict = field(default_factory=dict)
    contact_points: dict = field(default_factory=dict)


def _contact_points(db: Session, company_id, party_ids: list[uuid.UUID]) -> dict[tuple, str]:
    """`(party_id, kind) -> value`: the PRIMARY one, chosen exactly as the
    Contacts screens choose it (`party_service._primary_contact`): the one
    marked primary first, then general before invoice, then the oldest."""
    if not party_ids:
        return {}
    rows = (
        db.query(PartyContactPoint)
        .filter(PartyContactPoint.company_id == company_id, PartyContactPoint.party_id.in_(party_ids))
        .order_by(
            PartyContactPoint.party_id,
            PartyContactPoint.kind,
            PartyContactPoint.is_primary.desc(),
            PartyContactPoint.purpose,
            PartyContactPoint.created_at,
            PartyContactPoint.id,
        )
        .all()
    )
    out: dict[tuple, str] = {}
    for point in rows:
        out.setdefault((point.party_id, point.kind), point.value)
    return out


def _printable_statuses(sheet_row: CallSheet) -> tuple[str, ...]:
    return (ASSIGNMENT_BOOKED, ASSIGNMENT_SCHEDULED) if sheet_row.include_scheduled else (ASSIGNMENT_BOOKED,)


def _context(db: Session, sheet_row: CallSheet) -> _Context:
    company_id = sheet_row.company_id
    project_row = db.query(Project).filter(Project.id == sheet_row.project_id, Project.company_id == company_id).one()
    block = strip_of(db, sheet_row)
    company = db.get(Company, company_id)
    language = language_of(sheet_row.language)
    days = sorted({date.fromisoformat(d) for d in sheet_row.days or []})
    day_rows = {d.date: d for d in strip_days(db, block) if d.date in days}

    # THE STRIP GUARD: assignments of this sheet's strip and project only.
    assignments = (
        db.query(CrewAssignment)
        .filter(
            CrewAssignment.company_id == company_id,
            CrewAssignment.project_id == sheet_row.project_id,
            CrewAssignment.block_id == sheet_row.block_id,
            CrewAssignment.status.in_((ASSIGNMENT_BOOKED, ASSIGNMENT_SCHEDULED)),
        )
        .all()
    )
    party_ids = [a.party_id for a in assignments]
    parties = {p.id: p for p in db.query(Party).filter(Party.company_id == company_id, Party.id.in_(party_ids))} if party_ids else {}
    role_ids = {a.role_item_id for a in assignments if a.role_item_id}
    items = {i.id: i for i in db.query(Item).filter(Item.company_id == company_id, Item.id.in_(role_ids))} if role_ids else {}
    category_ids = {i.category_id for i in items.values() if i.category_id}
    categories = (
        {c.id: c for c in db.query(ItemCategory).filter(ItemCategory.company_id == company_id, ItemCategory.id.in_(category_ids))}
        if category_ids
        else {}
    )
    day_map: dict[uuid.UUID, dict[date, CrewAssignmentDay]] = {a.id: {} for a in assignments}
    if assignments:
        for entry in db.query(CrewAssignmentDay).filter(
            CrewAssignmentDay.company_id == company_id,
            CrewAssignmentDay.assignment_id.in_([a.id for a in assignments]),
            CrewAssignmentDay.is_active.is_(True),
        ):
            day_map[entry.assignment_id][entry.date] = entry
    points = _contact_points(db, company_id, party_ids)
    printable = _printable_statuses(sheet_row)
    people: list[_Person] = []
    scheduled_hidden: list[_Person] = []
    for assignment in assignments:
        party = parties.get(assignment.party_id)
        if party is None:
            continue
        item = items.get(assignment.role_item_id)
        role_name = None
        if item is not None:
            role_name = item_names.item_name(item, language)
        category = categories.get(item.category_id) if item is not None and item.category_id else None
        person = _Person(
            party_id=party.id,
            name=party.name,
            status=assignment.status,
            role_name=role_name,
            group=category.name if category else None,
            group_order=(0, category.position, category.name.casefold()) if category else (1, 0, ""),
            phone=points.get((party.id, "phone")),
            email=points.get((party.id, "email")),
            days={d: v for d, v in day_map.get(assignment.id, {}).items() if d in days},
        )
        if not person.days:
            continue
        if assignment.status in printable:
            people.append(person)
        else:
            scheduled_hidden.append(person)
    people.sort(key=lambda p: (p.group_order, p.name.casefold(), str(p.party_id)))

    location_ids = {d.location_id for d in day_rows.values() if d.location_id}
    if block.location_id:
        location_ids.add(block.location_id)
    stays = (
        db.query(HotelStay)
        .filter(HotelStay.company_id == company_id, HotelStay.project_id == sheet_row.project_id, HotelStay.is_active.is_(True))
        .order_by(HotelStay.check_in, HotelStay.id)
        .all()
        if days
        else []
    )
    stays = [s for s in stays if any(s.check_in <= d <= s.check_out for d in days)]
    location_ids |= {s.location_id for s in stays}
    hospital_rows = (
        db.query(Location)
        .join(ProjectLocation, ProjectLocation.location_id == Location.id)
        .filter(
            ProjectLocation.company_id == company_id,
            ProjectLocation.project_id == sheet_row.project_id,
            ProjectLocation.is_active.is_(True),
            Location.company_id == company_id,
            Location.is_active.is_(True),
        )
        .order_by(Location.name_key, Location.id)
        .all()
    )
    hospitals = [h for h in hospital_rows if USE_HOSPITAL in (h.uses or [])]
    locations = (
        {loc.id: loc for loc in db.query(Location).filter(Location.company_id == company_id, Location.id.in_(location_ids))}
        if location_ids
        else {}
    )
    contact_ids = {loc.contact_party_id for loc in list(locations.values()) + hospitals if loc.contact_party_id}
    users = user_names(db, [h.verified_by for h in hospitals])
    ctx = _Context(
        sheet=sheet_row,
        project=project_row,
        strip=block,
        company=company,
        language=language,
        days=days,
        day_rows=day_rows,
        people=people,
        scheduled_hidden=scheduled_hidden,
        locations=locations,
        stays=stays,
        hospitals=hospitals,
        overrides=sheet_row.overrides or {},
        users=users,
        db=db,
        contacts=(
            {p.id: p for p in db.query(Party).filter(Party.company_id == company_id, Party.id.in_(contact_ids))}
            if contact_ids
            else {}
        ),
        contact_points=_contact_points(db, company_id, list(contact_ids)),
    )
    return ctx


def _apply(entry: dict, overrides: dict, fields: Iterable[str]) -> dict:
    """An override wins over the bound value and is marked; the bound value
    travels beside it (`bound`) so the editor can show what Reset brings back."""
    marked: dict[str, bool] = {}
    bound: dict[str, Any] = {}
    for name in fields:
        if name in overrides and name not in BOOL_FIELDS:
            value = overrides[name]
            if name in TIME_FIELDS and value == "TBD":
                value = None
            bound[name] = entry.get(name)
            entry[name] = value
            marked[name] = True
    entry["overridden"] = marked
    entry["bound"] = bound
    return entry


def _short(d: date, language: str) -> str:
    return fmt_date(d, language, short=True)


def _shooting_location(ctx: _Context, d: date) -> Optional[Location]:
    day = ctx.day_rows.get(d)
    location_id = (day.location_id if day is not None else None) or ctx.strip.location_id
    return ctx.locations.get(location_id) if location_id else None


def _hotel_for(ctx: _Context, party_id: uuid.UUID, d: date) -> Optional[str]:
    for stay in ctx.stays:
        if stay.party_id == party_id and stay.check_in <= d < stay.check_out:
            hotel = ctx.locations.get(stay.location_id)
            if hotel is not None:
                return hotel.name
    return None


def _drop_hidden_details(entry: dict, *, phone: bool, email: bool) -> dict:
    """Decision 5: the value is REMOVED, not styled away. `bound` loses it too."""
    for name, hidden in (("phone", phone), ("email", email)):
        if hidden:
            entry.pop(name, None)
            entry.get("bound", {}).pop(name, None)
            entry.get("overridden", {}).pop(name, None)
            entry[f"{name}_hidden"] = True
    return entry


def _column_hidden(settings: dict, key: str) -> bool:
    for column in settings.get("columns") or []:
        if isinstance(column, dict) and column.get("key") == key:
            return bool(column.get("hide")) or not column.get("visible")
    return True


def _crew_table(ctx: _Context, block: dict, resolved: Resolved) -> dict:
    settings = block.get("settings") or {}
    lang = ctx.language
    mine = ctx.overrides.get(block["id"]) or {}
    bound_day = settings.get("day") if settings.get("bind") == "day" else None
    if bound_day:
        try:
            day = date.fromisoformat(bound_day)
        except ValueError:
            day = None
        dates = [day] if day else list(ctx.days)
        if day and day not in ctx.days:
            resolved.warn(
                f"A crew table is bound to {fmt_date(day, 'en')}, which is not one of this sheet's days. "
                f"Bind it to one of them or add the day to the sheet.",
                block["id"],
            )
    else:
        dates = list(ctx.days)
    hide_phone_col = _column_hidden(settings, "phone")
    hide_email_col = _column_hidden(settings, "email")
    rows: list[dict] = []
    for person in ctx.people:
        worked = sorted(d for d in person.days if d in dates)
        if not worked:
            continue
        first = worked[0]
        call = cs.resolve_call(person.days[first], ctx.day_rows.get(first), ctx.strip)
        wrap = cs.resolve_wrap(person.days[first], ctx.day_rows.get(first), ctx.strip)
        key = str(person.party_id)
        typed = mine.get(key) or {}
        if typed.get("hidden"):
            continue
        entry = {
            "key": key,
            "kind": "crew",
            "name": person.name,
            "position": person.role_name or "",
            "group": person.group or label("no_group", lang),
            "call": fmt_time(call),
            "wrap": fmt_time(wrap),
            "phone": person.phone,
            "email": person.email,
            "hotel": _hotel_for(ctx, person.party_id, first),
            "tentative": person.status == ASSIGNMENT_SCHEDULED,
            "group_order": list(person.group_order),
        }
        _apply(entry, typed, ("name", "position", "group", "call", "wrap", "phone", "email", "hotel"))
        _drop_hidden_details(entry, phone=hide_phone_col or bool(typed.get("hide_phone")), email=hide_email_col or bool(typed.get("hide_email")))
        if entry["call"] is None:
            resolved.warn(
                f"{entry['name']} has no call time on {_short(first, 'en')}; the sheet prints TBD. "
                f"Set a call time on the strip, the day or the person.",
                block["id"],
            )
        rows.append(entry)
    # Contacts added by hand: any of the company's contacts, by its own id.
    picks = [p for p in settings.get("contact_picks") or [] if isinstance(p, dict)]
    pick_ids = []
    for pick in picks:
        try:
            pick_ids.append(uuid.UUID(str(pick.get("party_id"))))
        except ValueError:
            continue
    db: Session = ctx.db
    found = (
        {p.id: p for p in db.query(Party).filter(Party.company_id == ctx.sheet.company_id, Party.id.in_(pick_ids), Party.is_active.is_(True))}
        if pick_ids
        else {}
    )
    points = _contact_points(db, ctx.sheet.company_id, list(found))
    for pick in picks:
        try:
            party = found.get(uuid.UUID(str(pick.get("party_id"))))
        except ValueError:
            party = None
        if party is None:
            resolved.warn("A contact added to a crew table is no longer one of your contacts; it is left out. Remove it.", block["id"])
            continue
        key = str(pick.get("id"))
        typed = mine.get(key) or {}
        if typed.get("hidden"):
            continue
        entry = {
            "key": key,
            "kind": "pick",
            "name": party.name,
            "position": pick.get("position") or "",
            "group": pick.get("group") or label("no_group", lang),
            "call": pick.get("call") or None,
            "wrap": pick.get("wrap") or None,
            "phone": points.get((party.id, "phone")),
            "email": points.get((party.id, "email")),
            "hotel": None,
            "via": pick.get("via") or None,
            "tentative": False,
        }
        _apply(entry, typed, ("name", "position", "group", "call", "wrap", "phone", "email", "hotel"))
        _drop_hidden_details(entry, phone=hide_phone_col or bool(typed.get("hide_phone")), email=hide_email_col or bool(typed.get("hide_email")))
        rows.append(entry)
    for manual in settings.get("manual_rows") or []:
        if not isinstance(manual, dict):
            continue
        key = str(manual.get("id"))
        typed = mine.get(key) or {}
        if typed.get("hidden"):
            continue
        entry = {
            "key": key,
            "kind": "manual",
            "name": manual.get("name") or "",
            "position": manual.get("position") or "",
            "group": manual.get("group") or label("no_group", lang),
            "call": manual.get("call") or None,
            "wrap": manual.get("wrap") or None,
            "phone": manual.get("phone") or None,
            "email": manual.get("email") or None,
            "hotel": manual.get("hotel") or None,
            "tentative": False,
        }
        _apply(entry, typed, ("name", "position", "group", "call", "wrap", "phone", "email", "hotel"))
        _drop_hidden_details(entry, phone=hide_phone_col or bool(typed.get("hide_phone")), email=hide_email_col or bool(typed.get("hide_email")))
        rows.append(entry)
    groups: list[dict] = []
    by_name: dict[str, dict] = {}
    for entry in rows:
        entry.pop("group_order", None)
        group = by_name.get(entry["group"])
        if group is None:
            group = {"name": entry["group"], "rows": []}
            by_name[entry["group"]] = group
            groups.append(group)
        group["rows"].append(entry)
    return {
        "title": label("block_crew", lang),
        "language": lang,
        "day": dates[0].isoformat() if bound_day and dates else None,
        "groups": groups,
    }


def _key_times(ctx: _Context, block: dict, resolved: Resolved) -> dict:
    settings = block.get("settings") or {}
    lang = ctx.language
    mine = ctx.overrides.get(block["id"]) or {}
    day = _bound_day(ctx, block, resolved, "A key times block")
    day_row = ctx.day_rows.get(day) if day else None
    rows = []
    for row in settings.get("rows") or []:
        if not isinstance(row, dict):
            continue
        source = row.get("source")
        if source == "call":
            value = fmt_time(cs.day_call(day_row, ctx.strip)) if day else None
        elif source == "wrap":
            value = fmt_time(cs.day_wrap(day_row, ctx.strip)) if day else None
        else:
            value = row.get("time") or None
        entry = {
            "id": row.get("id"),
            "label": (row.get("label") or "").strip() or label(row.get("label_key") or "", lang),
            "time": value,
            "source": source,
        }
        _apply(entry, mine.get(str(row.get("id"))) or {}, ("time", "label"))
        rows.append(entry)
    return {"title": label("block_key_times", lang), "language": lang, "day": day.isoformat() if day else None, "rows": rows}


def _weather(ctx: _Context, block: dict, resolved: Resolved) -> dict:
    """The block's day (and the outlook days after it) at that day's shooting
    location, from the forecast stored on the sheet. Nothing is fetched here."""
    lang = ctx.language
    mine = ctx.overrides.get(block["id"]) or {}
    wanted = wx.effective_settings(ctx.sheet.weather_settings, ctx.project.weather_settings)
    day = _bound_day(ctx, block, resolved, "A weather block")
    data = {
        "title": label("block_weather", lang), "language": lang, "day": day.isoformat() if day else None,
        "show": wanted["show"], "detail": wanted["detail"], "location": None,
        "lines": [], "hours": [], "as_of": None, "source": None,
    }
    if day is None:
        return data
    location = _shooting_location(ctx, day)
    has_position = location is not None and _coordinates(location) is not None
    if not has_position:
        resolved.warn(
            f"{fmt_date(day, 'en')} has no shooting location with a position, so there is no weather for it. "
            f"Add the location or its coordinates in the project's Locations tab.",
            block["id"],
        )
    elif not weather_client.configured():
        resolved.warn("Weather is not set up on this server. Ask your administrator.", block["id"])
    place = None
    if has_position:
        data["location"] = location.name
        place = ((ctx.sheet.weather or {}).get("places") or {}).get(wx.place_key(location.latitude, location.longitude))
    known = (place or {}).get("timezone")
    # Before a forecast has told us the location's time zone, the company's
    # stands in only for a location in its own country: a sunrise in the wrong
    # zone looks right and is not.
    company_zone_fits = (
        has_position
        and ctx.company.timezone != "UTC"
        and (location.country or ctx.company.address_country) == ctx.company.address_country
    )
    zone = resolve_zone(known or ctx.company.timezone)
    today = datetime.now(zone).date()
    used: list[str] = []
    for extra in range(wanted["outlook_days"] + 1):
        d = day + timedelta(days=extra)
        entry = ((place or {}).get("days") or {}).get(d.isoformat())
        note = ""
        if entry:
            used.append(entry["at"])
        elif not has_position:
            note = label("wx_no_place", lang)
        else:
            note = label("wx_not_yet" if d >= today else "wx_none", lang)
        rise, set_ = (
            wx.sun_times(location.latitude, location.longitude, d, zone)
            if has_position and (known or company_zone_fits)
            else (None, None)
        )
        line = {
            "key": d.isoformat(), "date": _short(d, lang), "forecast": bool(entry), **wx.day_line(entry, lang),
            "sunrise": rise or wx.NONE, "sunset": set_ or wx.NONE, "note": note,
        }
        _apply(line, mine.get(d.isoformat()) or {}, ("sky", "temp", "rain", "wind", "sunrise", "sunset", "note"))
        data["lines"].append(line)
    if place and wanted["detail"] != "day":
        day_row = ctx.day_rows.get(day)
        data["hours"] = wx.hour_rows(
            place.get("days") or {}, day,
            call=cs.day_call(day_row, ctx.strip), wrap=cs.day_wrap(day_row, ctx.strip),
            step=1 if wanted["detail"] == "1h" else 3, language=lang,
        )
    if used:
        # In the location's own time, like every other time on the sheet.
        data["as_of"] = _local_words(datetime.fromisoformat(min(used)), zone, lang)
        data["source"] = wx.SOURCE
    return data


def weather_wanted(db: Session, sheet_row: CallSheet) -> tuple[dict[str, tuple], set[str]]:
    """The positions the sheet's weather blocks print, and the dates: what a
    refresh has to fetch and keep."""
    blocks = [b for b, _level, _parent in engine.walk(sheet_row.rows or []) if b.get("type") == "weather"]
    if not blocks:
        return {}, set()
    ctx = _context(db, sheet_row)
    wanted = wx.effective_settings(sheet_row.weather_settings, ctx.project.weather_settings)
    places: dict[str, tuple] = {}
    days: list[date] = []
    for block in blocks:
        day = _bound_day(ctx, block, Resolved(language=ctx.language, days=ctx.days, data={}), "A weather block")
        location = _shooting_location(ctx, day) if day else None
        if location is None or _coordinates(location) is None:
            continue
        days.append(day)
        places[wx.place_key(location.latitude, location.longitude)] = (location.latitude, location.longitude)
    return places, weather_service.date_keys(days, wanted["outlook_days"])


def _bound_day(ctx: _Context, block: dict, resolved: Resolved, what: str) -> Optional[date]:
    value = (block.get("settings") or {}).get("day")
    if not value:
        return ctx.days[0] if ctx.days else None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    if day not in ctx.days:
        resolved.warn(
            f"{what} is bound to {fmt_date(day, 'en')}, which is not one of this sheet's days. "
            f"Bind it to one of them or add the day to the sheet.",
            block["id"],
        )
    return day


def _schedule(ctx: _Context, block: dict, resolved: Resolved) -> dict:
    settings = block.get("settings") or {}
    day = _bound_day(ctx, block, resolved, "A schedule")
    names = {}
    ids = []
    for row in settings.get("rows") or []:
        if isinstance(row, dict) and row.get("location_id"):
            try:
                ids.append(uuid.UUID(str(row["location_id"])))
            except ValueError:
                pass
    if ids:
        db: Session = ctx.db
        names = {
            str(loc.id): loc.name
            for loc in db.query(Location)
            .join(ProjectLocation, ProjectLocation.location_id == Location.id)
            .filter(
                Location.company_id == ctx.sheet.company_id,
                Location.id.in_(ids),
                ProjectLocation.project_id == ctx.sheet.project_id,
                ProjectLocation.company_id == ctx.sheet.company_id,
                ProjectLocation.is_active.is_(True),
            )
        }
    rows = []
    for row in settings.get("rows") or []:
        if not isinstance(row, dict):
            continue
        place = names.get(str(row.get("location_id"))) if row.get("location_id") else None
        rows.append(
            {
                "id": row.get("id"),
                "time": row.get("time") or None,
                "activity": row.get("activity") or "",
                "place": place or row.get("place") or "",
                "notes": row.get("notes") or "",
            }
        )
    return {"title": label("block_schedule", ctx.language), "language": ctx.language, "day": day.isoformat() if day else None, "rows": rows}


def _coordinates(location: Location) -> Optional[str]:
    if location.latitude is None or location.longitude is None:
        return None
    return f"{map_links._plain(location.latitude)}, {map_links._plain(location.longitude)}"


def qr_png(text: str) -> str:
    """A QR code of `text` as a `data:` PNG (the renderer may only print
    `data:` images, D168). `qrcode[pil]` is already declared for 2FA."""
    import qrcode

    image = qrcode.make(text, border=2)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def _contact_text(ctx: _Context, location: Location) -> Optional[str]:
    if location.contact_party_id:
        party = ctx.contacts.get(location.contact_party_id)
        if party is not None:
            phone = ctx.contact_points.get((party.id, "phone"))
            return f"{party.name}, {phone}" if phone else party.name
    return (location.contact_text or "").strip() or None


def _locations(ctx: _Context, block: dict, resolved: Resolved) -> dict:
    lang = ctx.language
    mine = ctx.overrides.get(block["id"]) or {}
    order: list[uuid.UUID] = []
    days_of: dict[uuid.UUID, list[date]] = {}
    for d in ctx.days:
        location = _shooting_location(ctx, d)
        if location is None:
            resolved.warn(
                f"{fmt_date(d, 'en')} has no shooting location. Set one on the strip or on the day in the calendar.",
                block["id"],
            )
            continue
        if location.id not in days_of:
            order.append(location.id)
            days_of[location.id] = []
        days_of[location.id].append(d)
    entries = []
    for location_id in order:
        location = ctx.locations[location_id]
        typed = mine.get(str(location_id)) or {}
        if typed.get("hidden"):
            continue
        coordinates = _coordinates(location)
        # D375: one link on paper (text and QR code), the company's choice.
        link = map_links.place_link(location, ctx.company.map_provider) if coordinates else None
        if coordinates is None:
            resolved.warn(
                f"The shooting location “{location.name}” has no position, so the sheet shows no map link or QR code for it. "
                f"Add its coordinates or a map link in the project's Locations tab.",
                block["id"],
            )
        entry = {
            "key": str(location_id),
            "name": location.name,
            "address": map_links.address_text(location),
            "coordinates": coordinates,
            "map_link": link,
            "qr": qr_png(link) if link else None,
            "source_link": location.source_link if (location.source_link or "").startswith(("https://", "http://")) else None,
            "access_notes": (location.access_notes or "").strip() or None,
            "contact": _contact_text(ctx, location),
            "phone": location.phone,
            "days": [_short(d, lang) for d in days_of[location_id]],
        }
        _apply(entry, typed, ("name", "address", "access_notes", "contact"))
        entries.append(entry)
    return {"title": label("block_locations", lang), "language": lang, "entries": entries}


def _printable_party_ids(ctx: _Context) -> set[uuid.UUID]:
    return {p.party_id for p in ctx.people}


def _hotels(ctx: _Context, block: dict, resolved: Resolved) -> dict:
    lang = ctx.language
    mine = ctx.overrides.get(block["id"]) or {}
    allowed = _printable_party_ids(ctx)
    names = {p.party_id: p.name for p in ctx.people}
    first_set = _shooting_location(ctx, ctx.days[0]) if ctx.days else None
    entries: list[dict] = []
    by_hotel: dict[uuid.UUID, dict] = {}
    for stay in ctx.stays:
        # A guest who is not printed on this sheet's crew (another strip,
        # scheduled while the sheet shows booked only) is never resolved.
        if stay.party_id not in allowed:
            continue
        hotel = ctx.locations.get(stay.location_id)
        if hotel is None:
            continue
        typed = mine.get(str(hotel.id)) or {}
        if typed.get("hidden"):
            continue
        if (mine.get(f"{hotel.id}:{stay.party_id}") or {}).get("hidden"):
            continue
        entry = by_hotel.get(hotel.id)
        if entry is None:
            entry = {
                "key": str(hotel.id),
                "name": hotel.name,
                "address": map_links.address_text(hotel),
                "phone": hotel.phone,
                "route_link": (
                    map_links.directions_link(hotel, first_set, ctx.company.map_provider)
                    if first_set is not None
                    else None
                ),
                "guests": [],
            }
            _apply(entry, typed, ("name", "address", "phone"))
            by_hotel[hotel.id] = entry
            entries.append(entry)
        entry["guests"].append(
            {
                "key": f"{hotel.id}:{stay.party_id}",
                "name": names.get(stay.party_id, ""),
                "check_in": _short(stay.check_in, lang),
                "check_out": _short(stay.check_out, lang),
            }
        )
    return {"title": label("block_hotels", lang), "language": lang, "entries": entries}


def _emergency(ctx: _Context, block: dict, resolved: Resolved) -> dict:
    lang = ctx.language
    mine = ctx.overrides.get(block["id"]) or {}
    first_set = _shooting_location(ctx, ctx.days[0]) if ctx.days else None
    country = (first_set.country if first_set is not None and first_set.country else None) or ctx.company.address_country
    defaults = cs.emergency_numbers(country)
    typed = mine.get("numbers") or {}
    numbers = []
    for key in ("police", "fire", "ambulance", "general", "on_site"):
        entry = {"key": key, "label": label(key, lang), "number": defaults.get(key)}
        _apply(entry, {"number": typed[key]} if key in typed else {}, ("number",))
        numbers.append(entry)
    if not defaults:
        resolved.warn(
            "FilmBill has no emergency numbers for the country of the first shooting location, so the emergency block "
            "shows empty fields. Type the numbers on the sheet.",
            block["id"],
        )
    hospitals = []
    for hospital in ctx.hospitals:
        if (mine.get(str(hospital.id)) or {}).get("hidden"):
            continue
        verified = hospital.verified_on is not None
        text = None
        if verified:
            who = ctx.users.get(hospital.verified_by) if hospital.verified_by else None
            when = fmt_date(hospital.verified_on, lang, weekday=False)
            text = label("verified_by_on", lang, who=who, when=when) if who else label("verified_on", lang, when=when)
        else:
            resolved.warn(
                f"The hospital “{hospital.name}” is not verified; the sheet marks it “not verified”. "
                f"Check it and mark it verified in the project's Locations tab.",
                block["id"],
            )
        hospitals.append(
            {
                "key": str(hospital.id),
                "name": hospital.name,
                "address": map_links.address_text(hospital),
                "phone": hospital.emergency_phone or hospital.phone,
                "verified": verified,
                "verified_text": text,
            }
        )
    return {"title": label("block_emergency", lang), "language": lang, "country": country, "numbers": numbers, "hospitals": hospitals}


def _header(ctx: _Context, block: dict, resolved: Resolved) -> dict:
    settings = block.get("settings") or {}
    lang = ctx.language
    mine = ctx.overrides.get(block["id"]) or {}
    contacts: list[dict] = []
    for contact in settings.get("contacts") or []:
        if isinstance(contact, dict) and not contact.get("hidden") and (contact.get("name") or "").strip():
            contacts.append({"name": contact.get("name"), "role": contact.get("role") or "", "phone": contact.get("phone") or ""})
    # Main contacts from the crew: only people on THIS strip's crew.
    on_strip = {p.party_id: p for p in ctx.people}
    for pick in settings.get("crew_contacts") or []:
        if not isinstance(pick, dict) or pick.get("hidden"):
            continue
        try:
            person = on_strip.get(uuid.UUID(str(pick.get("party_id"))))
        except ValueError:
            person = None
        if person is None:
            resolved.warn(
                "A main contact in the header is not on this strip's crew any more; it is left out. Pick another person.",
                block["id"],
            )
            continue
        key = str(person.party_id)
        typed = mine.get(key) or {}
        if typed.get("hidden"):
            continue
        entry = {"key": key, "name": person.name, "role": person.role_name or "", "phone": person.phone or ""}
        _apply(entry, typed, ("name", "role", "phone"))
        _drop_hidden_details(entry, phone=bool(pick.get("hide_phone") or typed.get("hide_phone")), email=False)
        contacts.append(entry)
    return {
        "title": f"{_project_title(ctx)} · {label('call_sheet', lang)}",
        "subtitle": fmt_date_range(ctx.days, lang),
        "language": lang,
        "contacts": contacts,
    }


def _project_title(ctx: "_Context") -> str:
    """The project's name, with the stop of the sheet's strip after it."""
    from ..models.project import ProjectStop
    from .project_stop_service import display_name

    stop = ctx.db.get(ProjectStop, ctx.strip.stop_id) if ctx.strip.stop_id else None
    return display_name(ctx.project.name, stop.name if stop is not None else None)


def resolve_call_sheet(db: Session, sheet_row: CallSheet, *, rows: Optional[list] = None) -> Resolved:
    """`{block_id: data}` for every block of the sheet (or of `rows`, an
    unsaved layout), with the warnings. Reads the database; renders nothing."""
    ctx = _context(db, sheet_row)
    layout_rows = rows if rows is not None else (sheet_row.rows or [])
    resolved = Resolved(language=ctx.language, days=ctx.days, data={})
    lang = ctx.language
    for block, _level, _parent in engine.walk(layout_rows):
        block_id = block.get("id")
        kind = block.get("type")
        if not block_id:
            continue
        if kind == "header":
            data = _header(ctx, block, resolved)
        elif kind == "crew_table":
            data = _crew_table(ctx, block, resolved)
        elif kind == "key_times":
            data = _key_times(ctx, block, resolved)
        elif kind == "schedule":
            data = _schedule(ctx, block, resolved)
        elif kind == "locations":
            data = _locations(ctx, block, resolved)
        elif kind == "hotels":
            data = _hotels(ctx, block, resolved)
        elif kind == "emergency":
            data = _emergency(ctx, block, resolved)
        elif kind == "weather":
            data = _weather(ctx, block, resolved)
        elif kind == "free_text":
            data = {"title": label((block.get("settings") or {}).get("title_key") or "block_notes", lang)}
        elif kind == "custom_table":
            data = {"title": label("block_table", lang), "language": lang}
        elif kind == "container":
            day = (block.get("settings") or {}).get("day")
            try:
                data = {"title": fmt_date(date.fromisoformat(day), lang) if day else "", "day": day}
            except ValueError:
                data = {"title": ""}
        elif kind == "contacts_table":
            data = {"title": label("block_crew", lang), "groups": []}
        else:
            data = {"title": ""}
        resolved.data[block_id] = data
    _sheet_warnings(ctx, resolved)
    return resolved


def _sheet_warnings(ctx: _Context, resolved: Resolved) -> None:
    if ctx.scheduled_hidden:
        names = ", ".join(sorted(p.name for p in ctx.scheduled_hidden)[:5])
        resolved.warn(
            f"{len(ctx.scheduled_hidden)} {'person is' if len(ctx.scheduled_hidden) == 1 else 'people are'} still scheduled, "
            f"not booked, on this strip ({names}), so the sheet leaves them out. Book them, or tick “Include scheduled” "
            f"to print them marked tentative."
        )
    tentative = [p for p in ctx.people if p.status == ASSIGNMENT_SCHEDULED]
    if tentative:
        names = ", ".join(sorted(p.name for p in tentative)[:5])
        resolved.warn(
            f"{len(tentative)} {'person is' if len(tentative) == 1 else 'people are'} still scheduled, not booked ({names}); "
            f"the sheet prints them marked tentative. Book them when they confirm."
        )
    seen: dict[str, int] = {}
    for person in ctx.people:
        key = " ".join(person.name.split()).casefold()
        seen[key] = seen.get(key, 0) + 1
    for person in ctx.people:
        if seen.get(" ".join(person.name.split()).casefold(), 0) > 1:
            resolved.warn(f"Two people on this sheet are called {person.name}. Check that both are meant to be on it.")


# ─── Rendering ──────────────────────────────────────────────────────────────


def _theme(db: Session, membership, row: CallSheet, theme_id=None) -> dict:
    wanted = theme_id if theme_id is not None else row.theme_id
    if wanted is not None:
        theme_row = design.theme(db, membership, wanted)
        if theme_row is None:
            raise LookupError("theme")
        return design.theme_content(theme_row)
    return design.theme_content(design.theme_row_for(db, membership.company_id, "call_sheet"))


def _page_words(language: str) -> tuple[str, str]:
    return ("page", "of") if language == "en" else ("Seite", "von")


@dataclass
class Rendering:
    rendered: engine.Rendered
    resolved: Resolved
    layout: dict
    theme: dict


def render(
    db: Session,
    membership,
    row: CallSheet,
    *,
    page: Optional[dict] = None,
    rows: Optional[list] = None,
    theme_id=None,
    footer_note: Optional[str] = None,
    draft: bool = True,
) -> Rendering:
    """The sheet's page. `page`/`rows` render an UNSAVED layout (the editor's
    preview); `draft` marks it DRAFT in the footer and on screen."""
    layout = design._sanitised({"page": page if page is not None else row.page, "rows": rows if rows is not None else row.rows})
    result = engine.plan(layout)
    if not result.ok:
        raise CallSheetError(" ".join(result.messages()))
    resolved = resolve_call_sheet(db, row, rows=layout["rows"])
    theme = _theme(db, membership, row, theme_id)
    lang = resolved.language
    note = footer_note if footer_note is not None else (label("draft", lang) if draft else None)
    rendered = engine.render_document(
        layout,
        theme,
        resolved.data,
        design.render_assets(db, membership, layout["rows"]),
        bundled_fonts(),
        footer_note=note,
        page_words=_page_words(lang),
        screen_note=label("draft", lang) if draft else None,
    )
    return Rendering(rendered=rendered, resolved=resolved, layout=layout, theme=theme)


# ─── Snapshots, changes, release ────────────────────────────────────────────


def scrub_rows(rows: list, overrides: dict) -> list:
    """The layout as a revision stores it: what a person typed and then hid
    is taken out of the block settings too (decision 5)."""
    out = copy.deepcopy(rows or [])
    for block, _level, _parent in engine.walk(out):
        settings = block.get("settings") or {}
        mine = (overrides or {}).get(block.get("id")) or {}
        if block.get("type") == "header":
            settings["contacts"] = [c for c in settings.get("contacts") or [] if isinstance(c, dict) and not c.get("hidden")]
        if block.get("type") == "crew_table":
            phone_col, email_col = _column_hidden(settings, "phone"), _column_hidden(settings, "email")
            kept = []
            for manual in settings.get("manual_rows") or []:
                if not isinstance(manual, dict):
                    continue
                typed = mine.get(str(manual.get("id"))) or {}
                if typed.get("hidden"):
                    continue
                manual = dict(manual)
                if phone_col or typed.get("hide_phone"):
                    manual.pop("phone", None)
                if email_col or typed.get("hide_email"):
                    manual.pop("email", None)
                kept.append(manual)
            settings["manual_rows"] = kept
    return out


def live_snapshot(db: Session, membership, row: CallSheet) -> tuple[dict, Rendering]:
    rendering = render(db, membership, row, draft=False)
    return _snapshot(row, rendering), rendering


def _snapshot(row: CallSheet, rendering: Rendering) -> dict:
    return {
        "schema_version": engine.SCHEMA_VERSION,
        "name": row.name,
        "language": rendering.resolved.language,
        "days": [d.isoformat() for d in rendering.resolved.days],
        "include_scheduled": row.include_scheduled,
        "page": rendering.layout["page"],
        "rows": scrub_rows(rendering.layout["rows"], row.overrides or {}),
        "theme": rendering.theme,
        "data": rendering.resolved.data,
        "asset_ids": design._asset_ids(rendering.layout["rows"]),
        "warnings": [w.message for w in rendering.resolved.warnings],
    }


def latest_revision(db: Session, row: CallSheet) -> Optional[CallSheetRevision]:
    return latest_revisions(db, row.company_id, [row.id]).get(row.id)


def changes(db: Session, membership, row: CallSheet) -> tuple[Optional[int], list[tuple[str, str]]]:
    """The live draft against the last released revision: `(block id,
    sentence)` per changed block."""
    last = latest_revision(db, row)
    if last is None:
        return None, []
    snapshot, _ = live_snapshot(db, membership, row)
    return last.number, cs.diff_blocks(last.snapshot, snapshot)


def _released_words(company: Company, at: datetime, language: str) -> str:
    return _local_words(at, resolve_zone(company.timezone), language)


def _local_words(at: datetime, zone, language: str) -> str:
    local = at.astimezone(zone)
    return f"{fmt_date(local.date(), language, weekday=False)}, {local.hour:02d}:{local.minute:02d}"


def release(db: Session, membership, row: CallSheet, note: Optional[str], *, expected: Optional[int], actor: audit.Actor) -> CallSheetRevision:
    """Revision n: resolve, render, store the PDF, write the snapshot and the
    change sentences. One revision number per sheet, gap-free under the row
    lock. Raises `PdfRenderError` (the router's 502) before anything is written."""
    _editable(row)
    locked = db.query(CallSheet).filter(CallSheet.id == row.id, CallSheet.company_id == row.company_id).with_for_update().one()
    _expect(locked, expected)
    note = (note or "").strip() or None
    if note and len(note) > MAX_NOTE:
        raise CallSheetError(f"The note is {len(note)} characters long; the limit is {MAX_NOTE}. Shorten it.")
    previous = latest_revision(db, locked)
    number = (previous.number if previous else 0) + 1
    released_at = datetime.now(timezone.utc)
    company = db.get(Company, locked.company_id)
    language = language_of(locked.language)
    footer = label("revision_footer", language, n=str(number), when=_released_words(company, released_at, language))
    rendering = render(db, membership, locked, footer_note=footer, draft=False)
    pdf = pdf_from_rendered(rendering.rendered)
    digest = hashlib.sha256(pdf).hexdigest()
    key = f"callsheets/{locked.company_id}/{locked.id}/r{number}-{digest[:16]}.pdf"
    s3_service.put_object(key, pdf, content_type="application/pdf")
    snapshot = _snapshot(locked, rendering)
    sentences = cs.diff_snapshots(previous.snapshot, snapshot) if previous is not None else []
    revision_row = CallSheetRevision(
        company_id=locked.company_id,
        call_sheet_id=locked.id,
        number=number,
        released_at=released_at,
        released_by=actor.user_id,
        note=note,
        draft_version=locked.draft_version,
        snapshot=snapshot,
        pdf_key=key,
        pdf_sha256=digest,
        pdf_bytes=len(pdf),
        changes=sentences,
    )
    db.add(revision_row)
    db.flush()
    _event(db, locked, "released", actor, revision_id=revision_row.id, payload={"number": number, "note": note})
    audit.record(
        db, actor, locked, "call_sheet.released", None,
        {"revision": number, "sha256": digest, "bytes": len(pdf), "changes": len(sentences)},
    )
    return revision_row


def download_target(
    db: Session, row: CallSheet, revision_row: CallSheetRevision, *, actor: audit.Actor, log_download: bool = True
) -> tuple[str, str]:
    """The stored PDF's object key and its download name: never a new render —
    revision n is what went out, whatever the system says today. The router
    turns the key into a link served through the API (`/files/object`), not a
    presigned bucket address, which only the LAN can reach."""
    filename = f"{row.name} - revision {revision_row.number}.pdf".replace("/", "-")
    if log_download:  # the review window only looks at the file; looking is not a download
        _event(db, row, "downloaded", actor, revision_id=revision_row.id, payload={"number": revision_row.number})
    return revision_row.pdf_key, filename


def mark_sent(db: Session, row: CallSheet, revision_row: CallSheetRevision, body: dict, *, actor: audit.Actor) -> CallSheetEvent:
    via = body.get("via")
    if via not in SENT_VIA:
        raise CallSheetError("Choose how the sheet was sent: email, WhatsApp, print, in person or other.")
    recipients = " ".join((body.get("recipients") or "").split())
    if not recipients:
        raise CallSheetError("Say who the sheet was sent to. Type the names or the group.")
    if len(recipients) > MAX_NOTE:
        raise CallSheetError(f"The recipients are {len(recipients)} characters long; the limit is {MAX_NOTE}. Shorten them.")
    note = (body.get("note") or "").strip() or None
    if note and len(note) > MAX_NOTE:
        raise CallSheetError(f"The note is {len(note)} characters long; the limit is {MAX_NOTE}. Shorten it.")
    payload = {"via": via, "recipients": recipients, "note": note, "number": revision_row.number}
    entry = _event(db, row, "marked_sent", actor, revision_id=revision_row.id, payload=payload)
    audit.record(db, actor, row, "call_sheet.marked_sent", None, {"revision": revision_row.number, "via": via})
    return entry
