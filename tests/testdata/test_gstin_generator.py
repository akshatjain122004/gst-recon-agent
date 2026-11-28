import random

import pytest

from app.core.gstin import GSTIN_CHARSET, STATE_CODES, is_valid_gstin, pan_of
from testdata.gstin import PAN_HOLDER_TYPES, make_gstin, random_gstin, random_pan


def test_make_gstin_builds_a_valid_gstin() -> None:
    assert make_gstin("27", "AAPFU0939F", "1") == "27AAPFU0939F1ZV"


@pytest.mark.parametrize(
    ("state", "pan", "entity", "match"),
    [
        ("00", "AAPFU0939F", "1", "state"),
        ("27", "AAPF0939F", "1", "PAN"),
        ("27", "aapfu0939f", "1", "PAN"),
        ("27", "AAPFU0939F", "0", "entity"),
        ("27", "AAPFU0939F", "10", "entity"),
    ],
)
def test_make_gstin_rejects_bad_parts(state: str, pan: str, entity: str, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        make_gstin(state, pan, entity)


def test_entity_can_be_a_letter() -> None:
    assert is_valid_gstin(make_gstin("09", "AAACR5055K", "A"))


def test_random_pan_shape_and_holder_type() -> None:
    rng = random.Random(1)
    for _ in range(200):
        pan = random_pan(rng)
        assert len(pan) == 10
        assert pan[:5].isalpha() and pan[5:9].isdigit() and pan[9].isalpha()
        assert pan[3] in PAN_HOLDER_TYPES


def test_random_pan_respects_holder_type() -> None:
    assert random_pan(random.Random(2), holder_type="C")[3] == "C"
    with pytest.raises(ValueError, match="holder"):
        random_pan(random.Random(2), holder_type="X")


def test_every_generated_gstin_is_valid_and_every_one_char_change_fails() -> None:
    """The 1.1 'Done when' check."""
    rng = random.Random(42)
    for _ in range(300):
        gstin = random_gstin(rng)
        assert is_valid_gstin(gstin), gstin
        for i in range(15):
            for ch in GSTIN_CHARSET:
                if ch != gstin[i]:
                    assert not is_valid_gstin(gstin[:i] + ch + gstin[i + 1 :])


def test_random_gstin_is_seeded_and_honours_arguments() -> None:
    assert random_gstin(random.Random(7)) == random_gstin(random.Random(7))
    g = random_gstin(random.Random(7), state="33", pan="AAACR5055K")
    assert g[:2] == "33" and pan_of(g) == "AAACR5055K"
    assert random_gstin(random.Random(7)).startswith(tuple(STATE_CODES))
