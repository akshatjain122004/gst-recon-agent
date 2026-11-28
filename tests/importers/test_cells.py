from datetime import date, datetime
from decimal import Decimal

import pytest

from app.importers.cells import (
    cell_amount_lenient,
    cell_date_day_first,
    cell_date_lenient,
    cell_money,
    cell_text,
    date_order_evidence,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (1180000, "1180000.00"),
        (0.3, "0.30"),  # Decimal(str(float)), not Decimal(float)
        ("1,18,000.00", "118000.00"),
        ("₹ 500", "500.00"),
        ("Rs. 1,500.50", "1500.50"),
        ("INR 75", "75.00"),
        ("-1,234.00", "-1234.00"),
        ("₹ -960.35", "-960.35"),
        ("-₹ 960.35", "-960.35"),
        ("(500)", "-500.00"),
        ("  42.10 ", "42.10"),
    ],
)
def test_lenient_amounts(raw: object, expected: str) -> None:
    value = cell_amount_lenient(raw)
    assert value == Decimal(expected)
    assert type(value) is Decimal


@pytest.mark.parametrize("raw", ["about 500", "1.2.3", "₹", "12,000 approx", "1.005", True])
def test_lenient_amount_rejects_junk(raw: object) -> None:
    with pytest.raises(ValueError):
        cell_amount_lenient(raw)


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_blank_amount_is_none(raw: object) -> None:
    assert cell_amount_lenient(raw) is None


def test_money_refuses_fractional_paise() -> None:
    with pytest.raises(ValueError, match="paisa"):
        cell_money(0.125)


def test_text_of_whole_number_cell() -> None:
    assert cell_text(45.0) == "45"
    assert cell_text(" INV-1 ") == "INV-1"


def test_day_first_portal_dates() -> None:
    assert cell_date_day_first("05/10/2025") == date(2025, 10, 5)
    assert cell_date_day_first(datetime(2025, 10, 5)) == date(2025, 10, 5)  # noqa: DTZ001
    assert cell_date_day_first(45935) == date(2025, 10, 5)  # Excel serial
    with pytest.raises(ValueError):
        cell_date_day_first("31/02/2025")


@pytest.mark.parametrize(
    ("raw", "order", "expected", "other"),
    [
        ("15/09/25", "dmy", date(2025, 9, 15), None),  # only one reading is a real date
        ("03/04/25", "dmy", date(2025, 4, 3), date(2025, 3, 4)),  # ambiguous: both listed
        ("03/04/25", "mdy", date(2025, 3, 4), date(2025, 4, 3)),
        ("05-05-2025", "dmy", date(2025, 5, 5), None),  # same either way
        ("2025-09-05", "dmy", date(2025, 9, 5), None),
        ("5-Sep-25", "mdy", date(2025, 9, 5), None),
        ("05 September 2025", "dmy", date(2025, 9, 5), None),
        (datetime(2025, 9, 5), "mdy", date(2025, 9, 5), None),  # noqa: DTZ001
    ],
)
def test_lenient_dates(raw: object, order: str, expected: date, other: date | None) -> None:
    assert cell_date_lenient(raw, order) == (expected, other)


@pytest.mark.parametrize("raw", ["15/15/25", "31/02/2025", "yesterday", "5-Foo-25", ""])
def test_lenient_date_rejects(raw: str) -> None:
    with pytest.raises(ValueError):
        cell_date_lenient(raw, "dmy")


def test_date_read_in_the_wrong_order_is_an_error_not_a_guess() -> None:
    with pytest.raises(ValueError, match="MDY"):
        cell_date_lenient("15/09/25", "mdy")


def test_date_order_evidence() -> None:
    assert date_order_evidence("15/09/25") == "dmy"
    assert date_order_evidence("09/15/25") == "mdy"
    assert date_order_evidence("03/04/25") is None
    assert date_order_evidence(datetime(2025, 9, 15)) is None  # noqa: DTZ001
