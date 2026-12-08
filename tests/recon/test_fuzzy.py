"""Fuzzy pass, probable matches and the GSTIN check (phase 3.4)."""

from collections import Counter
from datetime import timedelta

import pytest

from app.recon import evaluate as ev
from app.recon.engine import reconcile
from app.recon.fuzzy import letters_score
from app.recon.model import RowResult
from app.recon.normalise import normalise
from app.recon.status import MatchMethod, MatchStatus
from testdata.answer_key import read_answer_key
from testdata.dataset import DATASETS_DIR, STANDARD
from testdata.errors import TrapType
from tests.recon.test_exact import DAY, assert_pair, assert_unpaired, by_id, inv

M = MatchStatus
BRANCH = "29AAPFU0939F1ZJ"  # same PAN as test_exact.GSTIN, another state
OTHER_PAN = "27AAACR5055K1Z7"


# ---- Scoring the non-digit parts --------------------------------------------------------


def test_letters_score_compares_only_the_letters() -> None:
    assert letters_score(normalise("INV/25-26/45"), normalise("45")) == pytest.approx(0)
    assert letters_score(normalise("INVC-45"), normalise("INV-45")) == pytest.approx(85.71, 0.01)
    assert letters_score(normalise("45"), normalise("0045")) == 100


# ---- Probable matches -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("book", "g"),
    [
        ("A90123", "B90123"),  # series collision
        ("INV/25-26/90123", "INV/24-25/90123"),  # FY collision
        ("45", "45A"),  # suffix on one side only
        ("INVC-45", "INV-45"),  # score 85.7
        ("GST-0045", "SI-0045"),  # different prefix, score below 75: still a conflict
        ("TAXINVOICE-45A", "TAXINVOICE-45"),  # score 95, but a suffix is never fuzzy
    ],
)
def test_conflicting_numbers_with_equal_amounts_are_probable_matches(book: str, g: str) -> None:
    out = reconcile([inv("B1", number=book), inv("G1", number=g)])
    assert_pair(out, "B1", "G1", M.PROBABLE_MATCH)
    assert by_id(out)["B1"].method is MatchMethod.FUZZY


def test_near_identical_letters_are_never_auto_matched() -> None:
    """Interim rule B6: a prefix can be a branch or series, so one letter off is review."""
    out = reconcile([inv("B1", number="TAXINVOICEMH-45"), inv("G1", number="TAXINVOICEMN-45")])
    assert_pair(out, "B1", "G1", M.PROBABLE_MATCH)
    assert by_id(out)["B1"].method is MatchMethod.FUZZY


def test_an_fy_conflict_is_never_matched_however_similar() -> None:
    out = reconcile(
        [inv("B1", number="TAXINVOICE/25-26/45"), inv("G1", number="TAXINVOICE/24-25/45")]
    )
    assert_pair(out, "B1", "G1", M.PROBABLE_MATCH)


@pytest.mark.parametrize(
    ("book", "g"),
    [
        ("INV-0123", "INV-0124"),  # consecutive invoices: near-twin trap
        ("INV/25-26/0123", "INV/25-26/0124"),
        ("TAXINVOICEMH-45", "TAXINVOICEMH-46"),
        ("12A45", "12B45"),  # inner letters differ, score 0
    ],
)
def test_different_digits_or_unrelated_letters_are_never_paired(book: str, g: str) -> None:
    out = reconcile([inv("B1", number=book), inv("G1", number=g)])
    assert_unpaired(out, "B1", "G1")


@pytest.mark.parametrize(
    "change",
    [
        {"taxable": "1500.00"},
        {"cgst": "95.00"},
        {"on": DAY + timedelta(days=10)},
        {"gstin": OTHER_PAN},
        {"period": "202509"},
    ],
)
def test_probable_match_needs_same_supplier_amounts_date_and_period(change: dict) -> None:
    out = reconcile([inv("B1", number="A45", **change), inv("G1", number="B45")])
    assert_unpaired(out, "B1", "G1")


def test_exact_beats_probable() -> None:
    out = reconcile(
        [
            inv("B1", number="A45"),
            inv("G1", number="B45", order=1),
            inv("G2", number="A45", order=2),
        ]
    )
    assert_pair(out, "B1", "G2", M.MATCHED)
    assert by_id(out)["G1"].partner_id is None


# ---- GSTIN check ------------------------------------------------------------------------


def test_same_invoice_under_another_gstin_of_the_same_pan_is_a_gstin_mismatch() -> None:
    out = reconcile([inv("B1", gstin=BRANCH), inv("G1")])
    assert_pair(out, "B1", "G1", M.GSTIN_MISMATCH)


def test_gstin_mismatch_allows_a_different_tax_split() -> None:
    # The branch is in another state, so the books show IGST where 2B has CGST+SGST.
    book = inv("B1", gstin=BRANCH, igst="180.00", cgst="0.00", sgst="0.00")
    assert_pair(reconcile([book, inv("G1")]), "B1", "G1", M.GSTIN_MISMATCH)


@pytest.mark.parametrize(
    "book",
    [
        inv("B1", gstin=OTHER_PAN),  # another business altogether
        inv("B1", gstin=BRANCH, taxable="1500.00"),  # amount differs
        inv("B1", gstin=BRANCH, number="A45"),  # number not compatible
    ],
)
def test_gstin_check_needs_same_pan_number_and_amount(book) -> None:  # type: ignore[no-untyped-def]
    assert_unpaired(reconcile([book, inv("G1", number="INV/25-26/0045")]), "B1", "G1")


def test_right_gstin_beats_branch_gstin() -> None:
    out = reconcile([inv("B1"), inv("G1", gstin=BRANCH, order=1), inv("G2", order=2)])
    assert_pair(out, "B1", "G2", M.MATCHED)
    assert by_id(out)["G1"].partner_id is None


# ---- Datasets ---------------------------------------------------------------------------


def _results(name: str) -> dict[str, RowResult]:
    data = ev.load_dataset(name)
    return {r.id: r for c in data.clients.values() for r in reconcile(c)}


@pytest.mark.parametrize("name", STANDARD)
def test_pairs_are_one_to_one_and_symmetric(name: str) -> None:
    out = _results(name)
    partners = Counter(r.partner_id for r in out.values() if r.partner_id)
    assert all(n == 1 for n in partners.values()), "a row used twice"
    for r in out.values():
        if r.partner_id:
            p = out[r.partner_id]
            assert (p.partner_id, p.status) == (r.id, r.status)


def test_realistic_format_and_rounding_errors_are_matched() -> None:
    """3.4 'Done when', part 1."""
    key = read_answer_key(DATASETS_DIR / "realistic" / "answer_key.csv")
    out = _results("realistic")
    rows = [r for r in key if r["error_type"] in ("number_format", "rounding")]
    assert rows
    wrong = [
        r["row_id"]
        for r in rows
        if (out[r["row_id"]].status, out[r["row_id"]].partner_id or "")
        != (r["expected_status"], r["expected_partner"])
    ]
    assert wrong == []


def test_nasty_traps_are_never_matched_and_get_their_expected_status() -> None:
    """3.4 'Done when', part 2: every near-twin, FY and series trap stays unmatched."""
    key = read_answer_key(DATASETS_DIR / "nasty" / "answer_key.csv")
    out = _results("nasty")
    traps = [r for r in key if r["trap"]]
    assert {r["trap"] for r in traps} == {t.value for t in TrapType}
    assert all(out[r["row_id"]].status is not M.MATCHED for r in traps)
    wrong = [
        (r["trap"], r["row_id"], out[r["row_id"]].status)
        for r in traps
        if (out[r["row_id"]].status, out[r["row_id"]].partner_id or "")
        != (r["expected_status"], r["expected_partner"])
    ]
    assert wrong == []


@pytest.mark.parametrize("name", STANDARD)
def test_gstin_mismatches_found(name: str) -> None:
    key = read_answer_key(DATASETS_DIR / name / "answer_key.csv")
    out = _results(name)
    want = [r for r in key if r["expected_status"] == M.GSTIN_MISMATCH]
    assert [r["row_id"] for r in want if out[r["row_id"]].partner_id != r["expected_partner"]] == []
