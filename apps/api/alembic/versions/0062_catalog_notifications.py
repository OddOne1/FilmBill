"""A notification type for the price list (deleting a category).

* `notificationtype` gains `catalog`: "3 items need a new category" is sent
  to every owner and admin when a category is deleted and its items had to
  move.

**Down** turns `catalog` notifications into `account` ones rather than
losing them, and rebuilds the enum without the value.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0062_catalog_notifications"
down_revision: Union[str, Sequence[str], None] = "0061_calendar_connections"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TYPE notificationtype ADD VALUE IF NOT EXISTS 'catalog'")


def downgrade() -> None:
    op.execute("UPDATE notifications SET type = 'account' WHERE type = 'catalog'")
    op.execute("ALTER TYPE notificationtype RENAME TO notificationtype_cat")
    op.execute("CREATE TYPE notificationtype AS ENUM ('account', 'team', 'document')")
    op.execute(
        "ALTER TABLE notifications ALTER COLUMN type TYPE notificationtype "
        "USING type::text::notificationtype"
    )
    op.execute("DROP TYPE notificationtype_cat")
