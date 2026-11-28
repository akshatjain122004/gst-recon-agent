"""GSTR-2B JSON parser: unit cases on inline JSON, plus the 2.1 'Done when' check on the
standard datasets."""

import json
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.db.enums import DocumentType
from app.importers import gstr2b_fields as F
from app.importers.gstr2b_json import parse_gstr2b_json
from testdata.answer_key import read_answer_key
from testdata.dataset import DATASETS_DIR, STANDARD

RECIPIENT = "27AAPFU0939F1ZV"
SUPPLIER = "29AAGCB7383J1Z4"


def _doc(**over: object) -> dict:
    doc = {
        "inum": "INV/25-26/0045",
        "typ": "R",
        "dt": "05-10-2025",
        "val": "11800.00",
        "pos": "27",
        "rev": "N",
        "itcavl": "Y",
        "diffprcnt": 1,
        "items": [
            {"num": 1, "rt": 18, "txval": "10000.00", "igst": "1800.00", "cgst": 0, "sgst": 0,
             "cess": 0},
        ],
    }  # fmt: skip
    doc.update(over)
    return doc


def _file(sections: dict, summary: dict | None = None) -> str:
    data: dict = {
        "gstin": RECIPIENT,
        "rtnprd": "102025",
        "version": "test",
        "gendt": "14-11-2025",
        "docdata": sections,
    }
    if summary is not None:
        data["cpsumm"] = summary
    # Amounts as JSON numbers, written from strings so no float is ever involved.
    return re.sub(r'"(-?\d+\.\d+)"', r"\1", json.dumps({"data": data}))


def _b2b(*docs: dict, ctin: str = SUPPLIER) -> dict:
    return {
        "b2b": [
            {"ctin": ctin, "trdnm": "ACME", "supfildt": "11-11-2025", "supprd": "102025",
             "inv": list(docs)},
        ]
    }  # fmt: skip


def test_one_invoice_parses_to_one_row_with_decimals() -> None:
    result = parse_gstr2b_json(_file(_b2b(_doc())))
    assert result.issues == []
    assert result.recipient_gstin == RECIPIENT
    assert result.return_period == "202510"
    (row,) = result.rows
    assert row.position == 1
    assert row.section == "b2b"
    assert row.document_type is DocumentType.INVOICE
    assert row.supplier_gstin == SUPPLIER
    assert row.supplier_period == "202510"
    assert row.supplier_filing_date == date(2025, 11, 11)
    assert row.invoice_number == "INV/25-26/0045"
    assert row.invoice_date == date(2025, 10, 5)
    assert row.invoice_value == Decimal("11800.00")
    assert row.taxable_value == Decimal("10000.00")
    assert row.igst == Decimal("1800.00")
    assert row.cgst == row.sgst == row.cess == Decimal("0.00")
    assert row.itc_available is True
    assert row.reverse_charge is False
    assert row.place_of_supply == "27"
    assert row.diff_percent == Decimal("1")
    for amount in (row.invoice_value, row.taxable_value, row.igst, row.items[0].rate):
        assert type(amount) is Decimal


def test_amounts_never_pass_through_float() -> None:
    # 0.1 + 0.2 style values: exact as Decimal, wrong as float.
    doc = _doc(val=None, items=[])
    text = (
        _file(_b2b(doc))
        .replace('"val": null', '"val": 0.30')
        .replace(
            '"items": []',
            '"items": [{"num": 1, "rt": 0, "txval": 0.1, "igst": 0, "cgst": 0, "sgst": 0, '
            '"cess": 0}, {"num": 2, "rt": 0, "txval": 0.2, "igst": 0, "cgst": 0, "sgst": 0, '
            '"cess": 0}]',
        )
    )
    (row,) = parse_gstr2b_json(text).rows
    assert row.taxable_value == Decimal("0.30")
    assert row.invoice_value == Decimal("0.30")


def test_items_are_summed_to_invoice_level() -> None:
    items = [
        {"num": 1, "rt": 18, "txval": "10000.00", "igst": 0, "cgst": "900.00", "sgst": "900.00",
         "cess": 0},
        {"num": 2, "rt": 5, "txval": "500.00", "igst": 0, "cgst": "12.50", "sgst": "12.50",
         "cess": 0},
    ]  # fmt: skip
    (row,) = parse_gstr2b_json(_file(_b2b(_doc(items=items)))).rows
    assert row.taxable_value == Decimal("10500.00")
    assert row.cgst == row.sgst == Decimal("912.50")
    assert row.rates == (Decimal("18"), Decimal("5"))


def test_credit_and_debit_notes_carry_document_type_and_itc_sign() -> None:
    note = {k: v for k, v in _doc().items() if k != "inum"}
    sections = {
        "cdnr": [
            {"ctin": SUPPLIER, "trdnm": "ACME", "supfildt": "11-11-2025", "supprd": "102025",
             "nt": [{**note, "ntnum": "CN-1", "typ": "C", "suptyp": "R"},
                    {**note, "ntnum": "DN-1", "typ": "D", "suptyp": "R"}]},
        ]
    }  # fmt: skip
    credit, debit = parse_gstr2b_json(_file(sections)).rows
    assert (credit.section, credit.document_type) == ("cdnr", DocumentType.CREDIT_NOTE)
    assert credit.invoice_number == "CN-1"
    assert credit.itc_sign == -1
    assert credit.igst == Decimal("1800.00")  # stored positive; the sign lives in itc_sign
    assert debit.document_type is DocumentType.DEBIT_NOTE
    assert debit.itc_sign == 1


def test_amendments_keep_original_number_and_date() -> None:
    doc = _doc(oinum="INV/25-26/0040", oidt="28-09-2025")
    sections = {"b2ba": _b2b(doc)["b2b"]}
    (row,) = parse_gstr2b_json(_file(sections)).rows
    assert row.section == "b2ba"
    assert row.original_invoice_number == "INV/25-26/0040"
    assert row.original_invoice_date == date(2025, 9, 28)


def test_positions_run_across_sections_in_file_order() -> None:
    note = {**{k: v for k, v in _doc().items() if k != "inum"}, "ntnum": "CN-1", "typ": "C"}
    sections = {
        **_b2b(_doc(inum="A1"), _doc(inum="A2")),
        "b2ba": _b2b(_doc(inum="A3", oinum="A0", oidt="01-09-2025"))["b2b"],
        "cdnr": [{"ctin": SUPPLIER, "trdnm": "ACME", "supfildt": "11-11-2025",
                  "supprd": "102025", "nt": [note]}],
    }  # fmt: skip
    rows = parse_gstr2b_json(_file(sections)).rows
    assert [(r.position, r.invoice_number) for r in rows] == [
        (1, "A1"), (2, "A2"), (3, "A3"), (4, "CN-1"),
    ]  # fmt: skip


def test_itc_reason_and_reverse_charge() -> None:
    (row,) = parse_gstr2b_json(_file(_b2b(_doc(itcavl="N", rsn="P", rev="Y")))).rows
    assert row.itc_available is False
    assert row.itc_reason == "P"
    assert row.reverse_charge is True


def test_unknown_itc_flag_is_flagged_and_treated_as_not_available() -> None:
    result = parse_gstr2b_json(_file(_b2b(_doc(itcavl="T"))))
    (row,) = result.rows
    assert row.itc_available is False
    assert [(i.position, i.field, i.severity) for i in result.issues] == [
        (1, F.ITC_AVAILABLE, "warning")
    ]


def test_bad_document_is_flagged_with_its_position_never_dropped_silently() -> None:
    result = parse_gstr2b_json(_file(_b2b(_doc(inum="A1"), _doc(inum="A2", dt="2025-10-05"),
                                          _doc(inum="A3"))))  # fmt: skip
    assert [r.invoice_number for r in result.rows] == ["A1", "A3"]
    assert [r.position for r in result.rows] == [1, 3]
    (issue,) = result.issues
    assert (issue.position, issue.field, issue.severity) == (2, F.DATE, "error")
    assert "b2b[0].inv[1]" in issue.location
    assert result.documents_read == 3


def test_missing_items_is_an_error() -> None:
    result = parse_gstr2b_json(_file(_b2b(_doc(items=[]))))
    assert result.rows == []
    assert [i.field for i in result.issues] == [F.ITEMS]


def test_float_typed_strings_and_junk_amounts_are_flagged() -> None:
    result = parse_gstr2b_json(_file(_b2b(_doc(val="12,000"))))
    assert result.rows == []
    assert [i.field for i in result.issues] == [F.VALUE]


def test_not_a_2b_file() -> None:
    result = parse_gstr2b_json('{"hello": 1}')
    assert result.rows == []
    assert [i.severity for i in result.issues] == ["error"]
    result = parse_gstr2b_json("not json")
    assert [i.severity for i in result.issues] == ["error"]


def _summary(ttldocs: int, igst: str) -> dict:
    return {"b2b": [{"ctin": SUPPLIER, "trdnm": "ACME", "ttldocs": ttldocs, "txval": "10000.00",
                     "igst": igst, "cgst": 0, "sgst": 0, "cess": 0}]}  # fmt: skip


def test_row_totals_checked_against_the_files_own_summary() -> None:
    result = parse_gstr2b_json(_file(_b2b(_doc()), summary=_summary(1, "1800.00")))
    assert result.summary_checked is True
    assert result.issues == []


def test_summary_disagreement_is_reported() -> None:
    result = parse_gstr2b_json(_file(_b2b(_doc()), summary=_summary(2, "1799.00")))
    assert len(result.rows) == 1  # the rows still load; the file is flagged
    assert sorted(i.field for i in result.issues) == sorted([F.SUMMARY_TOTAL_DOCS, F.IGST])
    assert all(i.position is None and i.severity == "error" for i in result.issues)


def test_supplier_missing_from_summary_is_reported() -> None:
    result = parse_gstr2b_json(_file(_b2b(_doc(), ctin=RECIPIENT), summary=_summary(1, "1800.00")))
    assert {i.field for i in result.issues} == {F.SUPPLIER_GSTIN, F.SUMMARY_TOTAL_DOCS,
                                                F.TAXABLE_VALUE, F.IGST}  # fmt: skip


def test_no_summary_means_not_checked() -> None:
    result = parse_gstr2b_json(_file(_b2b(_doc())))
    assert result.summary_checked is False


# ---- 2.1 'Done when': every synthetic 2B file loads and agrees with its own totals --------


def _json_files() -> list[tuple[str, Path]]:
    files = []
    for name in STANDARD:
        manifest = json.loads((DATASETS_DIR / name / "manifest.json").read_text())
        for client in manifest["clients"]:
            for f in client["files"].values():
                files.append((name, DATASETS_DIR / name / f["gstr2b_json"]))
    return files


@pytest.fixture(scope="module")
def answer_keys() -> dict[str, dict[tuple[str, int], dict[str, str]]]:
    keys: dict[str, dict[tuple[str, int], dict[str, str]]] = defaultdict(dict)
    for name in STANDARD:
        for r in read_answer_key(DATASETS_DIR / name / "answer_key.csv"):
            if r["json_index"]:
                keys[name][(r["file"], int(r["json_index"]))] = r
    return keys


@pytest.mark.parametrize(("name", "path"), _json_files(), ids=lambda v: str(v)[-30:])
def test_standard_2b_files_load_and_match_their_own_totals(
    name: str, path: Path, answer_keys: dict
) -> None:
    result = parse_gstr2b_json(path.read_text(encoding="utf-8"))
    assert result.issues == []
    assert result.summary_checked is True
    assert result.documents_read == len(result.rows)

    rel = str(path.relative_to(DATASETS_DIR / name))
    expected = {pos: r for (f, pos), r in answer_keys[name].items() if f == rel}
    assert sorted(expected) == [r.position for r in result.rows]
    for row in result.rows:
        key = expected[row.position]
        assert row.supplier_gstin == key["supplier_gstin"]
        assert row.invoice_number == key["invoice_number"]
        assert row.invoice_date.isoformat() == key["invoice_date"]
        assert row.invoice_value == Decimal(key["total"])


def test_document_numbers_kept_as_typed() -> None:
    sections = {"b2ba": _b2b(_doc(inum=" INV-1 ", oinum=" INV-0 ", oidt="28-09-2025"))["b2b"]}
    (row,) = parse_gstr2b_json(_file(sections)).rows
    assert (row.invoice_number, row.original_invoice_number) == (" INV-1 ", " INV-0 ")


def test_blank_document_number_is_an_error() -> None:
    result = parse_gstr2b_json(_file(_b2b(_doc(inum="   "))))
    assert result.rows == []
    assert [i.field for i in result.issues] == [F.INVOICE_NUMBER]
