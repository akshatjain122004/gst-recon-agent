"""Cross-period carry-forward and classification of leftovers (phase 3.5)."""

from collections import Counter
from datetime import timedelta

import pytest

from app.recon import evaluate as ev
from app.recon.engine import reconcile
from app.recon.model import RowResult
from app.recon.status import MatchMethod, MatchStatus
from testdata.answer_key import read_answer_key
from testdata.dataset import DATASETS_DIR, STANDARD
from tests.recon.test_exact import DAY, assert_pair, assert_unpaired, by_id, inv

M = MatchStatus
SEP_DAY = DAY - timedelta(days=30)


# ---- Carry-forward ----------------------------------------------------------------------


def test_book_invoice_found_in_a_later_2b_is_carried_forward() -> None:
    out = reconcile([inv("B1", period="202509", on=SEP_DAY), inv("G1", on=SEP_DAY)])
    assert_pair(out, "B1", "G1", M.MATCHED)
    r = by_id(out)
    assert r["B1"].method is MatchMethod.CARRIED_FORWARD
    assert (r["B1"].partner_period, r["G1"].partner_period) == ("202510", "202509")


def test_2b_from_an_earlier_period_is_not_carried_forward() -> None:
    out = reconcile([inv("B1"), inv("G1", period="202509")])
    assert by_id(out)["B1"].status is not M.MATCHED


def test_carry_forward_needs_amounts_within_tolerance() -> None:
    out = reconcile([inv("B1", period="202509", taxable="1500.00"), inv("G1")])
    assert by_id(out)["B1"].status is not M.MATCHED


def test_same_period_match_beats_carry_forward() -> None:
    # Dates 4 days apart: two different book rows, both within 3 days of G1.
    early = inv("B0", period="202509", on=DAY - timedelta(days=3))
    out = reconcile([early, inv("B1", order=2, on=DAY + timedelta(days=1)), inv("G1")])
    assert_pair(out, "B1", "G1", M.MATCHED)
    assert by_id(out)["B1"].method is MatchMethod.EXACT


# ---- Mismatch pairs ---------------------------------------------------------------------


def test_amount_outside_tolerance_is_an_amount_mismatch() -> None:
    out = reconcile([inv("B1", taxable="1500.00", cgst="135.00", sgst="135.00"), inv("G1")])
    assert_pair(out, "B1", "G1", M.AMOUNT_MISMATCH)


@pytest.mark.parametrize(
    "change",
    [{"gstin": "27AAACR5055K1Z7"}, {"number": "INV/25-26/0046"}, {"number": "A45"}],
)
def test_amount_mismatch_needs_same_supplier_and_compatible_number(change: dict) -> None:
    out = reconcile([inv("B1", taxable="1500.00", **change), inv("G1")])
    assert_unpaired(out, "B1", "G1")


def test_date_beyond_tolerance_is_a_date_mismatch() -> None:
    out = reconcile([inv("B1", on=DAY + timedelta(days=10)), inv("G1")])
    assert_pair(out, "B1", "G1", M.DATE_MISMATCH)


# ---- Duplicates -------------------------------------------------------------------------


def test_second_voucher_is_a_duplicate_in_books() -> None:
    out = by_id(reconcile([inv("B1", order=1), inv("B2", order=2), inv("G1")]))
    assert (out["B2"].status, out["B2"].partner_id) == (M.DUPLICATE_IN_BOOKS, None)
    assert out["B1"].status is M.MATCHED


def test_booked_twice_and_not_filed() -> None:
    out = by_id(reconcile([inv("B1", order=1), inv("B2", order=2, number="45")]))
    assert out["B1"].status is M.MISSING_IN_2B
    assert out["B2"].status is M.DUPLICATE_IN_BOOKS


def test_booked_again_in_a_later_month_is_a_duplicate() -> None:
    out = by_id(
        reconcile(
            [inv("B1", period="202509", on=SEP_DAY), inv("B2", on=SEP_DAY), inv("G1", on=SEP_DAY)]
        )
    )
    assert out["B1"].status is M.MATCHED  # carried forward
    assert out["B2"].status is M.DUPLICATE_IN_BOOKS


def test_second_2b_row_is_a_duplicate_in_2b() -> None:
    out = by_id(reconcile([inv("B1"), inv("G1", order=1), inv("G2", order=2)]))
    assert (out["G2"].status, out["G2"].partner_id) == (M.DUPLICATE_IN_2B, None)


def test_same_number_and_amount_a_year_apart_is_not_a_duplicate() -> None:
    # Rent: numbering restarts each FY and the amount never changes.
    later = inv("B2", order=2, number="45", on=DAY + timedelta(days=365))
    out = by_id(reconcile([inv("B1", order=1, number="45"), later]))
    assert out["B2"].status is M.MISSING_IN_2B


def test_same_number_with_another_amount_is_not_a_duplicate() -> None:
    out = by_id(reconcile([inv("B1", order=1), inv("B2", order=2, taxable="5000.00")]))
    assert out["B2"].status is M.MISSING_IN_2B


def test_leftovers_are_missing() -> None:
    assert_unpaired(reconcile([inv("B1"), inv("G1", number="999")]), "B1", "G1")


# ---- Datasets ---------------------------------------------------------------------------


def _results(name: str) -> dict[str, RowResult]:
    data = ev.load_dataset(name)
    return {r.id: r for c in data.clients.values() for r in reconcile(c)}


@pytest.mark.parametrize("name", STANDARD)
def test_every_row_gets_exactly_one_status(name: str) -> None:
    """3.5 'Done when', part 1."""
    s = ev.evaluate_dataset(name, engine=reconcile)
    assert s.problems == []
    data = ev.load_dataset(name)
    counts = Counter(r.id for c in data.clients.values() for r in reconcile(c))
    assert set(counts.values()) == {1}


@pytest.mark.parametrize("name", STANDARD)
def test_late_filed_invoices_are_matched_in_the_second_period(name: str) -> None:
    """3.5 'Done when', part 2."""
    key = read_answer_key(DATASETS_DIR / name / "answer_key.csv")
    out = _results(name)
    late = [r for r in key if r["expected_method"] == MatchMethod.CARRIED_FORWARD]
    for r in late:
        got = out[r["row_id"]]
        assert (got.status, got.partner_id) == (M.MATCHED, r["expected_partner"]), r["row_id"]
        assert got.method is MatchMethod.CARRIED_FORWARD


@pytest.mark.parametrize("name", STANDARD)
def test_every_expected_status_is_found(name: str) -> None:
    key = read_answer_key(DATASETS_DIR / name / "answer_key.csv")
    out = _results(name)
    wrong = Counter(
        (r["expected_status"], out[r["row_id"]].status.value)
        for r in key
        if r["expected_status"]
        and (out[r["row_id"]].status, out[r["row_id"]].partner_id or "")
        != (r["expected_status"], r["expected_partner"])
    )
    assert wrong == Counter()


def test_nasty_accuracy_floor() -> None:
    assert ev.evaluate_dataset("nasty", engine=reconcile).accuracy >= ev.ACCURACY_FLOOR


def test_accuracy_floor_is_enforced_in_ci() -> None:
    assert ev.ENFORCE_ACCURACY is True
