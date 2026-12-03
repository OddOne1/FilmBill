"""Restaurant bookings (E-fixes part 3).

`restaurant_bookings`: a table booked at a restaurant a project uses — date,
optional time, the name it is booked under, optional number of people,
reference and note. Many per restaurant; removed with `is_active`, never
deleted. Company-scoped like every business row.

A new table only: nothing existing is copied or changed. **Down** drops it.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0041_restaurant_bookings"
down_revision: Union[str, Sequence[str], None] = "0040_item_pictures"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _fk(name, table, ondelete="RESTRICT"):
    return sa.Column(name, postgresql.UUID(as_uuid=True), sa.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=False)


def upgrade() -> None:
    op.create_table(
        "restaurant_bookings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        _fk("company_id", "companies", ondelete="CASCADE"),
        _fk("project_id", "projects"),
        _fk("location_id", "locations"),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("time", sa.Time(), nullable=True),
        sa.Column("booked_under", sa.String(255), nullable=False),
        sa.Column("people", sa.Integer(), nullable=True),
        sa.Column("reference", sa.String(255), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("people IS NULL OR people > 0", name="ck_restaurant_bookings_people"),
        sa.CheckConstraint("length(trim(booked_under)) > 0", name="ck_restaurant_bookings_booked_under"),
    )
    op.create_index("ix_restaurant_bookings_company_id", "restaurant_bookings", ["company_id"])
    op.create_index("ix_restaurant_bookings_project", "restaurant_bookings", ["project_id"])
    op.create_index("ix_restaurant_bookings_location", "restaurant_bookings", ["location_id"])


def downgrade() -> None:
    op.drop_index("ix_restaurant_bookings_location", table_name="restaurant_bookings")
    op.drop_index("ix_restaurant_bookings_project", table_name="restaurant_bookings")
    op.drop_index("ix_restaurant_bookings_company_id", table_name="restaurant_bookings")
    op.drop_table("restaurant_bookings")
