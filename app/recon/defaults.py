"""Default reconciliation tolerances. Firms can override them (per-firm settings, Phase 3+).

The synthetic answer keys are computed with these same values, so the generator and the
engine can't disagree. PROVISIONAL: see docs/decisions/0004-answer-key-semantics.md.
"""

from decimal import Decimal
from typing import Final

AMOUNT_TOLERANCE: Final = Decimal("1.00")  # ±₹1 on taxable value and on each tax head
# Interim rule B1 (decision 0014): `matched` needs the same invoice date. Dates up to
# DATE_TOLERANCE_DAYS apart only make a pair a candidate (fuzzy, duplicates); a pair that
# differs in date at all is a `date_mismatch` for review.
MATCH_DATE_DAYS: Final = 0
DATE_TOLERANCE_DAYS: Final = 3
