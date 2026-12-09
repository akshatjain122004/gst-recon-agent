import re
from collections import Counter
from decimal import Decimal

import pytest

from app.core.gstin import is_valid_gstin, same_pan
from app.recon.defaults import AMOUNT_TOLERANCE
from app.recon.status import MatchMethod, MatchStatus
from testdata.errors import ErrorConfig, ErrorType, ImportFlag, Sides, TrapType, inject
from testdata.invoices import GenConfig, generate_truth
from testdata.model import BookRecord, Gstr2bRecord, Truth

S = MatchStatus


@pytest.fixture(scope="module")
def world() -> tuple[Truth, Sides]:
    truth = generate_truth(GenConfig(clients=4, invoices_per_period=120, seed=11,
                                     client_sheet_share=0.5))  # fmt: skip
    return truth, inject(truth, ErrorConfig(error_rate=0.35, every_type=True, seed=11))


def _rows(sides: Sides) -> dict[str, BookRecord | Gstr2bRecord]:
    return {r.row_id: r for r in (*sides.books, *sides.gstr2b)}


def _digits(number: str) -> str:
    """The trailing digit run (the core), without leading zeros."""
    return str(int(re.findall(r"\d+", number)[-1]))


def test_every_row_has_exactly_one_expectation(world: tuple) -> None:
    """The 1.5 'Done when' check, in memory: the key accounts for every row on both sides."""
    _, sides = world
    ids = [r.row_id for r in (*sides.books, *sides.gstr2b)]
    assert len(ids) == len(set(ids))
    assert set(ids) == set(sides.expected)


def test_partners_are_symmetric_and_cross_sides(world: tuple) -> None:
    _, sides = world
    for row_id, e in sides.expected.items():
        if e.partner is None:
            continue
        assert row_id[0] != e.partner[0]  # B pairs with G
        back = sides.expected[e.partner]
        assert back.partner == row_id and back.status == e.status


def test_every_error_and_trap_type_appears(world: tuple) -> None:
    _, sides = world
    errors = {e.error for e in sides.expected.values()}
    traps = {e.trap for e in sides.expected.values()}
    assert set(ErrorType) <= errors
    assert set(TrapType) <= traps


def test_expected_matched_pairs_are_really_within_tolerance(world: tuple) -> None:
    _, sides = world
    rows = _rows(sides)
    checked = 0
    for row_id, e in sides.expected.items():
        if e.status != S.MATCHED or not row_id.startswith("B"):
            continue
        book, g = rows[row_id], rows[e.partner]
        assert book.supplier_gstin == g.supplier_gstin
        assert _digits(book.number) == _digits(g.number), (book.number, g.number)
        for head in ("taxable_value", "igst", "cgst", "sgst", "cess"):
            assert abs(getattr(book, head) - getattr(g, head)) <= AMOUNT_TOLERANCE, head
        d_b, d_g = book.invoice_date, g.invoice_date
        assert (d_b.year, d_b.month) == (d_g.year, d_g.month)  # CA rule B1 (0015)
        checked += 1
    assert checked > 100


def test_no_trap_is_ever_expected_matched(world: tuple) -> None:
    _, sides = world
    trap_rows = [e for e in sides.expected.values() if e.trap]
    assert trap_rows
    assert all(e.status != S.MATCHED for e in trap_rows)


def test_traps_look_alike_but_differ_only_in_number(world: tuple) -> None:
    _, sides = world
    rows = _rows(sides)
    by_uid_prefix: dict[str, list] = {}
    for r in rows.values():
        if r.uid.startswith("TRAP-"):
            by_uid_prefix.setdefault(r.uid.rsplit("-", 1)[0], []).append(r)
    assert by_uid_prefix
    for pair in by_uid_prefix.values():
        book, g = sorted(pair, key=lambda r: r.row_id)  # B... sorts before G...
        assert book.supplier_gstin == g.supplier_gstin
        assert book.invoice_date == g.invoice_date
        assert book.total == g.total and book.number != g.number


def test_near_twins_are_consecutive(world: tuple) -> None:
    _, sides = world
    rows = _rows(sides)
    twins = [rows[i] for i, e in sides.expected.items() if e.trap == TrapType.NEAR_TWIN]
    by_pair: dict[str, list] = {}
    for r in twins:
        by_pair.setdefault(r.uid.rsplit("-", 1)[0], []).append(int(_digits(r.number)))
    for nums in by_pair.values():
        assert sorted(nums)[1] - sorted(nums)[0] == 1


def test_gstin_errors(world: tuple) -> None:
    truth, sides = world
    rows = _rows(sides)
    sheet_clients = {c.key for c in truth.clients if c.books_style == "client_sheet"}
    for row_id, e in sides.expected.items():
        row = rows[row_id]
        if e.import_flag == ImportFlag.INVALID_GSTIN:
            assert e.status is None and not is_valid_gstin(row.supplier_gstin)
            assert row.client_key in sheet_clients
        elif e.status == S.GSTIN_MISMATCH and row_id.startswith("B"):
            partner = rows[e.partner]
            assert row.supplier_gstin != partner.supplier_gstin
            assert same_pan(row.supplier_gstin, partner.supplier_gstin)
        elif e.import_flag is None:
            assert is_valid_gstin(row.supplier_gstin), row_id


def test_duplicates_hold_the_whole_group_and_the_other_side(world: tuple) -> None:
    """Interim rule B3: two copies on the duplicated side, one row on the other side,
    all three held with the same status and no partner."""
    _, sides = world
    rows = _rows(sides)
    groups: dict[str, list[str]] = {}
    for row_id, e in sides.expected.items():
        if e.status in (S.DUPLICATE_IN_BOOKS, S.DUPLICATE_IN_2B):
            assert e.partner is None
            groups.setdefault(rows[row_id].uid, []).append(row_id)
    assert groups
    for ids in groups.values():
        [status] = {sides.expected[i].status for i in ids}
        dup, other = ("B", "G") if status == S.DUPLICATE_IN_BOOKS else ("G", "B")
        assert sorted(i[0] for i in ids) == sorted([dup, dup, other])


def test_late_filing_crosses_periods(world: tuple) -> None:
    _, sides = world
    rows = _rows(sides)
    late = [i for i, e in sides.expected.items()
            if e.error == ErrorType.LATE_FILING and i.startswith("B")]  # fmt: skip
    assert late
    for row_id in late:
        e = sides.expected[row_id]
        book, g = rows[row_id], rows[e.partner]
        assert e.method == MatchMethod.CARRIED_FORWARD
        assert g.return_period > book.period and g.supplier_period == g.return_period


def test_status_mix_is_plausible(world: tuple) -> None:
    _, sides = world
    counts = Counter(e.status for e in sides.expected.values())
    total = sum(counts.values())
    assert counts[S.MATCHED] / total > 0.5
    for status in MatchStatus:
        assert counts[status] > 0, status


def test_tax_split_keeps_total_and_flips_heads(world: tuple) -> None:
    _, sides = world
    rows = _rows(sides)
    for row_id, e in sides.expected.items():
        if e.status == S.TAX_HEAD_MISMATCH and row_id.startswith("B"):
            book, g = rows[row_id], rows[e.partner]
            assert book.total == g.total
            assert (book.igst > 0) != (g.igst > 0)


def test_injection_is_deterministic() -> None:
    truth = generate_truth(GenConfig(clients=2, invoices_per_period=50, seed=3))
    cfg = ErrorConfig(error_rate=0.2, every_type=True, seed=3)
    assert inject(truth, cfg) == inject(truth, cfg)


def test_error_rate_is_respected() -> None:
    truth = generate_truth(GenConfig(clients=2, invoices_per_period=200, seed=4))
    sides = inject(truth, ErrorConfig(error_rate=0.05, trap_rate=0, seed=4))
    errored = {r.uid for r in (*sides.books, *sides.gstr2b) if sides.expected[r.row_id].error}
    share = len(errored) / len(truth.invoices)
    assert Decimal("0.03") < Decimal(str(round(share, 3))) < Decimal("0.06")
