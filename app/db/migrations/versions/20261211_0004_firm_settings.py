"""firm_settings: per-firm reconciliation tolerance (CA rule B2, decision 0015) + RLS

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-11 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "firm_settings"


def _app_role() -> str:
    role = op.get_context().config.attributes.get("app_role") or get_settings().db_app_role
    if not role.replace("_", "").isalnum():
        raise ValueError(f"unsafe app role name: {role!r}")
    return role


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("firm_id", sa.UUID(), nullable=False),
        sa.Column(
            "amount_tolerance",
            sa.Numeric(precision=14, scale=2),
            server_default=sa.text("1.00"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "amount_tolerance >= 0 AND amount_tolerance <= 100",
            name=op.f("ck_firm_settings_amount_tolerance_range"),
        ),
        sa.ForeignKeyConstraint(
            ["firm_id", "updated_by"],
            ["users.firm_id", "users.id"],
            ondelete="RESTRICT",
            name=op.f("fk_firm_settings_firm_id_updated_by_users"),
        ),
        sa.ForeignKeyConstraint(
            ["firm_id"],
            ["firms.id"],
            ondelete="RESTRICT",
            name=op.f("fk_firm_settings_firm_id_firms"),
        ),
        sa.PrimaryKeyConstraint("firm_id", name=op.f("pk_firm_settings")),
    )

    app = _app_role()
    op.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY firm_isolation ON {TABLE} "
        "USING (firm_id = app_current_firm()) WITH CHECK (firm_id = app_current_firm())"
    )
    # Settings are changed in place (every change is in audit_log), never deleted.
    op.execute(f'GRANT SELECT, INSERT, UPDATE ON {TABLE} TO "{app}"')


def downgrade() -> None:
    op.drop_table(TABLE)
