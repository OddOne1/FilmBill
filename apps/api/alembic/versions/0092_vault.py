"""The document vault: folders, folder access, files and versions (V1).

* `vault_folders`: a tree. Company root, project roots, stop roots and the
  folders below them; `restricted` folders are shared by name.
* `vault_folder_access`: who a restricted folder is shared with (a person or a
  company role) and how far (`view` or `edit`).
* `vault_files` and `vault_file_versions`: one row per document and one per
  upload; the stored bytes of a version never change.

**Down** refuses while any file exists (the stored documents would be lost).

Revision ID: 0092_vault
Revises: 0091_page_email_layouts
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0092_vault"
down_revision: Union[str, Sequence[str], None] = "0091_page_email_layouts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "vault_folders",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("parent_id", _UUID, sa.ForeignKey("vault_folders.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("kind", sa.String(16), nullable=False, server_default="folder"),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("template_key", sa.String(32), nullable=True),
        sa.Column("project_id", _UUID, sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("stop_id", _UUID, sa.ForeignKey("project_stops.id", ondelete="SET NULL"), nullable=True),
        sa.Column("restricted", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("kind IN ('company_root','project_root','stop_root','folder')", name="ck_vault_folders_kind"),
    )
    op.create_index("ix_vault_folders_company_id", "vault_folders", ["company_id"])
    op.create_index("ix_vault_folders_company_parent", "vault_folders", ["company_id", "parent_id"])
    op.create_index("ix_vault_folders_company_project", "vault_folders", ["company_id", "project_id"])
    op.create_index(
        "uq_vault_folders_company_root", "vault_folders", ["company_id"], unique=True,
        postgresql_where=sa.text("kind = 'company_root'"),
    )
    op.create_index(
        "uq_vault_folders_project_root", "vault_folders", ["project_id"], unique=True,
        postgresql_where=sa.text("kind = 'project_root'"),
    )
    op.create_index(
        "uq_vault_folders_stop_root", "vault_folders", ["stop_id"], unique=True,
        postgresql_where=sa.text("kind = 'stop_root'"),
    )

    op.create_table(
        "vault_folder_access",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("folder_id", _UUID, sa.ForeignKey("vault_folders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", _UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
        sa.Column("role", sa.String(16), nullable=True),
        sa.Column("level", sa.String(8), nullable=False, server_default="view"),
        sa.Column("granted_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("level IN ('view','edit')", name="ck_vault_folder_access_level"),
        sa.CheckConstraint(
            "(user_id IS NOT NULL AND role IS NULL) OR (user_id IS NULL AND role IS NOT NULL)",
            name="ck_vault_folder_access_subject",
        ),
    )
    op.create_index("ix_vault_folder_access_company_id", "vault_folder_access", ["company_id"])
    op.create_index(
        "uq_vault_folder_access_user", "vault_folder_access", ["folder_id", "user_id"], unique=True,
        postgresql_where=sa.text("user_id IS NOT NULL"),
    )
    op.create_index(
        "uq_vault_folder_access_role", "vault_folder_access", ["folder_id", "role"], unique=True,
        postgresql_where=sa.text("role IS NOT NULL"),
    )

    op.create_table(
        "vault_files",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("folder_id", _UUID, sa.ForeignKey("vault_folders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False, server_default="other"),
        sa.Column("party_id", _UUID, sa.ForeignKey("parties.id", ondelete="SET NULL"), nullable=True),
        sa.Column("tags", sa.dialects.postgresql.ARRAY(sa.String()), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("owner_user_id", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_vault_files_company_id", "vault_files", ["company_id"])
    op.create_index("ix_vault_files_company_folder", "vault_files", ["company_id", "folder_id"])

    op.create_table(
        "vault_file_versions",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_id", _UUID, sa.ForeignKey("vault_files.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("s3_key", sa.String(500), nullable=False),
        sa.Column("thumb_key", sa.String(500), nullable=True),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("original_name", sa.String(255), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("expires_on", sa.Date(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("uploaded_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("file_id", "version_no", name="uq_vault_file_versions_no"),
        sa.CheckConstraint("version_no >= 1", name="ck_vault_file_versions_no"),
        sa.CheckConstraint(
            "expires_on IS NULL OR valid_from IS NULL OR expires_on >= valid_from", name="ck_vault_file_versions_dates"
        ),
    )
    op.create_index("ix_vault_file_versions_company_id", "vault_file_versions", ["company_id"])
    op.create_index("ix_vault_file_versions_sha", "vault_file_versions", ["company_id", "sha256"])


def downgrade() -> None:
    bind = op.get_bind()
    used = bind.execute(sa.text("SELECT count(*) FROM vault_files")).scalar()
    if used:
        raise RuntimeError(
            f"{used} stored document(s) exist. Downgrading would lose them; download them or restore from a backup first."
        )
    op.drop_index("ix_vault_file_versions_sha", table_name="vault_file_versions")
    op.drop_index("ix_vault_file_versions_company_id", table_name="vault_file_versions")
    op.drop_table("vault_file_versions")
    op.drop_index("ix_vault_files_company_folder", table_name="vault_files")
    op.drop_index("ix_vault_files_company_id", table_name="vault_files")
    op.drop_table("vault_files")
    op.drop_index("uq_vault_folder_access_role", table_name="vault_folder_access")
    op.drop_index("uq_vault_folder_access_user", table_name="vault_folder_access")
    op.drop_index("ix_vault_folder_access_company_id", table_name="vault_folder_access")
    op.drop_table("vault_folder_access")
    op.drop_index("uq_vault_folders_stop_root", table_name="vault_folders")
    op.drop_index("uq_vault_folders_project_root", table_name="vault_folders")
    op.drop_index("uq_vault_folders_company_root", table_name="vault_folders")
    op.drop_index("ix_vault_folders_company_project", table_name="vault_folders")
    op.drop_index("ix_vault_folders_company_parent", table_name="vault_folders")
    op.drop_index("ix_vault_folders_company_id", table_name="vault_folders")
    op.drop_table("vault_folders")
