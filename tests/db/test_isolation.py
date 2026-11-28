"""Firm isolation at the database layer, tested as the non-owner app role (RLS applies).

The app-level filters are the first layer; these tests prove the second layer holds even
when a query forgets `WHERE firm_id = ...`.
"""

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from app.db.models import RLS_TABLES
from tests.conftest import SeededFirm

pytestmark = pytest.mark.db


def _key(table: str) -> str:
    return "id" if table == "firms" else "firm_id"


def _set_firm(conn, firm: SeededFirm) -> None:
    conn.execute(text("SELECT set_config('app.firm_id', :f, true)"), {"f": str(firm.firm_id)})


@pytest.mark.parametrize("table", RLS_TABLES)
def test_firm_a_sees_zero_firm_b_rows(
    app_engine: Engine, firm_a: SeededFirm, firm_b: SeededFirm, table: str
) -> None:
    with app_engine.begin() as conn:
        _set_firm(conn, firm_a)
        # Deliberately no firm filter in the query: RLS alone must hide Firm B.
        firms_seen = conn.execute(text(f"SELECT DISTINCT {_key(table)} FROM {table}")).scalars()
        assert set(firms_seen) == {firm_a.firm_id}
        b_rows = conn.execute(
            text(f"SELECT count(*) FROM {table} WHERE {_key(table)} = :b"), {"b": firm_b.firm_id}
        ).scalar_one()
        assert b_rows == 0


@pytest.mark.parametrize("table", RLS_TABLES)
def test_no_firm_set_sees_nothing(app_engine: Engine, firm_a: SeededFirm, table: str) -> None:
    with app_engine.begin() as conn:
        assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0


def test_firm_setting_does_not_leak_to_next_transaction(
    app_engine: Engine, firm_a: SeededFirm
) -> None:
    with app_engine.connect() as conn:
        with conn.begin():
            _set_firm(conn, firm_a)
            assert conn.execute(text("SELECT count(*) FROM clients")).scalar_one() == 1
        # Same pooled connection, new transaction: SET LOCAL is gone.
        with conn.begin():
            assert conn.execute(text("SELECT count(*) FROM clients")).scalar_one() == 0


def test_cannot_insert_row_for_another_firm(
    app_engine: Engine, firm_a: SeededFirm, firm_b: SeededFirm
) -> None:
    with pytest.raises(ProgrammingError, match="row-level security"), app_engine.begin() as conn:
        _set_firm(conn, firm_a)
        conn.execute(
            text(
                "INSERT INTO clients (firm_id, name, gstin, state_code) "
                "VALUES (:b, 'Sneaky', '09ZZZZZ9999Z1Z9', '09')"
            ),
            {"b": firm_b.firm_id},
        )


def test_cannot_update_or_move_another_firms_rows(
    app_engine: Engine, firm_a: SeededFirm, firm_b: SeededFirm
) -> None:
    with app_engine.begin() as conn:
        _set_firm(conn, firm_a)
        updated = conn.execute(
            text("UPDATE clients SET name = 'pwned' WHERE id = :id"), {"id": firm_b.client_id}
        ).rowcount
        assert updated == 0
    # Moving one's own row into another firm is blocked by WITH CHECK.
    with pytest.raises(ProgrammingError, match="row-level security"), app_engine.begin() as conn:
        _set_firm(conn, firm_a)
        conn.execute(
            text("UPDATE clients SET firm_id = :b WHERE id = :id"),
            {"b": firm_b.firm_id, "id": firm_a.client_id},
        )


def test_cannot_reference_another_firms_client(
    app_engine: Engine, firm_a: SeededFirm, firm_b: SeededFirm
) -> None:
    """Composite FKs: a Firm A batch can't point at Firm B's client."""
    with pytest.raises(DBAPIError), app_engine.begin() as conn:
        _set_firm(conn, firm_a)
        conn.execute(
            text(
                "INSERT INTO import_batches (firm_id, client_id, period, file_type) "
                "VALUES (:a, :bc, '202610', 'books')"
            ),
            {"a": firm_a.firm_id, "bc": firm_b.client_id},
        )


@pytest.mark.parametrize("statement", ["UPDATE audit_log SET note = 'x'", "DELETE FROM audit_log"])
def test_audit_log_is_append_only_for_app_role(
    app_engine: Engine, firm_a: SeededFirm, statement: str
) -> None:
    with pytest.raises(ProgrammingError, match="permission denied"), app_engine.begin() as conn:
        _set_firm(conn, firm_a)
        conn.execute(text(statement))


def test_login_lookup_function_exposes_only_one_user(
    app_engine: Engine, firm_a: SeededFirm, firm_b: SeededFirm
) -> None:
    with app_engine.begin() as conn:
        rows = conn.execute(
            text("SELECT * FROM auth_user_by_email(:e)"), {"e": firm_a.email.upper()}
        ).all()
        assert len(rows) == 1
        assert rows[0].firm_id == firm_a.firm_id
        assert conn.execute(text("SELECT * FROM auth_user_by_email('%')")).all() == []
