"""Crew links: the "you're booked" and "not this time" emails (CL1, D318).

`crew_link_events.kind` gains `told_booked` and `told_filled`.

Revision ID: 0075_crew_link_told
Revises: 0074_document_note_texts
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0075_crew_link_told"
down_revision: str | None = "0074_document_note_texts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD = (
    "created", "sent_email", "copied", "reminded", "answered_yes", "answered_no",
    "change_requested", "acknowledged", "updates_on", "updates_off", "rotated",
)
_NEW = _OLD + ("told_booked", "told_filled")


def _check(kinds: tuple[str, ...]) -> None:
    op.drop_constraint("ck_crew_link_events_kind", "crew_link_events", type_="check")
    op.create_check_constraint(
        "ck_crew_link_events_kind", "crew_link_events", "kind IN (" + ", ".join(f"'{k}'" for k in kinds) + ")"
    )


def upgrade() -> None:
    _check(_NEW)


def downgrade() -> None:
    # The history refuses UPDATE and DELETE by trigger; the two new kinds cannot
    # stay under the old check, so the trigger is off while they go.
    op.execute("ALTER TABLE crew_link_events DISABLE TRIGGER USER")
    op.execute("DELETE FROM crew_link_events WHERE kind IN ('told_booked', 'told_filled')")
    op.execute("ALTER TABLE crew_link_events ENABLE TRIGGER USER")
    _check(_OLD)
