"""Every GSTR-2B field name, format and reason code, in one place.

Used by the Phase 1 test-data writer and the Phase 2 parser, so they can't drift apart.
Never hard-code these names anywhere else.

VERIFIED = False: names come from public documentation and practitioner samples. Check
every one against a real masked 2B file (Phase -1.2) and the official API spec before
relying on them, then flip this flag and note the source in docs/decisions/.
"""

from typing import Final

VERIFIED: Final = False

# ---- JSON ---------------------------------------------------------------------------

# Dates are DD-MM-YYYY; periods are MMYYYY.
JSON_DATE_FORMAT: Final = "%d-%m-%Y"

ROOT_DATA: Final = "data"
GSTIN: Final = "gstin"  # recipient (the client)
RETURN_PERIOD: Final = "rtnprd"
VERSION: Final = "version"
GENERATED_DATE: Final = "gendt"
DOCDATA: Final = "docdata"

SECTION_B2B: Final = "b2b"
SECTION_B2BA: Final = "b2ba"  # amendments of earlier B2B invoices
SECTION_CDNR: Final = "cdnr"  # credit / debit notes

# Supplier block
SUPPLIER_GSTIN: Final = "ctin"
TRADE_NAME: Final = "trdnm"
SUPPLIER_FILING_DATE: Final = "supfildt"
SUPPLIER_PERIOD: Final = "supprd"
INVOICES: Final = "inv"  # list key under b2b / b2ba supplier blocks
NOTES: Final = "nt"  # list key under cdnr supplier blocks

# Document level
INVOICE_NUMBER: Final = "inum"
NOTE_NUMBER: Final = "ntnum"
ORIGINAL_INVOICE_NUMBER: Final = "oinum"  # b2ba
ORIGINAL_INVOICE_DATE: Final = "oidt"  # b2ba
DOC_TYPE: Final = "typ"  # b2b: "R" regular; cdnr: "C" credit / "D" debit
SUPPLY_TYPE: Final = "suptyp"  # cdnr
DATE: Final = "dt"
VALUE: Final = "val"
PLACE_OF_SUPPLY: Final = "pos"
REVERSE_CHARGE: Final = "rev"  # "Y" / "N"
ITC_AVAILABLE: Final = "itcavl"  # "Y" / "N"; invoice level, not item level
ITC_REASON: Final = "rsn"
DIFF_PERCENT: Final = "diffprcnt"
SOURCE_TYPE: Final = "srctyp"
IRN: Final = "irn"
IRN_DATE: Final = "irngendate"
ITEMS: Final = "items"

# Counterparty summary: per section, one entry per supplier with that supplier's totals.
# Used to check that the rows we read add up to the file's own totals.
SUMMARY: Final = "cpsumm"  # sibling of docdata, under data
SUMMARY_TOTAL_DOCS: Final = "ttldocs"
# The amount keys inside a summary entry are the item-level ones: txval, igst, cgst, sgst, cess.

# Item level
ITEM_NUMBER: Final = "num"
RATE: Final = "rt"
TAXABLE_VALUE: Final = "txval"
IGST: Final = "igst"
CGST: Final = "cgst"
SGST: Final = "sgst"
CESS: Final = "cess"

YES: Final = "Y"
NO: Final = "N"
DOC_TYPE_REGULAR: Final = "R"
NOTE_TYPE_CREDIT: Final = "C"
NOTE_TYPE_DEBIT: Final = "D"
ITC_FLAG_VALUES: Final = (YES, NO)  # anything else is flagged and treated as "not available"
SUPPLY_TYPE_REGULAR: Final = "R"
SOURCE_E_INVOICE: Final = "e-Invoice"

# ---- ITC-not-available reasons (`rsn`) ------------------------------------------------
# Plain-words explanation and the action staff should take, in English and Hindi.

ITC_REASONS: Final[dict[str, dict[str, str]]] = {
    "P": {
        "portal": "POS and supplier state are same but recipient state is different",
        "en": "The supplier charged local tax (CGST+SGST) but you are registered in "
        "another state. Ask the supplier to amend the invoice.",
        "hi": "सप्लायर ने लोकल टैक्स (CGST+SGST) लगाया है, पर आपका रजिस्ट्रेशन दूसरे राज्य "
        "में है। सप्लायर से इनवॉइस संशोधित करवाएँ।",
    },
    "C": {
        "portal": "Return filed post annual cut-off",
        "en": "The supplier reported this after the time limit for claiming ITC "
        "(Section 16(4)). ITC is not available.",
        "hi": "सप्लायर ने इसे ITC क्लेम की समय-सीमा (धारा 16(4)) के बाद दिखाया है। ITC उपलब्ध नहीं है।",
    },
}

# ---- Excel ----------------------------------------------------------------------------
# Portal Excel: one sheet per section, two header rows (group + column), data below.

XLSX_SHEET_B2B: Final = "B2B"
XLSX_SHEET_B2BA: Final = "B2BA"
XLSX_SHEET_CDNR: Final = "B2B-CDNR"
XLSX_HEADER_ROWS: Final = (5, 6)  # 1-based: group header, column header
XLSX_FIRST_DATA_ROW: Final = 7
XLSX_DATE_FORMAT: Final = "%d/%m/%Y"

# (column header, group header) in sheet order; a blank group means "same as left".
XLSX_B2B_COLUMNS: Final = (
    ("GSTIN of supplier", ""),
    ("Trade/Legal name", ""),
    ("Invoice number", "Invoice details"),
    ("Invoice type", "Invoice details"),
    ("Invoice Date", "Invoice details"),
    ("Invoice Value(₹)", "Invoice details"),
    ("Place of supply", ""),
    ("Supply Attract Reverse Charge", ""),
    ("Rate(%)", ""),
    ("Taxable Value (₹)", ""),
    ("Integrated Tax(₹)", "Tax Amount"),
    ("Central Tax(₹)", "Tax Amount"),
    ("State/UT Tax(₹)", "Tax Amount"),
    ("Cess(₹)", "Tax Amount"),
    ("GSTR-1/IFF/GSTR-5 Period", ""),
    ("GSTR-1/IFF/GSTR-5 Filing Date", ""),
    ("ITC Availability", ""),
    ("Reason", ""),
    ("Applicable % of Tax Rate", ""),
    ("Source", ""),
    ("IRN", ""),
    ("IRN Date", ""),
)
XLSX_B2BA_EXTRA_COLUMNS: Final = (
    ("Original Invoice number", "Original details"),
    ("Original Invoice Date", "Original details"),
)
XLSX_CDNR_COLUMNS: Final = (
    ("GSTIN of supplier", ""),
    ("Trade/Legal name", ""),
    ("Note number", "Credit note/Debit note details"),
    ("Note type", "Credit note/Debit note details"),
    ("Note Supply type", "Credit note/Debit note details"),
    ("Note date", "Credit note/Debit note details"),
    ("Note Value (₹)", "Credit note/Debit note details"),
    *XLSX_B2B_COLUMNS[6:],
)
XLSX_NOTE_TYPE_LABELS: Final = {NOTE_TYPE_CREDIT: "Credit Note", NOTE_TYPE_DEBIT: "Debit Note"}
XLSX_INVOICE_TYPE_REGULAR: Final = "Regular"
