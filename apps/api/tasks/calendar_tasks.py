"""Celery side of the calendar push (CAL2): see `services/calendar_push_service.py`."""

from __future__ import annotations

import logging
import uuid

from celery import shared_task

# Importing it installs the commit listener in every worker process that loads
# this module (a worker's tasks write rows too: recurring invoices, for one).
from ..services import calendar_push_service  # noqa: F401

logger = logging.getLogger(__name__)

#: Named explicitly: Celery routes on the task's name, not its module.
SYNC_COMPANY_NAME = "calendar_push.sync_company"
SYNC_CONNECTION_NAME = "calendar_push.sync_connection"
RUN_ALL_NAME = "calendar_push.run_all"
CLEANUP_NAME = "calendar_push.cleanup"
BUSY_RUN_ALL_NAME = "calendar_busy.run_all"


@shared_task(name=SYNC_COMPANY_NAME)
def sync_company_task(company_id: str) -> dict:
    from ..database import SessionLocal
    from ..services import calendar_push_service as push

    # Cleared first: a change that lands while this run works queues the next one.
    push.clear_pending(company_id)
    db = SessionLocal()
    try:
        results = push.sync_company(db, uuid.UUID(company_id))
    finally:
        db.close()
    summary = {"connections": len(results), "remaining": sum(r.remaining for r in results)}
    logger.info("calendar_push.sync_company %s %s", company_id, summary)
    if summary["remaining"]:
        sync_company_task.apply_async(args=[company_id], countdown=5)
    return summary


@shared_task(name=SYNC_CONNECTION_NAME)
def sync_connection_task(connection_id: str) -> dict:
    from ..database import SessionLocal
    from ..models.calendar_sync import CalendarConnection
    from ..services import calendar_push_service as push

    db = SessionLocal()
    try:
        row = db.get(CalendarConnection, uuid.UUID(connection_id))
        if row is None:
            return {"found": False}
        result = push.sync_connection(db, row)
        _read_busy(db, row)
    finally:
        db.close()
    if result.remaining:
        sync_connection_task.apply_async(args=[connection_id], countdown=5)
    return {"found": True, "remaining": result.remaining, "status": result.status}


def _read_busy(db, row) -> None:
    """After the push: read the calendar's busy days (CAL3). A failure is kept on the connection, not raised."""
    from ..services import busy_service

    try:
        busy_service.refresh_connection(db, row)
    except Exception:  # noqa: BLE001 - the push already succeeded or failed on its own terms
        logger.exception("calendar_busy: reading %s failed", row.id)
        db.rollback()


@shared_task(name=BUSY_RUN_ALL_NAME)
def busy_run_all() -> int:
    from ..database import SessionLocal
    from ..services import busy_service

    db = SessionLocal()
    try:
        return busy_service.refresh_all(db)
    finally:
        db.close()


@shared_task(name=RUN_ALL_NAME)
def run_all() -> int:
    from ..database import SessionLocal
    from ..services import calendar_push_service as push

    db = SessionLocal()
    try:
        return push.run_all(db)
    finally:
        db.close()


@shared_task(name=CLEANUP_NAME)
def cleanup_task(snapshot: dict) -> dict:
    """After a disconnect: take FilmBill's entries out of that calendar, then tell Google.

    Works from a copy of the connection (the row is already gone). The secret
    travels encrypted, as it is stored.
    """
    from ..models.calendar_sync import CalendarConnection
    from ..services import calendar_push_service as push
    from ..services import google_oauth
    from ..services.secrets_service import decrypt_secret

    gone = CalendarConnection(
        id=uuid.UUID(snapshot["connection_id"]), provider=snapshot["provider"], account=snapshot["account"],
        calendar_url=snapshot["calendar_url"], secret_enc=snapshot["secret_enc"],
    )
    removed = push.remove_written(gone, list(snapshot.get("uids") or []))
    if gone.provider == "google":
        secret = decrypt_secret(gone.secret_enc)
        if secret:
            google_oauth.revoke(secret)
        google_oauth.forget_access_token(gone.id)
    return {"removed": removed}
