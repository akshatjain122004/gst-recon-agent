"""Per-firm reconciliation settings (CA rule B2, decision 0015): amount tolerance per head.

Default ±₹1; a partner can change it (the pilot firm uses ₹10). Firm A can never read
or change Firm B's settings, and every change is written to audit_log.
"""

import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, insert, select, text

from app.core.security import hash_password
from app.db import models as m
from tests.conftest import PASSWORD, SeededFirm, login

pytestmark = pytest.mark.db


def _add_staff(engine: Engine, firm: SeededFirm) -> str:
    email = f"staff-{uuid.uuid4().hex[:8]}@firm.test"
    with engine.begin() as conn:
        conn.execute(
            insert(m.User).values(
                firm_id=firm.firm_id,
                email=email,
                password_hash=hash_password(PASSWORD),
                full_name="Staff",
                role="staff",
            )
        )
    return email


def test_settings_require_auth(client: TestClient) -> None:
    assert client.get("/firm/settings").status_code == 401
    assert client.put("/firm/settings", json={"amount_tolerance": "10"}).status_code == 401


def test_default_tolerance_is_one_rupee_when_never_set(
    client: TestClient, clean_db: Engine, firm_a: SeededFirm
) -> None:
    with clean_db.begin() as conn:
        conn.execute(text("DELETE FROM firm_settings"))
    resp = client.get("/firm/settings", headers=login(client, firm_a.email))
    assert resp.status_code == 200
    assert resp.json() == {"amount_tolerance": "1.00"}


def test_partner_sets_ten_rupees_and_it_is_audited(
    client: TestClient, clean_db: Engine, firm_a: SeededFirm
) -> None:
    headers = login(client, firm_a.email)
    resp = client.put("/firm/settings", headers=headers, json={"amount_tolerance": "10"})
    assert resp.status_code == 200
    assert resp.json() == {"amount_tolerance": "10.00"}
    assert client.get("/firm/settings", headers=headers).json() == {"amount_tolerance": "10.00"}
    with clean_db.begin() as conn:
        row = conn.execute(
            select(m.AuditLog).where(
                m.AuditLog.firm_id == firm_a.firm_id, m.AuditLog.entity_type == "firm_settings"
            )
        ).one()
    assert row.user_id == firm_a.user_id
    assert row.action == "update"
    assert row.details == {"amount_tolerance": {"old": "1.00", "new": "10.00"}}


def test_setting_works_when_no_row_exists_yet(
    client: TestClient, clean_db: Engine, firm_a: SeededFirm
) -> None:
    with clean_db.begin() as conn:
        conn.execute(text("DELETE FROM firm_settings"))
    headers = login(client, firm_a.email)
    resp = client.put("/firm/settings", headers=headers, json={"amount_tolerance": "10"})
    assert resp.json() == {"amount_tolerance": "10.00"}


def test_staff_can_read_but_not_change(
    client: TestClient, clean_db: Engine, firm_a: SeededFirm
) -> None:
    headers = login(client, _add_staff(clean_db, firm_a))
    assert client.get("/firm/settings", headers=headers).status_code == 200
    resp = client.put("/firm/settings", headers=headers, json={"amount_tolerance": "10"})
    assert resp.status_code == 403
    assert client.get("/firm/settings", headers=headers).json() == {"amount_tolerance": "1.00"}


@pytest.mark.parametrize("value", ["-1", "100.01", "1.005", "abc", 10.5])
def test_out_of_range_or_malformed_values_are_rejected(
    client: TestClient, firm_a: SeededFirm, value: object
) -> None:
    headers = login(client, firm_a.email)
    resp = client.put("/firm/settings", headers=headers, json={"amount_tolerance": value})
    assert resp.status_code == 422


def test_firm_a_change_never_touches_firm_b(
    client: TestClient, firm_a: SeededFirm, firm_b: SeededFirm
) -> None:
    client.put(
        "/firm/settings", headers=login(client, firm_a.email), json={"amount_tolerance": "10"}
    )
    b = client.get("/firm/settings", headers=login(client, firm_b.email)).json()
    assert b == {"amount_tolerance": "1.00"}


def test_loaded_tolerances_reach_the_engine(clean_db: Engine, firm_a: SeededFirm) -> None:
    """A ₹5 gap is an amount_mismatch at ±₹1 and matched at the firm's ±₹10."""
    from app.db.firm_settings import load_tolerances
    from app.db.session import firm_session
    from app.recon.engine import reconcile
    from app.recon.status import MatchStatus
    from tests.recon.test_exact import by_id, inv

    pair = [inv("B1", taxable="1005.00"), inv("G1")]
    with firm_session(firm_a.firm_id) as db:
        assert load_tolerances(db, firm_a.firm_id).amount == Decimal("1.00")
        before = by_id(reconcile(pair, load_tolerances(db, firm_a.firm_id)))["B1"].status
    with clean_db.begin() as conn:
        conn.execute(
            text("UPDATE firm_settings SET amount_tolerance = 10 WHERE firm_id = :f"),
            {"f": firm_a.firm_id},
        )
    with firm_session(firm_a.firm_id) as db:
        tol = load_tolerances(db, firm_a.firm_id)
        after = by_id(reconcile(pair, tol))["B1"].status
    assert tol.amount == Decimal("10.00")
    assert (before, after) == (MatchStatus.AMOUNT_MISMATCH, MatchStatus.MATCHED)
