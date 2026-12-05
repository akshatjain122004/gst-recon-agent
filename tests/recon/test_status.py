"""Status enums and the ITC-eligibility field (phase 3.1)."""

import pytest

from app.db.enums import DocumentType
from app.recon.status import ItcEligibility, MatchStatus, ReviewState, itc_eligibility


def test_match_status_and_review_state_never_share_a_value() -> None:
    assert not {s.value for s in MatchStatus} & {s.value for s in ReviewState}


@pytest.mark.parametrize(
    ("doc", "itc_available", "reverse_charge", "expected"),
    [
        (DocumentType.INVOICE, True, False, ItcEligibility.ELIGIBLE),
        (DocumentType.DEBIT_NOTE, True, False, ItcEligibility.ELIGIBLE),
        (DocumentType.INVOICE, False, False, ItcEligibility.NOT_ELIGIBLE),
        (DocumentType.INVOICE, True, True, ItcEligibility.REVERSE_CHARGE),
        # itcavl = N wins over reverse charge: never safe to claim
        (DocumentType.INVOICE, False, True, ItcEligibility.NOT_ELIGIBLE),
        (DocumentType.CREDIT_NOTE, True, False, ItcEligibility.CREDIT_NOTE),
        (DocumentType.CREDIT_NOTE, False, False, ItcEligibility.CREDIT_NOTE),
    ],
)
def test_itc_eligibility(
    doc: DocumentType, itc_available: bool, reverse_charge: bool, expected: ItcEligibility
) -> None:
    assert itc_eligibility(doc, itc_available, reverse_charge) is expected


def test_itc_eligibility_values_match_the_answer_key() -> None:
    # testdata/answer_key.py writes these strings into expected_itc.
    assert {e.value for e in ItcEligibility} == {
        "eligible",
        "not_eligible",
        "reverse_charge",
        "credit_note",
    }
