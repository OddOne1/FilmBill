"""A purchase order can have its own intro and closing text (DD5c).

Empty means the company's preset text, as it reads when the order is issued.

Revision ID: 0085_purchase_order_texts
Revises: 0084_purchase_order_email
"""

from alembic import op
import sqlalchemy as sa

revision = "0085_purchase_order_texts"
down_revision = "0084_purchase_order_email"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("purchase_orders", sa.Column("intro_text", sa.Text(), nullable=True))
    op.add_column("purchase_orders", sa.Column("closing_text", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("purchase_orders", "closing_text")
    op.drop_column("purchase_orders", "intro_text")
