"""Write a client's purchase register for one period, in two styles.

- Tally style: a Tally Prime purchase-register export (header rows, real Excel dates,
  numeric amounts). Header names vary by `variant`, so the Phase 2 column mapper is tested.
- Client sheet: the client's own hand-made Excel (title rows, blank rows, a Total row,
  amounts typed as text, mixed date formats, credit notes as negative amounts).

Each writer returns {row_id: Excel row number}.
"""

import random
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from openpyxl.styles import Font

from testdata.invoices import period_dates
from testdata.model import BookRecord, Client
from testdata.writers.xlsx import new_workbook, save_deterministic

Getter = Callable[[BookRecord], Any]


def _mmyyyy(period: str) -> str:
    return f"{period[4:]}{period[:4]}"


def tally_filename(client: Client, period: str) -> str:
    return f"purchase_register_{client.key}_{_mmyyyy(period)}.xlsx"


def sheet_filename(client: Client, period: str) -> str:
    return f"purchase_sheet_{client.key}_{_mmyyyy(period)}.xlsx"


def _vch_type(b: BookRecord) -> str:
    return "Debit Note" if b.doc_type == "credit_note" else "Purchase"


# (header, getter) per variant. Column order differs between variants on purpose.
TALLY_VARIANTS: tuple[tuple[tuple[str, Getter], ...], ...] = (
    (
        ("Date", lambda b: b.invoice_date),
        ("Particulars", lambda b: b.supplier_name),
        ("Voucher Type", _vch_type),
        ("Voucher No.", lambda b: b.voucher_no),
        ("Supplier Invoice No.", lambda b: b.number),
        ("GSTIN/UIN", lambda b: b.supplier_gstin),
        ("Gross Total", lambda b: b.total),
        ("Taxable Value", lambda b: b.taxable_value),
        ("IGST", lambda b: b.igst),
        ("CGST", lambda b: b.cgst),
        ("SGST", lambda b: b.sgst),
        ("Cess", lambda b: b.cess),
    ),
    (
        ("Date", lambda b: b.invoice_date),
        ("Party Name", lambda b: b.supplier_name),
        ("Vch Type", _vch_type),
        ("Vch No.", lambda b: b.voucher_no),
        ("Bill No", lambda b: b.number),
        ("GSTIN", lambda b: b.supplier_gstin),
        ("Value", lambda b: b.taxable_value),
        ("Integrated Tax", lambda b: b.igst),
        ("Central Tax", lambda b: b.cgst),
        ("State Tax", lambda b: b.sgst),
        ("Cess", lambda b: b.cess),
        ("Total", lambda b: b.total),
    ),
    (  # messy: odd names, stray spaces, totals before taxes
        ("Voucher Date", lambda b: b.invoice_date),
        ("Supplier Name ", lambda b: b.supplier_name),
        ("Inv. No.", lambda b: b.number),
        ("Type", _vch_type),
        ("Vch #", lambda b: b.voucher_no),
        ("Party GSTIN", lambda b: b.supplier_gstin),
        ("Invoice Value", lambda b: b.total),
        ("Taxable Amt", lambda b: b.taxable_value),
        ("CGST Amt", lambda b: b.cgst),
        ("SGST Amt", lambda b: b.sgst),
        ("IGST Amt", lambda b: b.igst),
        ("CESS", lambda b: b.cess),
    ),
)
TALLY_HEADER_ROW = 7
_TALLY_DATE_FORMAT = "d-mmm-yy"
_MONEY_FORMAT = "#,##0.00"


def write_tally_register(
    client: Client, period: str, records: list[BookRecord], out_dir: Path, *, variant: int = 0
) -> tuple[Path, dict[str, int]]:
    columns = TALLY_VARIANTS[variant]
    start, end = period_dates(period)
    wb = new_workbook()
    ws = wb.active
    ws.title = "Purchase Register"
    ws["A1"] = client.name
    ws["A1"].font = Font(bold=True, size=12)
    ws["A2"] = f"GSTIN/UIN: {client.gstin}"
    ws["A4"] = "Purchase Register"
    ws["A4"].font = Font(bold=True)
    ws["A5"] = f"{start:%-d-%b-%Y} to {end:%-d-%b-%Y}"
    for col, (header, _) in enumerate(columns, start=1):
        cell = ws.cell(TALLY_HEADER_ROW, col, header)
        cell.font = Font(bold=True)
        ws.column_dimensions[cell.column_letter].width = 26 if col == 2 else 15

    positions: dict[str, int] = {}
    row = TALLY_HEADER_ROW + 1
    for rec in _in_order(client, period, records):
        positions[rec.row_id] = row
        for col, (_, get) in enumerate(columns, start=1):
            cell = ws.cell(row, col, get(rec))
            if isinstance(cell.value, date):
                cell.number_format = _TALLY_DATE_FORMAT
            elif isinstance(cell.value, Decimal):
                cell.number_format = _MONEY_FORMAT
        row += 1
    # Tally puts a grand total line under the register.
    ws.cell(row, 2, "Grand Total").font = Font(bold=True)
    for col, (header, get) in enumerate(columns, start=1):
        if header in {"Date", "Voucher Date", "Voucher No.", "Vch No.", "Vch #"}:
            continue
        values = [get(r) for r in records if r.client_key == client.key and r.period == period]
        if values and all(isinstance(v, Decimal) for v in values):
            ws.cell(row, col, sum(values, Decimal("0.00"))).font = Font(bold=True)

    path = out_dir / tally_filename(client, period)
    save_deterministic(wb, path)
    return path, positions


# ---- Client's own sheet ---------------------------------------------------------------

SHEET_VARIANTS: tuple[tuple[str, ...], ...] = (
    ("S.No", "Bill Date", "Party Name", "GST No", "Bill No", "Amount (before tax)", "CGST",
     "SGST", "IGST", "Cess", "Total Amount"),
    ("Sr", "Inv Date", "Supplier", "GSTIN", "Invoice No", "Basic", "IGST", "CGST", "SGST",
     "Cess", "Net Amt"),
)  # fmt: skip
SHEET_HEADER_ROW = 4

_FIELD_FOR = {
    "Amount (before tax)": "taxable_value", "Basic": "taxable_value",
    "CGST": "cgst", "SGST": "sgst", "IGST": "igst", "Cess": "cess",
    "Total Amount": "total", "Net Amt": "total",
}  # fmt: skip


def indian_grouping(value: Decimal) -> str:
    """1180000.50 -> '11,80,000.50' (lakh/crore grouping)."""
    sign = "-" if value < 0 else ""
    whole, frac = f"{abs(value):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join([*groups, tail])
    return f"{sign}{whole}.{frac}"


def _messy_amount(rng: random.Random, value: Decimal) -> Any:
    roll = rng.random()
    if value == 0 and roll < 0.5:
        return None  # blank instead of zero, as people often leave it
    if roll < 0.55:
        return value  # a real number
    if roll < 0.85:
        return indian_grouping(value)  # "1,18,000.00" typed as text
    return f"₹ {indian_grouping(value)}"


def _messy_date(rng: random.Random, d: date) -> Any:
    roll = rng.random()
    if roll < 0.5:
        return d
    if roll < 0.8:
        return d.strftime("%d-%m-%Y")
    return d.strftime("%d/%m/%y")


def write_client_sheet(
    client: Client,
    period: str,
    records: list[BookRecord],
    out_dir: Path,
    *,
    variant: int = 0,
    seed: int = 0,
) -> tuple[Path, dict[str, int]]:
    headers = SHEET_VARIANTS[variant]
    rng = random.Random(f"sheet:{seed}:{client.key}:{period}")
    start, _ = period_dates(period)
    wb = new_workbook()
    ws = wb.active
    ws.title = start.strftime("%b %y")
    ws["A1"] = f"{client.name} - Purchase details {start:%B %Y}"
    ws["A1"].font = Font(bold=True)
    ws["A2"] = f"GST No: {client.gstin}"
    for col, header in enumerate(headers, start=1):
        cell = ws.cell(SHEET_HEADER_ROW, col, header)
        cell.font = Font(bold=True)
        ws.column_dimensions[cell.column_letter].width = 24 if col == 3 else 14

    ordered = list(_in_order(client, period, records))
    blank_after = set(rng.sample(range(len(ordered)), k=min(2, len(ordered))))
    positions: dict[str, int] = {}
    totals: dict[str, Decimal] = {}
    row = SHEET_HEADER_ROW + 1
    for n, rec in enumerate(ordered, start=1):
        positions[rec.row_id] = row
        sign = Decimal(-1) if rec.doc_type == "credit_note" else Decimal(1)
        values: list[Any] = [n, _messy_date(rng, rec.invoice_date), rec.supplier_name,
                             rec.supplier_gstin, rec.number]  # fmt: skip
        for header in headers[5:]:
            amount = getattr(rec, _FIELD_FOR[header]) * sign
            totals[header] = totals.get(header, Decimal("0.00")) + amount
            values.append(_messy_amount(rng, amount))
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row, col, value)
            if isinstance(value, date):
                cell.number_format = "dd-mm-yyyy"
        row += 1
        if n - 1 in blank_after:
            row += 1  # a blank row in the middle of the data
    row += 1
    ws.cell(row, 3, "Total").font = Font(bold=True)
    for col, header in enumerate(headers[5:], start=6):
        ws.cell(row, col, totals.get(header, Decimal("0.00"))).font = Font(bold=True)

    path = out_dir / sheet_filename(client, period)
    save_deterministic(wb, path)
    return path, positions


def _in_order(client: Client, period: str, records: list[BookRecord]) -> list[BookRecord]:
    mine = [r for r in records if r.client_key == client.key and r.period == period]
    return sorted(mine, key=lambda r: (r.voucher_no, r.row_id))
