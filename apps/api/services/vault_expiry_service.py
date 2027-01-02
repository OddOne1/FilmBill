"""Expiry reminders for documents (V2), and the "ends before the shoot does" check.

**The job.** `run_expiry` looks at the current version of every document that
has a "valid until" date, in each company's own day, and writes **in-app
notifications only** (Mathias, 2026-12-18; mail may follow). A reminder is due
when the days left have fallen to one of the kind's reminder days (60, 30, 14, 7
by default) or, once, after the date has passed. Each reminder is decided once
per person, version and date (`vault_expiry_notices`), so the job may run every
hour or twice at once and still tells a person a thing once.

*Catching up.* A document uploaded with 5 days left is past its 60, 30, 14 and 7 day
reminders. The tightest one is sent, the looser ones are recorded as not sent,
so nobody gets three notices in a row.

*Who.* The document's owner (the uploader unless changed), plus every admin and
owner when the kind says so. **Only people who can open the folder** get one: a
reminder carries the document's name, so it must not reach somebody for whom
the folder does not exist (the rule of `Access`).

**The shoot check.** A document in a project's folders that runs out before the
project's last shoot day is flagged from the day it is stored: a location permit
that ends before the shoot is already useless. Documents of a stop are measured
against that stop's last shoot day, the others against the project's.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models.activity import Notification, NotificationType
from ..models.company import Company, CompanyMembership, CompanyRole
from ..models.project import ProjectBlock, ProjectDay
from ..models.user import User
from ..models.vault import (
    DEFAULT_REMINDER_DAYS,
    VaultExpiryNotice,
    VaultFile,
    VaultFileVersion,
    VaultFolder,
    VaultKind,
)
from . import vault_kind_service
from .vault_service import Access

logger = logging.getLogger(__name__)

#: The number stored for the one reminder after the date has passed.
AFTER = -1

_KIND_NAMES = {
    "en": {
        "permit": "Permit", "contract": "Contract", "insurance": "Insurance", "location_agreement": "Location agreement",
        "release": "Release", "risk_assessment": "Risk assessment", "quote_received": "Quote received", "photo": "Photo",
        "reference": "Reference", "other": "Document",
    },
    "de": {
        "permit": "Genehmigung", "contract": "Vertrag", "insurance": "Versicherung", "location_agreement": "Motivvertrag",
        "release": "Einverständniserklärung", "risk_assessment": "Gefährdungsbeurteilung", "quote_received": "Erhaltenes Angebot",
        "photo": "Foto", "reference": "Referenz", "other": "Dokument",
    },
}


def _language(user: User) -> str:
    value = (user.preferences or {}).get("language") if isinstance(user.preferences, dict) else None
    return value if value in ("en", "de") else "en"


def company_today(company: Company, now: datetime) -> date:
    try:
        zone = ZoneInfo(company.timezone or "UTC")
    except Exception:  # an unknown zone name must not stop everybody's reminders
        zone = timezone.utc
    return now.astimezone(zone).date()


def due_reminders(days_left: int, reminder_days: list[int], remind_after: bool) -> list[int]:
    """The reminders that are due now, loosest first (the schedule's own numbers, `AFTER` for the one after)."""
    due = [d for d in sorted(set(reminder_days), reverse=True) if days_left <= d]
    if remind_after and days_left <= AFTER:
        due.append(AFTER)
    return due


def title_for(language: str, name: str, days_left: int, expires_on: date) -> str:
    de = language == "de"
    day = expires_on.strftime("%d.%m.%Y") if de else expires_on.strftime("%-d %b %Y")
    if days_left < 0:
        text = f"{name} ist am {day} abgelaufen" if de else f"{name} expired on {day}"
    elif days_left == 0:
        text = f"{name} läuft heute ab" if de else f"{name} expires today"
    elif days_left == 1:
        text = f"{name} läuft morgen ab" if de else f"{name} expires tomorrow"
    else:
        text = f"{name} läuft in {days_left} Tagen ab" if de else f"{name} expires in {days_left} days"
    return text[:255]


def link_for_file(folder: VaultFolder, file: VaultFile) -> str:
    if folder.project_id:
        return f"/projects/{folder.project_id}?tab=documents&sub=files&folder={folder.id}&file={file.id}"
    return f"/documents?folder={folder.id}&file={file.id}"


@dataclass
class _Member:
    user: User
    role: CompanyRole


class _CompanyView:
    """What `Access.build` needs of a membership, for a job with no request."""

    def __init__(self, company_id: uuid.UUID, member: _Member):
        self.company_id = company_id
        self.role = member.role
        self.user = member.user


def _members(db: Session, company_id: uuid.UUID) -> dict[uuid.UUID, _Member]:
    rows = (
        db.query(CompanyMembership, User)
        .join(User, User.id == CompanyMembership.user_id)
        .filter(CompanyMembership.company_id == company_id, CompanyMembership.revoked_at.is_(None))
        .all()
    )
    return {m.user_id: _Member(user=u, role=m.role) for m, u in rows if m.is_active()}


def run_expiry(db: Session, now: Optional[datetime] = None) -> dict:
    """Write the reminders that are due. Commits per company; one company's failure does not stop the others."""
    now = now or datetime.now(timezone.utc)
    company_ids = [cid for (cid,) in db.query(VaultFile.company_id).filter(VaultFile.deleted_at.is_(None)).distinct().all()]
    totals = {"companies": 0, "notices": 0, "notifications": 0, "failed": 0}
    for company_id in company_ids:
        company = db.get(Company, company_id)
        if company is None:
            continue
        try:
            made = _run_company(db, company, now)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("vault expiry run failed for company %s", company_id)
            totals["failed"] += 1
            continue
        totals["companies"] += 1
        totals["notices"] += made[0]
        totals["notifications"] += made[1]
    return totals


def _run_company(db: Session, company: Company, now: datetime) -> tuple[int, int]:
    today = company_today(company, now)
    vault_kind_service.ensure_kinds(db, company.id)
    kinds = {k.key: k for k in db.query(VaultKind).filter(VaultKind.company_id == company.id).all()}
    members = _members(db, company.id)
    admins = [uid for uid, m in members.items() if m.role in (CompanyRole.owner, CompanyRole.admin)]
    if not members:
        return 0, 0
    # One Access per company; `_level_for` answers for any member, so nobody is built twice.
    any_member = _CompanyView(company.id, next(iter(members.values())))
    access = Access.build(db, any_member)

    latest = (
        db.query(VaultFileVersion.file_id, func.max(VaultFileVersion.version_no).label("n"))
        .filter(VaultFileVersion.company_id == company.id)
        .group_by(VaultFileVersion.file_id)
        .subquery()
    )
    rows = (
        db.query(VaultFile, VaultFileVersion)
        .join(latest, latest.c.file_id == VaultFile.id)
        .join(VaultFileVersion, (VaultFileVersion.file_id == VaultFile.id) & (VaultFileVersion.version_no == latest.c.n))
        .filter(
            VaultFile.company_id == company.id, VaultFile.deleted_at.is_(None), VaultFile.no_longer_needed.is_(False),
            VaultFileVersion.expires_on.isnot(None),
        )
        .all()
    )
    notices = notifications = 0
    for file, version in rows:
        folder = access.by_id.get(file.folder_id)
        if folder is None:  # an archived folder: nobody is asked about what they can no longer open
            continue
        kind = kinds.get(file.kind)
        reminder_days = list(kind.reminder_days) if kind else list(DEFAULT_REMINDER_DAYS)
        remind_after = kind.remind_after if kind else True
        days_left = (version.expires_on - today).days
        due = due_reminders(days_left, reminder_days, remind_after)
        if not due:
            continue
        recipients = {file.owner_user_id} if file.owner_user_id else set()
        if kind is not None and kind.notify_admins:
            recipients.update(admins)
        for user_id in recipients:
            member = members.get(user_id)
            if member is None or access._level_for(member.role, user_id, folder) is None:
                continue
            already = {
                d for (d,) in db.query(VaultExpiryNotice.days).filter(
                    VaultExpiryNotice.version_id == version.id, VaultExpiryNotice.user_id == user_id,
                    VaultExpiryNotice.expires_on == version.expires_on,
                )
            }
            fresh = [d for d in due if d not in already]
            if not fresh:
                continue
            tightest = min(fresh)
            for d in fresh:
                db.add(
                    VaultExpiryNotice(
                        company_id=company.id, version_id=version.id, user_id=user_id, days=d, expires_on=version.expires_on,
                        sent=(d == tightest),
                    )
                )
                notices += 1
            language = _language(member.user)
            label = (kind.name if kind and kind.name else None) or _KIND_NAMES[language].get(
                "other" if file.kind == vault_kind_service.UNTAGGED else file.kind
            ) or file.kind
            db.add(
                Notification(
                    user_id=user_id, type=NotificationType.vault, title=title_for(language, file.name, days_left, version.expires_on),
                    body=f"{label} · {folder.name}"[:2000], link=link_for_file(folder, file), read=False,
                )
            )
            notifications += 1
    db.flush()
    return notices, notifications


# ─── The shoot check ────────────────────────────────────────────────────────


def last_shoot_days(db: Session, company_id: uuid.UUID, project_ids: set[uuid.UUID]) -> tuple[dict, dict]:
    """(per project, per stop): the date of the last active shoot day."""
    if not project_ids:
        return {}, {}
    by_project = dict(
        db.query(ProjectDay.project_id, func.max(ProjectDay.date))
        .filter(ProjectDay.company_id == company_id, ProjectDay.project_id.in_(project_ids), ProjectDay.type == "shoot", ProjectDay.is_active.is_(True))
        .group_by(ProjectDay.project_id)
        .all()
    )
    by_stop = {
        stop_id: last
        for stop_id, last in db.query(ProjectBlock.stop_id, func.max(ProjectDay.date))
        .join(ProjectDay, ProjectDay.block_id == ProjectBlock.id)
        .filter(
            ProjectDay.company_id == company_id, ProjectDay.project_id.in_(project_ids), ProjectDay.type == "shoot",
            ProjectDay.is_active.is_(True), ProjectBlock.stop_id.isnot(None),
        )
        .group_by(ProjectBlock.stop_id)
        .all()
    }
    return by_project, by_stop


def ends_before_shoot(expires_on: Optional[date], folder: Optional[VaultFolder], by_project: dict, by_stop: dict) -> Optional[date]:
    """The last shoot day the document does not cover, or None."""
    if expires_on is None or folder is None or folder.project_id is None:
        return None
    last = by_stop.get(folder.stop_id) if folder.stop_id else None
    last = last or by_project.get(folder.project_id)
    return last if last is not None and expires_on < last else None
