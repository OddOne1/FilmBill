"""Fixed amounts in a billing plan, and Section B on a final invoice (P3b).

* `billing_plan_items.amount`: an advance or partial can bill a fixed NET amount
  instead of a percentage. Exactly one of `percent` and `amount` on such an
  item; the final item has neither.
* `document_groups.is_addition`: the group that holds "Changes and additions"
  on the final invoice of a plan (SCOPE section 8.1, Section B).

Nothing is backfilled: every existing item has a percent, no group is an addition.

Revision ID: 0049_billing_amounts_additions
Revises: 0048_billing_plans
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0049_billing_amounts_additions"
down_revision: Union[str, Sequence[str], None] = "0048_billing_plans"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD = "(kind = 'final' AND percent IS NULL) OR (kind <> 'final' AND percent > 0 AND percent < 100)"
NEW = (
    "(kind = 'final' AND percent IS NULL AND amount IS NULL) OR (kind <> 'final' AND "
    "((percent > 0 AND percent < 100 AND amount IS NULL) OR (amount > 0 AND percent IS NULL)))"
)


def upgrade() -> None:
    op.add_column("billing_plan_items", sa.Column("amount", sa.Numeric(18, 2), nullable=True))
    op.drop_constraint("ck_billing_plan_items_percent", "billing_plan_items", type_="check")
    op.create_check_constraint("ck_billing_plan_items_percent", "billing_plan_items", NEW)
    op.add_column("document_groups", sa.Column("is_addition", sa.Boolean(), nullable=False, server_default="false"))


def downgrade() -> None:
    bind = op.get_bind()
    blocking = bind.execute(sa.text("SELECT count(*) FROM billing_plan_items WHERE amount IS NOT NULL")).scalar()
    additions = bind.execute(sa.text("SELECT count(*) FROM document_groups WHERE is_addition")).scalar()
    if blocking or additions:
        raise RuntimeError(
            f"{blocking} billing plan item(s) bill a fixed amount and {additions} invoice(s) hold changes and additions. "
            "Invoices made from them are legal documents and must not lose that to make a downgrade pass."
        )
    op.drop_column("document_groups", "is_addition")
    op.drop_constraint("ck_billing_plan_items_percent", "billing_plan_items", type_="check")
    op.create_check_constraint("ck_billing_plan_items_percent", "billing_plan_items", OLD)
    op.drop_column("billing_plan_items", "amount")
