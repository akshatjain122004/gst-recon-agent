"""The one door to an LLM provider. Thin on purpose, so the provider can be swapped.

Rules (CLAUDE.md): temperature 0, a strict JSON schema, one retry on invalid output, then
give up so the caller falls back to "needs review". Every call is logged with what was
sent, what came back, model, tokens and latency. Client data sent to a provider may leave
India, so callers send only what the feature needs (see `mask_value`).

No provider is wired up yet: with `LLM_PROVIDER` unset the LLM is off, `get_llm()` returns
None and every LLM feature degrades to "needs review". Tests pass a fake `LLMClient`.
"""

import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

from app.core.config import get_settings

log = logging.getLogger("app.llm")


@dataclass(frozen=True)
class LLMReply:
    text: str
    model: str
    input_tokens: int
    output_tokens: int


class LLMClient(Protocol):
    def complete(self, *, system: str, user: str, schema: dict[str, Any]) -> LLMReply:
        """One completion at temperature 0, asked to answer as JSON matching `schema`."""
        ...


def get_llm() -> LLMClient | None:
    """The configured client, or None when the LLM is switched off."""
    provider = get_settings().llm_provider.strip()
    if not provider:
        return None
    raise NotImplementedError(f"LLM provider {provider!r} is not wired up yet")


def ask_json[T: BaseModel](
    client: LLMClient | None, *, task: str, system: str, user: str, answer: type[T]
) -> T | None:
    """Ask for a JSON answer validated against `answer`. None if off or still invalid after
    one retry. Never raises on provider or output errors: the caller degrades instead."""
    if client is None:
        return None
    schema = answer.model_json_schema()
    prompt = user
    for attempt in (1, 2):
        started = time.monotonic()
        try:
            reply = client.complete(system=system, user=prompt, schema=schema)
        except Exception:
            log.exception("llm call failed", extra={"task": task, "attempt": attempt})
            return None
        latency_ms = round((time.monotonic() - started) * 1000)
        log.info(
            "llm call",
            extra={
                "task": task,
                "attempt": attempt,
                "model": reply.model,
                "input_tokens": reply.input_tokens,
                "output_tokens": reply.output_tokens,
                "latency_ms": latency_ms,
                "sent": {"system": system, "user": prompt},
                "received": reply.text,
            },
        )
        try:
            return answer.model_validate(json.loads(reply.text))
        except (json.JSONDecodeError, ValidationError) as e:
            prompt = (
                f"{user}\n\nYour previous answer was not valid ({str(e)[:300]}). "
                "Answer again with JSON that matches the schema exactly."
            )
    log.warning("llm output invalid after retry", extra={"task": task})
    return None


def mask_value(value: object) -> str:
    """The shape of a value without its content: digits -> 9, letters -> A / a.

    "27AAPFU0939F1ZV" -> "99AAAAA9999A9AA", "1,18,000.00" -> "9,99,999.99". Enough for a
    model to tell a GSTIN from an amount or a date, without sending client data.
    """
    if value is None:
        return ""
    out = []
    for ch in str(value)[:40]:
        if ch.isdigit():
            out.append("9")
        elif ch.isalpha() or not ch.isascii():  # any script, so Hindi names are masked too
            out.append("A" if ch.isupper() else "a")
        else:
            out.append(ch)
    return "".join(out)
