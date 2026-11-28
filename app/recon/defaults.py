"""Default reconciliation tolerances. Firms can override them (per-firm settings, Phase 3+).

The synthetic answer keys are computed with these same values, so the generator and the
engine can't disagree. PROVISIONAL: see docs/decisions/0004-answer-key-semantics.md.
"""

from decimal import Decimal
from typing import Final

AMOUNT_TOLERANCE: Final = Decimal("1.00")  # ±₹1 on taxable value and on each tax head
DATE_TOLERANCE_DAYS: Final = 3  # not yet confirmed by a CA (Phase -1.4, question 4)
