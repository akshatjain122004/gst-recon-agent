"""Invoice-number normaliser: split a supplier's invoice number into comparable parts.

    INV/24-25/0045  ->  prefix INV, fy 2425, core 45
    2024-25/45      ->  fy 2425, core 45
    A45             ->  prefix A, core 45

Two numbers are *compatible* when their cores are equal and prefix and FY are each equal
or missing on one side. Equal cores with a different prefix, FY or suffix is a *conflict*
(possibly a different invoice, never a match). The raw value is always kept.

Pure functions, no I/O. Bump NORMALISER_VERSION whenever a rule changes: stored parts
record the version that produced them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

NORMALISER_VERSION: Final = "1"

# Alphanumeric runs, split again where letters meet digits: "INV0045" -> INV, 0045.
_TOKEN = re.compile(r"[A-Z]+|[0-9]+")
_FIRST_GST_YEAR: Final = 2017  # GST began on 1 Jul 2017; earlier "FYs" are just numbers


class Compatibility(StrEnum):
    COMPATIBLE = "compatible"
    CONFLICT = "conflict"  # same core, different prefix / FY / suffix
    DIFFERENT = "different"  # different core


@dataclass(frozen=True, slots=True)
class InvoiceNumber:
    raw: str
    prefix: str | None
    fy: str | None  # "2425" for FY 2024-25
    core: str  # digit groups without leading zeros (and any inner letters), "-"-joined
    suffix: str | None
    version: str = NORMALISER_VERSION

    @property
    def digits(self) -> tuple[str, ...]:
        """FY then the core's digit groups: two numbers with different digits are
        different invoices, however similar the rest looks."""
        groups = tuple(t for t in self.core.split("-") if t.isdigit())
        return ((self.fy,) if self.fy else ()) + groups


def _fy_of(start: str, end: str) -> str | None:
    """'24','25' or '2024','25' -> '2425' when they name a plausible financial year."""
    if len(end) != 2 or len(start) not in (2, 4):
        return None
    year = int(start) if len(start) == 4 else 2000 + int(start)
    if not _FIRST_GST_YEAR <= year <= 2099 or (year + 1) % 100 != int(end):
        return None
    return f"{year % 100:02d}{end}"


def _find_fy(tokens: list[str]) -> tuple[str, int, int] | None:
    """First FY among the tokens: (fy, start index, end index exclusive). An FY counts
    only when another digit group follows it, so a number like "2425" stays a number."""
    digit_at = [i for i, t in enumerate(tokens) if t.isdigit()]
    if len(digit_at) < 2:
        return None
    last = digit_at[-1]
    for i in digit_at:
        if i >= last:
            break
        tok = tokens[i]
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        if nxt.isdigit() and i + 1 < last and (fy := _fy_of(tok, nxt)):
            return fy, i, i + 2
        if len(tok) in (4, 6) and (fy := _fy_of(tok[:-2], tok[-2:])):
            return fy, i, i + 1
    return None


def _strip_zeros(tok: str) -> str:
    return (tok.lstrip("0") or "0") if tok.isdigit() else tok


def normalise(raw: str) -> InvoiceNumber:
    tokens = _TOKEN.findall(raw.upper())
    fy = None
    if found := _find_fy(tokens):
        fy, start, end = found
        tokens = tokens[:start] + tokens[end:]

    digit_at = [i for i, t in enumerate(tokens) if t.isdigit()]
    if not digit_at:  # letters only (or nothing): the whole thing is the core
        return InvoiceNumber(raw=raw, prefix=None, fy=fy, core="".join(tokens), suffix=None)

    first, last = digit_at[0], digit_at[-1]
    prefix = "".join(tokens[:first]) or None
    suffix = "".join(tokens[last + 1 :]) or None
    core = "-".join(_strip_zeros(t) for t in tokens[first : last + 1])
    return InvoiceNumber(raw=raw, prefix=prefix, fy=fy, core=core, suffix=suffix)


def _clash(a: str | None, b: str | None) -> bool:
    """Prefix and FY: a clash only when both sides have one and they differ."""
    return a is not None and b is not None and a != b


def compare(a: InvoiceNumber, b: InvoiceNumber) -> Compatibility:
    if not a.core or a.core != b.core:
        return Compatibility.DIFFERENT
    # A suffix on one side only ("45" vs "45A") may be a separate invoice: conflict.
    if _clash(a.prefix, b.prefix) or _clash(a.fy, b.fy) or a.suffix != b.suffix:
        return Compatibility.CONFLICT
    return Compatibility.COMPATIBLE
