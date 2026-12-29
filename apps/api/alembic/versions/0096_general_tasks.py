"""The Planner, second slice (PL2): a task may belong to no project.

`project_tasks.project_id` becomes nullable. Nothing is moved or rewritten.

**Down** deletes the tasks that have no project (there is no project to give
them) and makes the column required again.

Revision ID: 0096_general_tasks
Revises: 0093_vault_kinds_expiry
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0096_general_tasks"
down_revision: Union[str, Sequence[str], None] = "0093_vault_kinds_expiry"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("project_tasks", "project_id", nullable=True)


def downgrade() -> None:
    op.execute("DELETE FROM project_tasks WHERE project_id IS NULL")
    op.alter_column("project_tasks", "project_id", nullable=False)
