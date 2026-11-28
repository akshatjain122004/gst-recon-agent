import json
from dataclasses import dataclass, field
from typing import Any

import pytest

from app.core.llm import LLMReply
from app.importers.column_mapping import (
    ImportFileError,
    MappingError,
    confirm_mapping,
    find_header,
    header_signature,
    propose_mapping,
)
from app.importers.purchase_fields import SYNONYMS, BookField

HEADERS = ("S.No", "Bill Date", "Party Name", "GST No", "Bill No", "Basic", "IGST", "CGST",
           "SGST", "Cess", "Net Amt")  # fmt: skip
ROW = (1, "15/09/2025", "Shree Traders", "27AAPFU0939F1ZV", "INV-1", "1,000.00", 0, 90, 90,
       None, "1,180.00")  # fmt: skip


def _sheet(headers: tuple = HEADERS, rows: tuple = (ROW,), title_rows: int = 3) -> dict:
    top = [("My Company - purchases",), ("GST No: 27AAPFU0939F1ZV",), ()][:title_rows]
    return {"Sep 25": [*top, headers, *rows]}


@dataclass
class FakeLLM:
    answer: dict[str, Any]
    calls: list[str] = field(default_factory=list)

    def complete(self, *, system: str, user: str, schema: dict[str, Any]) -> LLMReply:
        self.calls.append(user)
        return LLMReply(json.dumps(self.answer), "fake", 10, 5)


def test_synonyms_never_point_two_fields_at_one_header() -> None:
    seen: dict[str, BookField] = {}
    for f, ranks in SYNONYMS.items():
        for name in (n for rank in ranks for n in rank):
            assert seen.setdefault(name, f) == f, name


def test_header_row_found_below_title_rows() -> None:
    assert find_header(_sheet()) == ("Sep 25", 3)
    assert find_header(_sheet(title_rows=0)) == ("Sep 25", 0)


def test_no_header_row() -> None:
    with pytest.raises(ImportFileError):
        find_header({"x": [("a", "b"), (1, 2)]})


def test_known_headers_map_and_still_need_one_confirmation() -> None:
    p = propose_mapping(_sheet())
    assert p.header_row == 4
    assert {f: c.header for f, c in p.columns.items()} == {
        BookField.SERIAL_NO: "S.No",
        BookField.INVOICE_DATE: "Bill Date",
        BookField.SUPPLIER_NAME: "Party Name",
        BookField.SUPPLIER_GSTIN: "GST No",
        BookField.INVOICE_NUMBER: "Bill No",
        BookField.TAXABLE_VALUE: "Basic",
        BookField.IGST: "IGST",
        BookField.CGST: "CGST",
        BookField.SGST: "SGST",
        BookField.CESS: "Cess",
        BookField.TOTAL: "Net Amt",
    }
    assert p.unmapped == [] and p.missing_required == []
    assert p.needs_confirmation  # first time for this layout: a person confirms once
    assert (p.date_evidence, p.suggested_date_order) == ({"dmy": 1, "mdy": 0}, "dmy")


def test_header_matching_ignores_case_spaces_and_symbols() -> None:
    headers = ("bill  date", "PARTY NAME ", "Party GSTIN", "Inv. No.", "Taxable Amt (₹)",
               "IGST Amt", "CGST Amt", "SGST Amt", "Invoice Value")  # fmt: skip
    p = propose_mapping(_sheet(headers, rows=()))
    assert p.missing_required == [] and p.unmapped == []


def test_unknown_header_is_listed_not_guessed() -> None:
    headers = (*HEADERS, "Kachha Bill Ref")
    p = propose_mapping(_sheet(headers, rows=((*ROW, "KB-9"),)))
    assert [(u.header, u.suggestion) for u in p.unmapped] == [("Kachha Bill Ref", None)]


def test_lower_ranked_duplicate_is_listed_for_a_decision() -> None:
    headers = ("Date", *HEADERS)  # Tally voucher date plus the bill date
    p = propose_mapping(_sheet(headers, rows=(("01/10/2025", *ROW),)))
    assert p.columns[BookField.INVOICE_DATE].header == "Bill Date"
    assert [u.header for u in p.unmapped] == ["Date"]
    assert "Bill Date" in p.unmapped[0].reason


def test_voucher_date_used_as_invoice_date_is_noted() -> None:
    headers = tuple("Date" if h == "Bill Date" else h for h in HEADERS)
    p = propose_mapping(_sheet(headers))
    assert p.columns[BookField.INVOICE_DATE].header == "Date"
    assert any("voucher date" in n for n in p.notes)


def test_missing_required_column() -> None:
    headers = tuple(h for h in HEADERS if h != "GST No")
    p = propose_mapping(_sheet(headers, rows=()))
    assert p.missing_required == [BookField.SUPPLIER_GSTIN]


def test_llm_suggests_for_unknown_headers_with_masked_values_only() -> None:
    headers = (*HEADERS, "Type")
    fake = FakeLLM({"mappings": [{"header": "Type", "field": "voucher_type"}]})
    p = propose_mapping(_sheet(headers, rows=((*ROW, "Debit Note"),)), llm=fake)
    assert [(u.header, u.suggestion) for u in p.unmapped] == [("Type", BookField.VOUCHER_TYPE)]
    assert p.needs_confirmation  # a suggestion is never applied on its own
    assert BookField.VOUCHER_TYPE not in p.columns
    (sent,) = fake.calls
    assert "Aaaaa Aaaa" in sent  # the shape of "Debit Note" ...
    for secret in ("Debit Note", "Shree Traders", "27AAPFU0939F1ZV", "1,180.00"):
        assert secret not in sent  # ... never the value


def test_llm_garbage_degrades_to_no_suggestion() -> None:
    headers = (*HEADERS, "Type")
    fake = FakeLLM({"mappings": [{"header": "Type", "field": "not_a_field"}]})
    p = propose_mapping(_sheet(headers, rows=((*ROW, "Debit Note"),)), llm=fake)
    assert [(u.header, u.suggestion) for u in p.unmapped] == [("Type", None)]
    assert len(fake.calls) == 2  # one retry


def test_confirm_requires_a_decision_on_every_unmapped_header() -> None:
    headers = (*HEADERS, "Type", "Remarks")
    p = propose_mapping(_sheet(headers, rows=((*ROW, "Purchase", "ok"),)))
    with pytest.raises(MappingError) as e:
        confirm_mapping(p, date_order="dmy")
    assert len(e.value.problems) == 2
    m = confirm_mapping(p, date_order="dmy", assign={"Type": BookField.VOUCHER_TYPE},
                        ignore=["Remarks"])  # fmt: skip
    assert m.columns[BookField.VOUCHER_TYPE] == "type"
    assert m.ignored == ("remarks",)


def test_confirm_can_change_a_proposed_column() -> None:
    headers = ("Date", *HEADERS)
    p = propose_mapping(_sheet(headers, rows=(("01/10/2025", *ROW),)))
    m = confirm_mapping(p, date_order="dmy", assign={"Date": BookField.INVOICE_DATE},
                        ignore=["Bill Date"])  # fmt: skip
    assert m.columns[BookField.INVOICE_DATE] == "date"
    assert "billdate" not in m.columns.values()


def test_confirm_rejects_missing_required_and_bad_input() -> None:
    p = propose_mapping(_sheet(tuple(h for h in HEADERS if h != "GST No"), rows=()))
    with pytest.raises(MappingError) as e:
        confirm_mapping(p, date_order="ymd", assign={"Nope": BookField.CESS})  # type: ignore[arg-type]
    assert len(e.value.problems) == 3


def test_saved_mapping_applies_without_confirmation() -> None:
    headers = (*HEADERS, "Type")
    first = propose_mapping(_sheet(headers, rows=((*ROW, "Purchase"),)))
    saved = confirm_mapping(first, date_order="dmy", assign={"Type": BookField.VOUCHER_TYPE})
    # Next month: same headers, different title rows and data.
    nxt = propose_mapping(_sheet(headers, rows=((*ROW, "Purchase"),), title_rows=1), saved=saved)
    assert not nxt.needs_confirmation
    assert nxt.date_order == "dmy"
    assert nxt.columns[BookField.VOUCHER_TYPE].source == "saved"
    # Headers changed: back to proposing.
    changed = propose_mapping(_sheet((*HEADERS, "Vch Type"), rows=()), saved=saved)
    assert changed.needs_confirmation


def test_signature_ignores_order_case_and_blank_headers() -> None:
    assert header_signature(["Bill No", "GSTIN", None]) == header_signature(["gstin", "BILL NO"])
    assert header_signature(["Bill No"]) != header_signature(["Bill No", "Type"])


def test_blank_headed_column_with_data_is_noted() -> None:
    headers = (*HEADERS, None)
    p = propose_mapping(_sheet(headers, rows=((*ROW, "stray"),)))
    assert any("L" in n and "no header" in n for n in p.notes)
