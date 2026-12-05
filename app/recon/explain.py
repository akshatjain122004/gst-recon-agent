"""LLM explainer for `probable_match` pairs: a plain-words reason the CA can read.

The answer is a SUGGESTION, kept apart from the engine's results. It never changes a
status, a partner or an amount; only a user's review does (CLAUDE.md rule 2). With the
LLM off, or on any failure, every pair falls back to "needs review" with a fixed reason,
so the engine gives the same answers either way.

Only what the question needs leaves the server (rule 10): the two invoice numbers and
their parts, how many days apart, whether the amounts agree, and the engine's reason.
No GSTINs, names, rupee amounts or dates.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from enum import StrEnum
from typing import Final

from pydantic import BaseModel, ConfigDict, Field

from app.core.llm import LLMClient, ask_json
from app.recon.model import ReconInvoice, RowResult, Side
from app.recon.normalise import InvoiceNumber
from app.recon.status import MatchStatus

TASK: Final = "probable_match_explainer"
MAX_REASON: Final = 300

# User-facing fallback wording, English and Hindi.
NEEDS_REVIEW_EN: Final = (
    "Same supplier, amount and date, but the invoice numbers differ. Please check."
)
NEEDS_REVIEW_HI: Final = "सप्लायर, राशि और तारीख वही है, पर बिल नंबर अलग है। कृपया जाँच करें।"

SYSTEM: Final = (
    "You help staff at an Indian CA firm review GST purchase reconciliation. You get two "
    "records the matching engine paired as a PROBABLE match: same supplier, same amounts, "
    "close dates, but invoice numbers that don't agree (a different prefix, series "
    "letter, financial year or suffix). Say whether they are likely the SAME invoice "
    "written differently, or likely two DIFFERENT invoices, and why, in one or two short "
    "sentences in English and in Hindi. A different financial year or series often means "
    "a different invoice. You only suggest; a person decides."
)


class SuggestionState(StrEnum):
    SUGGESTED = "suggested"  # the LLM answered; still only a suggestion
    NEEDS_REVIEW = "needs_review"  # LLM off or failed: a person must look


class ExplainerAnswer(BaseModel):
    """What the LLM must return (strict JSON schema)."""

    model_config = ConfigDict(extra="forbid", strict=True)

    likely_same: bool
    reason: str = Field(min_length=1, max_length=MAX_REASON)
    reason_hi: str = Field(min_length=1, max_length=MAX_REASON)


class Suggestion(BaseModel):
    model_config = ConfigDict(frozen=True)

    book_id: str
    gstr2b_id: str
    state: SuggestionState
    likely_same: bool | None
    reason: str
    reason_hi: str


def _number(n: InvoiceNumber) -> dict[str, str | None]:
    return {
        "as_written": n.raw.strip(),
        "prefix": n.prefix,
        "financial_year": n.fy,
        "number": n.core,
        "suffix": n.suffix,
    }


def _question(book: ReconInvoice, g: ReconInvoice, engine_reason: str) -> str:
    return json.dumps(
        {
            "books_invoice_number": _number(book.number),
            "gstr2b_invoice_number": _number(g.number),
            "document_type": book.document_type.value,
            "same_supplier": True,
            "amounts_within_tolerance": True,
            "days_apart": abs((book.invoice_date - g.invoice_date).days),
            "engine_reason": engine_reason,
        },
        ensure_ascii=False,
    )


def explain_probable(
    invoices: Sequence[ReconInvoice], results: Sequence[RowResult], llm: LLMClient | None
) -> list[Suggestion]:
    """One suggestion per probable_match pair, in book id order."""
    by_id = {i.id: i for i in invoices}
    pairs = sorted(
        (r for r in results if r.status is MatchStatus.PROBABLE_MATCH and r.side is Side.BOOKS),
        key=lambda r: r.id,
    )
    out: list[Suggestion] = []
    for r in pairs:
        if r.partner_id is None:
            raise ValueError(f"{r.id}: probable_match without a partner (engine bug)")
        book, g = by_id[r.id], by_id[r.partner_id]
        answer = ask_json(
            llm, task=TASK, system=SYSTEM, user=_question(book, g, r.reason), answer=ExplainerAnswer
        )
        if answer is None:
            out.append(
                Suggestion(book_id=book.id, gstr2b_id=g.id, state=SuggestionState.NEEDS_REVIEW,
                           likely_same=None, reason=NEEDS_REVIEW_EN, reason_hi=NEEDS_REVIEW_HI)
            )  # fmt: skip
        else:
            out.append(
                Suggestion(book_id=book.id, gstr2b_id=g.id, state=SuggestionState.SUGGESTED,
                           likely_same=answer.likely_same, reason=answer.reason,
                           reason_hi=answer.reason_hi)
            )  # fmt: skip
    return out
