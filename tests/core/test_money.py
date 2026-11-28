from decimal import Decimal

import pytest

from app.core.money import round_money, round_rupee, tax_on, to_paise


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1.005", "1.01"), ("1.004", "1.00"), ("2.675", "2.68"), ("-1.005", "-1.01")],
)
def test_round_money_is_half_up(value: str, expected: str) -> None:
    assert round_money(Decimal(value)) == Decimal(expected)


@pytest.mark.parametrize(
    ("value", "expected"), [("1179.50", "1180.00"), ("1179.49", "1179.00"), ("0.5", "1.00")]
)
def test_round_rupee(value: str, expected: str) -> None:
    result = round_rupee(Decimal(value))
    assert result == Decimal(expected)
    assert result.as_tuple().exponent == -2


def test_to_paise_is_exact_and_refuses_fractions() -> None:
    assert to_paise(Decimal("1180.05")) == 118005
    with pytest.raises(ValueError, match="fractional paise"):
        to_paise(Decimal("0.005"))


def test_tax_on() -> None:
    assert tax_on(Decimal("1000.00"), Decimal("18")) == Decimal("180.00")
    assert tax_on(Decimal("333.33"), Decimal("9")) == Decimal("30.00")  # 29.9997
