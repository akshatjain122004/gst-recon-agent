"""Purchase register (books) columns: the fields we need and the header names they go by.

Headers are compared after `norm_header` (lowercase, letters and digits only, '#' read as
'no'), so "Inv. No.", "inv no" and "INV NO" are the same header. Each field has synonyms in
ranks: rank 1 wins over rank 2 when a sheet has both (an explicit bill date beats Tally's
voucher date). A header that isn't listed here is "unmapped" and must be mapped or ignored
by a user; an LLM may suggest a field, but never decides.
"""

import re
from enum import StrEnum
from typing import Final

from app.db.enums import DocumentType


class BookField(StrEnum):
    SERIAL_NO = "serial_no"  # recognised so it isn't "unknown", never imported
    INVOICE_DATE = "invoice_date"
    SUPPLIER_NAME = "supplier_name"
    SUPPLIER_GSTIN = "supplier_gstin"
    INVOICE_NUMBER = "invoice_number"
    VOUCHER_TYPE = "voucher_type"
    VOUCHER_NO = "voucher_no"
    TAXABLE_VALUE = "taxable_value"
    IGST = "igst"
    CGST = "cgst"
    SGST = "sgst"
    CESS = "cess"
    TOTAL = "total"


REQUIRED_FIELDS: Final = (
    BookField.INVOICE_DATE,
    BookField.SUPPLIER_GSTIN,
    BookField.INVOICE_NUMBER,
    BookField.TAXABLE_VALUE,
    BookField.IGST,
    BookField.CGST,
    BookField.SGST,
    BookField.TOTAL,
)
AMOUNT_FIELDS: Final = (
    BookField.TAXABLE_VALUE,
    BookField.IGST,
    BookField.CGST,
    BookField.SGST,
    BookField.CESS,
    BookField.TOTAL,
)
# Blank tax cells mean zero (people leave them empty); blank taxable / total is an error.
BLANK_MEANS_ZERO: Final = (BookField.IGST, BookField.CGST, BookField.SGST, BookField.CESS)


def norm_header(text: object) -> str:
    if text is None:
        return ""
    s = str(text).lower().replace("#", "no").replace("₹", "")
    return re.sub(r"[^a-z0-9]", "", s)


# {field: (rank-1 synonyms, rank-2 synonyms)}, all already normalised.
SYNONYMS: Final[dict[BookField, tuple[tuple[str, ...], tuple[str, ...]]]] = {
    BookField.SERIAL_NO: (("sno", "srno", "sr", "slno", "serialno", "sn"), ()),
    BookField.INVOICE_DATE: (
        ("billdate", "invdate", "invoicedate", "supplierinvoicedate", "supplierinvdate",
         "supplierbilldate", "docdate", "documentdate"),
        ("date", "voucherdate", "vchdate"),
    ),
    BookField.SUPPLIER_NAME: (
        ("particulars", "partyname", "party", "supplier", "suppliername", "partyaccountname",
         "nameofsupplier", "vendor", "vendorname", "partyaccount"),
        (),
    ),
    BookField.SUPPLIER_GSTIN: (
        ("gstin", "gstinuin", "gstno", "partygstin", "suppliergstin", "gstnumber",
         "gstinofsupplier", "gstinno", "partygstinuin", "partygstno"),
        (),
    ),
    BookField.INVOICE_NUMBER: (
        ("supplierinvoiceno", "billno", "invoiceno", "invno", "supplierinvno", "billnumber",
         "invoicenumber", "supplierbillno", "supplierinvoicenumber"),
        ("refno", "referenceno"),
    ),
    BookField.VOUCHER_TYPE: (("vouchertype", "vchtype"), ()),
    BookField.VOUCHER_NO: (("voucherno", "vchno", "vouchernumber"), ()),
    BookField.TAXABLE_VALUE: (
        ("taxablevalue", "taxable", "taxableamt", "taxableamount", "amountbeforetax", "basic",
         "basicamount", "basicamt", "assessablevalue"),
        ("value",),
    ),
    BookField.IGST: (("igst", "integratedtax", "igstamt", "igstamount"), ()),
    BookField.CGST: (("cgst", "centraltax", "cgstamt", "cgstamount"), ()),
    BookField.SGST: (
        ("sgst", "statetax", "sgstamt", "sgstamount", "utgst", "stateuttax", "sgstutgst"),
        (),
    ),
    BookField.CESS: (("cess", "cessamt", "cessamount"), ()),
    BookField.TOTAL: (
        ("grosstotal", "total", "invoicevalue", "totalamount", "netamt", "netamount",
         "billamount", "invoiceamount", "totalinvoicevalue", "billvalue"),
        ("amount",),
    ),
}  # fmt: skip

# Words that mark a total / subtotal line (checked on the row's text cells, normalised).
TOTAL_ROW_WORDS: Final = ("total", "grandtotal", "subtotal")

# Tally voucher types (normalised) for purchases. A buyer's "Debit Note" voucher records
# the supplier's credit note (a purchase return), which is what 2B shows under cdnr.
VOUCHER_TYPES: Final[dict[str, DocumentType]] = {
    "purchase": DocumentType.INVOICE,
    "purchases": DocumentType.INVOICE,
    "purchaseinvoice": DocumentType.INVOICE,
    "debitnote": DocumentType.CREDIT_NOTE,
    "purchasereturn": DocumentType.CREDIT_NOTE,
}
