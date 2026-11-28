import json
from dataclasses import dataclass, field
from typing import Any

import pytest
from pydantic import BaseModel

from app.core import llm
from app.core.llm import LLMReply, ask_json, get_llm, mask_value


class Answer(BaseModel):
    value: int


@dataclass
class FakeLLM:
    replies: list[str]
    calls: list[dict[str, Any]] = field(default_factory=list)

    def complete(self, *, system: str, user: str, schema: dict[str, Any]) -> LLMReply:
        self.calls.append({"system": system, "user": user, "schema": schema})
        return LLMReply(text=self.replies.pop(0), model="fake", input_tokens=1, output_tokens=1)


def test_off_by_default_returns_none() -> None:
    assert get_llm() is None
    assert ask_json(None, task="t", system="s", user="u", answer=Answer) is None


def test_valid_answer() -> None:
    fake = FakeLLM([json.dumps({"value": 3})])
    assert ask_json(fake, task="t", system="s", user="u", answer=Answer) == Answer(value=3)
    assert fake.calls[0]["schema"] == Answer.model_json_schema()


def test_one_retry_then_gives_up() -> None:
    fake = FakeLLM(["not json", '{"value": "x"}'])
    assert ask_json(fake, task="t", system="s", user="u", answer=Answer) is None
    assert len(fake.calls) == 2
    assert "not valid" in fake.calls[1]["user"]


def test_retry_can_succeed() -> None:
    fake = FakeLLM(["oops", '{"value": 7}'])
    assert ask_json(fake, task="t", system="s", user="u", answer=Answer) == Answer(value=7)


def test_provider_error_degrades_to_none() -> None:
    class Broken:
        def complete(self, **_: Any) -> LLMReply:
            raise TimeoutError("provider down")

    assert ask_json(Broken(), task="t", system="s", user="u", answer=Answer) is None


def test_unknown_provider_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "get_settings", lambda: type("S", (), {"llm_provider": "x"})())
    with pytest.raises(NotImplementedError):
        get_llm()


@pytest.mark.parametrize(
    ("raw", "masked"),
    [
        ("27AAPFU0939F1ZV", "99AAAAA9999A9AA"),
        ("1,18,000.00", "9,99,999.99"),
        ("Shree Traders", "Aaaaa Aaaaaaa"),
        ("श्री", "aaaa"),
        (None, ""),
        (118000.5, "999999.9"),
    ],
)
def test_mask_value_hides_content(raw: object, masked: str) -> None:
    assert mask_value(raw) == masked
