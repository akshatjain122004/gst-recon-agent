"""Evaluation harness: run the engine on the standard datasets and grade it against
their answer keys, on status AND partner.

    python -m app.recon.evaluate                     # gate: 0 false matches, no problems
    python -m app.recon.evaluate --enforce-accuracy  # also accuracy >= 95% on nasty

A false match is a row marked `matched` that shouldn't be, or matched to the wrong
partner. It must be 0 on every dataset: one wrong "matched" can cost a client money.

Files go through the real Phase 2 importers and validation, as an upload would: rows an
import error holds back never reach the engine, and must get no status.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Final

from app.importers.column_mapping import confirm_mapping, propose_mapping, read_workbook
from app.importers.gstr2b_json import parse_gstr2b_json
from app.importers.purchase_fields import BookField
from app.importers.purchase_register import parse_purchase_register
from app.importers.validation import validate_books, validate_gstr2b
from app.recon.engine import reconcile
from app.recon.model import ReconInvoice, RowResult, Side, itc_of
from app.recon.normalise import normalise
from app.recon.status import MatchStatus
from testdata.answer_key import read_answer_key
from testdata.dataset import DATASETS_DIR, STANDARD

__all__ = ["evaluate_dataset", "itc_of", "load_dataset", "main", "score"]

Engine = Callable[[Sequence[ReconInvoice]], list[RowResult]]

ENGINE: Engine = reconcile
ACCURACY_FLOOR: Final = 0.95
ACCURACY_DATASET: Final = "nasty"
# Flip to True when the engine is complete (end of 3.5); until then CI enforces only
# the false-match rule (build plan 3.2).
ENFORCE_ACCURACY: Final = False


# ---- Loading ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Dataset:
    name: str
    clients: Mapping[str, tuple[ReconInvoice, ...]]  # client key -> both sides, all periods
    excluded: frozenset[str]  # answer-key row ids held back by import validation


def _books(root: Path, rel: str, gstin: str, period: str) -> tuple[list, set[int]]:
    sheets = read_workbook(root / rel)
    proposal = propose_mapping(sheets)
    # The one confirmation a user gives per new layout (decision 0006): accept the
    # proposal, and map the vague "Type" header to the voucher type.
    assign = {u.header: BookField.VOUCHER_TYPE for u in proposal.unmapped if u.header == "Type"}
    mapping = confirm_mapping(proposal, date_order="dmy", assign=assign)
    parsed = parse_purchase_register(sheets, mapping)
    report = validate_books(parsed, client_gstin=gstin, period=period)
    _check_file(rel, report.issues)
    return parsed.rows, set(report.excluded_positions)


def _gstr2b(root: Path, rel: str, gstin: str, period: str) -> tuple[list, set[int]]:
    parsed = parse_gstr2b_json((root / rel).read_text(encoding="utf-8"))
    report = validate_gstr2b(parsed, client_gstin=gstin, period=period)
    _check_file(rel, report.issues)
    return parsed.rows, set(report.excluded_positions)


def _check_file(rel: str, issues: Iterable) -> None:
    for i in issues:
        if i.severity == "error" and i.position is None:
            raise RuntimeError(f"{rel}: file-level import error: {i.message}")


@cache
def load_dataset(name: str) -> Dataset:
    root = DATASETS_DIR / name
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    ids = {
        (r["file"], int(r["json_index"] or r["xlsx_row"])): r["row_id"]
        for r in read_answer_key(root / "answer_key.csv")
    }
    clients: dict[str, tuple[ReconInvoice, ...]] = {}
    excluded: set[str] = set()
    for c in manifest["clients"]:
        invoices: list[ReconInvoice] = []
        for period, files in sorted(c["files"].items()):
            rows, held = _books(root, files["books"], c["gstin"], period)
            for r in rows:
                row_id = ids[(files["books"], r.source_row)]
                if r.source_row in held:
                    excluded.add(row_id)
                    continue
                invoices.append(
                    ReconInvoice(
                        id=row_id,
                        side=Side.BOOKS,
                        period=period,
                        order=r.source_row,
                        supplier_gstin=r.supplier_gstin,
                        number=normalise(r.invoice_number),
                        invoice_date=r.invoice_date,
                        document_type=r.document_type,
                        taxable_value=r.taxable_value,
                        igst=r.igst,
                        cgst=r.cgst,
                        sgst=r.sgst,
                        cess=r.cess,
                        total=r.total,
                    )
                )
            rows, held = _gstr2b(root, files["gstr2b_json"], c["gstin"], period)
            for g in rows:
                row_id = ids[(files["gstr2b_json"], g.position)]
                if g.position in held:
                    excluded.add(row_id)
                    continue
                invoices.append(
                    ReconInvoice(
                        id=row_id,
                        side=Side.GSTR2B,
                        period=period,
                        order=g.position,
                        supplier_gstin=g.supplier_gstin,
                        number=normalise(g.invoice_number),
                        invoice_date=g.invoice_date,
                        document_type=g.document_type,
                        taxable_value=g.taxable_value,
                        igst=g.igst,
                        cgst=g.cgst,
                        sgst=g.sgst,
                        cess=g.cess,
                        total=g.invoice_value,
                        itc_available=g.itc_available,
                        reverse_charge=g.reverse_charge,
                        itc_reason=g.itc_reason,
                    )
                )
        clients[c["key"]] = tuple(invoices)
    return Dataset(name=name, clients=clients, excluded=frozenset(excluded))


# ---- Scoring ----------------------------------------------------------------------------


@dataclass(frozen=True)
class FalseMatch:
    row_id: str
    partner_id: str | None
    expected_status: str
    expected_partner: str


@dataclass
class StatusStats:
    expected: int = 0
    predicted: int = 0
    correct: int = 0

    @property
    def precision(self) -> float | None:
        return self.correct / self.predicted if self.predicted else None

    @property
    def recall(self) -> float | None:
        return self.correct / self.expected if self.expected else None


@dataclass
class Score:
    total: int = 0
    correct: int = 0
    false_matches: list[FalseMatch] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # engine contract broken
    itc_wrong: list[str] = field(default_factory=list)
    per_status: dict[MatchStatus, StatusStats] = field(
        default_factory=lambda: {s: StatusStats() for s in MatchStatus}
    )

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 1.0


def score(
    key: Sequence[Mapping[str, str]], results: Sequence[RowResult], excluded: Iterable[str]
) -> Score:
    s = Score(total=len(key))
    excluded = set(excluded)
    counts = Counter(r.id for r in results)
    by_id = {r.id: r for r in results}
    known = {k["row_id"] for k in key}
    s.problems += [f"{i}: {n} results" for i, n in sorted(counts.items()) if n > 1]
    s.problems += [f"{i}: not in the answer key" for i in sorted(counts.keys() - known)]

    for k in key:
        row_id, expected = k["row_id"], k["expected_status"]
        got = by_id.get(row_id)
        if got is not None:
            s.per_status[got.status].predicted += 1
        if not expected:  # held back at import: must get no status
            if got is not None:
                s.problems.append(f"{row_id}: held back at import but got {got.status}")
            elif row_id in excluded:
                s.correct += 1
            continue
        s.per_status[MatchStatus(expected)].expected += 1
        if got is None:
            s.problems.append(f"{row_id}: no status")
            continue
        partner = got.partner_id or ""
        right_partner = partner == k["expected_partner"]
        if got.status == expected and right_partner:
            s.correct += 1
            s.per_status[got.status].correct += 1
        if got.status is MatchStatus.MATCHED and (
            expected != MatchStatus.MATCHED or not right_partner
        ):
            s.false_matches.append(FalseMatch(row_id, got.partner_id, expected, partner))
        if k["side"] == Side.GSTR2B and k["expected_itc"] and got.itc != k["expected_itc"]:
            s.itc_wrong.append(row_id)
    return s


def evaluate_dataset(name: str, engine: Engine | None = None) -> Score:
    run = engine or ENGINE
    data = load_dataset(name)
    results = [r for invoices in data.clients.values() for r in run(invoices)]
    key = read_answer_key(DATASETS_DIR / name / "answer_key.csv")
    return score(key, results, data.excluded)


# ---- Report and CLI ---------------------------------------------------------------------


def _pct(v: float | None) -> str:
    return "    -" if v is None else f"{v * 100:5.1f}"


def _print(name: str, s: Score) -> None:
    print(f"\n== {name}: {s.correct}/{s.total} correct ({s.accuracy * 100:.2f}%), "
          f"false matches: {len(s.false_matches)}, ITC wrong: {len(s.itc_wrong)}")  # fmt: skip
    print(f"   {'status':<20}{'expected':>9}{'predicted':>10}{'correct':>9}"
          f"{'precision':>11}{'recall':>8}")  # fmt: skip
    for status, st in s.per_status.items():
        if st.expected or st.predicted:
            print(f"   {status.value:<20}{st.expected:>9}{st.predicted:>10}{st.correct:>9}"
                  f"{_pct(st.precision):>11}{_pct(st.recall):>8}")  # fmt: skip
    for f in s.false_matches[:20]:
        print(f"   FALSE MATCH {f.row_id} -> {f.partner_id} "
              f"(expected {f.expected_status} -> {f.expected_partner or '-'})")  # fmt: skip
    for p in s.problems[:20]:
        print(f"   PROBLEM {p}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.recon.evaluate")
    floor = f"also fail if {ACCURACY_DATASET} accuracy < {ACCURACY_FLOOR:.0%}"
    parser.add_argument("--enforce-accuracy", action="store_true", help=floor)
    parser.add_argument("datasets", nargs="*", metavar="dataset", help=", ".join(STANDARD))
    args = parser.parse_args(argv)
    if unknown := [d for d in args.datasets if d not in STANDARD]:
        parser.error(f"unknown dataset {', '.join(unknown)}; choose from {', '.join(STANDARD)}")
    enforce = args.enforce_accuracy or ENFORCE_ACCURACY

    failures: list[str] = []
    for name in args.datasets or STANDARD:
        s = evaluate_dataset(name)
        _print(name, s)
        if s.false_matches:
            failures.append(f"{name}: {len(s.false_matches)} false matches")
        if s.problems:
            failures.append(f"{name}: {len(s.problems)} rows break the engine contract")
        if enforce and name == ACCURACY_DATASET and s.accuracy < ACCURACY_FLOOR:
            failures.append(f"{name}: accuracy {s.accuracy:.2%} < {ACCURACY_FLOOR:.0%}")

    print()
    for f in failures:
        print(f"FAIL {f}")
    if not failures:
        print("OK: 0 false matches" + (", accuracy floor met" if enforce else ""))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
