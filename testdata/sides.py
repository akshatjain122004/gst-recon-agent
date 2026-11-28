"""Turn true invoices into what each side records: GSTR-2B rows and book rows.

`clean_sides` gives a perfect copy (every invoice on both sides, in its own period).
The error injector (Phase 1.5) works on these records.
"""

import hashlib
from dataclasses import replace
from datetime import date, timedelta

from testdata.invoices import period_dates
from testdata.model import BookRecord, Gstr2bRecord, Invoice, ItcBlockReason, Truth

# ItcBlockReason -> portal `rsn` code (see app/importers/gstr2b_fields.ITC_REASONS).
RSN_CODES = {ItcBlockReason.POS_SAME_AS_SUPPLIER: "P"}


def next_period(period: str) -> str:
    year, month = int(period[:4]), int(period[4:])
    return f"{year + month // 12}{month % 12 + 1:02d}"


def filing_date(supplier_period: str, supplier_key: str) -> date:
    """GSTR-1 is due on the 11th of the next month; suppliers file a day or two either side."""
    _, end = period_dates(supplier_period)
    jitter = int(hashlib.sha256(f"{supplier_key}{supplier_period}".encode()).hexdigest(), 16) % 4
    return end + timedelta(days=9 + jitter)


def _uses_e_invoicing(supplier_key: str) -> bool:
    return int(hashlib.sha256(supplier_key.encode()).hexdigest(), 16) % 10 < 4


def irn_for(inv: Invoice) -> str | None:
    if not _uses_e_invoicing(inv.supplier_key):
        return None
    return hashlib.sha256(f"irn:{inv.supplier_gstin}:{inv.number}:{inv.uid}".encode()).hexdigest()


def to_2b(inv: Invoice, row_id: str, *, supplier_period: str | None = None) -> Gstr2bRecord:
    sp = supplier_period or inv.period
    return Gstr2bRecord(
        row_id=row_id,
        uid=inv.uid,
        client_key=inv.client_key,
        return_period=sp,
        supplier_gstin=inv.supplier_gstin,
        trade_name=inv.supplier_name.upper(),  # the portal shows registered names in caps
        supplier_period=sp,
        supplier_filing_date=filing_date(sp, inv.supplier_key),
        number=inv.number,
        invoice_date=inv.invoice_date,
        doc_type=inv.doc_type,
        items=inv.items,
        total=inv.total,
        place_of_supply=inv.place_of_supply,
        reverse_charge=inv.reverse_charge,
        itc_available=inv.itc_available,
        itc_reason_code=RSN_CODES[inv.itc_block_reason] if inv.itc_block_reason else None,
        irn=irn_for(inv),
    )


def to_book(inv: Invoice, row_id: str, voucher_no: int) -> BookRecord:
    return BookRecord(
        row_id=row_id,
        uid=inv.uid,
        client_key=inv.client_key,
        period=inv.period,
        voucher_no=voucher_no,
        supplier_gstin=inv.supplier_gstin,
        supplier_name=inv.supplier_name,
        number=inv.number,
        invoice_date=inv.invoice_date,
        doc_type=inv.doc_type,
        taxable_value=inv.taxable_value,
        igst=inv.igst,
        cgst=inv.cgst,
        sgst=inv.sgst,
        cess=inv.cess,
        total=inv.total,
    )


def assign_row_ids(
    gstr2b: list[Gstr2bRecord], books: list[BookRecord]
) -> tuple[list[Gstr2bRecord], list[BookRecord], dict[str, str]]:
    """Stable ids in file order: G-<client>-<period>-NNNN and B-<client>-<period>-NNNN.

    Input rows must carry unique temporary ids; returns {temporary id: final id}.
    """
    temp_ids = [r.row_id for r in (*gstr2b, *books)]
    if len(set(temp_ids)) != len(temp_ids):
        raise ValueError("temporary row ids must be unique")
    counters: dict[tuple[str, str, str], int] = {}
    mapping: dict[str, str] = {}

    def nxt(side: str, client: str, period: str, temp: str) -> str:
        key = (side, client, period)
        counters[key] = counters.get(key, 0) + 1
        mapping[temp] = f"{side}-{client}-{period}-{counters[key]:04d}"
        return mapping[temp]

    g_sorted = sorted(gstr2b, key=gstr2b_file_order)
    b_sorted = sorted(books, key=lambda b: (b.client_key, b.period, b.voucher_no))
    g_out = [replace(g, row_id=nxt("G", g.client_key, g.return_period, g.row_id)) for g in g_sorted]
    b_out = [replace(b, row_id=nxt("B", b.client_key, b.period, b.row_id)) for b in b_sorted]
    return g_out, b_out, mapping


def gstr2b_file_order(g: Gstr2bRecord) -> tuple:
    """The order documents appear in the 2B file: section, supplier, date, number."""
    section_rank = {"b2b": 0, "b2ba": 1, "cdnr": 2}[g.section]
    return (
        g.client_key,
        g.return_period,
        section_rank,
        g.supplier_gstin,
        g.invoice_date,
        g.number,
        g.uid,
    )


def clean_sides(truth: Truth) -> tuple[list[Gstr2bRecord], list[BookRecord]]:
    """Every invoice on both sides, no errors. For writer tests."""
    gstr2b = [to_2b(inv, f"g{n}") for n, inv in enumerate(truth.invoices)]
    books = []
    vouchers: dict[tuple[str, str], int] = {}
    for n, inv in enumerate(
        sorted(truth.invoices, key=lambda i: (i.client_key, i.period, i.invoice_date))
    ):
        key = (inv.client_key, inv.period)
        vouchers[key] = vouchers.get(key, 0) + 1
        books.append(to_book(inv, f"b{n}", vouchers[key]))
    g, b, _ = assign_row_ids(gstr2b, books)
    return g, b
