"""Purchase register parser: unit cases, plus the 2.3 'Done when' check on the standard
datasets (messy headers map after one confirmation per client; every non-invoice row and
ambiguous date is listed)."""

import json
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import openpyxl
import pytest

from app.db.enums import DocumentType
from app.importers.cells import numeric_date_parts
from app.importers.column_mapping import (
    ConfirmedMapping,
    MappingProposal,
    confirm_mapping,
    propose_mapping,
    read_workbook,
)
from app.importers.purchase_fields import BookField
from app.importers.purchase_register import parse_purchase_register
from testdata.answer_key import read_answer_key
from testdata.dataset import DATASETS_DIR, STANDARD

HEADERS = ("S.No", "Bill Date", "Party Name", "GST No", "Bill No", "Basic", "IGST", "CGST",
           "SGST", "Cess", "Net Amt")  # fmt: skip
GSTIN = "27AAPFU0939F1ZV"


def _row(n: int = 1, **over: Any) -> tuple:
    values = {"S.No": n, "Bill Date": "15/09/2025", "Party Name": "Shree Traders",
              "GST No": GSTIN, "Bill No": f"INV-{n}", "Basic": "1,000.00", "IGST": None,
              "CGST": 90, "SGST": 90, "Cess": None, "Net Amt": "1,180.00"}  # fmt: skip
    values.update(over)
    return tuple(values[h] for h in HEADERS)


def _parse(rows: list[tuple], headers: tuple = HEADERS, order: str = "dmy",
           assign: dict | None = None):  # fmt: skip
    sheets = {"Sep 25": [("Purchase details",), (), headers, *rows]}
    mapping = confirm_mapping(propose_mapping(sheets), date_order=order, assign=assign)  # type: ignore[arg-type]
    return parse_purchase_register(sheets, mapping)


def test_clean_row() -> None:
    result = _parse([_row()])
    assert result.issues == []
    (row,) = result.rows
    assert row.source_row == 4
    assert (row.supplier_gstin, row.invoice_number) == (GSTIN, "INV-1")
    assert row.invoice_date == date(2025, 9, 15)
    assert row.document_type is DocumentType.INVOICE
    assert (row.taxable_value, row.cgst, row.sgst, row.igst, row.cess, row.total) == (
        Decimal("1000.00"), Decimal("90.00"), Decimal("90.00"), Decimal("0.00"),
        Decimal("0.00"), Decimal("1180.00"),
    )  # fmt: skip


def test_gstin_is_cleaned_not_validated_here() -> None:
    (row,) = _parse([_row(**{"GST No": " 27aapfu 0939f1zv "})]).rows
    assert row.supplier_gstin == GSTIN


def test_blank_gstin_is_allowed_for_unregistered_suppliers() -> None:
    (row,) = _parse([_row(**{"GST No": None})]).rows
    assert row.supplier_gstin is None


def test_negative_row_is_a_credit_note_stored_positive() -> None:
    (row,) = _parse([_row(**{"Basic": "-1,000.00", "CGST": -90, "SGST": "₹ -90.00",
                              "Net Amt": "(1,180.00)"})]).rows  # fmt: skip
    assert row.document_type is DocumentType.CREDIT_NOTE
    assert (row.taxable_value, row.total) == (Decimal("1000.00"), Decimal("1180.00"))


def test_mixed_signs_are_an_error() -> None:
    result = _parse([_row(**{"CGST": -90})])
    assert result.rows == []
    assert [(i.code, i.position) for i in result.issues] == [("invalid_value", 4)]


def test_tally_debit_note_voucher_is_a_credit_note() -> None:
    headers = (*HEADERS, "Vch Type")
    rows = [(*_row(1), "Purchase"), (*_row(2), "Debit Note"), (*_row(3), "Journal")]
    result = _parse(rows, headers)
    assert [r.document_type for r in result.rows] == [DocumentType.INVOICE,
                                                     DocumentType.CREDIT_NOTE]  # fmt: skip
    assert [(i.position, i.field) for i in result.issues] == [(6, "voucher_type")]


def test_ambiguous_date_is_listed_with_both_readings() -> None:
    result = _parse([_row(**{"Bill Date": "03/04/25"})])
    (row,) = result.rows
    assert row.invoice_date == date(2025, 4, 3)
    (issue,) = result.issues_with("ambiguous_date")
    assert issue.position == 4
    assert "03 Apr 2025" in issue.message and "04 Mar 2025" in issue.message


def test_confirmed_month_first_order_is_used() -> None:
    (row,) = _parse([_row(**{"Bill Date": "03/04/25"})], order="mdy").rows
    assert row.invoice_date == date(2025, 3, 4)


def test_real_date_cells_are_never_ambiguous() -> None:
    result = _parse([_row(**{"Bill Date": datetime(2025, 4, 3)})])  # noqa: DTZ001
    assert result.issues == []


def test_blank_and_total_rows_are_non_invoice_rows_with_row_numbers() -> None:
    total = (None, None, "Total", None, None, "2,000.00", None, 180, 180, None, "2,360.00")
    rows = [_row(1), (None,) * 11, _row(2), (), total, (), ()]
    result = _parse(rows)
    assert len(result.rows) == 2
    assert [(i.position, i.message) for i in result.issues_with("non_invoice_row")] == [
        (5, "blank row"), (7, "blank row"), (8, "total row"),
    ]  # fmt: skip
    assert result.total_row_checked
    assert result.issues_with("total_mismatch") == []


def test_total_row_disagreeing_with_rows_is_flagged() -> None:
    total = (None, None, "Grand Total", None, None, "999.00", None, 90, 90, None, "1,180.00")
    result = _parse([_row(), total])
    assert [i.field for i in result.issues_with("total_mismatch")] == ["taxable_value"]


def test_row_with_amounts_but_no_invoice_number_or_gstin_is_an_error() -> None:
    result = _parse([_row(**{"Bill No": None, "GST No": None, "Party Name": "cash"})])
    assert [(i.severity, i.code) for i in result.issues] == [("error", "non_invoice_row")]


def test_bad_values_are_flagged_with_row_and_field() -> None:
    rows = [_row(1, **{"Basic": "approx 1000"}), _row(2, **{"Bill Date": "31/02/2025"}),
            _row(3, **{"Net Amt": None}), _row(4, **{"Bill No": None})]  # fmt: skip
    result = _parse(rows)
    assert result.rows == []
    assert [(i.position, i.field) for i in result.issues] == [
        (4, "taxable_value"), (5, "invoice_date"), (6, "total"), (7, "invoice_number"),
    ]  # fmt: skip


def test_layout_changed_since_confirmation() -> None:
    sheets = {"s": [HEADERS, _row()]}
    mapping = confirm_mapping(propose_mapping(sheets), date_order="dmy")
    other = {"s": [(*HEADERS, "Remarks"), _row()]}
    result = parse_purchase_register(other, mapping)
    assert [i.code for i in result.issues] == ["unreadable_file"]


# ---- 2.3 'Done when' -------------------------------------------------------------------

# What each header written by testdata/writers/books.py really holds.
TRUE_FIELD = {
    "Date": BookField.INVOICE_DATE, "Voucher Date": BookField.INVOICE_DATE,
    "Bill Date": BookField.INVOICE_DATE, "Inv Date": BookField.INVOICE_DATE,
    "Particulars": BookField.SUPPLIER_NAME, "Party Name": BookField.SUPPLIER_NAME,
    "Supplier Name": BookField.SUPPLIER_NAME, "Supplier": BookField.SUPPLIER_NAME,
    "Voucher Type": BookField.VOUCHER_TYPE, "Vch Type": BookField.VOUCHER_TYPE,
    "Type": BookField.VOUCHER_TYPE,
    "Voucher No.": BookField.VOUCHER_NO, "Vch No.": BookField.VOUCHER_NO,
    "Vch #": BookField.VOUCHER_NO,
    "Supplier Invoice No.": BookField.INVOICE_NUMBER, "Bill No": BookField.INVOICE_NUMBER,
    "Inv. No.": BookField.INVOICE_NUMBER, "Invoice No": BookField.INVOICE_NUMBER,
    "GSTIN/UIN": BookField.SUPPLIER_GSTIN, "GSTIN": BookField.SUPPLIER_GSTIN,
    "Party GSTIN": BookField.SUPPLIER_GSTIN, "GST No": BookField.SUPPLIER_GSTIN,
    "Gross Total": BookField.TOTAL, "Total": BookField.TOTAL,
    "Invoice Value": BookField.TOTAL, "Total Amount": BookField.TOTAL,
    "Net Amt": BookField.TOTAL,
    "Taxable Value": BookField.TAXABLE_VALUE, "Value": BookField.TAXABLE_VALUE,
    "Taxable Amt": BookField.TAXABLE_VALUE, "Amount (before tax)": BookField.TAXABLE_VALUE,
    "Basic": BookField.TAXABLE_VALUE,
    "IGST": BookField.IGST, "Integrated Tax": BookField.IGST, "IGST Amt": BookField.IGST,
    "CGST": BookField.CGST, "Central Tax": BookField.CGST, "CGST Amt": BookField.CGST,
    "SGST": BookField.SGST, "State Tax": BookField.SGST, "SGST Amt": BookField.SGST,
    "Cess": BookField.CESS, "CESS": BookField.CESS,
    "S.No": BookField.SERIAL_NO, "Sr": BookField.SERIAL_NO,
}  # fmt: skip


def _books_files() -> list[tuple[str, str, list[tuple[str, str]]]]:
    """(dataset, client, [(period, books file)]) in period order."""
    out = []
    for name in STANDARD:
        manifest = json.loads((DATASETS_DIR / name / "manifest.json").read_text())
        for c in manifest["clients"]:
            files = [(p, f["books"]) for p, f in sorted(c["files"].items())]
            out.append((name, c["key"], files))
    return out


def _user_confirms(proposal: MappingProposal) -> ConfirmedMapping:
    """What a staff member does once per client: check the proposal against what the
    columns really hold, answer the unmapped headers, pick the date order."""
    for f, choice in proposal.columns.items():
        assert TRUE_FIELD[choice.header.strip()] == f, choice.header
    assign = {u.header: TRUE_FIELD[u.header.strip()] for u in proposal.unmapped}
    order = proposal.suggested_date_order or "dmy"  # Tally exports real date cells
    return confirm_mapping(proposal, date_order=order, assign=assign)


@pytest.mark.parametrize(("name", "client", "files"), _books_files(),
                         ids=lambda v: v if isinstance(v, str) else "")  # fmt: skip
def test_standard_purchase_registers_import_after_one_confirmation(
    name: str, client: str, files: list[tuple[str, str]]
) -> None:
    root = DATASETS_DIR / name
    key_by_file: dict[str, dict[int, dict[str, str]]] = defaultdict(dict)
    for r in read_answer_key(root / "answer_key.csv"):
        if r["side"] == "books":
            key_by_file[r["file"]][int(r["xlsx_row"])] = r

    saved: ConfirmedMapping | None = None
    confirmations = 0
    for _period, rel in files:
        sheets = read_workbook(root / rel)
        proposal = propose_mapping(sheets, saved=saved)
        if proposal.needs_confirmation:
            saved = _user_confirms(proposal)
            confirmations += 1
        assert saved is not None
        result = parse_purchase_register(sheets, saved)

        # Every answer-key row loads with the right values and nothing errors.
        assert [i for i in result.issues if i.severity == "error"] == []
        expected = key_by_file[rel]
        assert sorted(expected) == [r.source_row for r in result.rows]
        for row in result.rows:
            k = expected[row.source_row]
            assert row.supplier_gstin == k["supplier_gstin"]
            assert row.invoice_number == k["invoice_number"]
            assert row.invoice_date.isoformat() == k["invoice_date"]
            assert row.total == abs(Decimal(k["total"]))

        # Every other non-empty or blank row inside the data is listed as a non-invoice row,
        # and every date typed as text that could be read both ways is listed.
        ws = openpyxl.load_workbook(root / rel, read_only=True).active
        values = list(ws.iter_rows(values_only=True))
        last = max(i for i, v in enumerate(values, 1) if any(c not in (None, "") for c in v))
        header = result.header_row
        assert header is not None
        others = {r for r in range(header + 1, last + 1) if r not in expected}
        assert {i.position for i in result.issues_with("non_invoice_row")} == others
        names = [str(c).strip() if c is not None else "" for c in values[header - 1]]
        date_col = next(i for i, h in enumerate(names)
                        if TRUE_FIELD.get(h) == BookField.INVOICE_DATE)  # fmt: skip
        ambiguous = {
            r for r in expected
            if (p := numeric_date_parts(values[r - 1][date_col])) and p[0] <= 12
            and p[1] <= 12 and p[0] != p[1]
        }  # fmt: skip
        assert {i.position for i in result.issues_with("ambiguous_date")} == ambiguous
        assert result.total_row_checked
        assert result.issues_with("total_mismatch") == []
    assert confirmations == 1


def test_invoice_number_kept_as_typed() -> None:
    rows = [_row(1, **{"Bill No": " INV/25-26/045 "}), _row(2, **{"Bill No": 45.0})]
    assert [r.invoice_number for r in _parse(rows).rows] == [" INV/25-26/045 ", "45"]
