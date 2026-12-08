"""Valid GST rates, keyed by effective date. An invoice is checked against the rates valid
on its own date, not today's.

Some removed rates stay legal for specific goods or services (SPECIAL_RATES). Without the
bill's HSN/SAC the importer can't tell, so such a rate still gets a warning (never a
block) that names where it is legal.

PROVISIONAL: see docs/decisions/0003-gst-rates.md and the interim answers D1-D3 in
0014. Confirm with a CA.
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
        "GST 2.0: 12% and 28% slabs removed; 40% for sin/luxury goods. A few goods and "
        "services keep a removed rate: see SPECIAL_RATES.",
    ),
)


@dataclass(frozen=True)
class SpecialRate:
    """A rate outside the general schedule that is still legal for named goods/services."""

    rate: Decimal
    effective_from: date
    until: date | None  # last day it applies; None = no end notified
    use_en: str
    use_hi: str


SPECIAL_RATES: tuple[SpecialRate, ...] = (
    SpecialRate(
        Decimal("28"),
        date(2025, 9, 22),
        date(2026, 1, 31),  # from 1 Feb 2026: 40% (pan masala, tobacco) or 18% (biris)
        "tobacco and pan masala (28% plus compensation cess, until 31 Jan 2026)",
        "तंबाकू और पान मसाला (28% और कंपेंसेशन सेस, 31 जनवरी 2026 तक)",
    ),
    SpecialRate(
        Decimal("12"),
        date(2025, 9, 22),
        None,
        "construction of flats in ongoing projects under the legacy option (SAC 9954)",
        "पुराने विकल्प वाले चालू प्रोजेक्ट में फ्लैट का निर्माण (SAC 9954)",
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


def special_uses(rate: Decimal, on: date, lang: str = "en") -> list[str]:
    """Where `rate` is still legal on `on` although the general schedule dropped it."""
    return [
        s.use_hi if lang == "hi" else s.use_en
        for s in SPECIAL_RATES
        if s.rate == rate
        and s.effective_from <= on
        and (s.until is None or on <= s.until)
        and rate not in valid_rates_on(on)
    ]
