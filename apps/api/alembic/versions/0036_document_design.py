"""Document themes, layouts and images (D1 part 2).

Three company-scoped tables, never deleted (`is_active`):

* `document_themes` — `palette`, `fonts`, `text_styles` (JSONB), `is_default`
  (one per company: a partial unique index over the active default),
  `schema_version`, a name unique among the company's active themes;
* `document_layouts` — `kind` (`sheet`; `letter` reserved), `theme_id`
  (RESTRICT, NULL = the company default), `page` and `rows` (JSONB, checked
  by the engine on every write), `schema_version`, `version` (saves);
* `document_assets` — an image's key in the bucket, its type (PNG, JPEG or
  WebP only), size in bytes and pixels, sha256, alt text, uploader.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0036_document_design"
down_revision: Union[str, Sequence[str], None] = "0035_project_locations_stays"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _company():
    return sa.Column(
        "company_id",
        postgresql.UUID(as_uuid=True),
        sa.ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )


def _stamps():
    return [
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "document_themes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        _company(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("name_key", sa.String(120), nullable=False),
        sa.Column("palette", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("fonts", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("text_styles", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
        *_stamps(),
    )
    op.create_index("ix_document_themes_company_id", "document_themes", ["company_id"])
    op.create_index(
        "uq_document_themes_company_name_active",
        "document_themes",
        ["company_id", "name_key"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )
    op.create_index(
        "uq_document_themes_company_default",
        "document_themes",
        ["company_id"],
        unique=True,
        postgresql_where=sa.text("is_default AND is_active"),
    )

    op.create_table(
        "document_layouts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        _company(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("name_key", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False, server_default="sheet"),
        sa.Column(
            "theme_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("document_themes.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("page", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("rows", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        *_stamps(),
        sa.CheckConstraint("kind IN ('sheet', 'letter')", name="ck_document_layouts_kind"),
    )
    op.create_index("ix_document_layouts_company_id", "document_layouts", ["company_id"])
    op.create_index(
        "uq_document_layouts_company_name_active",
        "document_layouts",
        ["company_id", "kind", "name_key"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )
    op.create_index("ix_document_layouts_theme", "document_layouts", ["theme_id"])

    op.create_table(
        "document_assets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        _company(),
        sa.Column("kind", sa.String(16), nullable=False, server_default="image"),
        sa.Column("s3_key", sa.String(512), nullable=False),
        sa.Column("content_type", sa.String(64), nullable=False),
        sa.Column("bytes", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("alt_text", sa.String(255), nullable=True),
        sa.Column("original_name", sa.String(255), nullable=True),
        sa.Column(
            "uploaded_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        *_stamps(),
        sa.CheckConstraint("kind IN ('image')", name="ck_document_assets_kind"),
        sa.CheckConstraint(
            "content_type IN ('image/png', 'image/jpeg', 'image/webp')", name="ck_document_assets_content_type"
        ),
    )
    op.create_index("ix_document_assets_company_id", "document_assets", ["company_id"])
    op.create_index("ix_document_assets_company_active", "document_assets", ["company_id", "is_active"])


def downgrade() -> None:
    op.drop_index("ix_document_assets_company_active", table_name="document_assets")
    op.drop_index("ix_document_assets_company_id", table_name="document_assets")
    op.drop_table("document_assets")
    op.drop_index("ix_document_layouts_theme", table_name="document_layouts")
    op.drop_index("uq_document_layouts_company_name_active", table_name="document_layouts")
    op.drop_index("ix_document_layouts_company_id", table_name="document_layouts")
    op.drop_table("document_layouts")
    op.drop_index("uq_document_themes_company_default", table_name="document_themes")
    op.drop_index("uq_document_themes_company_name_active", table_name="document_themes")
    op.drop_index("ix_document_themes_company_id", table_name="document_themes")
    op.drop_table("document_themes")
