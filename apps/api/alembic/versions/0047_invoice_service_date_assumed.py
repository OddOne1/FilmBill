"""Invoices: remember when the system chose the service date (I1 follow-up).

An invoice made without a service date gets today's date (or its project's
calendar window) so that finalizing is not blocked. When the date is today's,
the user has to confirm it before the invoice is numbered; this column is what
says "the system chose it". Typing a date clears it.

Revision ID: 0047_invoice_service_date_assumed
Revises: 0046_invoices_credit_notes
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0047_invoice_service_date_assumed"
down_revision: Union[str, Sequence[str], None] = "0046_invoices_credit_notes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("service_date_assumed", sa.Boolean(), nullable=False, server_default="false"),
    )


def downgrade() -> None:
    op.drop_column("documents", "service_date_assumed")
