import pytest

from app.core.gstin import (
    GSTIN_CHARSET,
    STATE_CODES,
    gstin_check_char,
    gstin_problem,
    is_valid_gstin,
    pan_of,
    same_pan,
)

# Publicly documented sample GSTINs with correct check characters.
KNOWN_GOOD = ["27AAPFU0939F1ZV", "29AAGCB7383J1Z4"]


@pytest.mark.parametrize("gstin", KNOWN_GOOD)
def test_known_good(gstin: str) -> None:
    assert is_valid_gstin(gstin)
    assert gstin_problem(gstin) is None
    assert gstin_check_char(gstin[:14]) == gstin[14]


def test_lowercase_and_whitespace_are_not_silently_accepted() -> None:
    # Callers normalise (strip/upper) explicitly; the validator itself is strict.
    assert not is_valid_gstin("27aapfu0939f1zv")
    assert not is_valid_gstin(" 27AAPFU0939F1ZV")


@pytest.mark.parametrize(
    ("gstin", "problem"),
    [
        ("", "length"),
        ("27AAPFU0939F1Z", "length"),
        ("27AAPFU0939F1ZVX", "length"),
        ("00AAPFU0939F1ZV", "state"),
        ("39AAPFU0939F1ZV", "state"),
        ("2AAAPFU0939F1ZV", "state"),
        ("27AAPF10939F1ZV", "pan"),  # digit where a PAN letter belongs
        ("27AAPFUA939F1ZV", "pan"),  # letter where a PAN digit belongs
        ("27AAPFU093911ZV", "pan"),  # PAN must end in a letter
        ("27AAPFU0939F0ZV", "entity"),  # entity number starts at 1
        ("27AAPFU0939F1-V", "charset"),
        ("27AAPFU0939F1ZW", "checksum"),
    ],
)
def test_broken(gstin: str, problem: str) -> None:
    assert not is_valid_gstin(gstin)
    assert gstin_problem(gstin) == problem


def test_every_one_character_change_of_known_good_fails() -> None:
    for gstin in KNOWN_GOOD:
        for i in range(15):
            for ch in GSTIN_CHARSET:
                if ch != gstin[i]:
                    mutated = gstin[:i] + ch + gstin[i + 1 :]
                    assert not is_valid_gstin(mutated), mutated


def test_check_char_rejects_bad_body() -> None:
    with pytest.raises(ValueError, match="14"):
        gstin_check_char("27AAPFU0939F1")
    with pytest.raises(ValueError, match="character"):
        gstin_check_char("27AAPFU0939F1#")


def test_pan_helpers() -> None:
    assert pan_of("27AAPFU0939F1ZV") == "AAPFU0939F"
    assert same_pan("27AAPFU0939F1ZV", "29AAPFU0939F1ZR")
    assert not same_pan("27AAPFU0939F1ZV", "27AAGCB7383J1Z4")


def test_state_codes_include_special_codes() -> None:
    assert STATE_CODES["27"] == "Maharashtra"
    assert {"97", "99"} <= STATE_CODES.keys()
    assert "00" not in STATE_CODES
