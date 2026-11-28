"""The one place money is rounded or converted. Money is Decimal, never float."""

from decimal import ROUND_HALF_UP, Decimal

PAISA = Decimal("0.01")
RUPEE = Decimal("1")
ZERO = Decimal("0.00")


def round_money(value: Decimal) -> Decimal:
    """Round to paise, half up (how GST amounts are rounded on invoices)."""
    return value.quantize(PAISA, rounding=ROUND_HALF_UP)


def round_rupee(value: Decimal) -> Decimal:
    """Round to the nearest rupee, half up, keeping two decimals (e.g. invoice totals)."""
    return value.quantize(RUPEE, rounding=ROUND_HALF_UP).quantize(PAISA)


def to_paise(value: Decimal) -> int:
    """Exact integer paise, for comparisons. Refuses values with fractional paise."""
    paise = value * 100
    if paise != paise.to_integral_value():
        raise ValueError(f"{value} has fractional paise; round it first")
    return int(paise)


def tax_on(taxable: Decimal, rate_percent: Decimal) -> Decimal:
    return round_money(taxable * rate_percent / 100)
