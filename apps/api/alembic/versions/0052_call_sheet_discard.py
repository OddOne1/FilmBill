"""A call sheet that was never released can be deleted.

`call_sheet_events` stays append-only, with one narrow exception: a row may be
deleted while no revision of its sheet exists. Such a sheet has only
"created" / "duplicated" events, nothing the crew was sent. The first release
makes the history permanent; revisions are still never deletable, and updates
are never allowed. Projects that never issued anything can be deleted on the
same terms.

Revision ID: 0052_call_sheet_discard
Revises: 0051_recurring_invoices, 0050_user_dashboards

Also the merge of the open branches: until the dashboard migration is renumbered
main has two heads (0050_user_dashboards beside dunning and recurring invoices).
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0052_call_sheet_discard"
down_revision: Union[str, Sequence[str], None] = ("0051_recurring_invoices", "0050_user_dashboards")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

GUARD = """
CREATE OR REPLACE FUNCTION call_sheet_events_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' AND NOT EXISTS (
        SELECT 1 FROM call_sheet_revisions r WHERE r.call_sheet_id = OLD.call_sheet_id
    ) THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION USING
        MESSAGE = TG_TABLE_NAME || ' is append-only; '
                  || TG_OP || ' is not permitted on it',
        ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
"""


def upgrade() -> None:
    op.execute(GUARD)
    op.execute("DROP TRIGGER call_sheet_events_no_update_delete ON call_sheet_events")
    op.execute(
        "CREATE TRIGGER call_sheet_events_no_update_delete BEFORE UPDATE OR DELETE ON call_sheet_events "
        "FOR EACH ROW EXECUTE FUNCTION call_sheet_events_guard()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER call_sheet_events_no_update_delete ON call_sheet_events")
    op.execute(
        "CREATE TRIGGER call_sheet_events_no_update_delete BEFORE UPDATE OR DELETE ON call_sheet_events "
        "FOR EACH ROW EXECUTE FUNCTION call_sheet_history_append_only()"
    )
    op.execute("DROP FUNCTION call_sheet_events_guard()")
