"""Schema guarantees: money is NUMERIC(14,2), every client-data table is under RLS,
the app role can't bypass RLS, and the migration matches the models."""

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Engine, Float, Numeric, text

from app.db.base import Base
from app.db.models import RLS_TABLES
from tests.conftest import TEST_ENV, alembic_config

MONEY_COLUMNS = {"taxable_value", "igst", "cgst", "sgst", "cess", "total"}


def test_no_float_columns_in_models() -> None:
    for table in Base.metadata.tables.values():
        for col in table.columns:
            assert not isinstance(col.type, Float), f"{table.name}.{col.name} is a float"


def test_money_columns_are_numeric_14_2_in_models() -> None:
    found = 0
    for table in Base.metadata.tables.values():
        for col in table.columns:
            if col.name in MONEY_COLUMNS:
                found += 1
                assert isinstance(col.type, Numeric), f"{table.name}.{col.name}"
                assert (col.type.precision, col.type.scale) == (14, 2), f"{table.name}.{col.name}"
                assert col.type.asdecimal
    assert found == 12  # 6 money columns x (purchase_invoices, gstr2b_invoices)


@pytest.mark.db
def test_no_float_or_unscaled_numeric_in_database(owner_engine: Engine) -> None:
    with owner_engine.connect() as conn:
        bad = conn.execute(
            text(
                """
                SELECT table_name, column_name, data_type, numeric_precision, numeric_scale
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND (data_type IN ('real', 'double precision', 'money')
                       OR (column_name = ANY(:money)
                           AND (data_type <> 'numeric' OR numeric_precision <> 14
                                OR numeric_scale <> 2)))
                """
            ),
            {"money": list(MONEY_COLUMNS)},
        ).all()
    assert bad == []


@pytest.mark.db
def test_every_firm_table_has_forced_rls_and_a_policy(owner_engine: Engine) -> None:
    """Catches a future table that has firm_id but someone forgot RLS for."""
    with owner_engine.connect() as conn:
        firm_tables = set(
            conn.execute(
                text(
                    "SELECT table_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND column_name = 'firm_id'"
                )
            ).scalars()
        ) | {"firms"}
        rows = conn.execute(
            text(
                """
                SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity,
                       (SELECT count(*) FROM pg_policies p
                        WHERE p.schemaname = 'public' AND p.tablename = c.relname) AS policies
                FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relname = ANY(:t)
                """
            ),
            {"t": list(firm_tables)},
        ).all()
    assert firm_tables == set(RLS_TABLES)
    for name, enabled, forced, policies in rows:
        assert enabled and forced and policies >= 1, name


@pytest.mark.db
def test_app_role_cannot_bypass_rls(app_engine: Engine) -> None:
    with app_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT rolsuper, rolbypassrls, "
                "EXISTS (SELECT 1 FROM pg_class WHERE relowner = r.oid AND relname = 'clients') "
                "FROM pg_roles r WHERE rolname = current_user"
            )
        ).one()
    assert tuple(row) == (False, False, False)


@pytest.mark.db
def test_migration_matches_models(owner_engine: Engine) -> None:
    with owner_engine.connect() as conn:
        ctx = MigrationContext.configure(
            conn, opts={"compare_type": True, "compare_server_default": True}
        )
        assert compare_metadata(ctx, Base.metadata) == []


@pytest.mark.db
def test_downgrade_and_upgrade_round_trip(owner_engine: Engine) -> None:
    with owner_engine.begin() as conn:
        command.downgrade(alembic_config(conn), "base")
        tables = conn.execute(
            text("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")
        ).scalar_one()
        assert tables == 1  # only alembic_version
        command.upgrade(alembic_config(conn), "head")
    assert TEST_ENV.db_app_role
