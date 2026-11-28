"""answer_key.csv: one row per document on each side, with where it sits in which file,
the expected match status and the expected partner. Phase 3's evaluation grades the
engine against this file.
"""

import csv
from dataclasses import dataclass
from pathlib import Path

from testdata.errors import Sides
from testdata.model import BookRecord, Gstr2bRecord, Truth

COLUMNS = (
    "row_id",
    "side",
    "client_key",
    "client_gstin",
    "period",
    "file",
    "json_index",
    "xlsx_file",
    "xlsx_sheet",
    "xlsx_row",
    "supplier_gstin",
    "invoice_number",
    "invoice_date",
    "total",
    "expected_status",
    "expected_partner",
    "expected_method",
    "expected_itc",
    "error_type",
    "trap",
    "import_flag",
    "uid",
)


@dataclass(frozen=True)
class Position:
    """Where a row ended up. For 2B: JSON file + document index, and the Excel copy.
    For books: the Excel file + row (json_index unused)."""

    file: str
    json_index: int | None
    xlsx_file: str
    xlsx_sheet: str
    xlsx_row: int


def itc_eligibility(g: Gstr2bRecord) -> str:
    if g.doc_type == "credit_note":
        return "credit_note"
    if not g.itc_available:
        return "not_eligible"
    if g.reverse_charge:
        return "reverse_charge"
    return "eligible"


def answer_key_rows(
    truth: Truth, sides: Sides, positions: dict[str, Position]
) -> list[dict[str, str]]:
    clients = {c.key: c for c in truth.clients}
    rows = []
    records: list[BookRecord | Gstr2bRecord] = [*sides.books, *sides.gstr2b]
    for rec in sorted(records, key=lambda r: r.row_id):
        e = sides.expected[rec.row_id]
        pos = positions[rec.row_id]
        is_2b = isinstance(rec, Gstr2bRecord)
        rows.append(
            {
                "row_id": rec.row_id,
                "side": "gstr2b" if is_2b else "books",
                "client_key": rec.client_key,
                "client_gstin": clients[rec.client_key].gstin,
                "period": rec.return_period if is_2b else rec.period,
                "file": pos.file,
                "json_index": "" if pos.json_index is None else str(pos.json_index),
                "xlsx_file": pos.xlsx_file,
                "xlsx_sheet": pos.xlsx_sheet,
                "xlsx_row": str(pos.xlsx_row),
                "supplier_gstin": rec.supplier_gstin,
                "invoice_number": rec.number,
                "invoice_date": rec.invoice_date.isoformat(),
                "total": f"{rec.total:.2f}",
                "expected_status": e.status.value if e.status else "",
                "expected_partner": e.partner or "",
                "expected_method": e.method.value if e.method else "",
                "expected_itc": itc_eligibility(rec) if is_2b else "",
                "error_type": e.error.value if e.error else "",
                "trap": e.trap.value if e.trap else "",
                "import_flag": e.import_flag.value if e.import_flag else "",
                "uid": rec.uid,
            }
        )
    return rows


def write_answer_key(rows: list[dict[str, str]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def read_answer_key(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))
