"""column_mappings: confirmed purchase register mappings per client (Phase 2.3) + RLS

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "column_mappings"


def _app_role() -> str:
    role = op.get_context().config.attributes.get("app_role") or get_settings().db_app_role
    if not role.replace("_", "").isalnum():
        raise ValueError(f"unsafe app role name: {role!r}")
    return role


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("firm_id", sa.UUID(), nullable=False),
        sa.Column("client_id", sa.UUID(), nullable=False),
        sa.Column("signature", sa.String(length=64), nullable=False),
        sa.Column("headers", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("columns", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("ignored", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("date_order", sa.String(length=3), nullable=False),
        sa.Column("confirmed_by", sa.UUID(), nullable=True),
        sa.Column(
            "confirmed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "date_order IN ('dmy', 'mdy')", name=op.f("ck_column_mappings_date_order_valid")
        ),
        sa.CheckConstraint(
            "signature ~ '^[0-9a-f]{64}$'", name=op.f("ck_column_mappings_signature_hex")
        ),
        sa.ForeignKeyConstraint(
            ["firm_id", "client_id"],
            ["clients.firm_id", "clients.id"],
            ondelete="RESTRICT",
            name=op.f("fk_column_mappings_firm_id_client_id_clients"),
        ),
        sa.ForeignKeyConstraint(
            ["firm_id", "confirmed_by"],
            ["users.firm_id", "users.id"],
            ondelete="RESTRICT",
            name=op.f("fk_column_mappings_firm_id_confirmed_by_users"),
        ),
        sa.ForeignKeyConstraint(
            ["firm_id"],
            ["firms.id"],
            ondelete="RESTRICT",
            name=op.f("fk_column_mappings_firm_id_firms"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_column_mappings")),
        sa.UniqueConstraint(
            "firm_id",
            "client_id",
            "signature",
            name=op.f("uq_column_mappings_firm_id_client_id_signature"),
        ),
        sa.UniqueConstraint("firm_id", "id", name=op.f("uq_column_mappings_firm_id_id")),
    )
    op.create_index(op.f("ix_column_mappings_firm_id"), TABLE, ["firm_id"], unique=False)

    app = _app_role()
    op.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY firm_isolation ON {TABLE} "
        "USING (firm_id = app_current_firm()) WITH CHECK (firm_id = app_current_firm())"
    )
    # Re-confirming a changed layout updates the row; mappings are never deleted.
    op.execute(f'GRANT SELECT, INSERT, UPDATE ON {TABLE} TO "{app}"')


def downgrade() -> None:
    op.drop_index(op.f("ix_column_mappings_firm_id"), table_name=TABLE)
    op.drop_table(TABLE)
