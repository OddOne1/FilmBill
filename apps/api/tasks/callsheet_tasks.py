"""Approved call sheets: take an approval into effect, and the net under it (CL1, slice 4)."""

from __future__ import annotations

import logging
import uuid

from celery import shared_task

logger = logging.getLogger(__name__)

#: Named explicitly: Celery routes on the task's name, not its module.
RUN_APPROVAL_NAME = "callsheet_approvals.run"
RUN_DUE_NAME = "callsheet_approvals.run_due"


def dispatch_deliveries(deliveries: list) -> int:
    """Hand each (delivery id, address) to the mail worker, one task per person."""
    from ..tasks.celery_app import send_task_safe
    from ..tasks.email_tasks import send_call_sheet_update_email

    for delivery_id, address in deliveries:
        send_task_safe(send_call_sheet_update_email, address, delivery_id=str(delivery_id))
    return len(deliveries)


@shared_task(name=RUN_APPROVAL_NAME)
def run_approval_task(approval_id: str) -> dict:
    """The delayed task of one approval. A no-op when it was stopped or already ran."""
    from ..database import SessionLocal
    from ..services import callsheet_approval_service as approvals

    db = SessionLocal()
    try:
        ids = approvals.run(db, uuid.UUID(approval_id))
    finally:
        db.close()
    queued = dispatch_deliveries(ids)
    logger.info("callsheet_approvals.run %s queued=%s", approval_id, queued)
    return {"queued": queued}


@shared_task(name=RUN_DUE_NAME)
def run_due() -> int:
    """The net: any approval whose time has come and that nothing ran (a lost task, a restart)."""
    from ..database import SessionLocal
    from ..services import callsheet_approval_service as approvals

    db = SessionLocal()
    try:
        due = approvals.due_approvals(db)
        queued: list = []
        for approval_id in due:
            queued.extend(approvals.run(db, approval_id))
    finally:
        db.close()
    dispatch_deliveries(queued)
    return len(due)
