"""LLM explainer for probable_match pairs (phase 3.6). Never calls a real LLM."""

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import pytest

from app.core.llm import LLMReply
from app.recon import evaluate as ev
from app.recon.engine import reconcile
from app.recon.explain import SuggestionState, explain_probable
from app.recon.model import ReconInvoice, RowResult
from app.recon.status import MatchStatus
from testdata.dataset import STANDARD
from tests.recon.test_exact import DAY, GSTIN, inv

M = MatchStatus
YES = json.dumps(
    {"likely_same": True, "reason": "Same number, other series letter.", "reason_hi": "वही बिल।"}
)


@dataclass
class FakeLLM:
    replies: list[str] = field(default_factory=list)
    default: str = YES
    calls: list[dict[str, Any]] = field(default_factory=list)

    def complete(self, *, system: str, user: str, schema: dict[str, Any]) -> LLMReply:
        self.calls.append({"system": system, "user": user, "schema": schema})
        text = self.replies.pop(0) if self.replies else self.default
        return LLMReply(text=text, model="fake", input_tokens=10, output_tokens=5)


class Broken:
    def complete(self, **_: Any) -> LLMReply:
        raise TimeoutError("provider down")


def scenario() -> tuple[list[ReconInvoice], list[RowResult]]:
    invoices = [
        inv("B1", number="A90123", taxable="45678.00"),  # probable with G1 (series)
        inv("G1", number="B90123", taxable="45678.00"),
        inv("B2", number="INV/25-26/0007", order=2, on=DAY + timedelta(days=1)),  # matched
        inv("G2", number="INV/25-26/0007", order=2, on=DAY + timedelta(days=1)),
        inv("B3", number="INV/25-26/0050", order=3, on=DAY + timedelta(days=2)),  # probable (FY)
        inv("G3", number="INV/24-25/0050", order=3, on=DAY + timedelta(days=2)),
    ]
    return invoices, reconcile(invoices)


def test_scenario_has_two_probable_pairs() -> None:
    _, results = scenario()
    assert sorted(r.id for r in results if r.status is M.PROBABLE_MATCH) == [
        "B1",
        "B3",
        "G1",
        "G3",
    ]


def test_llm_off_every_probable_pair_needs_review() -> None:
    invoices, results = scenario()
    out = explain_probable(invoices, results, llm=None)
    assert [(s.book_id, s.gstr2b_id) for s in out] == [("B1", "G1"), ("B3", "G3")]
    assert all(s.state is SuggestionState.NEEDS_REVIEW and s.likely_same is None for s in out)
    assert all(s.reason and s.reason_hi for s in out)  # a plain fallback, in both languages


def test_only_probable_pairs_are_sent_once_each() -> None:
    invoices, results = scenario()
    fake = FakeLLM()
    out = explain_probable(invoices, results, llm=fake)
    assert len(fake.calls) == 2
    assert [s.state for s in out] == [SuggestionState.SUGGESTED] * 2
    assert out[0].likely_same is True
    assert out[0].reason == "Same number, other series letter."


def test_only_what_the_question_needs_leaves_the_server() -> None:
    invoices, results = scenario()
    fake = FakeLLM()
    explain_probable(invoices, results, llm=fake)
    sent = fake.calls[0]["user"]
    assert "A90123" in sent and "B90123" in sent  # the numbers are the question
    for secret in (GSTIN, GSTIN[2:12], "45678", "4567", DAY.isoformat(), "2025"):
        assert secret not in sent, secret
    payload = json.loads(sent)
    assert payload["amounts_within_tolerance"] is True
    assert payload["days_apart"] == 0


def test_invalid_answers_degrade_to_needs_review() -> None:
    invoices, results = scenario()
    fake = FakeLLM(replies=["not json", '{"likely_same": "maybe"}'])
    out = explain_probable(invoices, results, llm=fake)
    assert out[0].state is SuggestionState.NEEDS_REVIEW
    assert out[1].state is SuggestionState.SUGGESTED  # the next pair is asked afresh


def test_overlong_reason_is_rejected() -> None:
    invoices, results = scenario()
    long = json.dumps({"likely_same": True, "reason": "x" * 1000, "reason_hi": "x"})
    out = explain_probable(invoices, results, llm=FakeLLM(replies=[long, long]))
    assert out[0].state is SuggestionState.NEEDS_REVIEW


def test_provider_failure_degrades_to_needs_review() -> None:
    invoices, results = scenario()
    out = explain_probable(invoices, results, llm=Broken())
    assert all(s.state is SuggestionState.NEEDS_REVIEW for s in out)


def test_every_call_is_logged_with_input_and_output(caplog: pytest.LogCaptureFixture) -> None:
    invoices, results = scenario()
    with caplog.at_level(logging.INFO, logger="app.llm"):
        explain_probable(invoices, results, llm=FakeLLM())
    calls = [r for r in caplog.records if r.getMessage() == "llm call"]
    assert len(calls) == 2
    for r in calls:
        assert r.task == "probable_match_explainer"  # type: ignore[attr-defined]
        assert "A90123" in r.sent["user"] or "0050" in r.sent["user"]  # type: ignore[attr-defined]
        assert r.received == YES  # type: ignore[attr-defined]
        assert r.model == "fake"  # type: ignore[attr-defined]


def test_suggestions_never_touch_results() -> None:
    invoices, results = scenario()
    before = list(results)
    explain_probable(invoices, results, llm=FakeLLM())
    assert results == before


@pytest.mark.parametrize("name", STANDARD)
def test_evaluation_is_identical_with_the_llm_on_or_off(name: str) -> None:
    """3.6 'Done when': the LLM can't move a single number."""
    yes_to_everything = FakeLLM()

    def with_llm(invoices: Sequence[ReconInvoice]) -> list[RowResult]:
        results = reconcile(invoices)
        explain_probable(invoices, results, llm=yes_to_everything)
        return results

    off = ev.evaluate_dataset(name, engine=reconcile)
    on = ev.evaluate_dataset(name, engine=with_llm)
    assert (on.correct, on.total, on.false_matches, on.itc_wrong) == (
        off.correct,
        off.total,
        off.false_matches,
        off.itc_wrong,
    )
    assert yes_to_everything.calls  # every dataset has probable pairs: the LLM really ran
