"""Saved column mappings: round trip, re-confirmation, audit trail, and firm isolation,
run as the non-owner app role (RLS applies)."""

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.db import models as m
from app.db.column_mappings import load_mapping, save_mapping
from app.db.session import set_firm
from app.importers.column_mapping import ConfirmedMapping
from app.importers.purchase_fields import BookField
from tests.conftest import SeededFirm

pytestmark = pytest.mark.db

SIGNATURE = "b" * 64
MAPPING = ConfirmedMapping(
    signature=SIGNATURE,
    columns={BookField.INVOICE_NUMBER: "billno", BookField.SUPPLIER_GSTIN: "gstno"},
    ignored=("remarks",),
    date_order="dmy",
)


def _session(engine: Engine, firm: SeededFirm) -> Session:
    session = Session(engine)
    session.begin()
    set_firm(session, firm.firm_id)
    return session


def test_save_and_load_round_trip_with_audit_entry(app_engine: Engine, firm_a: SeededFirm) -> None:
    with _session(app_engine, firm_a) as s:
        mapping_id = save_mapping(
            s,
            firm_a.firm_id,
            firm_a.client_id,
            MAPPING,
            ["Bill No", "GST No", "Remarks"],
            firm_a.user_id,
        )
        s.commit()
    with _session(app_engine, firm_a) as s:
        assert load_mapping(s, firm_a.firm_id, firm_a.client_id, SIGNATURE) == MAPPING
        assert load_mapping(s, firm_a.firm_id, firm_a.client_id, "c" * 64) is None
        entry = s.scalars(select(m.AuditLog).where(m.AuditLog.entity_id == str(mapping_id))).one()
        assert (entry.action, entry.user_id) == ("confirm_mapping", firm_a.user_id)


def test_reconfirming_the_same_layout_replaces_it(app_engine: Engine, firm_a: SeededFirm) -> None:
    changed = MAPPING.model_copy(update={"date_order": "mdy"})
    with _session(app_engine, firm_a) as s:
        first = save_mapping(s, firm_a.firm_id, firm_a.client_id, MAPPING, [], firm_a.user_id)
        second = save_mapping(s, firm_a.firm_id, firm_a.client_id, changed, [], firm_a.user_id)
        assert first == second
        assert load_mapping(s, firm_a.firm_id, firm_a.client_id, SIGNATURE) == changed
        s.rollback()


def test_firm_b_cannot_read_or_overwrite_firm_a_mapping(
    app_engine: Engine, firm_a: SeededFirm, firm_b: SeededFirm
) -> None:
    with _session(app_engine, firm_a) as s:
        save_mapping(s, firm_a.firm_id, firm_a.client_id, MAPPING, [], firm_a.user_id)
        s.commit()
    with _session(app_engine, firm_b) as s:
        # Even asking with Firm A's ids, RLS shows nothing.
        assert load_mapping(s, firm_a.firm_id, firm_a.client_id, SIGNATURE) is None
        count = s.execute(
            text("SELECT count(*) FROM column_mappings WHERE firm_id = :a"), {"a": firm_a.firm_id}
        ).scalar_one()
        assert count == 0
    with _session(app_engine, firm_b) as s, pytest.raises(DBAPIError, match="row-level security"):
        save_mapping(s, firm_a.firm_id, firm_a.client_id, MAPPING, [], firm_b.user_id)
