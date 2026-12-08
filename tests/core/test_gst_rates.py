from datetime import date
from decimal import Decimal

import pytest

from app.core.gst_rates import is_valid_rate, schedule_on, valid_rates_on


def test_rates_switch_on_22_sep_2025() -> None:
    assert is_valid_rate(Decimal("12"), date(2025, 9, 21))
    assert not is_valid_rate(Decimal("12"), date(2025, 9, 22))
    assert is_valid_rate(Decimal("40"), date(2025, 9, 22))
    assert not is_valid_rate(Decimal("40"), date(2025, 9, 21))


def test_common_rates_valid_throughout() -> None:
    for on in (date(2018, 1, 1), date(2026, 1, 1)):
        assert {Decimal("0"), Decimal("5"), Decimal("18")} <= valid_rates_on(on)


def test_decimal_equality_ignores_trailing_zeros() -> None:
    assert is_valid_rate(Decimal("18.00"), date(2026, 1, 1))


def test_before_gst_is_an_error() -> None:
    with pytest.raises(ValueError, match="no GST rate schedule"):
        schedule_on(date(2017, 6, 30))


# ---- Special rates (interim answers D1, D2: decision 0014) --------------------------------


def test_28_percent_stays_legal_for_tobacco_until_31_jan_2026_only() -> None:
    from app.core.gst_rates import special_uses

    assert any("tobacco" in u for u in special_uses(Decimal("28"), date(2026, 1, 31)))
    assert special_uses(Decimal("28"), date(2026, 2, 1)) == []
    assert special_uses(Decimal("28"), date(2025, 9, 21)) == []  # general rate then


def test_12_percent_stays_legal_for_legacy_construction() -> None:
    from app.core.gst_rates import special_uses

    assert any("construction" in u for u in special_uses(Decimal("12"), date(2026, 6, 1)))
    assert special_uses(Decimal("18"), date(2026, 6, 1)) == []


def test_special_rates_do_not_make_a_rate_generally_valid() -> None:
    assert not is_valid_rate(Decimal("28"), date(2025, 10, 1))
