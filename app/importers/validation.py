"""Validation report: check every loaded row and flag, never drop.

Severity means what happens next:
- error: the row is kept and shown, but excluded from matching until fixed (today only an
  invalid GSTIN, which can never match the portal).
- warning: the row is matched as usual; staff see the warning in the report.

Checks (build plan 2.4):
1. GSTIN fails validation (structure, state code, PAN, mod-36 checksum).
2. CGST != SGST; a rate that isn't valid on the invoice date (dated rate table).
3. Tax type doesn't fit the states: IGST on an intra-state supply, CGST+SGST on an
   inter-state one. 2B uses its place of supply; books (no POS column) use supplier state
   vs the client's state, which is also how an out-of-state hotel bill shows up.
4. Date outside the return period (warning on both sides: 2B legitimately carries earlier
   invoices, and books can hold late-booked bills that matching must still see).
5. Taxable + taxes != total, beyond ₹1.
6. Exact duplicate rows inside one file (same supplier, number, date, type and amounts).

User-facing wording lives in MESSAGES (English and Hindi), one place for this module.
"""

import calendar
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel

from app.core.gst_rates import RATE_SCHEDULES, special_uses, valid_rates_on
from app.core.gstin import STATE_CODES, gstin_problem
from app.core.money import round_money
from app.db.enums import DocumentType
from app.importers.gstr2b_model import Gstr2bFile, ParseIssue, Severity
from app.importers.purchase_register import BooksFile

TOLERANCE = Decimal("1.00")  # rupees, for totals and tax-vs-rate checks
EXACT_FIT = Decimal("0.02")  # rounding of two half-taxes
ALL_RATES = frozenset(r for s in RATE_SCHEDULES for r in s.rates)
FileKind = Literal["gstr2b", "books"]

# code -> (severity, English, Hindi). Templates are filled with str.format(**params).
MESSAGES: dict[str, tuple[Severity, str, str]] = {
    "invalid_gstin": (
        "error",
        "Supplier GSTIN {gstin!r} is not valid ({problem}); fix it before matching",
        "सप्लायर GSTIN {gstin!r} सही नहीं है ({problem}); मिलान से पहले ठीक करें",
    ),
    "number_too_long": (
        "error",
        "Invoice number {number!r} is longer than {limit} characters; it can't be stored",
        "इनवॉइस नंबर {number!r} {limit} अक्षरों से लंबा है; इसे सहेजा नहीं जा सकता",
    ),
    "no_gstin": (
        "warning",
        "No supplier GSTIN: an unregistered supplier, so no ITC",
        "सप्लायर GSTIN नहीं है: अपंजीकृत सप्लायर, ITC नहीं मिलेगा",
    ),
    "cgst_sgst_unequal": (
        "warning",
        "CGST {cgst} and SGST {sgst} should be equal",
        "CGST {cgst} और SGST {sgst} बराबर होने चाहिए",
    ),
    "invalid_rate": (
        "warning",
        "Rate {rate}% is not a GST rate valid on {when}{hint}",
        "{rate}% की दर {when} को मान्य GST दर नहीं है{hint_hi}",
    ),
    "tax_not_matching_rate": (
        "warning",
        "Tax {tax} doesn't match {rate}% of {taxable} (expected about {expected})",
        "टैक्स {tax}, {taxable} का {rate}% नहीं है (लगभग {expected} होना चाहिए)",
    ),
    "unusual_rate": (
        "warning",
        "Tax is {implied}% of the taxable value, more than any GST rate valid on {when}",
        "टैक्स कर-योग्य मूल्य का {implied}% है, जो {when} की हर मान्य GST दर से ज़्यादा है",
    ),
    "igst_and_local_tax": (
        "warning",
        "Both IGST and CGST/SGST are charged on one bill",
        "एक ही बिल पर IGST और CGST/SGST दोनों लगे हैं",
    ),
    "igst_on_intra_state": (
        "warning",
        "IGST charged, but supplier ({supplier_state}) and place of supply ({pos_state}) are "
        "the same state: expected CGST+SGST",
        "IGST लगाया गया है, पर सप्लायर ({supplier_state}) और सप्लाई का स्थान ({pos_state}) एक ही "
        "राज्य है: CGST+SGST होना चाहिए",
    ),
    "local_tax_on_inter_state": (
        "warning",
        "CGST+SGST charged, but supplier ({supplier_state}) and place of supply ({pos_state}) "
        "are different states: expected IGST (ITC may be blocked until the supplier amends)",
        "CGST+SGST लगाया गया है, पर सप्लायर ({supplier_state}) और सप्लाई का स्थान ({pos_state}) "
        "अलग राज्य हैं: IGST होना चाहिए (सप्लायर के संशोधन तक ITC रुक सकता है)",
    ),
    "date_outside_period": (
        "warning",
        "Invoice date {when} is outside the period {period}",
        "इनवॉइस की तारीख {when} अवधि {period} से बाहर है",
    ),
    "date_before_gst": (
        "warning",
        "Invoice date {when} is before GST began (1 Jul 2017)",
        "इनवॉइस की तारीख {when} GST शुरू होने (1 जुलाई 2017) से पहले की है",
    ),
    "total_mismatch": (
        "warning",
        "Taxable {taxable} + taxes {tax} = {expected}, but the total is {total}",
        "कर-योग्य {taxable} + टैक्स {tax} = {expected}, पर कुल {total} है",
    ),
    "total_excludes_tax": (
        "warning",
        "Total {total} equals the taxable value without tax {tax}; fine for a reverse-charge "
        "bill, otherwise check it",
        "कुल {total} बिना टैक्स {tax} के कर-योग्य मूल्य के बराबर है; रिवर्स चार्ज बिल हो तो ठीक है, वरना जाँचें",
    ),
    "exact_duplicate": (
        "warning",
        "Same supplier, number, date and amounts as {other}",
        "{other} जैसा ही सप्लायर, नंबर, तारीख और रकम",
    ),
    "wrong_recipient": (
        "error",
        "This 2B is for GSTIN {found}, not this client ({expected})",
        "यह 2B GSTIN {found} का है, इस क्लाइंट ({expected}) का नहीं",
    ),
    "wrong_period": (
        "error",
        "This 2B is for period {found}, not {expected}",
        "यह 2B अवधि {found} का है, {expected} का नहीं",
    ),
}


class ImportReport(BaseModel):
    """What staff see after an upload: rows read, rows valid, and every issue by row."""

    file_type: FileKind
    rows_read: int  # rows / documents found in the file, readable or not
    rows_loaded: int  # turned into invoice rows
    rows_valid: int  # loaded and no error: these go to matching
    excluded_positions: list[int]  # loaded but held back from matching by an error
    issues: list[ParseIssue]  # parse issues and validation issues, in row order
    counts: dict[str, int]  # issues by code

    @property
    def ok(self) -> bool:
        return all(i.severity != "error" for i in self.issues)


@dataclass(frozen=True)
class _Doc:
    """The fields the checks need, from either side."""

    position: int
    location: str
    gstin: str | None
    number: str
    when: date
    doc_type: DocumentType
    taxable: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    cess: Decimal
    total: Decimal
    pos: str | None  # 2B place of supply; None for books
    reverse_charge: bool | None  # None = unknown (books)
    items: tuple[tuple[Decimal, Decimal, Decimal], ...] | None  # (rate, taxable, tax), 2B
    diff_percent: Decimal = Decimal("1")

    @property
    def tax(self) -> Decimal:
        return self.igst + self.cgst + self.sgst + self.cess

    def duplicate_key(self) -> tuple[Any, ...]:
        return (
            self.gstin,
            self.number,
            self.when,
            self.doc_type,
            self.taxable,
            self.igst,
            self.cgst,
            self.sgst,
            self.cess,
            self.total,
        )


def _issue(doc: _Doc | None, code: str, **params: Any) -> ParseIssue:
    severity, en, hi = MESSAGES[code]
    return ParseIssue(
        severity=severity,
        code=code,
        position=doc.position if doc else None,
        location=doc.location if doc else "",
        field=None,
        message=en.format(**params),
        message_hi=hi.format(**params),
    )


def period_bounds(period: str) -> tuple[date, date]:
    year, month = int(period[:4]), int(period[4:])
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def _state(code: str | None) -> str:
    return f"{code} {STATE_CODES.get(code or '', '?')}" if code else "?"


# ---- checks -----------------------------------------------------------------------------


MAX_NUMBER_LENGTH = 64  # invoice_number_raw column


def _check_number(doc: _Doc) -> Iterable[ParseIssue]:
    if len(doc.number) > MAX_NUMBER_LENGTH:
        yield _issue(
            doc, "number_too_long", number=doc.number[:20] + "...", limit=MAX_NUMBER_LENGTH
        )


def _check_gstin(doc: _Doc) -> Iterable[ParseIssue]:
    if doc.gstin is None:
        yield _issue(doc, "no_gstin")
    elif problem := gstin_problem(doc.gstin):
        yield _issue(doc, "invalid_gstin", gstin=doc.gstin, problem=problem)


def _invalid_rate(doc: _Doc, rate: Decimal) -> ParseIssue:
    """A removed rate that is still legal for named goods/services says so (D1, D2)."""
    en, hi = special_uses(rate, doc.when), special_uses(rate, doc.when, "hi")
    return _issue(
        doc,
        "invalid_rate",
        rate=rate.normalize(),
        when=doc.when,
        hint=f". It is still legal only for {'; '.join(en)}: check the HSN/SAC on the bill"
        if en
        else "",
        hint_hi=f"। यह दर सिर्फ़ {'; '.join(hi)} के लिए मान्य है: बिल पर HSN/SAC जाँचें" if hi else "",
    )


def _check_rates(doc: _Doc) -> Iterable[ParseIssue]:
    if doc.cgst != doc.sgst:
        yield _issue(doc, "cgst_sgst_unequal", cgst=doc.cgst, sgst=doc.sgst)
    try:
        valid = valid_rates_on(doc.when)
    except ValueError:
        yield _issue(doc, "date_before_gst", when=doc.when)
        return
    if doc.items is not None:  # 2B: each rate line says its rate
        for rate, taxable, tax in doc.items:
            if rate not in valid:
                yield _invalid_rate(doc, rate)
            expected = round_money(taxable * rate * doc.diff_percent / 100)
            if abs(tax - expected) > TOLERANCE:
                yield _issue(
                    doc,
                    "tax_not_matching_rate",
                    tax=tax,
                    rate=rate.normalize(),
                    taxable=taxable,
                    expected=expected,
                )
        return
    # Books: one line per bill, so only the implied rate can be checked, and a bill with
    # items at two rates implies a blend (5% + 18% -> 11.2%) that is no single rate. So flag
    # only what a blend can't explain: a rate that exists in another schedule but not on
    # this date (12% after 22 Sep 2025), or a rate above every valid one.
    tax = doc.igst + doc.cgst + doc.sgst
    if doc.taxable <= 0:
        return

    def fits(rate: Decimal, within: Decimal = TOLERANCE) -> bool:
        return abs(tax - doc.taxable * rate / 100) <= within

    if any(fits(r) for r in valid):
        return
    # Claim a removed rate only on a near-exact fit (halves rounded to the paisa), so a
    # blend that happens to land near 12% isn't reported as a 12% bill.
    if legacy := sorted(r for r in ALL_RATES - valid if fits(r, EXACT_FIT)):
        yield _invalid_rate(doc, legacy[0])
    elif tax > doc.taxable * max(valid) / 100 + TOLERANCE:
        implied = (tax * 100 / doc.taxable).quantize(Decimal("0.01"))
        yield _issue(doc, "unusual_rate", implied=implied, when=doc.when)


def _check_tax_type(doc: _Doc, client_state: str) -> Iterable[ParseIssue]:
    has_igst = doc.igst > 0
    has_local = doc.cgst > 0 or doc.sgst > 0
    if has_igst and has_local:
        yield _issue(doc, "igst_and_local_tax")
        return
    if doc.gstin is None or doc.gstin[:2] not in STATE_CODES:
        return
    supplier_state = doc.gstin[:2]
    pos_state = doc.pos or client_state
    intra = supplier_state == pos_state
    params = {"supplier_state": _state(supplier_state), "pos_state": _state(pos_state)}
    if intra and has_igst:
        yield _issue(doc, "igst_on_intra_state", **params)
    elif not intra and has_local:
        yield _issue(doc, "local_tax_on_inter_state", **params)


def _check_period(doc: _Doc, period: str) -> Iterable[ParseIssue]:
    start, end = period_bounds(period)
    if not start <= doc.when <= end:
        yield _issue(doc, "date_outside_period", when=doc.when, period=period)


def _check_total(doc: _Doc) -> Iterable[ParseIssue]:
    expected = doc.taxable + doc.tax
    if abs(doc.total - expected) <= TOLERANCE:
        return
    if doc.tax > 0 and abs(doc.total - doc.taxable) <= TOLERANCE:
        # Reverse charge: the bill is the taxable value; the buyer pays the tax.
        if doc.reverse_charge is not True:
            yield _issue(doc, "total_excludes_tax", total=doc.total, tax=doc.tax)
        return
    yield _issue(
        doc, "total_mismatch", taxable=doc.taxable, tax=doc.tax, expected=expected, total=doc.total
    )


def _check_duplicates(docs: list[_Doc]) -> Iterable[ParseIssue]:
    first: dict[tuple[Any, ...], _Doc] = {}
    for doc in docs:
        earlier = first.setdefault(doc.duplicate_key(), doc)
        if earlier is not doc:
            yield _issue(doc, "exact_duplicate", other=earlier.location)


# ---- reports ----------------------------------------------------------------------------


def _report(
    kind: FileKind,
    read: int,
    parse_issues: list[ParseIssue],
    docs: list[_Doc],
    client_gstin: str,
    period: str,
    file_issues: list[ParseIssue],
) -> ImportReport:
    client_state = client_gstin[:2]
    issues = list(file_issues) + list(parse_issues)
    for doc in docs:
        issues += [
            *_check_number(doc),
            *_check_gstin(doc),
            *_check_rates(doc),
            *_check_tax_type(doc, client_state),
            *_check_period(doc, period),
            *_check_total(doc),
        ]
    issues += _check_duplicates(docs)
    issues.sort(key=lambda i: (i.position is not None, i.position or 0))
    loaded = {d.position for d in docs}
    excluded = sorted(
        {i.position for i in issues if i.severity == "error" and i.position in loaded}
    )
    counts: dict[str, int] = {}
    for i in issues:
        counts[i.code] = counts.get(i.code, 0) + 1
    blocked = any(i.severity == "error" and i.position is None for i in file_issues)
    return ImportReport(
        file_type=kind,
        rows_read=read,
        rows_loaded=len(docs),
        rows_valid=0 if blocked else len(docs) - len(excluded),
        excluded_positions=excluded,
        issues=issues,
        counts=counts,
    )


def validate_gstr2b(parsed: Gstr2bFile, *, client_gstin: str, period: str) -> ImportReport:
    """`period` is the YYYYMM the 2B was uploaded for."""
    file_issues = []
    if parsed.recipient_gstin and parsed.recipient_gstin != client_gstin:
        file_issues.append(
            _issue(None, "wrong_recipient", found=parsed.recipient_gstin, expected=client_gstin)
        )
    if parsed.return_period and parsed.return_period != period:
        file_issues.append(
            _issue(None, "wrong_period", found=parsed.return_period, expected=period)
        )
    docs = [
        _Doc(
            position=r.position,
            location=f"{r.sheet} row {r.source_row}" if r.sheet else f"document {r.position}",
            gstin=r.supplier_gstin,
            number=r.invoice_number,
            when=r.invoice_date,
            doc_type=r.document_type,
            taxable=r.taxable_value,
            igst=r.igst,
            cgst=r.cgst,
            sgst=r.sgst,
            cess=r.cess,
            total=r.invoice_value,
            pos=r.place_of_supply,
            reverse_charge=r.reverse_charge,
            items=tuple((i.rate, i.taxable_value, i.igst + i.cgst + i.sgst) for i in r.items),
            diff_percent=r.diff_percent,
        )
        for r in parsed.rows
    ]
    return _report(
        "gstr2b", parsed.documents_read, parsed.issues, docs, client_gstin, period, file_issues
    )


def validate_books(parsed: BooksFile, *, client_gstin: str, period: str) -> ImportReport:
    docs = [
        _Doc(
            position=r.source_row,
            location=f"row {r.source_row}",
            gstin=r.supplier_gstin,
            number=r.invoice_number,
            when=r.invoice_date,
            doc_type=r.document_type,
            taxable=r.taxable_value,
            igst=r.igst,
            cgst=r.cgst,
            sgst=r.sgst,
            cess=r.cess,
            total=r.total,
            pos=None,
            reverse_charge=None,
            items=None,
        )
        for r in parsed.rows
    ]
    return _report("books", parsed.rows_read, parsed.issues, docs, client_gstin, period, [])
