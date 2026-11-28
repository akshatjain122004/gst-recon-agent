from collections import defaultdict
from dataclasses import replace
from decimal import Decimal

import pytest

from app.core.gst_rates import valid_rates_on
from app.core.gstin import is_valid_gstin, same_pan
from app.core.money import to_paise
from testdata.invoices import GenConfig, format_number, generate_truth
from testdata.model import NumberStyle, SupplierKind, Truth

CFG = GenConfig(clients=4, invoices_per_period=150, seed=7)


@pytest.fixture(scope="module")
def truth() -> Truth:
    return generate_truth(CFG)


def test_totals_add_up_within_one_rupee(truth: Truth) -> None:
    """The 1.2 'Done when' check."""
    for inv in truth.invoices:
        # Reverse charge: the supplier doesn't collect tax, so the bill is the taxable value.
        expected = inv.taxable_value + (0 if inv.reverse_charge else inv.tax_total)
        assert abs(expected - inv.total) <= Decimal("1"), inv.uid
        assert inv.total == inv.total.to_integral_value()  # rounded to the rupee


def test_all_money_is_decimal_with_paise(truth: Truth) -> None:
    for inv in truth.invoices:
        for item in inv.items:
            for v in (item.taxable, item.igst, item.cgst, item.sgst, item.cess):
                assert isinstance(v, Decimal)
                to_paise(v)  # raises if fractional paise


def test_tax_split_follows_place_of_supply(truth: Truth) -> None:
    for inv in truth.invoices:
        intra = inv.supplier_gstin[:2] == inv.place_of_supply
        for item in inv.items:
            if intra:
                assert item.igst == 0 and item.cgst == item.sgst
            else:
                assert item.cgst == item.sgst == 0
            if item.rate > 0 and item.taxable >= 100:
                assert item.igst + item.cgst + item.sgst > 0


def test_rates_are_valid_on_the_invoice_date(truth: Truth) -> None:
    for inv in truth.invoices:
        for item in inv.items:
            assert item.rate in valid_rates_on(inv.invoice_date), inv.uid


def test_one_item_per_rate_per_invoice(truth: Truth) -> None:
    """GSTR-1 reports one line per rate, which is how 2B Excel rows group into invoices."""
    for inv in truth.invoices:
        rates = [i.rate for i in inv.items]
        assert len(rates) == len(set(rates)), inv.uid


def test_both_rate_schedules_appear(truth: Truth) -> None:
    rates = {i.rate for inv in truth.invoices for i in inv.items}
    assert Decimal("12") in rates and Decimal("40") in rates


def test_invoice_dates_fall_inside_their_period(truth: Truth) -> None:
    for inv in truth.invoices:
        assert inv.invoice_date.strftime("%Y%m") == inv.period


def test_counts_per_client_and_period(truth: Truth) -> None:
    counts: dict[tuple[str, str], int] = defaultdict(int)
    for inv in truth.invoices:
        counts[(inv.client_key, inv.period)] += 1
    assert set(counts.values()) == {CFG.invoices_per_period}
    assert len(counts) == CFG.clients * len(CFG.periods)


def test_numbers_rise_with_dates_per_supplier_and_are_unique(truth: Truth) -> None:
    by_series: dict[tuple[str, str], list] = defaultdict(list)
    for inv in truth.invoices:
        by_series[(inv.supplier_key, inv.doc_type)].append(inv)
    for docs in by_series.values():
        seqs = [d.seq for d in sorted(docs, key=lambda d: (d.invoice_date, d.seq))]
        assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
        assert len({d.number for d in docs}) == len(docs)


def test_recurring_suppliers_bill_same_amount_with_consecutive_numbers(truth: Truth) -> None:
    recurring = {s.key for s in truth.suppliers if s.kind == SupplierKind.RECURRING}
    assert recurring
    for key in recurring:
        docs = sorted((i for i in truth.invoices if i.supplier_key == key), key=lambda i: i.seq)
        assert len(docs) == len(CFG.periods)
        assert len({d.total for d in docs}) == 1
        assert [d.seq - docs[0].seq for d in docs] == list(range(len(docs)))
        assert all(d.invoice_date.day == 1 for d in docs)


def test_reverse_charge_invoices_carry_tax_but_bill_excludes_it(truth: Truth) -> None:
    rcm = [i for i in truth.invoices if i.reverse_charge]
    for inv in rcm:
        assert inv.tax_total > 0
        assert abs(inv.total - inv.taxable_value) <= Decimal("0.50")


def test_special_documents_present(truth: Truth) -> None:
    kinds = defaultdict(int)
    for inv in truth.invoices:
        kinds["credit_note"] += inv.doc_type == "credit_note"
        kinds["rcm"] += inv.reverse_charge
        kinds["itc_n"] += not inv.itc_available
    assert all(kinds[k] > 0 for k in ("credit_note", "rcm", "itc_n")), kinds


def test_itc_blocked_invoices_are_out_of_state_suppliers_charging_local_tax(
    truth: Truth,
) -> None:
    for inv in (i for i in truth.invoices if not i.itc_available):
        client_state = next(c.state for c in truth.clients if c.key == inv.client_key)
        assert inv.place_of_supply == inv.supplier_gstin[:2] != client_state
        assert inv.cgst > 0 and inv.igst == 0


def test_gstins_valid_and_branches_share_pan(truth: Truth) -> None:
    assert all(is_valid_gstin(c.gstin) for c in truth.clients)
    branches = [s for s in truth.suppliers if s.other_gstins]
    assert branches
    for s in truth.suppliers:
        assert is_valid_gstin(s.gstin)
        for other in s.other_gstins:
            assert is_valid_gstin(other) and same_pan(other, s.gstin) and other != s.gstin
    assert len({s.gstin for s in truth.suppliers}) == len(truth.suppliers)


def test_both_books_styles_and_several_number_styles(truth: Truth) -> None:
    assert {c.books_style for c in truth.clients} == {"tally", "client_sheet"}
    assert len({s.number_style for s in truth.suppliers}) >= 4


def test_same_seed_same_data_different_seed_different_data() -> None:
    small = replace(CFG, clients=2, invoices_per_period=40)
    assert generate_truth(small) == generate_truth(small)
    assert generate_truth(small) != generate_truth(replace(small, seed=8))


@pytest.mark.parametrize(
    ("style", "prefix", "expected"),
    [
        (NumberStyle.SLASH_FY, "INV", "INV/25-26/0045"),
        (NumberStyle.PLAIN, "INV", "45"),
        (NumberStyle.DASH, "GST", "GST-0045"),
        (NumberStyle.LONG_FY, "", "2025-26/45"),
        (NumberStyle.SERIES, "A", "A45"),
    ],
)
def test_number_formats(style: NumberStyle, prefix: str, expected: str) -> None:
    from datetime import date

    assert format_number(style, prefix, 45, date(2025, 10, 3)) == expected


def test_fy_boundary_in_numbers() -> None:
    from datetime import date

    assert format_number(NumberStyle.SLASH_FY, "INV", 1, date(2025, 3, 31)) == "INV/24-25/0001"
    assert format_number(NumberStyle.SLASH_FY, "INV", 1, date(2025, 4, 1)) == "INV/25-26/0001"
