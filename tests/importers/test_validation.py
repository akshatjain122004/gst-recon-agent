"""Validation report: one test per check on hand-built rows, plus the 2.4 'Done when' check
(every planted data-quality error in the standard datasets appears in the report)."""

import json
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.db.enums import DocumentType
from app.importers.column_mapping import confirm_mapping, propose_mapping, read_workbook
from app.importers.gstr2b_excel import parse_gstr2b_xlsx
from app.importers.gstr2b_json import parse_gstr2b_json
from app.importers.gstr2b_model import Gstr2bFile, Gstr2bItem, Gstr2bRow, ParseIssue
from app.importers.purchase_fields import BookField
from app.importers.purchase_register import BookRow, BooksFile, parse_purchase_register
from app.importers.validation import MESSAGES, ImportReport, validate_books, validate_gstr2b
from testdata.answer_key import read_answer_key
from testdata.dataset import DATASETS_DIR, STANDARD
from testdata.gstin import make_gstin

CLIENT = make_gstin("27", "AAPFU0939F")  # Maharashtra
LOCAL = make_gstin("27", "AAGCB7383J")
OUTSIDE = make_gstin("29", "AAGCB7383J")  # Karnataka
PERIOD = "202510"
D = Decimal


def _book(n: int = 1, **over: Any) -> BookRow:
    values: dict[str, Any] = {
        "source_row": 4 + n,
        "supplier_gstin": LOCAL,
        "supplier_name": "ACME",
        "invoice_number": f"INV-{n}",
        "invoice_date": date(2025, 10, 5),
        "voucher_no": None,
        "voucher_type": None,
        "document_type": DocumentType.INVOICE,
        "taxable_value": D("1000.00"),
        "igst": D("0.00"),
        "cgst": D("90.00"),
        "sgst": D("90.00"),
        "cess": D("0.00"),
        "total": D("1180.00"),
    }
    values.update(over)
    return BookRow(**values)


def _books(*rows: BookRow, period: str = PERIOD) -> ImportReport:
    parsed = BooksFile(
        sheet="s",
        header_row=4,
        rows=list(rows),
        issues=[],
        rows_read=len(rows),
        total_row_checked=False,
    )
    return validate_books(parsed, client_gstin=CLIENT, period=period)


def _codes(report: ImportReport) -> list[tuple[int | None, str]]:
    return [(i.position, i.code) for i in report.issues]


def test_clean_rows_have_no_issues() -> None:
    report = _books(
        _book(1), _book(2, supplier_gstin=OUTSIDE, igst=D("180.00"), cgst=D("0.00"), sgst=D("0.00"))
    )
    assert report.issues == []
    assert (report.rows_read, report.rows_loaded, report.rows_valid) == (2, 2, 2)
    assert report.ok


def test_invalid_gstin_is_an_error_and_excludes_the_row_from_matching() -> None:
    typo = LOCAL[:5] + ("X" if LOCAL[5] != "X" else "Y") + LOCAL[6:]
    report = _books(_book(1), _book(2, supplier_gstin=typo))
    assert _codes(report) == [(6, "invalid_gstin")]
    (issue,) = report.issues
    assert issue.severity == "error" and "checksum" in issue.message
    assert issue.message_hi and "GSTIN" in issue.message_hi
    assert (report.rows_valid, report.excluded_positions) == (1, [6])
    assert not report.ok


def test_missing_gstin_is_a_warning() -> None:
    assert _codes(_books(_book(supplier_gstin=None))) == [(5, "no_gstin")]


def test_cgst_must_equal_sgst() -> None:
    report = _books(_book(cgst=D("90.00"), sgst=D("89.00"), total=D("1179.00")))
    assert _codes(report) == [(5, "cgst_sgst_unequal")]


def test_rate_check_uses_the_rates_valid_on_the_invoice_date() -> None:
    twelve = {"cgst": D("60.00"), "sgst": D("60.00"), "total": D("1120.00")}
    assert _books(_book(invoice_date=date(2025, 9, 10), **twelve), period="202509").issues == []
    late = _books(_book(invoice_date=date(2025, 10, 5), **twelve))
    assert _codes(late) == [(5, "invalid_rate")]
    assert "12%" in late.issues[0].message


def test_removed_rate_warning_names_where_it_is_still_legal() -> None:
    """Interim answers D1/D2: a warning, never a block; staff check the bill's HSN/SAC."""
    twelve = {"cgst": D("60.00"), "sgst": D("60.00"), "total": D("1120.00")}
    late = _books(_book(invoice_date=date(2025, 10, 5), **twelve))
    assert "construction" in late.issues[0].message
    assert "निर्माण" in late.issues[0].message_hi
    pan = {"cgst": D("140.00"), "sgst": D("140.00"), "total": D("1280.00")}
    oct25 = _books(_book(invoice_date=date(2025, 10, 5), **pan))
    assert _codes(oct25) == [(5, "invalid_rate")] and "tobacco" in oct25.issues[0].message
    feb26 = _books(_book(invoice_date=date(2026, 2, 5), **pan), period="202602")
    assert "tobacco" not in feb26.issues[0].message


def test_blend_near_a_removed_rate_is_not_called_that_rate() -> None:
    # 18% + 5% lines that blend to 12.05%: within a rupee of 12%, but not a 12% bill.
    blend = _book(taxable_value=D("1301.31"), cgst=D("78.40"), sgst=D("78.39"), total=D("1458.00"))
    assert [c for _, c in _codes(_books(blend))] == ["cgst_sgst_unequal"]


def test_blended_rates_are_not_flagged_but_impossible_ones_are() -> None:
    # 600 @ 18% + 400 @ 5% = 128 tax on 1000: no single rate, but a normal two-rate bill.
    blend = _book(cgst=D("64.00"), sgst=D("64.00"), total=D("1128.00"))
    assert _books(blend).issues == []
    too_high = _book(cgst=D("250.00"), sgst=D("250.00"), total=D("1500.00"))
    assert _codes(_books(too_high)) == [(5, "unusual_rate")]


def test_tax_type_must_fit_the_states() -> None:
    igst_local = _book(1, igst=D("180.00"), cgst=D("0.00"), sgst=D("0.00"))
    local_outside = _book(2, supplier_gstin=OUTSIDE)
    both = _book(3, igst=D("10.00"), cgst=D("85.00"), sgst=D("85.00"))
    assert _codes(_books(igst_local, local_outside, both)) == [
        (5, "igst_on_intra_state"),
        (6, "local_tax_on_inter_state"),
        (7, "igst_and_local_tax"),
    ]


def test_date_outside_period_is_a_warning() -> None:
    report = _books(_book(invoice_date=date(2025, 9, 30)))
    assert _codes(report) == [(5, "date_outside_period")]
    assert report.rows_valid == 1


def test_total_must_equal_taxable_plus_taxes_within_a_rupee() -> None:
    assert _books(_book(total=D("1181.00"))).issues == []
    assert _codes(_books(_book(total=D("1185.00")))) == [(5, "total_mismatch")]
    # Total = taxable: how a reverse-charge bill looks; listed so staff can confirm.
    assert _codes(_books(_book(total=D("1000.00")))) == [(5, "total_excludes_tax")]


def test_exact_duplicates_point_at_the_first_row() -> None:
    report = _books(_book(1), _book(2, invoice_number="INV-1"), _book(3))
    (issue,) = report.issues
    assert (issue.position, issue.code) == (6, "exact_duplicate")
    assert "row 5" in issue.message
    # Different amount: not an exact duplicate (matching decides what it is).
    assert _books(_book(1), _book(2, invoice_number="INV-1", total=D("1181.00"))).issues == []


def test_parse_and_validation_issues_come_out_in_row_order() -> None:
    blank = ParseIssue(
        severity="warning",
        code="non_invoice_row",
        position=9,
        location="row 9",
        field=None,
        message="blank row",
    )
    parsed = BooksFile(
        sheet="s",
        header_row=4,
        rows=[_book(1), _book(9, supplier_gstin=None)],
        issues=[blank],
        rows_read=3,
        total_row_checked=False,
    )
    report = validate_books(parsed, client_gstin=CLIENT, period=PERIOD)
    assert _codes(report) == [(9, "non_invoice_row"), (13, "no_gstin")]
    assert report.counts == {"non_invoice_row": 1, "no_gstin": 1}


def _g(n: int = 1, **over: Any) -> Gstr2bRow:
    values: dict[str, Any] = {
        "position": n,
        "section": "b2b",
        "document_type": DocumentType.INVOICE,
        "supplier_gstin": OUTSIDE,
        "trade_name": "ACME",
        "supplier_period": PERIOD,
        "supplier_filing_date": date(2025, 11, 11),
        "invoice_number": f"INV-{n}",
        "invoice_date": date(2025, 10, 5),
        "invoice_value": D("1180.00"),
        "place_of_supply": "27",
        "reverse_charge": False,
        "itc_available": True,
        "itc_reason": None,
        "diff_percent": D("1"),
        "source_type": None,
        "irn": None,
        "items": (
            Gstr2bItem(
                rate=D("18"),
                taxable_value=D("1000.00"),
                igst=D("180.00"),
                cgst=D("0.00"),
                sgst=D("0.00"),
                cess=D("0.00"),
            ),
        ),
        "taxable_value": D("1000.00"),
        "igst": D("180.00"),
        "cgst": D("0.00"),
        "sgst": D("0.00"),
        "cess": D("0.00"),
    }
    values.update(over)
    return Gstr2bRow(**values)


def _2b(*rows: Gstr2bRow, gstin: str = CLIENT, period: str = PERIOD) -> ImportReport:
    parsed = Gstr2bFile(
        recipient_gstin=gstin,
        return_period=period,
        rows=list(rows),
        issues=[],
        documents_read=len(rows),
        summary_checked=True,
    )
    return validate_gstr2b(parsed, client_gstin=CLIENT, period=PERIOD)


def test_2b_clean_and_earlier_invoice() -> None:
    assert _2b(_g()).issues == []
    report = _2b(_g(invoice_date=date(2025, 8, 20)))
    assert _codes(report) == [(1, "date_outside_period")]


def test_2b_rate_lines_checked_against_their_own_rate() -> None:
    bad_rate = Gstr2bItem(
        rate=D("12"),
        taxable_value=D("1000.00"),
        igst=D("120.00"),
        cgst=D("0.00"),
        sgst=D("0.00"),
        cess=D("0.00"),
    )
    wrong_tax = Gstr2bItem(
        rate=D("18"),
        taxable_value=D("1000.00"),
        igst=D("170.00"),
        cgst=D("0.00"),
        sgst=D("0.00"),
        cess=D("0.00"),
    )
    report = _2b(
        _g(1, items=(bad_rate,), igst=D("120.00"), invoice_value=D("1120.00")),
        _g(2, items=(wrong_tax,), igst=D("170.00"), invoice_value=D("1170.00")),
    )
    assert _codes(report) == [(1, "invalid_rate"), (2, "tax_not_matching_rate")]


def test_2b_uses_place_of_supply_for_the_tax_type() -> None:
    # Hotel in Karnataka, POS Karnataka: CGST+SGST is right for the supplier (2B blocks
    # the ITC itself with rsn P), so no tax-type warning on the 2B side.
    local = Gstr2bItem(
        rate=D("5"),
        taxable_value=D("1000.00"),
        igst=D("0.00"),
        cgst=D("25.00"),
        sgst=D("25.00"),
        cess=D("0.00"),
    )
    hotel = _g(
        items=(local,),
        igst=D("0.00"),
        cgst=D("25.00"),
        sgst=D("25.00"),
        invoice_value=D("1050.00"),
        place_of_supply="29",
        itc_available=False,
        itc_reason="P",
    )
    assert _2b(hotel).issues == []
    assert _codes(_2b(_g(place_of_supply="29"))) == [(1, "igst_on_intra_state")]


def test_2b_reverse_charge_value_may_exclude_tax() -> None:
    assert _2b(_g(reverse_charge=True, invoice_value=D("1000.00"))).issues == []


def test_2b_for_another_client_or_period_is_a_file_error() -> None:
    report = _2b(_g(), gstin=LOCAL, period="202509")
    assert [(i.position, i.code) for i in report.issues] == [
        (None, "wrong_recipient"),
        (None, "wrong_period"),
    ]
    assert report.rows_valid == 0


def test_every_message_has_english_and_hindi() -> None:
    for code, (severity, en, hi) in MESSAGES.items():
        assert severity in ("error", "warning"), code
        assert en and hi and en != hi, code


# ---- 2.4 'Done when': every planted data-quality error appears in the report ------------

# What the generator plants that an import check (not matching) must catch.
PLANTED = {
    "gstin_typo": {"invalid_gstin"},
    "tax_split": {"igst_on_intra_state", "local_tax_on_inter_state"},
}


def _cases() -> list[tuple[str, dict, str, dict]]:
    out = []
    for name in STANDARD:
        manifest = json.loads((DATASETS_DIR / name / "manifest.json").read_text())
        for c in manifest["clients"]:
            for period, f in c["files"].items():
                out.append((name, c, period, f))
    return out


@pytest.mark.parametrize(
    ("name", "client", "period", "files"), _cases(), ids=lambda v: v if isinstance(v, str) else ""
)
def test_planted_data_quality_errors_all_appear(
    name: str, client: dict, period: str, files: dict
) -> None:
    root = DATASETS_DIR / name
    key: dict[str, dict[int, dict[str, str]]] = defaultdict(dict)
    for r in read_answer_key(root / "answer_key.csv"):
        key[r["file"]][int(r["json_index"] or r["xlsx_row"])] = r

    sheets = read_workbook(root / files["books"])
    proposal = propose_mapping(sheets)
    assign = {u.header: BookField.VOUCHER_TYPE for u in proposal.unmapped if u.header == "Type"}
    mapping = confirm_mapping(proposal, date_order="dmy", assign=assign)
    books = validate_books(
        parse_purchase_register(sheets, mapping), client_gstin=client["gstin"], period=period
    )
    reports = {
        files["books"]: books,
        files["gstr2b_json"]: validate_gstr2b(
            parse_gstr2b_json((root / files["gstr2b_json"]).read_text(encoding="utf-8")),
            client_gstin=client["gstin"],
            period=period,
        ),
    }
    xlsx = validate_gstr2b(
        parse_gstr2b_xlsx(root / files["gstr2b_xlsx"]), client_gstin=client["gstin"], period=period
    )
    assert _codes(xlsx) == _codes(reports[files["gstr2b_json"]])  # same report either format

    for rel, report in reports.items():
        found: dict[int, set[str]] = defaultdict(set)
        for i in report.issues:
            assert i.position is not None, i  # no file-level problems in the standard data
            found[i.position].add(i.code)
        # A whole duplicate group is held (interim rule B3), but import flags only the
        # later copies: the first row of each uid in this file is the original.
        first_of_uid: dict[str, int] = {}
        for pos, row in sorted(key[rel].items()):
            first_of_uid.setdefault(row["uid"], pos)
        for pos, row in key[rel].items():
            # Planted in the books; the 2B partner carries the same error_type, unchanged.
            want = set(PLANTED.get(row["error_type"], set())) if row["side"] == "books" else set()
            if (
                row["expected_status"] in ("duplicate_in_books", "duplicate_in_2b")
                and first_of_uid[row["uid"]] != pos
            ):
                want.add("exact_duplicate")
            if row["import_flag"] == "invalid_gstin":
                want.add("invalid_gstin")
            if want:
                assert found[pos] & want, (rel, pos, row["error_type"], found[pos])
        # Errors only where the answer key expects the row to be held back from matching.
        held_back = {p for p, r in key[rel].items() if r["import_flag"] == "invalid_gstin"}
        assert set(report.excluded_positions) == held_back
        assert report.rows_valid == report.rows_loaded - len(held_back)
