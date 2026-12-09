"""Default reconciliation tolerances. A firm can override the amount tolerance in
`firm_settings` (CA rule B2, decision 0015; see app/db/firm_settings.py).

The synthetic answer keys are computed with these same values, so the generator and the
engine can't disagree. PROVISIONAL: see docs/decisions/0004-answer-key-semantics.md.
"""

from decimal import Decimal
from typing import Final

AMOUNT_TOLERANCE: Final = Decimal("1.00")  # ±₹1 on taxable value and on each tax head
# CA rule B1 (decision 0015): `matched` needs invoice dates in the same calendar month
# (see `exact.same_month`); another month is a `date_mismatch` for review. Dates up to
# DATE_TOLERANCE_DAYS apart are the candidate window for fuzzy pairs and duplicates.
DATE_TOLERANCE_DAYS: Final = 3
