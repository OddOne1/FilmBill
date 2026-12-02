"""A picture on every item (UI-2).

The picture belonged to the ownership record (`devices.image_s3_key`), so
only an owned piece of equipment could have one — a rented-in camera, a
studio or a crew role could not. It now belongs to the item, whatever its
kind; weight, size and notes stay with ownership.

1. `items.image_key` (String 512, nullable), added only when missing.
2. Each device's `image_s3_key` is COPIED to its item (`devices.catalog_item_id`,
   one device per item since 0037) wherever the item has no picture yet.
   The stored objects are not moved, renamed or deleted: the key still
   points at `devices/<company>/<device>/…`, which the object proxy keeps
   serving, so every existing picture keeps working.
3. `devices.image_s3_key` is left as it was and no longer written.

**Idempotent**: the copy only fills an empty `image_key`; running it twice
changes nothing the second time.

**Down**: each item's key is written back to its device — a picture
uploaded or removed after the upgrade is what the older code then shows —
and the column is dropped. A picture on an item with no ownership record
has nowhere to go in the older schema; its objects stay in the bucket.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0040_item_pictures"
down_revision: Union[str, Sequence[str], None] = "0039_item_names_english_required"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_column(table: str, column: str) -> bool:
    return column in {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if not _has_column("items", "image_key"):
        op.add_column("items", sa.Column("image_key", sa.String(512), nullable=True))
    op.execute(
        "UPDATE items SET image_key = d.image_s3_key FROM devices d "
        "WHERE d.catalog_item_id = items.id AND d.company_id = items.company_id "
        "AND d.image_s3_key IS NOT NULL AND items.image_key IS NULL"
    )


def downgrade() -> None:
    if _has_column("items", "image_key"):
        op.execute(
            "UPDATE devices SET image_s3_key = i.image_key FROM items i "
            "WHERE devices.catalog_item_id = i.id AND devices.company_id = i.company_id"
        )
        op.drop_column("items", "image_key")
