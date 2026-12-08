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
        "another state. If the supply really took place in the supplier's state (for "
        "example a hotel stay there), this ITC is not available to you. If the supplier "
        "reported the wrong place of supply, ask them to correct it.",
        "hi": "सप्लायर ने लोकल टैक्स (CGST+SGST) लगाया है, पर आपका रजिस्ट्रेशन दूसरे राज्य "
        "में है। अगर सप्लाई सच में सप्लायर के राज्य में हुई (जैसे वहाँ होटल में ठहरना), तो यह "
        "ITC आपको नहीं मिलेगा। अगर सप्लायर ने प्लेस ऑफ सप्लाई गलत दिखाया है, तो उससे सुधार "
        "करवाएँ।",
    },
    "C": {
        "portal": "Return filed post annual cut-off",
        "en": "The supplier reported this after the time limit for claiming ITC "
        "(Section 16(4)). ITC is not available, and a supplier amendment can't revive it. "
        "Check the financial year and any specific relief before writing it off.",
        "hi": "सप्लायर ने इसे ITC क्लेम की समय-सीमा (धारा 16(4)) के बाद दिखाया है। ITC उपलब्ध "
        "नहीं है, और सप्लायर के संशोधन से भी नहीं मिलेगा। छोड़ने से पहले वित्त वर्ष और कोई खास "
        "छूट जाँच लें।",
    },
}

# ---- Excel ----------------------------------------------------------------------------
# Portal Excel: a "Read me" sheet, then one sheet per section with title rows, a group
# header row and a column header row, then one row per rate line of each document
# (document fields repeat on every line). The parser finds the header row by its text, so
# the row numbers below are only what the synthetic writer uses.

XLSX_SHEET_README: Final = "Read me"
XLSX_README_GSTIN: Final = "GSTIN"  # label cell; the value is in the next column
XLSX_README_PERIOD: Final = "Tax period"  # MMYYYY
XLSX_SHEET_B2B: Final = "B2B"
XLSX_SHEET_B2BA: Final = "B2BA"
XLSX_SHEET_CDNR: Final = "B2B-CDNR"
XLSX_HEADER_ROWS: Final = (5, 6)  # 1-based: group header, column header
XLSX_FIRST_DATA_ROW: Final = 7
XLSX_DATE_FORMAT: Final = "%d/%m/%Y"
XLSX_YES: Final = "Yes"
XLSX_NO: Final = "No"

# Column headers
XLSX_COL_SUPPLIER_GSTIN: Final = "GSTIN of supplier"
XLSX_COL_TRADE_NAME: Final = "Trade/Legal name"
XLSX_COL_INVOICE_NUMBER: Final = "Invoice number"
XLSX_COL_INVOICE_TYPE: Final = "Invoice type"
XLSX_COL_INVOICE_DATE: Final = "Invoice Date"
XLSX_COL_INVOICE_VALUE: Final = "Invoice Value(₹)"
XLSX_COL_PLACE_OF_SUPPLY: Final = "Place of supply"  # state name
XLSX_COL_REVERSE_CHARGE: Final = "Supply Attract Reverse Charge"
XLSX_COL_RATE: Final = "Rate(%)"
XLSX_COL_TAXABLE_VALUE: Final = "Taxable Value (₹)"
XLSX_COL_IGST: Final = "Integrated Tax(₹)"
XLSX_COL_CGST: Final = "Central Tax(₹)"
XLSX_COL_SGST: Final = "State/UT Tax(₹)"
XLSX_COL_CESS: Final = "Cess(₹)"
XLSX_COL_SUPPLIER_PERIOD: Final = "GSTR-1/IFF/GSTR-5 Period"  # MMYYYY
XLSX_COL_SUPPLIER_FILING_DATE: Final = "GSTR-1/IFF/GSTR-5 Filing Date"
XLSX_COL_ITC_AVAILABLE: Final = "ITC Availability"
XLSX_COL_ITC_REASON: Final = "Reason"  # portal wording, see ITC_REASONS[...]["portal"]
XLSX_COL_DIFF_PERCENT: Final = "Applicable % of Tax Rate"  # blank = 100
XLSX_COL_SOURCE: Final = "Source"
XLSX_COL_IRN: Final = "IRN"
XLSX_COL_IRN_DATE: Final = "IRN Date"
XLSX_COL_ORIGINAL_NUMBER: Final = "Original Invoice number"
XLSX_COL_ORIGINAL_DATE: Final = "Original Invoice Date"
XLSX_COL_NOTE_NUMBER: Final = "Note number"
XLSX_COL_NOTE_TYPE: Final = "Note type"
XLSX_COL_NOTE_SUPPLY_TYPE: Final = "Note Supply type"
XLSX_COL_NOTE_DATE: Final = "Note date"
XLSX_COL_NOTE_VALUE: Final = "Note Value (₹)"

# (column header, group header) in sheet order; a blank group means "same as left".
XLSX_B2B_COLUMNS: Final = (
    (XLSX_COL_SUPPLIER_GSTIN, ""),
    (XLSX_COL_TRADE_NAME, ""),
    (XLSX_COL_INVOICE_NUMBER, "Invoice details"),
    (XLSX_COL_INVOICE_TYPE, "Invoice details"),
    (XLSX_COL_INVOICE_DATE, "Invoice details"),
    (XLSX_COL_INVOICE_VALUE, "Invoice details"),
    (XLSX_COL_PLACE_OF_SUPPLY, ""),
    (XLSX_COL_REVERSE_CHARGE, ""),
    (XLSX_COL_RATE, ""),
    (XLSX_COL_TAXABLE_VALUE, ""),
    (XLSX_COL_IGST, "Tax Amount"),
    (XLSX_COL_CGST, "Tax Amount"),
    (XLSX_COL_SGST, "Tax Amount"),
    (XLSX_COL_CESS, "Tax Amount"),
    (XLSX_COL_SUPPLIER_PERIOD, ""),
    (XLSX_COL_SUPPLIER_FILING_DATE, ""),
    (XLSX_COL_ITC_AVAILABLE, ""),
    (XLSX_COL_ITC_REASON, ""),
    (XLSX_COL_DIFF_PERCENT, ""),
    (XLSX_COL_SOURCE, ""),
    (XLSX_COL_IRN, ""),
    (XLSX_COL_IRN_DATE, ""),
)
XLSX_B2BA_EXTRA_COLUMNS: Final = (
    (XLSX_COL_ORIGINAL_NUMBER, "Original details"),
    (XLSX_COL_ORIGINAL_DATE, "Original details"),
)
XLSX_CDNR_COLUMNS: Final = (
    (XLSX_COL_SUPPLIER_GSTIN, ""),
    (XLSX_COL_TRADE_NAME, ""),
    (XLSX_COL_NOTE_NUMBER, "Credit note/Debit note details"),
    (XLSX_COL_NOTE_TYPE, "Credit note/Debit note details"),
    (XLSX_COL_NOTE_SUPPLY_TYPE, "Credit note/Debit note details"),
    (XLSX_COL_NOTE_DATE, "Credit note/Debit note details"),
    (XLSX_COL_NOTE_VALUE, "Credit note/Debit note details"),
    *XLSX_B2B_COLUMNS[6:],
)
XLSX_NOTE_TYPE_LABELS: Final = {NOTE_TYPE_CREDIT: "Credit Note", NOTE_TYPE_DEBIT: "Debit Note"}
XLSX_INVOICE_TYPE_REGULAR: Final = "Regular"
