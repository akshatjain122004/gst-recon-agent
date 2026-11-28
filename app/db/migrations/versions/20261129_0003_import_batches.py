"""import columns: active batches + reports, held-back rows, 2B section / amendments (2.5)

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-29 18:00:00.000000

No new tables, so RLS and grants are unchanged (the tables already have them).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INVOICE_TABLES = ("purchase_invoices", "gstr2b_invoices")


def upgrade() -> None:
    op.add_column(
        "import_batches",
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "import_batches",
        sa.Column("report", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_import_batches_active_not_superseded"),
        "import_batches",
        "NOT (is_active AND superseded_by IS NOT NULL)",
    )
    op.create_index(
        "uq_import_batches_one_active",
        "import_batches",
        ["firm_id", "client_id", "period", "file_type"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )

    for table in INVOICE_TABLES:
        op.add_column(
            table,
            sa.Column("held_back", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        )
        op.add_column(
            table,
            sa.Column(
                "import_issues",
                postgresql.JSONB(astext_type=sa.Text()),
                server_default=sa.text("'[]'::jsonb"),
                nullable=False,
            ),
        )

    op.add_column(
        "purchase_invoices", sa.Column("supplier_gstin_raw", sa.String(length=64), nullable=True)
    )
    op.add_column("purchase_invoices", sa.Column("voucher_no", sa.String(length=32), nullable=True))
    op.add_column(
        "purchase_invoices", sa.Column("voucher_type", sa.String(length=50), nullable=True)
    )

    op.add_column(
        "gstr2b_invoices",
        sa.Column("section", sa.String(length=4), server_default=sa.text("'b2b'"), nullable=False),
    )
    op.add_column(
        "gstr2b_invoices",
        sa.Column("original_invoice_number", sa.String(length=64), nullable=True),
    )
    op.add_column("gstr2b_invoices", sa.Column("original_invoice_date", sa.Date(), nullable=True))
    op.create_check_constraint(
        op.f("ck_gstr2b_invoices_section_valid"),
        "gstr2b_invoices",
        "section IN ('b2b', 'b2ba', 'cdnr')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_gstr2b_invoices_section_valid"), "gstr2b_invoices", type_="check")
    for column in ("original_invoice_date", "original_invoice_number", "section"):
        op.drop_column("gstr2b_invoices", column)
    for column in ("voucher_type", "voucher_no", "supplier_gstin_raw"):
        op.drop_column("purchase_invoices", column)
    for table in INVOICE_TABLES:
        op.drop_column(table, "import_issues")
        op.drop_column(table, "held_back")
    op.drop_index("uq_import_batches_one_active", table_name="import_batches")
    op.drop_constraint(
        op.f("ck_import_batches_active_not_superseded"), "import_batches", type_="check"
    )
    op.drop_column("import_batches", "report")
    op.drop_column("import_batches", "is_active")
