"""What kinds of document a company keeps (V2), and how their expiry is watched.

The ten kinds of V1 are seeded as rows the first time a company asks, so a
file's `kind` (a key) keeps meaning what it meant. A company may change how a
kind is watched (asks for a date, the reminder days, whether admins hear of it),
make kinds of its own, and put its own kinds away. A seeded kind cannot be
renamed: its name is translated by the screen, and files hold its key. Any kind
can be deleted (D383): its documents stay, without a kind.
"""

from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..models.vault import (
    DEFAULT_REMINDER_DAYS,
    KINDS,
    KINDS_NOTIFYING_ADMINS,
    VaultFile,
    VaultFileVersion,
    VaultKind,
    VaultKindSeed,
)
from . import audit
from .permissions import scoped
from .quote_service import QuoteConflict, QuoteError

MAX_REMINDERS = 8
MAX_REMINDER_DAYS = 365
MAX_CUSTOM_KINDS = 50
#: What a document holds when its kind was deleted (SCOPE D383): it keeps everything else and waits for a new kind.
#: Not a row of `vault_kinds`: nobody can choose it, and the screen says "No kind".
UNTAGGED = "untagged"


def ensure_kinds(db: Session, company_id: uuid.UUID) -> None:
    """Seed the company's kinds the first time, and only then. Safe to call concurrently.

    The marker (`vault_kind_seeds`) is what stops a kind that was deleted from coming back:
    a company with no kinds left is not a company that never had any."""
    if db.query(VaultKindSeed.id).filter(VaultKindSeed.company_id == company_id).first() is not None:
        return
    exists = db.query(VaultKind.id).filter(VaultKind.company_id == company_id).first()
    if exists is None:
        rows = [
            {
                "id": uuid.uuid4(), "company_id": company_id, "key": key, "name": None, "is_system": True, "has_expiry": has_expiry,
                "reminder_days": list(DEFAULT_REMINDER_DAYS), "remind_after": True, "notify_admins": key in KINDS_NOTIFYING_ADMINS,
                "is_active": True, "position": position,
            }
            for position, (key, has_expiry) in enumerate(KINDS)
        ]
        db.execute(pg_insert(VaultKind).values(rows).on_conflict_do_nothing(constraint="uq_vault_kinds_company_key"))
    db.execute(
        pg_insert(VaultKindSeed).values(id=uuid.uuid4(), company_id=company_id).on_conflict_do_nothing(constraint="uq_vault_kind_seeds_company")
    )
    db.flush()


def kinds_for(db: Session, membership, *, include_inactive: bool = False) -> list[VaultKind]:
    ensure_kinds(db, membership.company_id)
    query = scoped(db.query(VaultKind), membership)
    if not include_inactive:
        query = query.filter(VaultKind.is_active.is_(True))
    return query.order_by(VaultKind.position, VaultKind.key).all()


def active_keys(db: Session, membership) -> set[str]:
    return {k.key for k in kinds_for(db, membership)}


def get_kind(db: Session, membership, kind_id: uuid.UUID) -> Optional[VaultKind]:
    ensure_kinds(db, membership.company_id)
    return scoped(db.query(VaultKind), membership).filter(VaultKind.id == kind_id).first()


def _clean_name(name: Optional[str]) -> str:
    cleaned = " ".join((name or "").split())
    if not cleaned:
        raise QuoteError("This kind of document has no name. Type a name.")
    if len(cleaned) > 80:
        raise QuoteError("This kind of document has a name longer than 80 characters. Shorten it.")
    return cleaned


def clean_reminder_days(days: list[int]) -> list[int]:
    """Whole days from 0 to 365, no repeats, largest first."""
    unique = sorted({int(d) for d in days}, reverse=True)
    if any(d < 0 or d > MAX_REMINDER_DAYS for d in unique):
        raise QuoteError(f"A reminder is a number of days from 0 to {MAX_REMINDER_DAYS}. Change the days.")
    if len(unique) > MAX_REMINDERS:
        raise QuoteError(f"A kind of document can have up to {MAX_REMINDERS} reminders. Remove some days.")
    return unique


def _snapshot(kind: VaultKind) -> dict:
    return {
        "key": kind.key, "name": kind.name, "has_expiry": kind.has_expiry, "reminder_days": list(kind.reminder_days),
        "remind_after": kind.remind_after, "notify_admins": kind.notify_admins, "is_active": kind.is_active,
    }


def create_kind(
    db: Session, membership, *, name: str, has_expiry: bool, reminder_days: list[int], remind_after: bool, notify_admins: bool,
    actor: audit.Actor,
) -> VaultKind:
    ensure_kinds(db, membership.company_id)
    clean = _clean_name(name)
    existing = scoped(db.query(VaultKind), membership).all()
    if len([k for k in existing if not k.is_system]) >= MAX_CUSTOM_KINDS:
        raise QuoteError(f"A company can have up to {MAX_CUSTOM_KINDS} kinds of its own. Put one away first.")
    if any((k.name or "").casefold() == clean.casefold() for k in existing):
        raise QuoteError("There is already a kind of document with this name. Choose another name.")
    kind = VaultKind(
        company_id=membership.company_id, key=f"custom_{uuid.uuid4().hex[:8]}", name=clean, is_system=False, has_expiry=has_expiry,
        reminder_days=clean_reminder_days(reminder_days), remind_after=remind_after, notify_admins=notify_admins, is_active=True,
        position=max((k.position for k in existing), default=0) + 1,
    )
    db.add(kind)
    db.flush()
    audit.record(db, actor, kind, "vault.kind_created", after=_snapshot(kind))
    return kind


def update_kind(
    db: Session, kind: VaultKind, *, fields: set[str], name, has_expiry, reminder_days, remind_after, notify_admins, is_active,
    actor: audit.Actor,
) -> VaultKind:
    before = _snapshot(kind)
    if "name" in fields:
        if kind.is_system:
            raise QuoteError("The name of a standard kind of document cannot be changed. Make a kind of your own instead.")
        kind.name = _clean_name(name)
    if "is_active" in fields:
        if kind.is_system and not is_active:
            raise QuoteError("A standard kind of document cannot be put away. Switch off its date instead.")
        kind.is_active = bool(is_active)
    if "has_expiry" in fields:
        kind.has_expiry = bool(has_expiry)
    if "reminder_days" in fields:
        kind.reminder_days = clean_reminder_days(reminder_days or [])
    if "remind_after" in fields:
        kind.remind_after = bool(remind_after)
    if "notify_admins" in fields:
        kind.notify_admins = bool(notify_admins)
    db.flush()
    after = _snapshot(kind)
    if after != before:
        audit.record(db, actor, kind, "vault.kind_updated", before=before, after=after)
    return kind


def files_using(db: Session, membership, key: str) -> int:
    return scoped(db.query(VaultFile.id), membership).filter(VaultFile.kind == key, VaultFile.deleted_at.is_(None)).count()


def dated_counts(db: Session, membership) -> dict[str, int]:
    """Per kind: documents (not in the trash, not marked no longer needed) whose current version has a valid-until date.
    These are the ones the expiry reminders are about; the same rule the hourly job uses."""
    latest = (
        db.query(VaultFileVersion.file_id, func.max(VaultFileVersion.version_no).label("n"))
        .filter(VaultFileVersion.company_id == membership.company_id)
        .group_by(VaultFileVersion.file_id)
        .subquery()
    )
    rows = (
        scoped(db.query(VaultFile.kind, func.count(VaultFile.id)), membership)
        .join(latest, latest.c.file_id == VaultFile.id)
        .join(VaultFileVersion, (VaultFileVersion.file_id == VaultFile.id) & (VaultFileVersion.version_no == latest.c.n))
        .filter(VaultFile.deleted_at.is_(None), VaultFile.no_longer_needed.is_(False), VaultFileVersion.expires_on.isnot(None))
        .group_by(VaultFile.kind)
        .all()
    )
    return dict(rows)


def delete_kind(db: Session, membership, kind: VaultKind, *, confirm_in_use: bool, actor: audit.Actor) -> int:
    """Delete a kind, a standard one too. Its documents are never deleted: they keep everything and lose only the kind
    (`UNTAGGED`), also the ones in the trash, so restoring one does not bring back a kind that is gone. Returns how
    many documents lost the kind. With documents in it, nothing happens until the caller confirmed."""
    using = files_using(db, membership, kind.key)
    if using and not confirm_in_use:
        raise QuoteConflict(
            f"{using} {'document uses' if using == 1 else 'documents use'} this kind. They are not deleted: they stay without a kind, "
            "and someone can give them a new one. Confirm to delete the kind."
        )
    dated = dated_counts(db, membership).get(kind.key, 0)
    affected = (
        scoped(db.query(VaultFile), membership)
        .filter(VaultFile.kind == kind.key)
        .update({VaultFile.kind: UNTAGGED}, synchronize_session=False)
    )
    audit.record(
        db, actor, kind, "vault.kind_deleted", before=_snapshot(kind),
        after={"documents_left_without_kind": affected, "with_valid_until_date": dated},
    )
    db.delete(kind)
    db.flush()
    return affected
