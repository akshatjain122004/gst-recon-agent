"""Cross-period carry-forward and classification of leftovers (phase 3.5)."""

from collections import Counter
from datetime import date, timedelta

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


def test_booked_after_its_2b_month_is_paired_for_review() -> None:
    """Interim rule B8: pair it, but check it wasn't claimed already: never auto-matched."""
    out = reconcile([inv("B1", period="202511"), inv("G1")])
    assert_pair(out, "B1", "G1", M.PROBABLE_MATCH)
    r = by_id(out)
    assert r["B1"].method is MatchMethod.CARRIED_FORWARD
    assert (r["B1"].partner_period, r["G1"].partner_period) == ("202510", "202511")


def test_filed_late_with_another_amount_is_kept_apart() -> None:
    """CA rule B9 (decision 0015): filed late AND the amount differs -> two separate
    unmatched rows, not a cross-period pair."""
    out = reconcile([inv("B1", period="202509", taxable="1500.00"), inv("G1")])
    assert_unpaired(out, "B1", "G1")
    r = by_id(out)
    assert (r["B1"].status, r["G1"].status) == (M.MISSING_IN_2B, M.MISSING_IN_BOOKS)


def test_filed_late_with_another_day_in_the_same_month_is_matched() -> None:
    """CA rule B1 across periods: a different day in the same month still matches."""
    out = reconcile(
        [inv("B1", period="202509", on=SEP_DAY), inv("G1", on=SEP_DAY + timedelta(days=2))]
    )
    assert_pair(out, "B1", "G1", M.MATCHED)
    assert by_id(out)["B1"].method is MatchMethod.CARRIED_FORWARD


def test_filed_late_with_a_date_in_another_month_is_a_date_mismatch_across_periods() -> None:
    out = reconcile(
        [inv("B1", period="202509", on=date(2025, 9, 30)), inv("G1", on=date(2025, 10, 1))]
    )
    assert_pair(out, "B1", "G1", M.DATE_MISMATCH)
    assert by_id(out)["B1"].method is MatchMethod.CARRIED_FORWARD


def test_same_period_match_beats_carry_forward() -> None:
    # Dates 4 days apart: two different book rows; only B1 has G1's exact date.
    early = inv("B0", period="202509", on=DAY - timedelta(days=4))
    out = reconcile([early, inv("B1", order=2), inv("G1")])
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


def test_date_in_another_month_is_a_date_mismatch() -> None:
    out = reconcile([inv("B1", on=date(2025, 9, 28)), inv("G1")])
    assert_pair(out, "B1", "G1", M.DATE_MISMATCH)


# ---- Duplicates -------------------------------------------------------------------------


def test_second_voucher_holds_the_whole_duplicate_group() -> None:
    out = by_id(reconcile([inv("B1", order=1), inv("B2", order=2), inv("G1")]))
    for i in ("B1", "B2", "G1"):
        assert (out[i].status, out[i].partner_id) == (M.DUPLICATE_IN_BOOKS, None), i
    assert "B2" in out["B1"].reason and "B1" in out["G1"].reason


def test_booked_twice_and_not_filed() -> None:
    out = by_id(reconcile([inv("B1", order=1), inv("B2", order=2, number="45")]))
    assert out["B1"].status is M.DUPLICATE_IN_BOOKS
    assert out["B2"].status is M.DUPLICATE_IN_BOOKS


def test_booked_again_in_a_later_month_holds_both_and_the_late_2b_row() -> None:
    out = by_id(
        reconcile(
            [inv("B1", period="202509", on=SEP_DAY), inv("B2", on=SEP_DAY), inv("G1", on=SEP_DAY)]
        )
    )
    for i in ("B1", "B2", "G1"):
        assert out[i].status is M.DUPLICATE_IN_BOOKS, i


def test_second_2b_row_holds_the_whole_duplicate_group() -> None:
    out = by_id(reconcile([inv("B1"), inv("G1", order=1), inv("G2", order=2)]))
    for i in ("B1", "G1", "G2"):
        assert (out[i].status, out[i].partner_id) == (M.DUPLICATE_IN_2B, None), i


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
def test_late_filed_invoices_are_paired_across_periods(name: str) -> None:
    """3.5 'Done when', part 2 (rules B7-B9: late filing, late booking)."""
    key = read_answer_key(DATASETS_DIR / name / "answer_key.csv")
    out = _results(name)
    late = [r for r in key if r["expected_method"] == MatchMethod.CARRIED_FORWARD]
    if name != "easy":  # easy's only late case is filed-late-with-another-amount (B9)
        assert late
    assert {r["expected_status"] for r in late} <= {M.MATCHED, M.DATE_MISMATCH, M.PROBABLE_MATCH}
    for r in late:
        got = out[r["row_id"]]
        want = (r["expected_status"], r["expected_partner"])
        assert (got.status, got.partner_id) == want, r["row_id"]
        assert got.method is MatchMethod.CARRIED_FORWARD


@pytest.mark.parametrize("name", ["easy", "nasty"])
def test_filed_late_with_another_amount_stays_apart_in_datasets(name: str) -> None:
    """CA rule B9 (decision 0015) on the standard datasets: no partner on either side."""
    key = read_answer_key(DATASETS_DIR / name / "answer_key.csv")
    out = _results(name)
    rows = [r for r in key if r["error_type"] == "late_filing_amount_diff"]
    assert rows
    for r in rows:
        got = out[r["row_id"]]
        assert got.partner_id is None, r["row_id"]
        assert got.status in (M.MISSING_IN_2B, M.MISSING_IN_BOOKS), r["row_id"]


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


@pytest.mark.parametrize("name", STANDARD)
def test_no_matched_pair_spans_two_calendar_months(name: str) -> None:
    """CA rule B1 (decision 0015) on every dataset: `matched` never crosses a month."""
    data = ev.load_dataset(name)
    rows = {i.id: i for c in data.clients.values() for i in c}
    matched = [r for r in _results(name).values() if r.status is M.MATCHED and r.partner_id]
    assert matched
    for r in matched:
        a, b = rows[r.id].invoice_date, rows[r.partner_id].invoice_date
        assert (a.year, a.month) == (b.year, b.month), (r.id, r.partner_id)


@pytest.mark.parametrize("name", ["realistic", "nasty"])
def test_date_shift_across_month_is_a_date_mismatch_in_datasets(name: str) -> None:
    key = read_answer_key(DATASETS_DIR / name / "answer_key.csv")
    out = _results(name)
    rows = [r for r in key if r["error_type"] == "date_shift_across_month"]
    assert rows
    for r in rows:
        assert out[r["row_id"]].status is M.DATE_MISMATCH, r["row_id"]
