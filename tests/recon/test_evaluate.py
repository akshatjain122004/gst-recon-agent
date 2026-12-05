"""Evaluation harness (phase 3.2): scoring rules, dataset loading and the CLI gate."""

from collections.abc import Sequence

import pytest

from app.recon import evaluate as ev
from app.recon.engine import reconcile
from app.recon.model import ReconInvoice, RowResult, Side
from app.recon.status import ItcEligibility, MatchStatus
from testdata.answer_key import read_answer_key
from testdata.dataset import DATASETS_DIR, STANDARD

M = MatchStatus


def key_row(
    row_id: str, side: str, status: str, partner: str = "", itc: str = "", flag: str = ""
) -> dict[str, str]:
    return {
        "row_id": row_id,
        "side": side,
        "expected_status": status,
        "expected_partner": partner,
        "expected_itc": itc,
        "import_flag": flag,
        "error_type": "",
        "trap": "",
    }


KEY = [
    key_row("B1", "books", "matched", "G1"),
    key_row("G1", "gstr2b", "matched", "B1", itc="eligible"),
    key_row("B2", "books", "missing_in_2b"),
    key_row("G2", "gstr2b", "missing_in_books", itc="eligible"),
    key_row("B3", "books", "probable_match", "G3"),
    key_row("G3", "gstr2b", "probable_match", "B3", itc="eligible"),
    key_row("B4", "books", "", flag="invalid_gstin"),  # held back at import
]


def res(
    row_id: str, status: MatchStatus, partner: str | None = None, itc: ItcEligibility | None = None
) -> RowResult:
    side = Side.BOOKS if row_id.startswith("B") else Side.GSTR2B
    if side is Side.GSTR2B and itc is None:
        itc = ItcEligibility.ELIGIBLE
    return RowResult(id=row_id, side=side, status=status, partner_id=partner, itc=itc)


PERFECT = [
    res("B1", M.MATCHED, "G1"),
    res("G1", M.MATCHED, "B1"),
    res("B2", M.MISSING_IN_2B),
    res("G2", M.MISSING_IN_BOOKS),
    res("B3", M.PROBABLE_MATCH, "G3"),
    res("G3", M.PROBABLE_MATCH, "B3"),
]


def replace(results: Sequence[RowResult], *new: RowResult) -> list[RowResult]:
    ids = {r.id for r in new}
    return [r for r in results if r.id not in ids] + list(new)


# ---- Scoring ----------------------------------------------------------------------------


def test_perfect_results_score_full_marks() -> None:
    s = ev.score(KEY, PERFECT, excluded={"B4"})
    assert s.false_matches == []
    assert s.correct == s.total == 7
    assert s.problems == []


def test_matched_when_expected_missing_is_a_false_match() -> None:
    results = replace(PERFECT, res("B2", M.MATCHED, "G2"), res("G2", M.MATCHED, "B2"))
    s = ev.score(KEY, results, excluded={"B4"})
    assert {f.row_id for f in s.false_matches} == {"B2", "G2"}


def test_matched_to_the_wrong_partner_is_a_false_match() -> None:
    results = replace(
        PERFECT,
        res("B1", M.MATCHED, "G3"),
        res("G3", M.MATCHED, "B1"),
        res("G1", M.MISSING_IN_BOOKS),
        res("B3", M.MISSING_IN_2B),
    )
    s = ev.score(KEY, results, excluded={"B4"})
    assert {f.row_id for f in s.false_matches} == {"B1", "G3"}


def test_probable_match_with_any_partner_is_not_a_false_match() -> None:
    results = replace(PERFECT, res("B2", M.PROBABLE_MATCH, "G2"), res("G2", M.PROBABLE_MATCH, "B2"))
    s = ev.score(KEY, results, excluded={"B4"})
    assert s.false_matches == []
    assert s.correct == 5  # but the two rows are wrong


def test_right_status_with_wrong_partner_is_not_correct() -> None:
    results = replace(PERFECT, res("B3", M.PROBABLE_MATCH, "G2"))
    s = ev.score(KEY, results, excluded={"B4"})
    assert s.correct == 6


def test_held_back_row_must_get_no_status() -> None:
    s = ev.score(KEY, [*PERFECT, res("B4", M.MISSING_IN_2B)], excluded=set())
    assert s.correct == 6
    assert any("B4" in p for p in s.problems)


def test_row_without_a_result_is_reported() -> None:
    s = ev.score(KEY, PERFECT[1:], excluded={"B4"})
    assert any("B1" in p and "no status" in p for p in s.problems)


def test_row_with_two_results_is_reported() -> None:
    s = ev.score(KEY, [*PERFECT, res("B2", M.MISSING_IN_2B)], excluded={"B4"})
    assert any("B2" in p and "2 results" in p for p in s.problems)


def test_unknown_row_is_reported() -> None:
    s = ev.score(KEY, [*PERFECT, res("B9", M.MISSING_IN_2B)], excluded={"B4"})
    assert any("B9" in p for p in s.problems)


def test_wrong_itc_eligibility_is_counted_separately() -> None:
    results = replace(PERFECT, res("G2", M.MISSING_IN_BOOKS, itc=ItcEligibility.NOT_ELIGIBLE))
    s = ev.score(KEY, results, excluded={"B4"})
    assert s.correct == 7  # status and partner are right
    assert s.itc_wrong == ["G2"]


def test_precision_and_recall_per_status() -> None:
    results = replace(PERFECT, res("B2", M.PROBABLE_MATCH, "G2"), res("G2", M.PROBABLE_MATCH, "B2"))
    s = ev.score(KEY, results, excluded={"B4"})
    probable = s.per_status[M.PROBABLE_MATCH]
    assert (probable.expected, probable.predicted, probable.correct) == (2, 4, 2)
    assert probable.precision == pytest.approx(0.5)
    assert probable.recall == pytest.approx(1.0)
    missing = s.per_status[M.MISSING_IN_2B]
    assert (missing.expected, missing.predicted, missing.correct) == (1, 0, 0)
    assert missing.precision is None  # nothing predicted


# ---- Datasets through the real importers -----------------------------------------------


@pytest.mark.parametrize("name", STANDARD)
def test_loader_accounts_for_every_answer_key_row(name: str) -> None:
    data = ev.load_dataset(name)
    key = read_answer_key(DATASETS_DIR / name / "answer_key.csv")
    loaded = {inv.id for client in data.clients.values() for inv in client}
    flagged = {r["row_id"] for r in key if r["import_flag"]}
    assert loaded | data.excluded == {r["row_id"] for r in key}
    assert not loaded & data.excluded
    assert data.excluded == flagged  # held back exactly where the key expects it


def test_loader_builds_normalised_invoices() -> None:
    data = ev.load_dataset("easy")
    invoices = [inv for client in data.clients.values() for inv in client]
    assert {inv.side for inv in invoices} == {Side.BOOKS, Side.GSTR2B}
    assert all(isinstance(inv, ReconInvoice) and inv.number.core for inv in invoices)
    assert all(inv.period in ("202509", "202510") for inv in invoices)


def stub_engine(invoices: Sequence[ReconInvoice]) -> list[RowResult]:
    """Everything unmatched: the 3.2 'Done when' engine."""
    return [
        RowResult(
            id=i.id,
            side=i.side,
            status=M.MISSING_IN_2B if i.side is Side.BOOKS else M.MISSING_IN_BOOKS,
            itc=ev.itc_of(i),
        )
        for i in invoices
    ]


@pytest.mark.parametrize("name", STANDARD)
def test_stub_engine_scores_exactly_the_expected_missing_rows(name: str) -> None:
    key = read_answer_key(DATASETS_DIR / name / "answer_key.csv")
    s = ev.evaluate_dataset(name, engine=stub_engine)
    missing = sum(r["expected_status"] in (M.MISSING_IN_2B, M.MISSING_IN_BOOKS) for r in key) + sum(
        bool(r["import_flag"]) for r in key
    )
    assert s.false_matches == []
    assert s.problems == []
    assert s.total == len(key)
    assert s.correct == missing
    assert s.itc_wrong == []


def test_engine_with_a_false_match_is_caught_on_real_data() -> None:
    def pair_first_two(invoices: Sequence[ReconInvoice]) -> list[RowResult]:
        out = stub_engine(invoices)
        book = next(r for r in out if r.side is Side.BOOKS)
        # A 2B row the key doesn't pair with this book row.
        g = next(r for r in out if r.side is Side.GSTR2B and r.id != book.id)
        return replace(
            out,
            RowResult(id=book.id, side=book.side, status=M.MATCHED, partner_id=g.id),
            RowResult(id=g.id, side=g.side, status=M.MATCHED, partner_id=book.id, itc=g.itc),
        )

    s = ev.evaluate_dataset("easy", engine=pair_first_two)
    assert len(s.false_matches) >= 1


def test_the_real_engine_never_false_matches() -> None:
    for name in STANDARD:
        assert ev.evaluate_dataset(name, engine=reconcile).false_matches == []


# ---- CLI gate ---------------------------------------------------------------------------


def test_cli_passes_and_prints_a_table(capsys: pytest.CaptureFixture[str]) -> None:
    assert ev.main([]) == 0
    out = capsys.readouterr().out
    for name in STANDARD:
        assert name in out
    assert "false matches" in out.lower()


def test_cli_fails_on_a_false_match(monkeypatch: pytest.MonkeyPatch) -> None:
    def always_wrong(invoices: Sequence[ReconInvoice]) -> list[RowResult]:
        out = stub_engine(invoices)
        b = next(r for r in out if r.side is Side.BOOKS)
        return replace(out, RowResult(id=b.id, side=b.side, status=M.MATCHED, partner_id=None))

    monkeypatch.setattr(ev, "ENGINE", always_wrong)
    assert ev.main([]) == 1


def test_cli_fails_below_the_accuracy_floor_when_enforced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ev, "ENGINE", stub_engine)
    assert ev.main(["--enforce-accuracy"]) == 1
