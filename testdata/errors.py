"""Copy true invoices into both sides, plant errors and false-match traps, and record what
the engine is expected to say about every row.

Expected statuses follow docs/decisions/0004-answer-key-semantics.md. Each invoice gets at
most one error, so every expectation is unambiguous.
"""

import random
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum

from app.core.gstin import GSTIN_CHARSET
from app.core.money import round_money
from app.recon.defaults import DATE_TOLERANCE_DAYS
from app.recon.status import MatchMethod, MatchStatus
from testdata.invoices import financial_year, invoice_total, make_item, period_dates
from testdata.model import (
    BookRecord,
    Client,
    Gstr2bRecord,
    Invoice,
    Item,
    Supplier,
    SupplierKind,
    Truth,
)
from testdata.sides import assign_row_ids, next_period, to_2b, to_book


class ErrorType(StrEnum):
    MISSING_IN_2B = "missing_in_2b"  # supplier didn't file
    MISSING_IN_BOOKS = "missing_in_books"  # not booked
    NUMBER_FORMAT = "number_format"
    ROUNDING = "rounding"
    AMOUNT_DIFF = "amount_diff"
    DUPLICATE_IN_BOOKS = "duplicate_in_books"
    DUPLICATE_IN_2B = "duplicate_in_2b"
    GSTIN_BRANCH = "gstin_branch"  # booked under another GSTIN of the same PAN
    GSTIN_TYPO = "gstin_typo"  # client sheets only; caught at import
    DATE_SHIFT_WITHIN = "date_shift_within"
    DATE_SHIFT_BEYOND = "date_shift_beyond"
    DATE_SHIFT_ACROSS_MONTH = "date_shift_across_month"  # 1-3 days, into another month
    TAX_SPLIT = "tax_split"
    LATE_FILING = "late_filing"
    LATE_FILING_AMOUNT_DIFF = "late_filing_amount_diff"  # filed late and amounts differ
    LATE_BOOKING = "late_booking"  # booked in the month after its 2B


class TrapType(StrEnum):
    NEAR_TWIN = "near_twin"
    FY_COLLISION = "fy_collision"
    SERIES_COLLISION = "series_collision"


class ImportFlag(StrEnum):
    INVALID_GSTIN = "invalid_gstin"


ERROR_WEIGHTS: dict[ErrorType, int] = {
    ErrorType.MISSING_IN_2B: 16,
    ErrorType.MISSING_IN_BOOKS: 10,
    ErrorType.NUMBER_FORMAT: 16,
    ErrorType.ROUNDING: 12,
    ErrorType.AMOUNT_DIFF: 8,
    ErrorType.DUPLICATE_IN_BOOKS: 5,
    ErrorType.DUPLICATE_IN_2B: 3,
    ErrorType.GSTIN_BRANCH: 5,
    ErrorType.GSTIN_TYPO: 3,
    ErrorType.DATE_SHIFT_WITHIN: 4,
    ErrorType.DATE_SHIFT_BEYOND: 4,
    ErrorType.DATE_SHIFT_ACROSS_MONTH: 4,
    ErrorType.TAX_SPLIT: 2,
    ErrorType.LATE_FILING: 8,
    ErrorType.LATE_FILING_AMOUNT_DIFF: 3,
    ErrorType.LATE_BOOKING: 3,
}


@dataclass(frozen=True)
class Expectation:
    status: MatchStatus | None  # None only for rows flagged at import
    partner: str | None  # row id on the other side
    method: MatchMethod | None = None
    error: ErrorType | None = None
    trap: TrapType | None = None
    import_flag: ImportFlag | None = None


@dataclass(frozen=True)
class ErrorConfig:
    error_rate: float = 0.15
    trap_rate: float = 0.02  # traps added, as a share of invoices per client-period
    every_type: bool = False  # force at least one of every feasible error and trap per client
    seed: int = 42


@dataclass
class Sides:
    gstr2b: list[Gstr2bRecord] = field(default_factory=list)
    books: list[BookRecord] = field(default_factory=list)
    expected: dict[str, Expectation] = field(default_factory=dict)  # by final row id


class _Builder:
    """Collects rows with temporary ids and their expectations."""

    def __init__(self) -> None:
        self.gstr2b: list[Gstr2bRecord] = []
        self.books: list[BookRecord] = []
        self.expected: dict[str, Expectation] = {}
        self._n = 0
        self._vouchers: dict[tuple[str, str], int] = {}

    def _tmp(self, side: str) -> str:
        self._n += 1
        return f"{side}{self._n}"

    def add_2b(self, inv: Invoice, *, supplier_period: str | None = None) -> Gstr2bRecord:
        rec = to_2b(inv, self._tmp("g"), supplier_period=supplier_period)
        self.gstr2b.append(rec)
        return rec

    def add_book(self, inv: Invoice) -> BookRecord:
        key = (inv.client_key, inv.period)
        self._vouchers[key] = self._vouchers.get(key, 0) + 1
        rec = to_book(inv, self._tmp("b"), self._vouchers[key])
        self.books.append(rec)
        return rec

    def replace_book(self, rec: BookRecord, **changes: object) -> BookRecord:
        new = replace(rec, **changes)
        self.books[self.books.index(rec)] = new
        return new

    def pair(
        self,
        book: BookRecord,
        g: Gstr2bRecord,
        status: MatchStatus,
        error: ErrorType | None = None,
        trap: TrapType | None = None,
        method: MatchMethod | None = None,
    ) -> None:
        self.expected[book.row_id] = Expectation(status, g.row_id, method, error, trap)
        self.expected[g.row_id] = Expectation(status, book.row_id, method, error, trap)

    def alone(
        self,
        rec: BookRecord | Gstr2bRecord,
        status: MatchStatus | None,
        error: ErrorType | None = None,
        trap: TrapType | None = None,
        import_flag: ImportFlag | None = None,
    ) -> None:
        self.expected[rec.row_id] = Expectation(status, None, None, error, trap, import_flag)


# ---- Book-side variations ---------------------------------------------------------------


def renumber_compatibly(rng: random.Random, inv: Invoice) -> str:
    """Write the same invoice number differently, keeping it *compatible*: equal core
    (digits), and prefix / FY either equal or missing on one side."""
    number = inv.number
    options: list[Callable[[], str]] = [
        lambda: number.lower(),
        lambda: number.replace("/", " / ") if "/" in number else f" {number} ",
        lambda: number.replace("-", ""),
    ]
    if number.isdigit():  # plain: pad, or add the supplier's usual prefix
        options += [lambda: f"{int(number):05d}", lambda: f"INV-{number}"]
    elif inv.doc_type == "invoice" and number.count("/") == 2 and len(number.split("/")[1]) == 5:
        prefix, fy, seq = number.split("/")
        start, _ = financial_year(inv.invoice_date)
        options += [
            lambda: f"{prefix}-{fy}-{seq}",  # INV-25-26-0045
            lambda: str(int(seq)),  # core only: prefix and FY missing on one side
            lambda: f"{prefix}/{start}-{fy[3:]}/{int(seq)}",  # long FY, unpadded
            lambda: f"{fy}/{seq}",  # prefix dropped, FY kept
        ]
    candidates = [v for v in (opt() for opt in options) if v != number]
    return rng.choice(candidates)


def _rounding_change(rng: random.Random, book: BookRecord) -> dict[str, Decimal]:
    """Taxable off by up to ₹1 and total off by ₹1: within tolerance."""
    delta = Decimal(rng.choice([1, -1])) * Decimal(rng.randint(1, 100)) / 100
    return {
        "taxable_value": book.taxable_value + delta,
        "total": book.total + (Decimal("1.00") if delta > 0 else Decimal("-1.00")),
    }


def _scaled_items(items: tuple[Item, ...], factor: Decimal, intra: bool) -> tuple[Item, ...]:
    return tuple(make_item(i.rate, round_money(i.taxable * factor), intra) for i in items)


def _book_amounts(items: tuple[Item, ...], reverse_charge: bool) -> dict[str, Decimal]:
    zero = Decimal("0.00")
    return {
        "taxable_value": sum((i.taxable for i in items), zero),
        "igst": sum((i.igst for i in items), zero),
        "cgst": sum((i.cgst for i in items), zero),
        "sgst": sum((i.sgst for i in items), zero),
        "cess": sum((i.cess for i in items), zero),
        "total": invoice_total(items, reverse_charge=reverse_charge),
    }


def _changed_amounts(rng: random.Random, inv: Invoice) -> dict[str, Decimal]:
    """Book amounts 5-30% off the bill's, on every item."""
    pct = Decimal(rng.randint(5, 30)) * rng.choice([1, -1])
    intra = inv.supplier_gstin[:2] == inv.place_of_supply
    items = _scaled_items(inv.items, 1 + pct / 100, intra)
    return _book_amounts(items, inv.reverse_charge)


def _shift_date(rng: random.Random, on: date, period: str, days: range) -> date:
    """Move a date by `days` (either direction) while staying in the same period."""
    start, end = period_dates(period)
    for _ in range(50):
        shifted = on + timedelta(days=rng.choice([1, -1]) * rng.choice(days))
        if start <= shifted <= end:
            return shifted
    raise ValueError(f"cannot shift {on} by {days} inside {period}")


def _typo(rng: random.Random, gstin: str) -> str:
    i = rng.randrange(2, 15)  # keep the state code, so it still looks plausible
    return gstin[:i] + rng.choice([c for c in GSTIN_CHARSET if c != gstin[i]]) + gstin[i + 1 :]


# ---- Main entry -------------------------------------------------------------------------


def _feasible(
    err: ErrorType,
    inv: Invoice,
    truth: Truth,
    suppliers: dict[str, Supplier],
    clients: dict[str, Client],
) -> bool:
    supplier = suppliers[inv.supplier_key]
    if err == ErrorType.GSTIN_BRANCH:
        return bool(supplier.other_gstins)
    if err == ErrorType.GSTIN_TYPO:
        return clients[inv.client_key].books_style == "client_sheet"
    if err in (ErrorType.LATE_FILING, ErrorType.LATE_FILING_AMOUNT_DIFF, ErrorType.LATE_BOOKING):
        return inv.period != truth.periods[-1]
    if err == ErrorType.TAX_SPLIT:
        # A split needs tax to split; on a 0% bill both files would be identical.
        return inv.igst + inv.cgst + inv.sgst >= Decimal("2.00")
    if err in (ErrorType.DATE_SHIFT_WITHIN, ErrorType.DATE_SHIFT_BEYOND):
        start, end = period_dates(inv.period)
        return (end - start).days >= 2 * 15
    return True


def inject(truth: Truth, cfg: ErrorConfig) -> Sides:
    rng = random.Random(f"errors:{cfg.seed}")
    suppliers = {s.key: s for s in truth.suppliers}
    clients = {c.key: c for c in truth.clients}
    b = _Builder()

    for client in truth.clients:
        mine = [i for i in truth.invoices if i.client_key == client.key]
        # Errors only hit ordinary bills; credit notes, RCM and the blocked-ITC hotel stay
        # clean so their own expectations (ITC eligibility) stay simple.
        pool = [
            i
            for i in mine
            if i.doc_type == "invoice"
            and suppliers[i.supplier_key].kind in (SupplierKind.REGULAR, SupplierKind.RECURRING)
        ]
        rng.shuffle(pool)
        plan: dict[str, ErrorType] = {}
        if cfg.every_type:
            for err in ErrorType:
                pick = next(
                    (
                        i
                        for i in pool
                        if i.uid not in plan and _feasible(err, i, truth, suppliers, clients)
                    ),
                    None,
                )
                if pick is not None:
                    plan[pick.uid] = err
        target = round(len(pool) * cfg.error_rate)
        for inv in pool:
            if len(plan) >= target:
                break
            if inv.uid in plan:
                continue
            feasible = [e for e in ErrorType if _feasible(e, inv, truth, suppliers, clients)]
            weights = [ERROR_WEIGHTS[e] for e in feasible]
            plan[inv.uid] = rng.choices(feasible, weights=weights)[0]

        for inv in sorted(mine, key=lambda i: (i.period, i.invoice_date, i.uid)):
            _apply(b, rng, inv, plan.get(inv.uid), suppliers)

        for period in truth.periods:
            n_traps = round(sum(1 for i in mine if i.period == period) * cfg.trap_rate)
            kinds = list(TrapType) if cfg.every_type else []
            kinds += [rng.choice(list(TrapType)) for _ in range(max(0, n_traps - len(kinds)))]
            regular = [s for s in suppliers.values() if s.client_key == client.key
                       and s.kind == SupplierKind.REGULAR]  # fmt: skip
            for n, trap in enumerate(kinds):
                _add_trap(b, rng, trap, rng.choice(regular), client.state, period, n)

    gstr2b, books, mapping = assign_row_ids(b.gstr2b, b.books)
    expected = {
        mapping[tmp]: replace(e, partner=mapping[e.partner] if e.partner else None)
        for tmp, e in b.expected.items()
    }
    return Sides(gstr2b=gstr2b, books=books, expected=expected)


def _apply(
    b: _Builder,
    rng: random.Random,
    inv: Invoice,
    err: ErrorType | None,
    suppliers: dict[str, Supplier],
) -> None:
    S = MatchStatus
    match err:
        case None:
            b.pair(b.add_book(inv), b.add_2b(inv), S.MATCHED)
        case ErrorType.MISSING_IN_2B:
            b.alone(b.add_book(inv), S.MISSING_IN_2B, err)
        case ErrorType.MISSING_IN_BOOKS:
            b.alone(b.add_2b(inv), S.MISSING_IN_BOOKS, err)
        case ErrorType.NUMBER_FORMAT:
            book = b.add_book(inv)
            book = b.replace_book(book, number=renumber_compatibly(rng, inv))
            b.pair(book, b.add_2b(inv), S.MATCHED, err)
        case ErrorType.ROUNDING:
            book = b.add_book(inv)
            book = b.replace_book(book, **_rounding_change(rng, book))
            b.pair(book, b.add_2b(inv), S.MATCHED, err)
        case ErrorType.AMOUNT_DIFF:
            book = b.replace_book(b.add_book(inv), **_changed_amounts(rng, inv))
            b.pair(book, b.add_2b(inv), S.AMOUNT_MISMATCH, err)
        case ErrorType.DUPLICATE_IN_BOOKS:
            # The whole group is held, with its 2B row: order never picks the claim (B3).
            for rec in (b.add_book(inv), b.add_2b(inv), b.add_book(inv)):
                b.alone(rec, S.DUPLICATE_IN_BOOKS, err)
        case ErrorType.DUPLICATE_IN_2B:
            for rec in (b.add_book(inv), b.add_2b(inv), b.add_2b(inv)):
                b.alone(rec, S.DUPLICATE_IN_2B, err)
        case ErrorType.GSTIN_BRANCH:
            branch = rng.choice(suppliers[inv.supplier_key].other_gstins)
            book = b.replace_book(b.add_book(inv), supplier_gstin=branch)
            b.pair(book, b.add_2b(inv), S.GSTIN_MISMATCH, err)
        case ErrorType.GSTIN_TYPO:
            book = b.replace_book(b.add_book(inv), supplier_gstin=_typo(rng, inv.supplier_gstin))
            b.alone(book, None, err, import_flag=ImportFlag.INVALID_GSTIN)
            b.alone(b.add_2b(inv), S.MISSING_IN_BOOKS, err)
        case ErrorType.DATE_SHIFT_WITHIN | ErrorType.DATE_SHIFT_BEYOND:
            within = err == ErrorType.DATE_SHIFT_WITHIN
            days = range(1, DATE_TOLERANCE_DAYS + 1) if within else range(5, 16)
            shifted = _shift_date(rng, inv.invoice_date, inv.period, days)
            book = b.replace_book(b.add_book(inv), invoice_date=shifted)
            b.pair(book, b.add_2b(inv), S.MATCHED, err)  # same month: matched (B1, 0015)
        case ErrorType.DATE_SHIFT_ACROSS_MONTH:
            start, end = period_dates(inv.period)
            k = timedelta(days=rng.choice(range(1, DATE_TOLERANCE_DAYS + 1)))
            shifted = start - k if rng.random() < 0.5 else end + k
            book = b.replace_book(b.add_book(inv), invoice_date=shifted)
            b.pair(book, b.add_2b(inv), S.DATE_MISMATCH, err)  # another month: review (B1)
        case ErrorType.TAX_SPLIT:
            intra = inv.supplier_gstin[:2] == inv.place_of_supply
            items = tuple(make_item(i.rate, i.taxable, not intra) for i in inv.items)
            book = b.add_book(inv)
            amounts = _book_amounts(items, inv.reverse_charge)
            amounts["total"] = book.total  # same bill total, only the split differs
            book = b.replace_book(book, **amounts)
            b.pair(book, b.add_2b(inv), S.TAX_HEAD_MISMATCH, err)
        case ErrorType.LATE_FILING:
            book = b.add_book(inv)
            g = b.add_2b(inv, supplier_period=next_period(inv.period))
            b.pair(book, g, S.MATCHED, err, method=MatchMethod.CARRIED_FORWARD)
        case ErrorType.LATE_FILING_AMOUNT_DIFF:
            book = b.replace_book(b.add_book(inv), **_changed_amounts(rng, inv))
            g = b.add_2b(inv, supplier_period=next_period(inv.period))
            # CA rule B9 (decision 0015): filed late and the amount differs -> kept apart.
            b.alone(book, S.MISSING_IN_2B, err)
            b.alone(g, S.MISSING_IN_BOOKS, err)
        case ErrorType.LATE_BOOKING:
            g = b.add_2b(inv)
            book = b.add_book(replace(inv, period=next_period(inv.period)))
            b.pair(book, g, S.PROBABLE_MATCH, err, method=MatchMethod.CARRIED_FORWARD)


def _add_trap(
    b: _Builder,
    rng: random.Random,
    trap: TrapType,
    supplier: Supplier,
    client_state: str,
    period: str,
    n: int,
) -> None:
    """Two different real invoices that look alike: one only in books, one only in 2B.
    Same supplier, date and amount; only the invoice number tells them apart."""
    start, end = period_dates(period)
    on = date.fromordinal(rng.randint(start.toordinal(), end.toordinal()))
    taxable = round_money(Decimal(rng.randint(2000, 200000)) + Decimal(rng.randint(0, 99)) / 100)
    # Far above the supplier's normal series (which starts below 400), so no clash.
    seq = 90000 + 10 * rng.randint(0, 899) + n

    fy_start, fy_end = financial_year(on)
    fy = f"{fy_start % 100:02d}-{fy_end % 100:02d}"
    prev_fy = f"{(fy_start - 1) % 100:02d}-{fy_start % 100:02d}"
    letters = "ABCDEFGHKMRST"
    a, other = rng.sample(letters, 2)
    numbers = {
        TrapType.NEAR_TWIN: (f"{supplier.number_prefix}-{seq:06d}",
                             f"{supplier.number_prefix}-{seq + 1:06d}"),
        TrapType.FY_COLLISION: (f"INV/{fy}/{seq:04d}", f"INV/{prev_fy}/{seq:04d}"),
        TrapType.SERIES_COLLISION: (f"{a}{seq}", f"{other}{seq}"),
    }[trap]  # fmt: skip

    items = (make_item(Decimal("18"), taxable, supplier.state == client_state),)

    def doc(number: str, tag: str) -> Invoice:
        return Invoice(
            uid=f"TRAP-{supplier.client_key}-{period}-{trap.value}-{n}-{tag}",
            client_key=supplier.client_key,
            supplier_key=supplier.key,
            supplier_gstin=supplier.gstin,
            supplier_name=supplier.name,
            period=period,
            seq=seq,
            number=number,
            invoice_date=on,
            doc_type="invoice",
            items=items,
            total=invoice_total(items),
            place_of_supply=client_state,
            reverse_charge=False,
        )

    book = b.add_book(doc(numbers[0], "books"))
    g = b.add_2b(doc(numbers[1], "2b"))
    if trap == TrapType.NEAR_TWIN:
        b.alone(book, MatchStatus.MISSING_IN_2B, trap=trap)
        b.alone(g, MatchStatus.MISSING_IN_BOOKS, trap=trap)
    else:
        b.pair(book, g, MatchStatus.PROBABLE_MATCH, trap=trap)
