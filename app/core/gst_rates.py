"""Valid GST rates, keyed by effective date. An invoice is checked against the rates valid
on its own date, not today's.

PROVISIONAL: see docs/decisions/0003-gst-rates.md. Confirm with a CA before Phase 2.4
uses this to flag invoices.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


def _rates(*values: str) -> frozenset[Decimal]:
    return frozenset(Decimal(v) for v in values)


@dataclass(frozen=True)
class RateSchedule:
    effective_from: date
    rates: frozenset[Decimal]  # combined rate in percent (IGST, or CGST + SGST)
    note: str


RATE_SCHEDULES: tuple[RateSchedule, ...] = (
    RateSchedule(
        date(2017, 7, 1),
        _rates("0", "0.1", "0.25", "1.5", "3", "5", "6", "12", "18", "28"),
        "Original GST slabs (5/12/18/28) plus special rates; compensation cess on top.",
    ),
    RateSchedule(
        date(2025, 9, 22),
        _rates("0", "0.1", "0.25", "1.5", "3", "5", "18", "40"),
        "GST 2.0: 12% and 28% slabs removed; 40% for sin/luxury goods. Tobacco keeps "
        "legacy rates and cess until notified, so 28% is not yet confirmed gone for it.",
    ),
)


def schedule_on(on: date) -> RateSchedule:
    applicable = [s for s in RATE_SCHEDULES if s.effective_from <= on]
    if not applicable:
        raise ValueError(f"no GST rate schedule before {RATE_SCHEDULES[0].effective_from}")
    return max(applicable, key=lambda s: s.effective_from)


def valid_rates_on(on: date) -> frozenset[Decimal]:
    return schedule_on(on).rates


def is_valid_rate(rate: Decimal, on: date) -> bool:
    return rate in valid_rates_on(on)
