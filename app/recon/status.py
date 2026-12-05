"""Match status (set only by the engine) and review state (set only by users).

Two separate enums: never mix them. Adding a status means updating the classifier,
the evaluation script, dashboard filters and the Excel export too.
"""

from enum import StrEnum

from app.db.enums import DocumentType


class MatchStatus(StrEnum):
    MATCHED = "matched"
    PROBABLE_MATCH = "probable_match"  # never counts as matched until a user accepts it
    GSTIN_MISMATCH = "gstin_mismatch"
    AMOUNT_MISMATCH = "amount_mismatch"
    TAX_HEAD_MISMATCH = "tax_head_mismatch"
    DATE_MISMATCH = "date_mismatch"
    DUPLICATE_IN_BOOKS = "duplicate_in_books"
    DUPLICATE_IN_2B = "duplicate_in_2b"
    MISSING_IN_2B = "missing_in_2b"
    MISSING_IN_BOOKS = "missing_in_books"


class ReviewState(StrEnum):
    UNREVIEWED = "unreviewed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    MANUALLY_MATCHED = "manually_matched"
    RESOLVED = "resolved"


class MatchMethod(StrEnum):
    EXACT = "exact"
    FUZZY = "fuzzy"
    MANUAL = "manual"
    CARRIED_FORWARD = "carried_forward"


class ItcEligibility(StrEnum):
    """Third, separate field: whether a 2B document's credit is safe to claim. A `matched`
    invoice that is `not_eligible` is matched but must not be claimed."""

    ELIGIBLE = "eligible"
    NOT_ELIGIBLE = "not_eligible"  # itcavl = N; show the rsn reason in plain words
    REVERSE_CHARGE = "reverse_charge"  # rev = Y: buyer pays the tax, separate ITC total
    CREDIT_NOTE = "credit_note"  # reduces ITC


def itc_eligibility(
    document_type: DocumentType, itc_available: bool, reverse_charge: bool
) -> ItcEligibility:
    """From the 2B row's document type, `itcavl` and `rev`. Unsure means not eligible:
    itcavl = N wins over reverse charge."""
    if document_type == DocumentType.CREDIT_NOTE:
        return ItcEligibility.CREDIT_NOTE
    if not itc_available:
        return ItcEligibility.NOT_ELIGIBLE
    if reverse_charge:
        return ItcEligibility.REVERSE_CHARGE
    return ItcEligibility.ELIGIBLE
