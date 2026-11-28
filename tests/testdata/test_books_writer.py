from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

from testdata.invoices import GenConfig, generate_truth
from testdata.model import BookRecord, Truth
from testdata.sides import clean_sides
from testdata.writers.books import (
    SHEET_HEADER_ROW,
    SHEET_VARIANTS,
    TALLY_HEADER_ROW,
    TALLY_VARIANTS,
    indian_grouping,
    write_client_sheet,
    write_tally_register,
)

PERIOD = "202509"


@pytest.fixture(scope="module")
def data() -> tuple[Truth, list[BookRecord]]:
    truth = generate_truth(GenConfig(clients=1, invoices_per_period=60, seed=5))
    _, books = clean_sides(truth)
    return truth, [b for b in books if b.period == PERIOD]


def _parse_amount(value: object) -> Decimal:
    """What Phase 2 must do: numbers, '1,18,000.00', '₹ 500.00', blanks."""
    if value is None:
        return Decimal("0.00")
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    return Decimal(str(value).replace("₹", "").replace(",", "").strip())


def _parse_date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    text = str(value)
    fmt = "%d-%m-%Y" if "-" in text else "%d/%m/%y"
    return datetime.strptime(text, fmt).date()  # noqa: DTZ007 (date only)


@pytest.mark.parametrize("variant", range(len(TALLY_VARIANTS)))
def test_tally_register_round_trips(tmp_path: Path, data: tuple, variant: int) -> None:
    truth, books = data
    client = truth.clients[0]
    path, positions = write_tally_register(client, PERIOD, books, tmp_path, variant=variant)
    assert path.name == "purchase_register_C1_092025.xlsx"
    ws = openpyxl.load_workbook(path).active
    headers = [c.value for c in ws[TALLY_HEADER_ROW]]
    assert headers == [h for h, _ in TALLY_VARIANTS[variant]]
    col = {h: i + 1 for i, h in enumerate(headers)}
    bill_col = col.get("Supplier Invoice No.") or col.get("Bill No") or col["Inv. No."]
    total_col = col.get("Gross Total") or col.get("Total") or col["Invoice Value"]
    assert len(positions) == len(books)
    for rec in books:
        row = positions[rec.row_id]
        assert ws.cell(row, bill_col).value == rec.number
        assert ws.cell(row, 1).value.date() == rec.invoice_date  # a real Excel date
        assert Decimal(str(ws.cell(row, total_col).value)) == rec.total
    grand = ws.max_row
    assert ws.cell(grand, 2).value == "Grand Total"


def test_tally_header_variants_really_differ() -> None:
    headers = [tuple(h for h, _ in v) for v in TALLY_VARIANTS]
    assert len(set(headers)) == len(headers)
    assert "Supplier Invoice No." in headers[0] and "Bill No" in headers[1]


@pytest.mark.parametrize("variant", range(len(SHEET_VARIANTS)))
def test_client_sheet_is_messy_but_recoverable(tmp_path: Path, data: tuple, variant: int) -> None:
    truth, books = data
    client = truth.clients[0]
    path, positions = write_client_sheet(client, PERIOD, books, tmp_path, variant=variant, seed=1)
    ws = openpyxl.load_workbook(path).active
    assert ws["A1"].value.startswith(client.name)  # title row above the header
    headers = [c.value for c in ws[SHEET_HEADER_ROW]]
    assert tuple(headers) == SHEET_VARIANTS[variant]
    col = {h: i + 1 for i, h in enumerate(headers)}
    total_col = col.get("Total Amount") or col["Net Amt"]

    text_amounts = rupee_signs = text_dates = 0
    for rec in books:
        row = positions[rec.row_id]
        raw_total = ws.cell(row, total_col).value
        text_amounts += isinstance(raw_total, str)
        rupee_signs += isinstance(raw_total, str) and "₹" in raw_total
        sign = -1 if rec.doc_type == "credit_note" else 1
        assert _parse_amount(raw_total) == rec.total * sign
        raw_date = ws.cell(row, 2).value
        text_dates += isinstance(raw_date, str)
        assert _parse_date(raw_date) == rec.invoice_date
    assert text_amounts and rupee_signs and text_dates

    data_rows = [r for r in range(SHEET_HEADER_ROW + 1, ws.max_row + 1)]
    blank = [r for r in data_rows if all(c.value is None for c in ws[r])]
    assert len(blank) >= 2  # blank rows inside the data and before the total
    assert ws.cell(ws.max_row, 3).value == "Total"


def test_client_sheet_total_row_is_correct(tmp_path: Path, data: tuple) -> None:
    truth, books = data
    path, _ = write_client_sheet(truth.clients[0], PERIOD, books, tmp_path, seed=1)
    ws = openpyxl.load_workbook(path).active
    expected = sum(
        (b.total * (-1 if b.doc_type == "credit_note" else 1) for b in books), Decimal(0)
    )
    assert Decimal(str(ws.cell(ws.max_row, 11).value)) == expected


def test_book_files_are_reproducible(tmp_path: Path, data: tuple) -> None:
    truth, books = data
    client = truth.clients[0]
    outs = []
    for run in ("a", "b"):
        t, _ = write_tally_register(client, PERIOD, books, tmp_path / run)
        s, _ = write_client_sheet(client, PERIOD, books, tmp_path / run, seed=9)
        outs.append((t.read_bytes(), s.read_bytes()))
    assert outs[0] == outs[1]


@pytest.mark.parametrize(
    ("value", "text"),
    [
        ("0.50", "0.50"),
        ("500", "500.00"),
        ("118000", "1,18,000.00"),
        ("11800000.5", "1,18,00,000.50"),
        ("-1234567", "-12,34,567.00"),
    ],
)
def test_indian_grouping(value: str, text: str) -> None:
    assert indian_grouping(Decimal(value)) == text
