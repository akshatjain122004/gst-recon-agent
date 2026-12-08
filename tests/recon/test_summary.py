"""ITC summary per client and period (phase 3.7)."""

from collections import Counter
from datetime import timedelta
from decimal import Decimal

import pytest

from app.db.enums import DocumentType
from app.importers.gstr2b_fields import ITC_REASONS
from app.recon import evaluate as ev
from app.recon.engine import reconcile
from app.recon.model import ReconInvoice
from app.recon.status import ItcEligibility, MatchStatus
from app.recon.summary import Bucket, ItcSummary, summarise
from testdata.answer_key import read_answer_key
from testdata.dataset import DATASETS_DIR, STANDARD
from tests.recon.test_exact import DAY, inv

M = MatchStatus
D = Decimal


def with_flags(i: ReconInvoice, **kw: object) -> ReconInvoice:
    from dataclasses import replace

    return replace(i, **kw)  # type: ignore[arg-type]


def run(invoices: list[ReconInvoice], period: str = "202510") -> ItcSummary:
    return summarise(invoices, reconcile(invoices), period)


# ---- Buckets ----------------------------------------------------------------------------


def test_matched_eligible_is_safe_with_the_2b_amounts() -> None:
    s = run([inv("B1", cgst="90.50", sgst="89.50"), inv("G1")])
    assert s.safe.count == 1
    assert (s.safe.cgst, s.safe.sgst, s.safe.tax) == (D("90.00"), D("90.00"), D("180.00"))
    assert (s.safe.rows, s.safe.valued) == (("B1", "G1"), ("G1",))


def test_itc_not_available_is_matched_but_never_safe() -> None:
    g = with_flags(inv("G1"), itc_available=False, itc_reason="P")
    s = run([inv("B1"), g])
    assert s.safe.count == 0
    assert s.not_eligible.count == 1 and s.not_eligible.tax == D("180.00")
    [item] = s.not_eligible_items
    assert (item.book_id, item.gstr2b_id, item.rsn) == ("B1", "G1", "P")
    assert item.reason == ITC_REASONS["P"]["en"]
    assert item.reason_hi == ITC_REASONS["P"]["hi"]


def test_unknown_reason_code_gets_a_plain_fallback() -> None:
    g = with_flags(inv("G1"), itc_available=False, itc_reason="Something new")
    [item] = run([inv("B1"), g]).not_eligible_items
    assert "Something new" in item.reason and "Something new" in item.reason_hi


def test_reverse_charge_is_its_own_total() -> None:
    s = run([inv("B1"), with_flags(inv("G1"), reverse_charge=True)])
    assert (s.safe.count, s.reverse_charge.count) == (0, 1)


def test_matched_credit_note_reduces_itc() -> None:
    cn = DocumentType.CREDIT_NOTE
    s = run([inv("B1", doc=cn), inv("G1", doc=cn)])
    assert (s.safe.count, s.credit_notes.count) == (0, 1)
    assert s.credit_notes.tax == D("180.00")  # shown as a reduction, stored positive


def test_missing_in_2b_is_itc_at_risk_with_book_amounts() -> None:
    s = run([inv("B1", cgst="91.00", sgst="91.00")])
    assert s.at_risk.count == 1 and s.at_risk.tax == D("182.00")


def test_book_credit_note_missing_in_2b_is_not_itc_at_risk() -> None:
    s = run([inv("B1", doc=DocumentType.CREDIT_NOTE)])
    assert s.at_risk.count == 0
    assert s.review[M.MISSING_IN_2B].count == 1


def test_everything_else_is_to_review_once_per_pair() -> None:
    s = run(
        [
            inv("B1", number="A45"),
            inv("G1", number="B45"),  # probable
            inv("B2", number="77", taxable="5000.00"),
            inv("G2", number="77"),  # amount mismatch
            inv("G3", number="88"),  # missing in books
        ]
    )
    assert s.review[M.PROBABLE_MATCH].count == 1
    assert s.review[M.PROBABLE_MATCH].rows == ("B1", "G1")
    assert s.review[M.AMOUNT_MISMATCH].count == 1
    assert s.review[M.MISSING_IN_BOOKS].count == 1
    assert s.safe.count == s.at_risk.count == 0


def test_carried_forward_counts_in_the_2b_month() -> None:
    book = inv("B1", period="202509", on=DAY - timedelta(days=30))
    g = inv("G1", on=DAY - timedelta(days=30))
    assert run([book, g], "202510").safe.count == 1
    sep = run([book, g], "202509")
    assert sep.safe.count == sep.at_risk.count == 0


def test_amounts_are_decimal() -> None:
    s = run([inv("B1"), inv("G1")])
    for v in (s.safe.taxable, s.safe.igst, s.safe.tax, s.at_risk.tax):
        assert type(v) is Decimal


# ---- Datasets ---------------------------------------------------------------------------


def _summaries(name: str) -> list[tuple[dict[str, ReconInvoice], ItcSummary]]:
    data = ev.load_dataset(name)
    out = []
    for invoices in data.clients.values():
        results = reconcile(invoices)
        by_id = {i.id: i for i in invoices}
        for period in sorted({i.period for i in invoices}):
            out.append((by_id, summarise(invoices, results, period)))
    return out


def _buckets(s: ItcSummary) -> list[Bucket]:
    return [s.safe, s.not_eligible, s.reverse_charge, s.credit_notes, s.at_risk,
            *s.review.values()]  # fmt: skip


@pytest.mark.parametrize("name", STANDARD)
def test_totals_equal_the_sum_of_the_invoice_rows(name: str) -> None:
    """3.7 'Done when', part 1: each bucket re-added from its rows, exactly."""
    for by_id, s in _summaries(name):
        for b in _buckets(s):
            # A pair is one document, valued on its 2B side; a lone row on its own.
            assert set(b.valued) <= set(b.rows)
            assert b.count == len(b.valued)
            docs = [by_id[i] for i in b.valued]
            for field in ("taxable_value", "igst", "cgst", "sgst", "cess"):
                total = sum((getattr(d, field) for d in docs), D(0))
                assert getattr(b, "taxable" if field == "taxable_value" else field) == total
            assert b.tax == b.igst + b.cgst + b.sgst + b.cess


@pytest.mark.parametrize("name", STANDARD)
def test_every_row_is_in_exactly_one_bucket_of_one_period(name: str) -> None:
    data = ev.load_dataset(name)
    seen = Counter(i for _, s in _summaries(name) for b in _buckets(s) for i in b.rows)
    every = {i.id for c in data.clients.values() for i in c}
    assert set(seen) == every
    assert set(seen.values()) == {1}


@pytest.mark.parametrize("name", STANDARD)
def test_itc_not_available_never_counts_as_safe(name: str) -> None:
    """3.7 'Done when', part 2."""
    key = {r["row_id"]: r for r in read_answer_key(DATASETS_DIR / name / "answer_key.csv")}
    blocked = {i for i, r in key.items() if r["expected_itc"] == ItcEligibility.NOT_ELIGIBLE}
    assert blocked
    summaries = [s for _, s in _summaries(name)]
    assert not blocked & {i for s in summaries for i in s.safe.rows}
    listed = {item.gstr2b_id for s in summaries for item in s.not_eligible_items}
    matched_blocked = {i for i in blocked if key[i]["expected_status"] == M.MATCHED}
    assert matched_blocked and matched_blocked <= listed


def test_not_eligible_advice_does_not_always_say_amend() -> None:
    """Interim answer C5: a correctly charged local tax (an out-of-state hotel stay) stays
    blocked, so "ask the supplier to amend" is only for a wrongly reported invoice; and an
    expired claim (16(4)) can't be revived by an amendment."""
    pos, late = ITC_REASONS["P"], ITC_REASONS["C"]
    assert "hotel" in pos["en"] and "wrong" in pos["en"]
    assert "होटल" in pos["hi"]
    assert "amendment" in late["en"] and "can't" in late["en"]
