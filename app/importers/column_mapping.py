"""Find a purchase register's header row and work out which column is which.

Flow:
1. `propose_mapping` finds the header row (whatever row it's on, on whichever sheet) and
   maps headers from the synonym list. With a saved mapping for the same layout (same
   header signature) it applies that and needs no confirmation.
2. Headers it doesn't know are listed as `unmapped`. If an LLM is configured it may
   *suggest* a field for each, using only header names and masked value shapes. A
   suggestion is never applied on its own.
3. A user confirms with `confirm_mapping`: every unmapped header is assigned or ignored,
   and the sheet's date order (DD/MM or MM/DD) is chosen, helped by the evidence found.
   The confirmed mapping is saved per client so next month's upload maps automatically.
"""

import hashlib
import io
import json
import zipfile
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

import openpyxl
from pydantic import BaseModel, ConfigDict

from app.core.llm import LLMClient, ask_json, mask_value
from app.importers.cells import date_order_evidence, is_blank
from app.importers.purchase_fields import REQUIRED_FIELDS, SYNONYMS, BookField, norm_header

SheetRows = list[tuple[Any, ...]]
DateOrder = Literal["dmy", "mdy"]

HEADER_SCAN_ROWS = 30
MIN_HEADER_MATCHES = 4  # known headers needed before a row counts as the header row
SAMPLE_VALUES = 3  # masked sample values per unknown column sent to the LLM

_SYNONYM_INDEX: dict[str, tuple[BookField, int]] = {
    name: (field, rank)
    for field, ranks in SYNONYMS.items()
    for rank, names in enumerate(ranks, start=1)
    for name in names
}


class ImportFileError(ValueError):
    """The file can't be used at all (not Excel, no header row, layout changed)."""


class MappingError(ValueError):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


class ColumnChoice(BaseModel):
    model_config = ConfigDict(frozen=True)

    field: BookField
    column: int  # 0-based
    header: str
    source: Literal["synonym", "saved", "user"]


class UnmappedColumn(BaseModel):
    model_config = ConfigDict(frozen=True)

    column: int
    header: str
    reason: str
    suggestion: BookField | None = None  # an LLM suggestion, shown for confirmation only


class MappingProposal(BaseModel):
    sheet: str
    header_row: int  # 1-based Excel row
    headers: list[str]
    signature: str
    columns: dict[BookField, ColumnChoice]
    unmapped: list[UnmappedColumn]
    missing_required: list[BookField]
    date_evidence: dict[str, int]  # {"dmy": n, "mdy": n} from unambiguous text dates
    suggested_date_order: DateOrder | None
    date_order: DateOrder | None  # set when a saved mapping was applied
    needs_confirmation: bool
    notes: list[str]


class ConfirmedMapping(BaseModel):
    """What gets saved per client: headers (normalised) by field, and the date order."""

    model_config = ConfigDict(frozen=True)

    signature: str
    columns: dict[BookField, str]
    ignored: tuple[str, ...] = ()
    date_order: DateOrder


# ---- reading ----------------------------------------------------------------------------


def read_workbook(source: Path | bytes) -> dict[str, SheetRows]:
    """Every sheet's cell values. Dates come back as datetime, numbers as int / float."""
    try:
        stream = io.BytesIO(source) if isinstance(source, bytes) else source
        wb = openpyxl.load_workbook(stream, read_only=True, data_only=True)
    except (zipfile.BadZipFile, OSError, KeyError, ValueError) as e:
        raise ImportFileError(f"not a readable Excel file: {e}") from e
    try:
        return {ws.title: [tuple(r) for r in ws.iter_rows(values_only=True)] for ws in wb}
    finally:
        wb.close()


def match_header(text: Any) -> tuple[BookField, int] | None:
    return _SYNONYM_INDEX.get(norm_header(text))


def header_signature(headers: Iterable[Any]) -> str:
    """Identifies a layout by its header names (order-independent), so a saved mapping is
    reused only when the headers are the same."""
    names = sorted(n for n in (norm_header(h) for h in headers) if n)
    return hashlib.sha256("|".join(names).encode()).hexdigest()


def find_header(sheets: Mapping[str, SheetRows]) -> tuple[str, int]:
    """(sheet, 0-based row) of the row with the most known headers."""
    best: tuple[int, str, int] | None = None
    for sheet, rows in sheets.items():
        for i, row in enumerate(rows[:HEADER_SCAN_ROWS]):
            score = len({m[0] for v in row if (m := match_header(v))})
            if score >= MIN_HEADER_MATCHES and (best is None or score > best[0]):
                best = (score, sheet, i)
    if best is None:
        raise ImportFileError(
            "no header row found: expected columns such as Bill No, GSTIN, Taxable Value"
        )
    return best[1], best[2]


def find_header_by_signature(sheets: Mapping[str, SheetRows], signature: str) -> tuple[str, int]:
    for sheet, rows in sheets.items():
        for i, row in enumerate(rows[:HEADER_SCAN_ROWS]):
            if any(not is_blank(v) for v in row) and header_signature(row) == signature:
                return sheet, i
    raise ImportFileError("the column headers differ from the confirmed mapping; confirm again")


def _header_text(value: Any) -> str:
    return "" if value is None else str(value).strip()


# ---- proposing --------------------------------------------------------------------------


def _date_evidence(rows: SheetRows, start: int, column: int | None) -> Counter[str]:
    evidence: Counter[str] = Counter({"dmy": 0, "mdy": 0})
    if column is None:
        return evidence
    for row in rows[start:]:
        if column < len(row) and (order := date_order_evidence(row[column])):
            evidence[order] += 1
    return evidence


def _from_synonyms(
    headers: list[str],
) -> tuple[dict[BookField, ColumnChoice], list[UnmappedColumn]]:
    candidates: dict[BookField, list[tuple[int, int, str]]] = {}
    unknown: list[UnmappedColumn] = []
    for col, header in enumerate(headers):
        if not header:
            continue
        match = match_header(header)
        if match is None:
            unknown.append(UnmappedColumn(column=col, header=header, reason="unknown header"))
            continue
        field, rank = match
        candidates.setdefault(field, []).append((rank, col, header))
    columns: dict[BookField, ColumnChoice] = {}
    for field, options in candidates.items():
        rank, col, header = min(options)
        columns[field] = ColumnChoice(field=field, column=col, header=header, source="synonym")
        for _, other_col, other in sorted(options)[1:]:
            unknown.append(
                UnmappedColumn(
                    column=other_col,
                    header=other,
                    reason=f"also looks like {field.value}; {header!r} was used for it",
                )
            )
    return columns, sorted(unknown, key=lambda u: u.column)


def _from_saved(headers: list[str], saved: ConfirmedMapping) -> dict[BookField, ColumnChoice]:
    by_norm = {norm_header(h): (col, h) for col, h in enumerate(headers) if h}
    columns = {}
    for field, name in saved.columns.items():
        col, header = by_norm[name]
        columns[field] = ColumnChoice(field=field, column=col, header=header, source="saved")
    return columns


class _SuggestedField(BaseModel):
    header: str
    field: BookField | None


class _Suggestions(BaseModel):
    mappings: list[_SuggestedField]


_SUGGEST_SYSTEM = (
    "You map column headers of an Indian purchase register (a Tally export or a "
    "hand-made Excel sheet) to known fields. Values are masked: 9 = digit, A/a = letter. "
    "Answer null for a header that is none of the fields. Only suggest; a person confirms."
)


def _suggest(
    llm: LLMClient | None,
    rows: SheetRows,
    start: int,
    unmapped: list[UnmappedColumn],
    taken: Iterable[BookField],
) -> list[UnmappedColumn]:
    if llm is None or not unmapped:
        return unmapped
    taken = set(taken)
    columns = []
    for u in unmapped:
        samples = [
            row[u.column]
            for row in rows[start:]
            if u.column < len(row) and not is_blank(row[u.column])
        ][:SAMPLE_VALUES]
        columns.append({"header": u.header, "sample_shapes": [mask_value(s) for s in samples]})
    user = json.dumps(
        {
            "fields": [f.value for f in BookField],
            "already_mapped": sorted(f.value for f in taken),
            "columns": columns,
        },
        ensure_ascii=False,
    )
    answer = ask_json(
        llm, task="column_mapping", system=_SUGGEST_SYSTEM, user=user, answer=_Suggestions
    )
    if answer is None:
        return unmapped
    by_header = {s.header: s.field for s in answer.mappings}
    return [u.model_copy(update={"suggestion": by_header.get(u.header)}) for u in unmapped]


def propose_mapping(
    sheets: Mapping[str, SheetRows],
    saved: ConfirmedMapping | None = None,
    llm: LLMClient | None = None,
) -> MappingProposal:
    sheet, header_at = find_header(sheets)
    rows = sheets[sheet]
    headers = [_header_text(v) for v in rows[header_at]]
    signature = header_signature(headers)
    notes = []
    data_start = header_at + 1
    blank_headed = [
        col
        for col, h in enumerate(headers)
        if not h and any(col < len(r) and not is_blank(r[col]) for r in rows[data_start:])
    ]
    if blank_headed:
        letters = ", ".join(openpyxl.utils.get_column_letter(c + 1) for c in blank_headed)
        notes.append(f"column(s) {letters} have values but no header; they are not imported")

    if saved is not None and saved.signature == signature:
        columns, unmapped, date_order = _from_saved(headers, saved), [], saved.date_order
    else:
        columns, unmapped = _from_synonyms(headers)
        unmapped = _suggest(llm, rows, data_start, unmapped, columns)
        date_order = None
    if BookField.INVOICE_DATE in columns and match_header(
        columns[BookField.INVOICE_DATE].header
    ) == (BookField.INVOICE_DATE, 2):
        notes.append(
            f"{columns[BookField.INVOICE_DATE].header!r} (voucher date) is used as the "
            "invoice date; no bill-date column was found"
        )

    date_col = columns.get(BookField.INVOICE_DATE)
    evidence = _date_evidence(rows, data_start, date_col.column if date_col else None)
    suggested: DateOrder | None = None
    if evidence["dmy"] and not evidence["mdy"]:
        suggested = "dmy"
    elif evidence["mdy"] and not evidence["dmy"]:
        suggested = "mdy"
    missing = [f for f in REQUIRED_FIELDS if f not in columns]
    return MappingProposal(
        sheet=sheet,
        header_row=header_at + 1,
        headers=headers,
        signature=signature,
        columns=columns,
        unmapped=unmapped,
        missing_required=missing,
        date_evidence=dict(evidence),
        suggested_date_order=suggested,
        date_order=date_order,
        needs_confirmation=date_order is None or bool(unmapped) or bool(missing),
        notes=notes,
    )


# ---- confirming -------------------------------------------------------------------------


def confirm_mapping(
    proposal: MappingProposal,
    *,
    date_order: DateOrder,
    assign: Mapping[str, BookField] | None = None,
    ignore: Sequence[str] = (),
) -> ConfirmedMapping:
    """A user's decision on a proposal. `assign` maps header text to a field (for unmapped
    headers, or to change a proposed one); `ignore` lists headers not to import.
    Raises MappingError listing everything still undecided or inconsistent."""
    problems: list[str] = []
    known = {norm_header(h) for h in proposal.headers if h}
    columns = {field: norm_header(c.header) for field, c in proposal.columns.items()}
    ignored = {norm_header(h) for h in ignore}
    for header, field in (assign or {}).items():
        name = norm_header(header)
        if name not in known:
            problems.append(f"no column called {header!r}")
            continue
        columns = {f: h for f, h in columns.items() if h != name}  # a header has one field
        columns[field] = name
    if date_order not in ("dmy", "mdy"):
        problems.append(f"date order must be dmy or mdy, got {date_order!r}")
    mapped = set(columns.values())
    for u in proposal.unmapped:
        name = norm_header(u.header)
        if name not in mapped and name not in ignored:
            problems.append(f"decide what {u.header!r} is, or ignore it")
    for field in REQUIRED_FIELDS:
        if field not in columns:
            problems.append(f"no column chosen for {field.value}")
    if problems:
        raise MappingError(problems)
    return ConfirmedMapping(
        signature=proposal.signature,
        columns=columns,
        ignored=tuple(sorted(ignored - mapped)),
        date_order=date_order,
    )
