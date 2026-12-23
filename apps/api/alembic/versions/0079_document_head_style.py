"""A document's head: a letter with the envelope window, or compact (DD2).

Revision ID: 0079_document_head_style
Revises: 0078_project_language
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0079_document_head_style"
down_revision: Union[str, Sequence[str], None] = "0078_project_language"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("head_style", sa.String(length=8), nullable=False, server_default="letter"))
    op.create_check_constraint("ck_documents_head_style", "documents", "head_style IN ('letter','compact')")


def downgrade() -> None:
    op.drop_constraint("ck_documents_head_style", "documents", type_="check")
    op.drop_column("documents", "head_style")
