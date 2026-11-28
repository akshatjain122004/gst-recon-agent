"""GSTR-2B Excel parser: unit cases on small workbooks, plus the 2.2 'Done when' check
(the JSON and Excel copies of every standard dataset give identical rows)."""

import io
import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import openpyxl
import pytest

from app.db.enums import DocumentType
from app.importers import gstr2b_fields as F
from app.importers.gstr2b_excel import parse_gstr2b_xlsx
from app.importers.gstr2b_json import parse_gstr2b_json
from testdata.answer_key import read_answer_key
from testdata.dataset import DATASETS_DIR, STANDARD

RECIPIENT = "27AAPFU0939F1ZV"
SUPPLIER = "29AAGCB7383J1Z4"
B2B_HEADERS = [h for h, _ in F.XLSX_B2B_COLUMNS]


def _b2b_row(**over: Any) -> list[Any]:
    values = {
        "GSTIN of supplier": SUPPLIER,
        "Trade/Legal name": "ACME",
        "Invoice number": "INV-1",
        "Invoice type": "Regular",
        "Invoice Date": "05/10/2025",
        "Invoice Value(₹)": 11800,
        "Place of supply": "Maharashtra",
        "Supply Attract Reverse Charge": "No",
        "Rate(%)": 18,
        "Taxable Value (₹)": 10000,
        "Integrated Tax(₹)": 1800,
        "Central Tax(₹)": 0,
        "State/UT Tax(₹)": 0,
        "Cess(₹)": 0,
        "GSTR-1/IFF/GSTR-5 Period": "102025",
        "GSTR-1/IFF/GSTR-5 Filing Date": "11/11/2025",
        "ITC Availability": "Yes",
        "Reason": "",
        "Applicable % of Tax Rate": "",
        "Source": "",
        "IRN": "",
        "IRN Date": "",
    }
    values.update(over)
    return [values[h] for h in B2B_HEADERS]


def _workbook(
    rows: list[list[Any]],
    *,
    sheet: str = F.XLSX_SHEET_B2B,
    headers: list[str] = B2B_HEADERS,
    title_rows: int = 4,
    readme: bool = True,
) -> bytes:
    wb = openpyxl.Workbook()
    ws0 = wb.active
    if readme:
        ws0.title = F.XLSX_SHEET_README
        ws0["A3"], ws0["B3"] = F.XLSX_README_GSTIN, RECIPIENT
        ws0["A4"], ws0["B4"] = F.XLSX_README_PERIOD, "102025"
    else:
        ws0.title = "Other"
    ws = wb.create_sheet(sheet)
    for r in range(1, title_rows + 1):
        ws.cell(r, 1, f"title line {r}")
    ws.append(headers)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_one_invoice_row() -> None:
    result = parse_gstr2b_xlsx(_workbook([_b2b_row()]))
    assert result.issues == []
    assert (result.recipient_gstin, result.return_period) == (RECIPIENT, "202510")
    (row,) = result.rows
    assert (row.position, row.sheet, row.source_row) == (1, F.XLSX_SHEET_B2B, 6)
    assert row.section == "b2b"
    assert row.document_type is DocumentType.INVOICE
    assert row.supplier_gstin == SUPPLIER
    assert row.invoice_date == date(2025, 10, 5)
    assert row.invoice_value == Decimal("11800.00")
    assert row.taxable_value == Decimal("10000.00")
    assert row.igst == Decimal("1800.00")
    assert row.place_of_supply == "27"
    assert row.supplier_period == "202510"
    assert row.supplier_filing_date == date(2025, 11, 11)
    assert row.diff_percent == Decimal("1")  # blank = full rate
    assert row.itc_available is True
    assert row.reverse_charge is False
    for amount in (row.invoice_value, row.taxable_value, row.igst, row.items[0].rate):
        assert type(amount) is Decimal


def test_float_cells_become_exact_decimals() -> None:
    # openpyxl returns floats for numbers; 0.1 + 0.2 must still be 0.30.
    rows = [
        _b2b_row(**{"Invoice Value(₹)": 0.3, "Rate(%)": 0, "Taxable Value (₹)": 0.1,
                    "Integrated Tax(₹)": 0}),
        _b2b_row(**{"Invoice Value(₹)": 0.3, "Rate(%)": 5, "Taxable Value (₹)": 0.2,
                    "Integrated Tax(₹)": 0}),
    ]  # fmt: skip
    (row,) = parse_gstr2b_xlsx(_workbook(rows)).rows
    assert row.taxable_value == Decimal("0.30")


def test_one_row_per_rate_groups_into_one_document() -> None:
    rows = [
        _b2b_row(**{"Rate(%)": 18, "Taxable Value (₹)": 10000, "Integrated Tax(₹)": 1800}),
        _b2b_row(**{"Rate(%)": 5, "Taxable Value (₹)": 500, "Integrated Tax(₹)": 25}),
        _b2b_row(**{"Invoice number": "INV-2"}),
    ]
    result = parse_gstr2b_xlsx(_workbook(rows))
    first, second = result.rows
    assert first.rates == (Decimal("18"), Decimal("5"))
    assert first.taxable_value == Decimal("10500.00")
    assert (first.source_row, second.source_row) == (6, 8)
    assert (first.position, second.position) == (1, 2)
    assert result.documents_read == 2


def test_adjacent_duplicate_documents_split_on_repeated_rate() -> None:
    """A document reported twice in a row: same fields, so the repeated rate starts the
    second copy. GSTR-1 has one line per rate per invoice."""
    result = parse_gstr2b_xlsx(_workbook([_b2b_row(), _b2b_row()]))
    assert [r.invoice_number for r in result.rows] == ["INV-1", "INV-1"]
    assert [r.taxable_value for r in result.rows] == [Decimal("10000.00")] * 2


def test_header_row_found_wherever_it_is_and_columns_in_any_order() -> None:
    headers = list(reversed(B2B_HEADERS))
    rows = [list(reversed(_b2b_row()))]
    (row,) = parse_gstr2b_xlsx(_workbook(rows, headers=headers, title_rows=1)).rows
    assert (row.source_row, row.invoice_number) == (3, "INV-1")


def test_blank_rows_are_skipped() -> None:
    result = parse_gstr2b_xlsx(_workbook([_b2b_row(), [None] * 22, _b2b_row(**{
        "Invoice number": "INV-2"})]))  # fmt: skip
    assert [r.source_row for r in result.rows] == [6, 8]
    assert result.issues == []


def test_bad_cell_is_flagged_with_sheet_and_row() -> None:
    rows = [_b2b_row(), _b2b_row(**{"Invoice number": "INV-2", "Invoice Date": "2025-10-05"}),
            _b2b_row(**{"Invoice number": "INV-3"})]  # fmt: skip
    result = parse_gstr2b_xlsx(_workbook(rows))
    assert [r.invoice_number for r in result.rows] == ["INV-1", "INV-3"]
    (issue,) = result.issues
    assert (issue.severity, issue.position, issue.field) == ("error", 2, "Invoice Date")
    assert issue.location == f"{F.XLSX_SHEET_B2B} row 7"
    assert result.documents_read == 3


def test_date_cells_typed_as_dates_are_accepted() -> None:
    row = _b2b_row(**{"Invoice Date": datetime(2025, 10, 5)})  # noqa: DTZ001
    (parsed,) = parse_gstr2b_xlsx(_workbook([row])).rows
    assert parsed.invoice_date == date(2025, 10, 5)


def test_text_amounts_and_junk() -> None:
    ok = _b2b_row(**{"Invoice Value(₹)": "11,800.00"})
    bad = _b2b_row(**{"Invoice number": "INV-2", "Invoice Value(₹)": "about 11800"})
    result = parse_gstr2b_xlsx(_workbook([ok, bad]))
    assert [r.invoice_value for r in result.rows] == [Decimal("11800.00")]
    assert [i.field for i in result.issues] == ["Invoice Value(₹)"]


def test_reason_text_maps_back_to_portal_code() -> None:
    reason = F.ITC_REASONS["P"]["portal"]
    row = _b2b_row(**{"ITC Availability": "No", "Reason": reason})
    (parsed,) = parse_gstr2b_xlsx(_workbook([row])).rows
    assert (parsed.itc_available, parsed.itc_reason) == (False, "P")


def test_unknown_itc_flag_warns_and_is_not_available() -> None:
    result = parse_gstr2b_xlsx(_workbook([_b2b_row(**{"ITC Availability": "Maybe"})]))
    (row,) = result.rows
    assert row.itc_available is False
    assert [(i.severity, i.field) for i in result.issues] == [("warning", "ITC Availability")]


def test_applicable_percent_is_a_fraction_of_the_rate() -> None:
    row = _b2b_row(**{"Applicable % of Tax Rate": 65})
    (parsed,) = parse_gstr2b_xlsx(_workbook([row])).rows
    assert parsed.diff_percent == Decimal("0.65")


def test_place_of_supply_as_code_or_name() -> None:
    rows = [_b2b_row(**{"Place of supply": "29"}),
            _b2b_row(**{"Invoice number": "INV-2", "Place of supply": "29-Karnataka"}),
            _b2b_row(**{"Invoice number": "INV-3", "Place of supply": "karnataka"}),
            _b2b_row(**{"Invoice number": "INV-4", "Place of supply": "Atlantis"})]  # fmt: skip
    result = parse_gstr2b_xlsx(_workbook(rows))
    assert [r.place_of_supply for r in result.rows] == ["29", "29", "29"]
    assert [(i.position, i.field) for i in result.issues] == [(4, "Place of supply")]


def test_credit_note_sheet() -> None:
    headers = [h for h, _ in F.XLSX_CDNR_COLUMNS]
    base = dict(zip(B2B_HEADERS, _b2b_row(), strict=True))
    note = {
        **base,
        "Note number": "CN-1",
        "Note type": "Credit Note",
        "Note Supply type": "Regular",
        "Note date": "06/10/2025",
        "Note Value (₹)": 11800,
    }
    rows = [[note[h] for h in headers]]  # fmt: skip
    (row,) = parse_gstr2b_xlsx(_workbook(rows, sheet=F.XLSX_SHEET_CDNR, headers=headers)).rows
    assert (row.section, row.document_type) == ("cdnr", DocumentType.CREDIT_NOTE)
    assert (row.invoice_number, row.invoice_date) == ("CN-1", date(2025, 10, 6))
    assert row.itc_sign == -1


def test_amendment_sheet_keeps_original_details() -> None:
    headers = [h for h, _ in F.XLSX_B2BA_EXTRA_COLUMNS + F.XLSX_B2B_COLUMNS]
    rows = [["INV-0", "28/09/2025", *_b2b_row()]]
    (row,) = parse_gstr2b_xlsx(_workbook(rows, sheet=F.XLSX_SHEET_B2BA, headers=headers)).rows
    assert row.section == "b2ba"
    assert (row.original_invoice_number, row.original_invoice_date) == ("INV-0", date(2025, 9, 28))


def test_missing_column_is_a_file_error() -> None:
    headers = [h for h in B2B_HEADERS if h != "Invoice Date"]
    rows = [[v for h, v in zip(B2B_HEADERS, _b2b_row(), strict=True) if h != "Invoice Date"]]
    result = parse_gstr2b_xlsx(_workbook(rows, headers=headers))
    assert result.rows == []
    assert [(i.severity, i.position, i.field) for i in result.issues] == [
        ("error", None, "Invoice Date")
    ]


def test_not_a_2b_workbook() -> None:
    result = parse_gstr2b_xlsx(_workbook([], sheet="Purchases", readme=False))
    assert [i.severity for i in result.issues] == ["error"]
    result = parse_gstr2b_xlsx(b"not an excel file")
    assert [i.severity for i in result.issues] == ["error"]


# ---- 2.2 'Done when': JSON and Excel copies of the same dataset give identical rows ------


def _file_pairs() -> list[tuple[str, str, str]]:
    pairs = []
    for name in STANDARD:
        manifest = json.loads((DATASETS_DIR / name / "manifest.json").read_text())
        for client in manifest["clients"]:
            for f in client["files"].values():
                pairs.append((name, f["gstr2b_json"], f["gstr2b_xlsx"]))
    return pairs


@pytest.mark.parametrize(("name", "json_rel", "xlsx_rel"), _file_pairs(),
                         ids=lambda v: str(v)[-30:])  # fmt: skip
def test_excel_and_json_copies_give_identical_rows(name: str, json_rel: str, xlsx_rel: str) -> None:
    root = DATASETS_DIR / name
    from_json = parse_gstr2b_json((root / json_rel).read_text(encoding="utf-8"))
    from_xlsx = parse_gstr2b_xlsx(root / xlsx_rel)
    assert from_xlsx.issues == []
    assert (from_xlsx.recipient_gstin, from_xlsx.return_period) == (
        from_json.recipient_gstin, from_json.return_period,
    )  # fmt: skip
    location = {"sheet", "source_row"}
    assert [r.model_dump(exclude=location) for r in from_xlsx.rows] == [
        r.model_dump(exclude=location) for r in from_json.rows
    ]
    # Every Excel row lands where the answer key says it is.
    key = {
        int(r["json_index"]): (r["xlsx_sheet"], int(r["xlsx_row"]))
        for r in read_answer_key(root / "answer_key.csv")
        if r["file"] == json_rel
    }
    assert {r.position: (r.sheet, r.source_row) for r in from_xlsx.rows} == key


def test_accepts_a_path(tmp_path: Path) -> None:
    path = tmp_path / "2b.xlsx"
    path.write_bytes(_workbook([_b2b_row()]))
    assert len(parse_gstr2b_xlsx(path).rows) == 1


def test_document_numbers_kept_as_typed() -> None:
    headers = [h for h, _ in F.XLSX_B2BA_EXTRA_COLUMNS + F.XLSX_B2B_COLUMNS]
    rows = [[" INV-0 ", "28/09/2025", *_b2b_row(**{"Invoice number": " INV-1 "})],
            ["INV-7", "28/09/2025", *_b2b_row(**{"Invoice number": 45})]]  # fmt: skip
    first, second = parse_gstr2b_xlsx(_workbook(rows, sheet=F.XLSX_SHEET_B2BA,
                                                headers=headers)).rows  # fmt: skip
    assert (first.invoice_number, first.original_invoice_number) == (" INV-1 ", " INV-0 ")
    assert second.invoice_number == "45"
