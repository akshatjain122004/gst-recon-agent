"""Match status (set only by the engine) and review state (set only by users).

Two separate enums: never mix them. Adding a status means updating the classifier,
the evaluation script, dashboard filters and the Excel export too.
"""

from enum import StrEnum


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
