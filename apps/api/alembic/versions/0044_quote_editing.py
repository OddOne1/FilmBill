"""Quote editing (Q2): quotes without a project, payment terms as a choice,
and the budget made from a quote.

* `documents.project_id` becomes nullable: a rough quote often comes before
  any project or budget exists.
* `documents.payment_terms` becomes two columns: `payment_terms_choice`
  (`net14 | net30 | blank`) and `payment_terms_text`. **Every Q1 quote keeps
  its text word for word**: the column is renamed to `payment_terms_text`
  and every row gets the choice `blank`, which prints the text alone — what
  it printed before. Finalized quotes print from their stored snapshot and
  their stored PDF anyway; neither is touched.
* `documents.linked_budget_id`: the budget made from this quote (Part 5).

**Down** refuses while a quote has no project or uses 14 or 30 days, rather
than invent a project or drop a choice somebody made; otherwise it reverses
all three.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0044_quote_editing"
down_revision: Union[str, Sequence[str], None] = "0043_documents_quotes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.alter_column("documents", "project_id", existing_type=UUID, nullable=True)
    op.alter_column("documents", "payment_terms", new_column_name="payment_terms_text", existing_type=sa.Text())
    op.add_column(
        "documents",
        sa.Column("payment_terms_choice", sa.String(8), nullable=False, server_default="blank"),
    )
    op.create_check_constraint(
        "ck_documents_payment_terms_choice", "documents", "payment_terms_choice IN ('net14', 'net30', 'blank')"
    )
    op.add_column(
        "documents",
        sa.Column("linked_budget_id", UUID, sa.ForeignKey("budgets.id", ondelete="RESTRICT"), nullable=True),
    )
    op.create_index("ix_documents_linked_budget", "documents", ["linked_budget_id"])


def downgrade() -> None:
    bind = op.get_bind()
    blocking = bind.execute(
        sa.text(
            "SELECT count(*) FROM documents WHERE project_id IS NULL OR payment_terms_choice <> 'blank'"
        )
    ).scalar()
    if blocking:
        raise RuntimeError(
            f"{blocking} quote(s) have no project or use 14 or 30 days as payment terms. "
            "0043 has a place for neither; give them a project and type the terms as text first."
        )
    op.drop_index("ix_documents_linked_budget", table_name="documents")
    op.drop_column("documents", "linked_budget_id")
    op.drop_constraint("ck_documents_payment_terms_choice", "documents", type_="check")
    op.drop_column("documents", "payment_terms_choice")
    op.alter_column("documents", "payment_terms_text", new_column_name="payment_terms", existing_type=sa.Text())
    op.alter_column("documents", "project_id", existing_type=UUID, nullable=False)
