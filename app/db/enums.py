"""Enums stored in the database (as text + CHECK). Match status enums live in app.recon.status."""

from enum import StrEnum


class UserRole(StrEnum):
    PARTNER = "partner"
    STAFF = "staff"


class FileType(StrEnum):
    GSTR2B = "gstr2b"
    BOOKS = "books"


class DocumentType(StrEnum):
    INVOICE = "invoice"
    CREDIT_NOTE = "credit_note"
    DEBIT_NOTE = "debit_note"


class InvoiceSource(StrEnum):
    """Where a book (purchase register) row came from.

    Only `extracted` and `manual` rows are ever exported to Tally: the rest came from the books.
    """

    TALLY = "tally"
    CLIENT_SHEET = "client_sheet"  # the client's own hand-made Excel
    EXTRACTED = "extracted"  # read from a bill photo/PDF (Phase 5)
    MANUAL = "manual"
