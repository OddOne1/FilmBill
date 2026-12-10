"""E-invoice and PDF/A-3 output for invoices and credit notes.

Columns on `document_versions` (append-only: they are written in the same
INSERT as the rest of the row at finalize, never updated):

* `pdf_conformance` — the archival flavour the stored PDF was converted to.
* `einvoice_profile`, `einvoice_xml_key`, `einvoice_xml_sha256` — the XML
  embedded in the PDF (Factur-X / ZUGFeRD, EN 16931) and where its bytes are
  kept.
* `xrechnung_key`, `xrechnung_sha256` — the separate XRechnung file for a
  customer with a Leitweg-ID.
* `einvoice_note` — why an invoice carries no XML, when data was missing.

Nothing is backfilled: every earlier invoice stays exactly the PDF it was
finalized as (rule 3), and its row says so by having no profile.

Revision ID: 0050_einvoice_pdfa
Revises: 0049_billing_amounts_additions
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0050_einvoice_pdfa"
down_revision: Union[str, Sequence[str], None] = "0049_billing_amounts_additions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNS = (
    ("pdf_conformance", sa.String(16)),
    ("einvoice_profile", sa.String(16)),
    ("einvoice_xml_key", sa.String(512)),
    ("einvoice_xml_sha256", sa.String(64)),
    ("xrechnung_key", sa.String(512)),
    ("xrechnung_sha256", sa.String(64)),
    ("einvoice_note", sa.Text()),
)


def upgrade() -> None:
    for name, kind in COLUMNS:
        op.add_column("document_versions", sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    kept = bind.execute(sa.text("SELECT count(*) FROM document_versions WHERE einvoice_xml_key IS NOT NULL OR xrechnung_key IS NOT NULL")).scalar()
    if kept:
        raise RuntimeError(
            f"{kept} invoice(s) carry structured e-invoice data. They are legal documents; "
            "dropping the columns would lose where that data is kept."
        )
    for name, _ in reversed(COLUMNS):
        op.drop_column("document_versions", name)
