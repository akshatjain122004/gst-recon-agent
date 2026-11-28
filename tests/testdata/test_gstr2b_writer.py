import json
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

from app.importers import gstr2b_fields as F
from testdata.invoices import GenConfig, generate_truth
from testdata.model import Gstr2bRecord, Truth
from testdata.sides import clean_sides
from testdata.writers.gstr2b import write_gstr2b_json, write_gstr2b_xlsx
from testdata.writers.jsonout import dumps

PERIOD = "202510"


@pytest.fixture(scope="module")
def data() -> tuple[Truth, list[Gstr2bRecord]]:
    truth = generate_truth(GenConfig(clients=1, invoices_per_period=80, seed=3))
    gstr2b, _ = clean_sides(truth)
    recs = [g for g in gstr2b if g.return_period == PERIOD]
    # Add one amendment so every section is exercised.
    amended = replace(
        next(r for r in recs if r.section == "b2b"),
        row_id="G-C1-202510-9999",
        uid="amend-1",
        number="INV-AMENDED-1",
        original_number="INV-ORIG-1",
        original_date=date(2025, 9, 20),
    )
    return truth, [*recs, amended]


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)


def test_json_shape_and_values(tmp_path: Path, data: tuple) -> None:
    truth, recs = data
    client = truth.clients[0]
    path, positions = write_gstr2b_json(client, PERIOD, recs, tmp_path)
    assert path.name == f"GSTR2B_{client.gstin}_102025.json"
    root = _load(path)[F.ROOT_DATA]
    assert root[F.GSTIN] == client.gstin
    assert root[F.RETURN_PERIOD] == "102025"
    docdata = root[F.DOCDATA]
    assert set(docdata) == {F.SECTION_B2B, F.SECTION_B2BA, F.SECTION_CDNR}

    by_number = {r.number: r for r in recs}
    seen = 0
    for section, list_key, num_key in (
        (F.SECTION_B2B, F.INVOICES, F.INVOICE_NUMBER),
        (F.SECTION_B2BA, F.INVOICES, F.INVOICE_NUMBER),
        (F.SECTION_CDNR, F.NOTES, F.NOTE_NUMBER),
    ):
        for block in docdata[section]:
            assert len(block[F.SUPPLIER_GSTIN]) == 15
            assert len(block[F.SUPPLIER_PERIOD]) == 6
            for doc in block[list_key]:
                seen += 1
                rec = by_number[doc[num_key]]
                assert positions[rec.row_id] == seen
                assert doc[F.DATE] == rec.invoice_date.strftime("%d-%m-%Y")
                assert doc[F.VALUE] == rec.total and isinstance(doc[F.VALUE], Decimal)
                assert doc[F.ITC_AVAILABLE] in ("Y", "N")
                assert doc[F.REVERSE_CHARGE] in ("Y", "N")
                assert "itcavl" not in doc[F.ITEMS][0]  # invoice level, not item level
                txval = sum(Decimal(i[F.TAXABLE_VALUE]) for i in doc[F.ITEMS])
                assert txval == rec.taxable_value
                if doc[F.ITC_AVAILABLE] == "N":
                    assert doc[F.ITC_REASON] in F.ITC_REASONS
    assert seen == len(recs) == len(positions)
    b2ba = docdata[F.SECTION_B2BA][0][F.INVOICES][0]
    assert (b2ba[F.ORIGINAL_INVOICE_NUMBER], b2ba[F.ORIGINAL_INVOICE_DATE]) == (
        "INV-ORIG-1",
        "20-09-2025",
    )


def test_json_amounts_keep_paise_exactly(tmp_path: Path, data: tuple) -> None:
    truth, recs = data
    path, _ = write_gstr2b_json(truth.clients[0], PERIOD, recs, tmp_path)
    text = path.read_text()
    assert "e+" not in text.lower() and "e-0" not in text.lower()
    item = _load(path)[F.ROOT_DATA][F.DOCDATA][F.SECTION_B2B][0][F.INVOICES][0][F.ITEMS][0]
    assert item[F.TAXABLE_VALUE].as_tuple().exponent == -2


def test_rejects_records_from_another_period(tmp_path: Path, data: tuple) -> None:
    truth, recs = data
    with pytest.raises(ValueError, match="does not belong"):
        write_gstr2b_json(truth.clients[0], "202509", recs, tmp_path)


def test_xlsx_opens_with_expected_headers_and_rows(tmp_path: Path, data: tuple) -> None:
    truth, recs = data
    path, positions = write_gstr2b_xlsx(truth.clients[0], PERIOD, recs, tmp_path)
    wb = openpyxl.load_workbook(path)
    assert wb.sheetnames == ["Read me", F.XLSX_SHEET_B2B, F.XLSX_SHEET_B2BA, F.XLSX_SHEET_CDNR]
    ws = wb[F.XLSX_SHEET_B2B]
    header = [c.value for c in ws[F.XLSX_HEADER_ROWS[1]]]
    assert header == [h for h, _ in F.XLSX_B2B_COLUMNS]
    b2b = [r for r in recs if r.section == "b2b"]
    data_rows = ws.max_row - F.XLSX_FIRST_DATA_ROW + 1
    assert data_rows == sum(len(r.items) for r in b2b)  # one row per rate
    for rec in b2b:
        sheet, row = positions[rec.row_id]
        assert sheet == F.XLSX_SHEET_B2B
        assert ws.cell(row, 3).value == rec.number
        assert Decimal(str(ws.cell(row, 10).value)) == rec.items[0].taxable
    cdnr = wb[F.XLSX_SHEET_CDNR]
    assert [c.value for c in cdnr[6]] == [h for h, _ in F.XLSX_CDNR_COLUMNS]


def test_files_are_byte_for_byte_reproducible(tmp_path: Path, data: tuple) -> None:
    truth, recs = data
    client = truth.clients[0]
    outputs = []
    for run in ("a", "b"):
        j, _ = write_gstr2b_json(client, PERIOD, recs, tmp_path / run)
        x, _ = write_gstr2b_xlsx(client, PERIOD, recs, tmp_path / run)
        outputs.append((j.read_bytes(), x.read_bytes()))
    assert outputs[0] == outputs[1]


def test_json_writer_refuses_floats_and_handles_escapes() -> None:
    with pytest.raises(TypeError, match="float"):
        dumps({"val": 1.5})
    with pytest.raises(ValueError, match="cannot write"):
        dumps(Decimal("NaN"))
    text = dumps({"a": 'He said "hi"\\\n', "b": [], "c": {}, "d": None, "e": True, "f": 3})
    assert json.loads(text) == {
        "a": 'He said "hi"\\\n',
        "b": [],
        "c": {},
        "d": None,
        "e": True,
        "f": 3,
    }
