"""The daily run of recurring invoices (D277).

Hourly, because a missed hour is harmless and a daily task would make "on the
1st" mean "some time on the 1st or 2nd" depending on when beat started.
Idempotent: a schedule that ran today has a `next_run` in the future, and the
selection takes each row with `FOR UPDATE SKIP LOCKED`, so a second beat
process (every deploy has one) steps over what the first holds.
"""

from __future__ import annotations

import logging

from celery import shared_task

logger = logging.getLogger(__name__)

#: Named explicitly: Celery routes on the task's name, not its module.
RUN_DUE_NAME = "recurring_invoices.run_due"


@shared_task(name=RUN_DUE_NAME)
def run_due() -> dict:
    from ..database import SessionLocal
    from ..services import recurring_service

    db = SessionLocal()
    try:
        result = recurring_service.run_due(db)
    finally:
        db.close()
    logger.info("recurring_invoices.run_due %s", result)
    return result
