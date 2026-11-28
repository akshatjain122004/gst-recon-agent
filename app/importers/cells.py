"""Reading Excel cell values safely. openpyxl gives str, int, float, datetime or None.

Money: a float cell is converted with `Decimal(str(value))`, never `Decimal(value)`, so a
cell showing 0.3 becomes Decimal("0.3"), not 0.299999... Each reader raises ValueError
with a plain message; parsers turn that into an issue on the row.
"""

import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from app.core.money import round_money

_PLAIN_NUMBER = re.compile(r"-?\d+(\.\d+)?")
_EXCEL_EPOCH = date(1899, 12, 30)  # serial 1 = 1900-01-01, allowing for Excel's 1900 leap bug


def is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def cell_text(value: Any) -> str | None:
    """Text as typed. Whole-number cells (an invoice no. typed as 45) become "45"."""
    if is_blank(value):
        return None
    if isinstance(value, bool):
        raise ValueError(f"expected text, got {value!r}")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime | date):
        raise ValueError(f"expected text, got a date {value!r}")
    return str(value).strip()


def cell_decimal(value: Any) -> Decimal:
    """A number cell, or text holding a plain number (thousands commas allowed)."""
    if isinstance(value, bool) or is_blank(value):
        raise ValueError(f"expected a number, got {value!r}")
    if isinstance(value, int | Decimal):
        number = Decimal(value)
    elif isinstance(value, float):
        number = Decimal(str(value))
    elif isinstance(value, str):
        cleaned = value.strip().replace(",", "")
        if not _PLAIN_NUMBER.fullmatch(cleaned):
            raise ValueError(f"expected a number, got {value!r}")
        number = Decimal(cleaned)
    else:
        raise ValueError(f"expected a number, got {value!r}")
    if not number.is_finite():
        raise ValueError(f"expected a number, got {value!r}")
    return number


def cell_money(value: Any) -> Decimal:
    """An amount in rupees with at most two decimals, rounded to paise."""
    number = cell_decimal(value)
    if number != round_money(number):
        raise ValueError(f"amount has fractions of a paisa: {value!r}")
    return round_money(number)


def excel_serial_date(serial: int | float) -> date:
    if serial < 1 or serial > 2958465:  # 9999-12-31
        raise ValueError(f"{serial!r} is not an Excel date")
    if isinstance(serial, float) and not serial.is_integer():
        serial = int(serial)  # a time of day; the date part is what counts
    return _EXCEL_EPOCH + timedelta(days=int(serial))


def cell_date_day_first(value: Any) -> date:
    """A date cell, an Excel serial, or text DD/MM/YYYY or DD-MM-YYYY (4-digit year).

    Only for files whose format is known to be day-first (the portal's own Excel).
    Client sheets need the ambiguity checks in the purchase register importer instead.
    """
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, int | float) and not isinstance(value, bool):
        return excel_serial_date(value)
    text = cell_text(value)
    m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", text or "")
    if not m:
        raise ValueError(f"expected a date DD/MM/YYYY, got {value!r}")
    try:
        return date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError as e:
        raise ValueError(f"not a real date: {value!r}") from e
