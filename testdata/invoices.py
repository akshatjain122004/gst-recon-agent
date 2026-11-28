"""Generate clients, suppliers and their true invoices for a set of tax periods.

Everything is driven by one `random.Random`, so the same seed gives the same data.
"""

import calendar
import random
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from faker import Faker

from app.core.gst_rates import RATE_SCHEDULES, valid_rates_on
from app.core.money import ZERO, round_money, round_rupee, tax_on
from testdata.gstin import SUPPLIER_STATES, random_gstin, random_pan
from testdata.model import (
    Client,
    Invoice,
    ItcBlockReason,
    Item,
    NumberStyle,
    Supplier,
    SupplierKind,
    Truth,
)

# How often each rate appears on generated items, by schedule. Only rates valid in that
# schedule may appear (checked in tests).
_RATE_WEIGHTS: dict[date, dict[str, int]] = {
    RATE_SCHEDULES[0].effective_from: {"18": 45, "12": 18, "5": 20, "28": 8, "0": 6, "3": 3},
    RATE_SCHEDULES[1].effective_from: {"18": 58, "5": 30, "0": 6, "40": 3, "3": 3},
}
_CESS_RATE_ON_28 = Decimal("12")  # legacy: compensation cess on some 28% goods

_NAME_SUFFIXES = (
    "Traders", "Enterprises", "& Sons", "Pvt Ltd", "Industries", "Agencies",
    "Distributors", "Steel", "Chemicals", "Textiles", "Electricals", "Hardware",
    "Logistics", "Packaging", "Pharma", "Paper Mart",
)  # fmt: skip
_CLIENT_SUFFIXES = ("Manufacturing Co", "Retail Pvt Ltd", "Foods", "Auto Parts", "Garments")
_PREFIXES = ("INV", "SI", "TI", "BILL", "GST", "TAX")
_STYLE_WEIGHTS = {
    NumberStyle.SLASH_FY: 35,
    NumberStyle.PLAIN: 25,
    NumberStyle.DASH: 20,
    NumberStyle.LONG_FY: 10,
    NumberStyle.SERIES: 10,
}
_CLIENT_STATES = ("27", "24", "09", "08", "23", "33", "29", "06", "19", "36")


@dataclass(frozen=True)
class GenConfig:
    clients: int = 5
    invoices_per_period: int = 200  # per client
    periods: tuple[str, ...] = ("202509", "202510")
    seed: int = 42
    client_sheet_share: float = 0.4  # share of clients whose books are their own Excel
    intra_state_share: float = 0.6
    branch_share: float = 0.15  # suppliers with other GSTINs under the same PAN
    credit_note_share: float = 0.03
    pos_mismatch_share: float = 0.02  # out-of-state supplier charged CGST+SGST


def financial_year(d: date) -> tuple[int, int]:
    start = d.year if d.month >= 4 else d.year - 1
    return start, start + 1


def format_number(style: NumberStyle, prefix: str, seq: int, d: date) -> str:
    fy_start, fy_end = financial_year(d)
    match style:
        case NumberStyle.SLASH_FY:
            return f"{prefix}/{fy_start % 100:02d}-{fy_end % 100:02d}/{seq:04d}"
        case NumberStyle.PLAIN:
            return str(seq)
        case NumberStyle.DASH:
            return f"{prefix}-{seq:04d}"
        case NumberStyle.LONG_FY:
            return f"{fy_start}-{fy_end % 100:02d}/{seq}"
        case NumberStyle.SERIES:
            return f"{prefix}{seq}"


def credit_note_number(supplier: Supplier, seq: int) -> str:
    return f"CN/{seq:03d}" if supplier.number_style != NumberStyle.PLAIN else f"CN{seq}"


def period_dates(period: str) -> tuple[date, date]:
    year, month = int(period[:4]), int(period[4:])
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def pick_rate(rng: random.Random, on: date) -> Decimal:
    schedule_start = max(s for s in _RATE_WEIGHTS if s <= on)
    weights = _RATE_WEIGHTS[schedule_start]
    rate = Decimal(rng.choices(list(weights), weights=list(weights.values()))[0])
    if rate not in valid_rates_on(on):
        raise ValueError(f"rate weights list {rate}%, which is not valid on {on}")
    return rate


def make_item(
    rate: Decimal, taxable: Decimal, intra_state: bool, *, cess_rate: Decimal = ZERO
) -> Item:
    if intra_state:
        half = tax_on(taxable, rate / 2)
        igst, cgst, sgst = ZERO, half, half
    else:
        igst, cgst, sgst = tax_on(taxable, rate), ZERO, ZERO
    return Item(rate, taxable, igst, cgst, sgst, tax_on(taxable, cess_rate))


def invoice_total(items: tuple[Item, ...], *, reverse_charge: bool = False) -> Decimal:
    """Bills are rounded to the rupee, so ±₹1 differences appear naturally downstream.

    Under reverse charge the supplier doesn't collect tax: the bill is the taxable value
    and the buyer pays the tax (2B still reports the tax amounts). See decision 0003.
    """
    taxable = sum((i.taxable for i in items), ZERO)
    tax = sum((i.igst + i.cgst + i.sgst + i.cess for i in items), ZERO)
    return round_rupee(taxable if reverse_charge else taxable + tax)


def _random_taxable(rng: random.Random) -> Decimal:
    # Log-uniform between ₹500 and ₹5,00,000, in paise.
    paise = int(10 ** rng.uniform(4.7, 7.7))
    return round_money(Decimal(paise) / 100)


def _company_name(fake: Faker, rng: random.Random, suffixes: tuple[str, ...]) -> str:
    first = fake.last_name()
    if rng.random() < 0.3:
        return f"Shree {first} {rng.choice(suffixes)}"
    if rng.random() < 0.3:
        return f"{first} {fake.last_name()} {rng.choice(suffixes)}"
    return f"{first} {rng.choice(suffixes)}"


def _make_client(rng: random.Random, fake: Faker, n: int, cfg: GenConfig) -> Client:
    style = "client_sheet" if rng.random() < cfg.client_sheet_share else "tally"
    return Client(
        key=f"C{n}",
        name=_company_name(fake, rng, _CLIENT_SUFFIXES),
        gstin=random_gstin(rng, state=_CLIENT_STATES[(n - 1) % len(_CLIENT_STATES)]),
        books_style=style,
    )


def _make_suppliers(
    rng: random.Random, fake: Faker, client: Client, cfg: GenConfig
) -> list[Supplier]:
    count = max(8, cfg.invoices_per_period // 6)
    kinds = [SupplierKind.RECURRING, SupplierKind.RECURRING, SupplierKind.RCM]
    if cfg.pos_mismatch_share > 0:
        kinds.append(SupplierKind.OUT_OF_STATE_LOCAL_TAX)
    kinds += [SupplierKind.REGULAR] * (count - len(kinds))

    out_of_state = [s for s in SUPPLIER_STATES if s != client.state]
    suppliers = []
    for i, kind in enumerate(kinds, start=1):
        intra = kind != SupplierKind.OUT_OF_STATE_LOCAL_TAX and (
            kind == SupplierKind.RECURRING or rng.random() < cfg.intra_state_share
        )
        state = client.state if intra else rng.choice(out_of_state)
        pan = random_pan(rng)
        other: tuple[str, ...] = ()
        if kind == SupplierKind.REGULAR and rng.random() < cfg.branch_share:
            branch_states = rng.sample([s for s in SUPPLIER_STATES if s != state], 2)
            other = tuple(
                random_gstin(rng, state=s, pan=pan) for s in branch_states[: rng.randint(1, 2)]
            )
        style = rng.choices(list(_STYLE_WEIGHTS), weights=list(_STYLE_WEIGHTS.values()))[0]
        prefix = (
            rng.choice("ABCDEFGHKMRST") if style == NumberStyle.SERIES else rng.choice(_PREFIXES)
        )
        name = _company_name(fake, rng, _NAME_SUFFIXES)
        recurring_taxable = recurring_rate = None
        if kind == SupplierKind.RECURRING:
            name = f"{fake.last_name()} {'Properties' if i == 1 else 'Facility Services'}"
            recurring_taxable = Decimal(rng.randrange(15, 150) * 1000)
            recurring_rate = Decimal("18")
        elif kind == SupplierKind.RCM:
            name = f"{fake.last_name()} Roadways"
        elif kind == SupplierKind.OUT_OF_STATE_LOCAL_TAX:
            name = f"Hotel {fake.last_name()} Residency"
        suppliers.append(
            Supplier(
                key=f"{client.key}-S{i:02d}",
                client_key=client.key,
                name=name,
                gstin=random_gstin(rng, state=state, pan=pan),
                kind=kind,
                number_style=style,
                number_prefix=prefix,
                other_gstins=other,
                recurring_taxable=recurring_taxable,
                recurring_rate=recurring_rate,
            )
        )
    return suppliers


class _Sequencer:
    """Each supplier's running document number. Gaps model sales to other customers."""

    def __init__(self, rng: random.Random) -> None:
        self._rng = rng
        self._next: dict[tuple[str, str], int] = {}

    def next(self, supplier_key: str, series: str, *, consecutive: bool = False) -> int:
        key = (supplier_key, series)
        current = self._next.get(key, self._rng.randint(1, 400))
        self._next[key] = current + (1 if consecutive else self._rng.randint(1, 25))
        return current


def _items_for(
    rng: random.Random, supplier: Supplier, client: Client, on: date
) -> tuple[tuple[Item, ...], str, bool, bool, ItcBlockReason | None]:
    """Items, place of supply, reverse charge, ITC available, block reason."""
    pos = client.state
    if supplier.kind == SupplierKind.OUT_OF_STATE_LOCAL_TAX:
        # Hotel stay in another state: POS is the hotel's state, so CGST+SGST is charged,
        # and 2B blocks ITC because the recipient is registered elsewhere.
        items = (make_item(Decimal("5"), _random_taxable(rng), intra_state=True),)
        return items, supplier.state, False, False, ItcBlockReason.POS_SAME_AS_SUPPLIER
    intra = supplier.state == pos
    if supplier.kind == SupplierKind.RECURRING:
        if supplier.recurring_taxable is None or supplier.recurring_rate is None:
            raise ValueError(f"recurring supplier {supplier.key} has no fixed amount")
        items = (make_item(supplier.recurring_rate, supplier.recurring_taxable, intra),)
        return items, pos, False, True, None
    if supplier.kind == SupplierKind.RCM:
        items = (make_item(Decimal("5"), _random_taxable(rng), intra),)
        return items, pos, True, True, None
    n_items = 1 if rng.random() < 0.85 else 2
    items_list = []
    for _ in range(n_items):
        rate = pick_rate(rng, on)
        cess = _CESS_RATE_ON_28 if rate == 28 and rng.random() < 0.3 else ZERO
        item = make_item(rate, _random_taxable(rng), intra, cess_rate=cess)
        # GSTR-1 reports one line per rate per invoice, so a repeated rate is dropped (after
        # drawing it, so the random stream and every other invoice stay the same).
        if all(i.rate != rate for i in items_list):
            items_list.append(item)
    return tuple(items_list), pos, False, True, None


def generate_truth(cfg: GenConfig) -> Truth:
    rng = random.Random(cfg.seed)
    fake = Faker("en_IN")
    fake.seed_instance(cfg.seed)
    truth = Truth(periods=cfg.periods)
    seq = _Sequencer(rng)

    for n in range(1, cfg.clients + 1):
        client = _make_client(rng, fake, n, cfg)
        suppliers = _make_suppliers(rng, fake, client, cfg)
        truth.clients.append(client)
        truth.suppliers.extend(suppliers)
        regular = [s for s in suppliers if s.kind == SupplierKind.REGULAR]
        special = {k: [s for s in suppliers if s.kind == k] for k in SupplierKind}
        # Zipf-ish: a few suppliers send most of the bills.
        weights = [1 / (i + 1) for i in range(len(regular))]

        for period in cfg.periods:
            start, end = period_dates(period)
            plan: list[tuple[Supplier, date]] = []
            for s in special[SupplierKind.RECURRING]:
                plan.append((s, start))  # billed on the 1st every month
            n_special = round(cfg.invoices_per_period * cfg.pos_mismatch_share)
            for s in special[SupplierKind.OUT_OF_STATE_LOCAL_TAX]:
                plan += [(s, _random_day(rng, start, end)) for _ in range(n_special)]
            for s in special[SupplierKind.RCM]:
                plan += [(s, _random_day(rng, start, end)) for _ in range(2)]
            while len(plan) < cfg.invoices_per_period:
                s = rng.choices(regular, weights=weights)[0]
                plan.append((s, _random_day(rng, start, end)))
            # Numbers must rise with dates for each supplier.
            plan.sort(key=lambda p: (p[1], p[0].key))

            for supplier, on in plan:
                is_cn = (
                    supplier.kind == SupplierKind.REGULAR and rng.random() < cfg.credit_note_share
                )
                items, pos, rcm, itc, reason = _items_for(rng, supplier, client, on)
                if is_cn:
                    number_seq = seq.next(supplier.key, "CN", consecutive=True)
                    number = credit_note_number(supplier, number_seq)
                    # Credit notes are usually a fraction of an earlier bill.
                    items = tuple(
                        make_item(
                            i.rate,
                            round_money(i.taxable * Decimal(rng.randint(5, 40)) / 100),
                            supplier.state == pos,
                        )
                        for i in items
                    )
                else:
                    number_seq = seq.next(
                        supplier.key, "INV", consecutive=supplier.kind == SupplierKind.RECURRING
                    )
                    number = format_number(
                        supplier.number_style, supplier.number_prefix, number_seq, on
                    )
                uid = f"{client.key}-{period}-{len(truth.invoices) + 1:05d}"
                truth.invoices.append(
                    Invoice(
                        uid=uid,
                        client_key=client.key,
                        supplier_key=supplier.key,
                        supplier_gstin=supplier.gstin,
                        supplier_name=supplier.name,
                        period=period,
                        seq=number_seq,
                        number=number,
                        invoice_date=on,
                        doc_type="credit_note" if is_cn else "invoice",
                        items=items,
                        total=invoice_total(items, reverse_charge=rcm),
                        place_of_supply=pos,
                        reverse_charge=rcm,
                        itc_available=itc,
                        itc_block_reason=reason,
                    )
                )
    return truth


def _random_day(rng: random.Random, start: date, end: date) -> date:
    return date.fromordinal(rng.randint(start.toordinal(), end.toordinal()))
