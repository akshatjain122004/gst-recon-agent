"""Write a client's GSTR-2B for one return period, as the portal's JSON and Excel.

All field names come from app/importers/gstr2b_fields.py. Each writer returns where every
row ended up (JSON document index / Excel sheet + row), for the answer key.
"""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from openpyxl.styles import Alignment, Font

from app.core.gstin import STATE_CODES
from app.importers import gstr2b_fields as F
from testdata.model import Client, Gstr2bRecord
from testdata.sides import gstr2b_file_order
from testdata.writers.jsonout import dumps
from testdata.writers.xlsx import new_workbook, save_deterministic

GENERATOR_VERSION = "GSTN_2B_V2.0-synthetic"


def mmyyyy(period: str) -> str:
    return f"{period[4:]}{period[:4]}"


def _yn(flag: bool) -> str:
    return F.YES if flag else F.NO


def _dt(d: date) -> str:
    return d.strftime(F.JSON_DATE_FORMAT)


def gstr2b_filename(client: Client, period: str, ext: str) -> str:
    return f"GSTR2B_{client.gstin}_{mmyyyy(period)}.{ext}"


def _generated_on(period: str) -> date:
    year, month = int(period[:4]), int(period[4:])
    return date(year + month // 12, month % 12 + 1, 14)  # 2B is generated on the 14th


def _items_json(rec: Gstr2bRecord) -> list[dict[str, Any]]:
    return [
        {
            F.ITEM_NUMBER: n,
            F.RATE: item.rate,
            F.TAXABLE_VALUE: item.taxable,
            F.IGST: item.igst,
            F.CGST: item.cgst,
            F.SGST: item.sgst,
            F.CESS: item.cess,
        }
        for n, item in enumerate(rec.items, start=1)
    ]


def _doc_json(rec: Gstr2bRecord) -> dict[str, Any]:
    doc: dict[str, Any] = {}
    if rec.section == F.SECTION_CDNR:
        doc[F.NOTE_NUMBER] = rec.number
        doc[F.DOC_TYPE] = F.NOTE_TYPE_CREDIT
        doc[F.SUPPLY_TYPE] = F.SUPPLY_TYPE_REGULAR
    else:
        if rec.section == F.SECTION_B2BA:
            doc[F.ORIGINAL_INVOICE_NUMBER] = rec.original_number
            doc[F.ORIGINAL_INVOICE_DATE] = _dt(rec.original_date) if rec.original_date else None
        doc[F.INVOICE_NUMBER] = rec.number
        doc[F.DOC_TYPE] = F.DOC_TYPE_REGULAR
    doc[F.DATE] = _dt(rec.invoice_date)
    doc[F.VALUE] = rec.total
    doc[F.PLACE_OF_SUPPLY] = rec.place_of_supply
    doc[F.REVERSE_CHARGE] = _yn(rec.reverse_charge)
    doc[F.ITC_AVAILABLE] = _yn(rec.itc_available)
    if rec.itc_reason_code:
        doc[F.ITC_REASON] = rec.itc_reason_code
    doc[F.DIFF_PERCENT] = Decimal("1")
    if rec.irn:
        doc[F.SOURCE_TYPE] = F.SOURCE_E_INVOICE
        doc[F.IRN] = rec.irn
        doc[F.IRN_DATE] = _dt(rec.invoice_date)
    doc[F.ITEMS] = _items_json(rec)
    return doc


def _summary_entry(ctin: str, docs: list[Gstr2bRecord]) -> dict[str, Any]:
    """The supplier's totals in this section, as the file's own cross-check."""
    return {
        F.SUPPLIER_GSTIN: ctin,
        F.TRADE_NAME: docs[0].trade_name,
        F.SUMMARY_TOTAL_DOCS: len(docs),
        F.TAXABLE_VALUE: sum((d.taxable_value for d in docs), Decimal("0.00")),
        F.IGST: sum((d.igst for d in docs), Decimal("0.00")),
        F.CGST: sum((d.cgst for d in docs), Decimal("0.00")),
        F.SGST: sum((d.sgst for d in docs), Decimal("0.00")),
        F.CESS: sum((d.cess for d in docs), Decimal("0.00")),
    }


def build_gstr2b_json(
    client: Client, period: str, records: list[Gstr2bRecord]
) -> tuple[dict[str, Any], dict[str, int]]:
    """Returns the JSON document and {row_id: 1-based document index in file order}."""
    ordered = sorted(records, key=gstr2b_file_order)
    sections: dict[str, dict[str, list[Gstr2bRecord]]] = defaultdict(lambda: defaultdict(list))
    for rec in ordered:
        if rec.client_key != client.key or rec.return_period != period:
            raise ValueError(f"{rec.row_id} does not belong in {client.key} {period}")
        sections[rec.section][rec.supplier_gstin].append(rec)

    positions: dict[str, int] = {}
    docdata: dict[str, Any] = {}
    summary: dict[str, Any] = {}
    for section in (F.SECTION_B2B, F.SECTION_B2BA, F.SECTION_CDNR):
        blocks = []
        for ctin, docs in sections.get(section, {}).items():
            first = docs[0]
            list_key = F.NOTES if section == F.SECTION_CDNR else F.INVOICES
            for rec in docs:
                positions[rec.row_id] = len(positions) + 1
            blocks.append(
                {
                    F.SUPPLIER_GSTIN: ctin,
                    F.TRADE_NAME: first.trade_name,
                    F.SUPPLIER_FILING_DATE: _dt(first.supplier_filing_date),
                    F.SUPPLIER_PERIOD: mmyyyy(first.supplier_period),
                    list_key: [_doc_json(rec) for rec in docs],
                }
            )
        if blocks:
            docdata[section] = blocks
            summary[section] = [
                _summary_entry(ctin, docs) for ctin, docs in sections[section].items()
            ]

    doc = {
        F.ROOT_DATA: {
            F.GSTIN: client.gstin,
            F.RETURN_PERIOD: mmyyyy(period),
            F.VERSION: GENERATOR_VERSION,
            F.GENERATED_DATE: _dt(_generated_on(period)),
            F.DOCDATA: docdata,
            F.SUMMARY: summary,
        }
    }
    return doc, positions


def write_gstr2b_json(
    client: Client, period: str, records: list[Gstr2bRecord], out_dir: Path
) -> tuple[Path, dict[str, int]]:
    doc, positions = build_gstr2b_json(client, period, records)
    path = out_dir / gstr2b_filename(client, period, "json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps(doc) + "\n", encoding="utf-8")
    return path, positions


# ---- Excel ----------------------------------------------------------------------------


def _xlsx_rows(rec: Gstr2bRecord) -> list[list[Any]]:
    """One row per item (rate), as the portal Excel does; document fields repeat."""
    xd = F.XLSX_DATE_FORMAT
    rows = []
    for item in rec.items:
        if rec.section == F.SECTION_CDNR:
            head = [
                rec.supplier_gstin,
                rec.trade_name,
                rec.number,
                F.XLSX_NOTE_TYPE_LABELS[F.NOTE_TYPE_CREDIT],
                F.XLSX_INVOICE_TYPE_REGULAR,
                rec.invoice_date.strftime(xd),
                rec.total,
            ]
        else:
            head = [
                rec.supplier_gstin,
                rec.trade_name,
                rec.number,
                F.XLSX_INVOICE_TYPE_REGULAR,
                rec.invoice_date.strftime(xd),
                rec.total,
            ]
        reason = F.ITC_REASONS[rec.itc_reason_code]["portal"] if rec.itc_reason_code else ""
        tail = [
            STATE_CODES[rec.place_of_supply],
            F.XLSX_YES if rec.reverse_charge else F.XLSX_NO,
            item.rate,
            item.taxable,
            item.igst,
            item.cgst,
            item.sgst,
            item.cess,
            mmyyyy(rec.supplier_period),
            rec.supplier_filing_date.strftime(xd),
            F.XLSX_YES if rec.itc_available else F.XLSX_NO,
            reason,
            "",
            F.SOURCE_E_INVOICE if rec.irn else "",
            rec.irn or "",
            rec.invoice_date.strftime(xd) if rec.irn else "",
        ]
        extra = []
        if rec.section == F.SECTION_B2BA:
            extra = [
                rec.original_number,
                rec.original_date.strftime(xd) if rec.original_date else "",
            ]
        rows.append(extra + head + tail)
    return rows


def write_gstr2b_xlsx(
    client: Client, period: str, records: list[Gstr2bRecord], out_dir: Path
) -> tuple[Path, dict[str, tuple[str, int]]]:
    """Returns the path and {row_id: (sheet, first Excel row of the document)}."""
    ordered = sorted(records, key=gstr2b_file_order)
    wb = new_workbook()
    readme = wb.active
    readme.title = F.XLSX_SHEET_README
    readme["A1"] = "Goods and Services Tax - GSTR-2B (synthetic test data)"
    readme["A1"].font = Font(bold=True)
    readme["A3"], readme["B3"] = F.XLSX_README_GSTIN, client.gstin
    readme["A4"], readme["B4"] = F.XLSX_README_PERIOD, mmyyyy(period)

    layouts = {
        F.SECTION_B2B: (F.XLSX_SHEET_B2B, F.XLSX_B2B_COLUMNS),
        F.SECTION_B2BA: (F.XLSX_SHEET_B2BA, F.XLSX_B2BA_EXTRA_COLUMNS + F.XLSX_B2B_COLUMNS),
        F.SECTION_CDNR: (F.XLSX_SHEET_CDNR, F.XLSX_CDNR_COLUMNS),
    }
    positions: dict[str, tuple[str, int]] = {}
    for section, (title, columns) in layouts.items():
        ws = wb.create_sheet(title)
        ws["A1"] = f"Taxable inward supplies received from registered persons ({title})"
        ws["A1"].font = Font(bold=True)
        ws["A2"] = f"GSTIN: {client.gstin}    Tax period: {mmyyyy(period)}"
        group_row, header_row = F.XLSX_HEADER_ROWS
        last_group = None
        for col, (header, group) in enumerate(columns, start=1):
            if group and group != last_group:
                ws.cell(group_row, col, group).font = Font(bold=True)
            last_group = group or None
            cell = ws.cell(header_row, col, header)
            cell.font = Font(bold=True)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            ws.column_dimensions[cell.column_letter].width = max(12, min(len(header) + 2, 28))
        row = F.XLSX_FIRST_DATA_ROW
        for rec in (r for r in ordered if r.section == section):
            positions[rec.row_id] = (title, row)
            for values in _xlsx_rows(rec):
                for col, value in enumerate(values, start=1):
                    ws.cell(row, col, value)
                row += 1
        ws.freeze_panes = ws.cell(F.XLSX_FIRST_DATA_ROW, 3)

    path = out_dir / gstr2b_filename(client, period, "xlsx")
    save_deterministic(wb, path)
    return path, positions
