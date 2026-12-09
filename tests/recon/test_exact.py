"""Exact match pass (phase 3.3) and one-to-one assignment."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.db.enums import DocumentType
from app.recon import evaluate as ev
from app.recon.engine import Tolerances, reconcile
from app.recon.model import ReconInvoice, RowResult, Side
from app.recon.normalise import normalise
from app.recon.status import ItcEligibility, MatchMethod, MatchStatus
from testdata.answer_key import read_answer_key
from testdata.dataset import DATASETS_DIR, STANDARD

M = MatchStatus
GSTIN = "27AAPFU0939F1ZV"
DAY = date(2025, 10, 10)


def inv(
    row_id: str,
    *,
    number: str = "INV/25-26/0045",
    gstin: str | None = GSTIN,
    period: str = "202510",
    order: int = 1,
    on: date = DAY,
    doc: DocumentType = DocumentType.INVOICE,
    taxable: str = "1000.00",
    igst: str = "0.00",
    cgst: str = "90.00",
    sgst: str = "90.00",
    cess: str = "0.00",
    itc_available: bool = True,
) -> ReconInvoice:
    side = Side.BOOKS if row_id.startswith("B") else Side.GSTR2B
    amounts = [Decimal(v) for v in (taxable, igst, cgst, sgst, cess)]
    return ReconInvoice(
        id=row_id,
        side=side,
        period=period,
        order=order,
        supplier_gstin=gstin,
        number=normalise(number),
        invoice_date=on,
        document_type=doc,
        taxable_value=amounts[0],
        igst=amounts[1],
        cgst=amounts[2],
        sgst=amounts[3],
        cess=amounts[4],
        total=sum(amounts, Decimal(0)),
        itc_available=itc_available,
    )


def by_id(results: list[RowResult]) -> dict[str, RowResult]:
    assert len({r.id for r in results}) == len(results), "one result per row"
    return {r.id: r for r in results}


def assert_pair(results: list[RowResult], book: str, g: str, status: MatchStatus) -> None:
    r = by_id(results)
    assert (r[book].status, r[book].partner_id) == (status, g)
    assert (r[g].status, r[g].partner_id) == (status, book)


def assert_unpaired(results: list[RowResult], *ids: str) -> None:
    r = by_id(results)
    for i in ids:
        assert r[i].partner_id is None
        assert r[i].status is (M.MISSING_IN_2B if i.startswith("B") else M.MISSING_IN_BOOKS)


# ---- Matching ---------------------------------------------------------------------------


def test_identical_invoices_match_exactly() -> None:
    out = reconcile([inv("B1"), inv("G1")])
    assert_pair(out, "B1", "G1", M.MATCHED)
    assert by_id(out)["B1"].method is MatchMethod.EXACT


@pytest.mark.parametrize("number", ["INV-0045", "45", "0045", "inv / 2025-26 / 45"])
def test_compatible_numbers_match(number: str) -> None:
    assert_pair(reconcile([inv("B1", number=number), inv("G1")]), "B1", "G1", M.MATCHED)


def test_one_rupee_on_taxable_and_every_head_still_matches() -> None:
    book = inv("B1", taxable="1001.00", cgst="91.00", sgst="89.00")
    assert_pair(reconcile([book, inv("G1")]), "B1", "G1", M.MATCHED)


@pytest.mark.parametrize(
    "change",
    [{"taxable": "1001.01"}, {"cgst": "91.01"}, {"sgst": "88.99"}, {"cess": "1.01"}],
)
def test_beyond_one_rupee_on_any_head_is_not_matched(change: dict[str, str]) -> None:
    out = reconcile([inv("B1", **change), inv("G1")])  # type: ignore[arg-type]
    assert by_id(out)["B1"].status is not M.MATCHED


def test_tolerance_is_configurable() -> None:
    out = reconcile([inv("B1", taxable="1003.00"), inv("G1")], Tolerances(amount=Decimal("5")))
    assert_pair(out, "B1", "G1", M.MATCHED)


@pytest.mark.parametrize(
    "book",
    [
        inv("B1", gstin="29AAPFU0939F1ZJ"),  # another GSTIN
        inv("B1", gstin=None),  # no GSTIN in books
        inv("B1", number="INV/24-25/0045"),  # FY conflict
        inv("B1", number="SI/25-26/0045"),  # prefix conflict
        inv("B1", number="INV/25-26/0046"),  # another invoice
        inv("B1", doc=DocumentType.CREDIT_NOTE),  # credit note vs invoice
        inv("B1", period="202511"),  # 2B from an earlier period: never carried
    ],
)
def test_never_matched(book: ReconInvoice) -> None:
    # Some of these are flagged by later passes (gstin_mismatch, probable_match): fine,
    # as long as none is ever `matched`.
    out = by_id(reconcile([book, inv("G1")]))
    assert out["B1"].status is not M.MATCHED
    assert out["G1"].status is not M.MATCHED


@pytest.mark.parametrize("days", [1, 3, 15, -9])
def test_another_day_in_the_same_month_is_matched(days: int) -> None:
    """CA rule B1 (decision 0015): dates may differ within the same calendar month."""
    out = reconcile([inv("B1", on=DAY + timedelta(days=days)), inv("G1")])
    assert_pair(out, "B1", "G1", M.MATCHED)


@pytest.mark.parametrize(
    ("book_day", "g_day"),
    [
        (date(2025, 9, 30), date(2025, 10, 1)),  # one day apart, across a month end
        (date(2025, 10, 31), date(2025, 11, 1)),
        (date(2024, 10, 10), date(2025, 10, 10)),  # same day and month, another year
    ],
)
def test_another_month_is_never_matched(book_day: date, g_day: date) -> None:
    """CA rule B1: a different calendar month is a date_mismatch for review."""
    out = reconcile([inv("B1", on=book_day), inv("G1", on=g_day)])
    r = by_id(out)
    assert r["B1"].status is not M.MATCHED
    assert r["G1"].status is not M.MATCHED


def test_the_closer_date_wins_within_the_month() -> None:
    far = inv("B0", order=1, on=DAY - timedelta(days=8))
    out = reconcile([far, inv("B1", order=2), inv("G1")])
    assert_pair(out, "B1", "G1", M.MATCHED)


def test_igst_against_cgst_sgst_with_the_same_total_is_a_tax_head_mismatch() -> None:
    book = inv("B1", igst="180.00", cgst="0.00", sgst="0.00")
    assert_pair(reconcile([book, inv("G1")]), "B1", "G1", M.TAX_HEAD_MISMATCH)


def test_tax_split_with_a_different_total_is_not_a_tax_head_mismatch() -> None:
    book = inv("B1", igst="190.00", cgst="0.00", sgst="0.00")
    out = reconcile([book, inv("G1")])
    assert by_id(out)["B1"].status not in (M.MATCHED, M.TAX_HEAD_MISMATCH)


# ---- One-to-one assignment ---------------------------------------------------------------


def test_booked_twice_holds_the_whole_group_and_its_2b_row() -> None:
    """Interim rule B3: input order never decides which copy is claimed."""
    books = [inv("B2", order=7), inv("B1", order=3)]
    for invoices in ([*books, inv("G1")], [inv("G1"), *reversed(books)]):
        out = by_id(reconcile(invoices))
        for i in ("B1", "B2", "G1"):
            assert (out[i].status, out[i].partner_id) == (M.DUPLICATE_IN_BOOKS, None), i


def test_reported_twice_in_2b_holds_both_rows_and_the_book_row() -> None:
    out = by_id(reconcile([inv("B1"), inv("G2", order=9), inv("G1", order=2)]))
    for i in ("B1", "G1", "G2"):
        assert (out[i].status, out[i].partner_id) == (M.DUPLICATE_IN_2B, None), i


def test_closer_amount_wins_over_order() -> None:
    # Dates 4 days apart, so the two 2B rows aren't one document reported twice.
    far = inv("G1", order=1, taxable="1000.90", on=DAY - timedelta(days=4))
    near = inv("G2", order=2)
    out = reconcile([inv("B1"), far, near])
    assert_pair(out, "B1", "G2", M.MATCHED)


def test_a_match_beats_a_tax_head_mismatch() -> None:
    split = inv("G1", order=1, igst="180.00", cgst="0.00", sgst="0.00")
    same = inv("G2", order=2)
    out = reconcile([inv("B1"), split, same])
    assert_pair(out, "B1", "G2", M.MATCHED)


# ---- Every row gets a result -----------------------------------------------------------


def test_every_row_gets_exactly_one_result_and_2b_rows_carry_itc() -> None:
    invoices = [inv("B1"), inv("G1", itc_available=False), inv("B2", number="77")]
    out = by_id(reconcile(invoices))
    assert set(out) == {"B1", "G1", "B2"}
    assert out["G1"].itc is ItcEligibility.NOT_ELIGIBLE
    assert out["B1"].itc is None


# ---- Datasets ---------------------------------------------------------------------------


def test_easy_every_exact_pair_in_the_answer_key_is_matched() -> None:
    """The 3.3 'Done when' check."""
    key = read_answer_key(DATASETS_DIR / "easy" / "answer_key.csv")
    out = {r.id: r for r in reconcile_dataset("easy")}
    expected = [
        r
        for r in key
        if r["side"] == "books"
        and r["expected_status"] == M.MATCHED
        and r["expected_method"] != MatchMethod.CARRIED_FORWARD
    ]
    assert expected
    missed = [r["row_id"] for r in expected if out[r["row_id"]].partner_id != r["expected_partner"]]
    assert missed == []


@pytest.mark.parametrize("name", STANDARD)
def test_no_false_matches(name: str) -> None:
    assert ev.evaluate_dataset(name, engine=reconcile).false_matches == []


def reconcile_dataset(name: str) -> list[RowResult]:
    data = ev.load_dataset(name)
    return [r for invoices in data.clients.values() for r in reconcile(invoices)]
