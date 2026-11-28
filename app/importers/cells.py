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


# ---- client-made sheets: amounts typed as text, dates in any order -----------------------

_CURRENCY = re.compile(r"^(₹|rs\.?|inr)\s*", re.IGNORECASE)
_MONTHS = {
    m: i
    for i, m in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1
    )
}


def cell_amount_lenient(value: Any) -> Decimal | None:
    """An amount as people type it: 1180000, "1,18,000.00", "₹ 500", "Rs. 500", "(500)".

    None for a blank cell. Raises ValueError for anything else; never guesses.
    """
    if is_blank(value):
        return None
    if not isinstance(value, str):
        return cell_money(value)
    text = value.strip()
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1].strip()
    # "-₹ 500", "₹ -500" and "Rs. -500" all occur: take the sign and the currency in any order.
    while True:
        if text.startswith("-"):
            negative, text = not negative, text[1:].strip()
        elif _CURRENCY.match(text):
            text = _CURRENCY.sub("", text, count=1).strip()
        else:
            break
    text = text.replace(",", "").replace(" ", "")
    if not re.fullmatch(r"\d+(\.\d+)?", text):
        raise ValueError(f"not an amount: {value!r}")
    amount = cell_money(text)
    return -amount if negative else amount


DateOrder = str  # "dmy" or "mdy"
DATE_ORDERS: tuple[DateOrder, ...] = ("dmy", "mdy")


def _year(text: str) -> int:
    year = int(text)
    return 2000 + year if len(text) == 2 else year


def numeric_date_parts(value: Any) -> tuple[int, int, int] | None:
    """(first, second, year) for text like 03/04/25 or 03-04-2025; None for anything else."""
    if not isinstance(value, str):
        return None
    m = re.fullmatch(r"\s*(\d{1,2})[/.-](\d{1,2})[/.-](\d{2}|\d{4})\s*", value)
    return (int(m[1]), int(m[2]), _year(m[3])) if m else None


def date_order_evidence(value: Any) -> DateOrder | None:
    """Which order a text date proves: '15/09/25' proves dmy, '09/15/25' proves mdy."""
    parts = numeric_date_parts(value)
    if parts is None:
        return None
    first, second, _ = parts
    if first > 12 >= second:
        return "dmy"
    if second > 12 >= first:
        return "mdy"
    return None


def cell_date_lenient(value: Any, order: DateOrder) -> tuple[date, date | None]:
    """(the date read with `order`, the other possible reading or None).

    Accepts date cells, Excel serials, 4-digit-year-first text (2025-09-05), month names
    (5-Sep-25, 05 Sep 2025) and numeric text in either order. A second reading is returned
    when the text is genuinely ambiguous (both parts 12 or less and different), so the
    caller can list it; `order` is the order a user confirmed for this sheet.
    """
    if order not in DATE_ORDERS:
        raise ValueError(f"unknown date order {order!r}")
    if isinstance(value, datetime):
        return value.date(), None
    if isinstance(value, date):
        return value, None
    if isinstance(value, int | float) and not isinstance(value, bool):
        return excel_serial_date(value), None
    text = cell_text(value)
    if text is None:
        raise ValueError("date is blank")
    if m := re.fullmatch(r"(\d{4})[/.-](\d{1,2})[/.-](\d{1,2})", text):
        return _real_date(int(m[1]), int(m[2]), int(m[3]), value), None
    if m := re.fullmatch(r"(\d{1,2})[\s/.-]*([A-Za-z]{3})[A-Za-z]*[\s/.,-]*(\d{2}|\d{4})", text):
        month = _MONTHS.get(m[2].lower())
        if month is None:
            raise ValueError(f"unknown month in {value!r}")
        return _real_date(_year(m[3]), month, int(m[1]), value), None
    parts = numeric_date_parts(text)
    if parts is None:
        raise ValueError(f"not a date: {value!r}")
    first, second, year = parts
    dmy = _safe_date(year, second, first)
    mdy = _safe_date(year, first, second)
    chosen, other = (dmy, mdy) if order == "dmy" else (mdy, dmy)
    if chosen is None:
        raise ValueError(f"{value!r} is not a real date when read as {order.upper()}")
    return chosen, (other if other != chosen else None)


def _real_date(year: int, month: int, day: int, raw: Any) -> date:
    found = _safe_date(year, month, day)
    if found is None:
        raise ValueError(f"not a real date: {raw!r}")
    return found


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None
