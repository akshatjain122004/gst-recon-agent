"""The normaliser against every expected pair in the standard datasets: pairs the answer
key links are compatible, FY and series traps conflict, near-twins differ."""

import pytest

from app.recon.normalise import Compatibility, compare, normalise
from app.recon.status import MatchStatus
from testdata.answer_key import read_answer_key
from testdata.dataset import DATASETS_DIR, STANDARD
from testdata.errors import TrapType


def _pairs(name: str) -> list[tuple[dict[str, str], dict[str, str]]]:
    rows = read_answer_key(DATASETS_DIR / name / "answer_key.csv")
    by_id = {r["row_id"]: r for r in rows}
    return [
        (r, by_id[r["expected_partner"]])
        for r in rows
        if r["side"] == "books" and r["expected_partner"]
    ]


@pytest.mark.parametrize("name", STANDARD)
def test_every_linked_pair_is_compatible_except_traps(name: str) -> None:
    wrong = [
        (book["invoice_number"], g["invoice_number"], book["expected_status"])
        for book, g in _pairs(name)
        if book["expected_status"] != MatchStatus.PROBABLE_MATCH
        and compare(normalise(book["invoice_number"]), normalise(g["invoice_number"]))
        is not Compatibility.COMPATIBLE
    ]
    assert wrong == []


@pytest.mark.parametrize("name", STANDARD)
def test_fy_and_series_traps_conflict(name: str) -> None:
    traps = [
        (book, g)
        for book, g in _pairs(name)
        if book["trap"] in (TrapType.FY_COLLISION, TrapType.SERIES_COLLISION)
    ]
    assert all(
        compare(normalise(b["invoice_number"]), normalise(g["invoice_number"]))
        is Compatibility.CONFLICT
        for b, g in traps
    )


def test_nasty_has_traps_to_check() -> None:
    rows = read_answer_key(DATASETS_DIR / "nasty" / "answer_key.csv")
    assert {r["trap"] for r in rows} >= {t.value for t in TrapType}


def test_near_twins_are_different_invoices() -> None:
    rows = read_answer_key(DATASETS_DIR / "nasty" / "answer_key.csv")
    twins: dict[tuple[str, str], list[str]] = {}
    for r in rows:
        if r["trap"] == TrapType.NEAR_TWIN:
            twins.setdefault((r["client_key"], r["total"]), []).append(r["invoice_number"])
    assert twins
    for numbers in twins.values():
        a, b = numbers[:2]
        assert compare(normalise(a), normalise(b)) is Compatibility.DIFFERENT
