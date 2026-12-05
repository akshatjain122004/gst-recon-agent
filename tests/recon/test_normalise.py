"""Invoice-number normaliser (phase 3.1): parts, compatibility and conflicts."""

import pytest

from app.recon.normalise import (
    NORMALISER_VERSION,
    Compatibility,
    InvoiceNumber,
    compare,
    normalise,
)


def parts(raw: str) -> tuple[str | None, str | None, str, str | None]:
    n = normalise(raw)
    return n.prefix, n.fy, n.core, n.suffix


# ---- Splitting into parts ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("INV/24-25/0045", ("INV", "2425", "45", None)),
        ("inv/24-25/0045", ("INV", "2425", "45", None)),
        ("INV / 24-25 / 0045", ("INV", "2425", "45", None)),
        ("INV/2024-25/45", ("INV", "2425", "45", None)),
        ("INV-24-25-0045", ("INV", "2425", "45", None)),
        ("INV/2425/0045", ("INV", "2425", "45", None)),  # dashes removed from the FY
        ("2024-25/45", (None, "2425", "45", None)),
        ("202425/45", (None, "2425", "45", None)),
        ("24-25/0045", (None, "2425", "45", None)),
        ("INV-0045", ("INV", None, "45", None)),
        ("INV0045", ("INV", None, "45", None)),
        ("0045", (None, None, "45", None)),
        ("45", (None, None, "45", None)),
        (" 45 ", (None, None, "45", None)),
        ("A45", ("A", None, "45", None)),
        ("GST-0045-B", ("GST", None, "45", "B")),
        ("CN/001", ("CN", None, "1", None)),
    ],
)
def test_parts(raw: str, expected: tuple[str | None, str | None, str, str | None]) -> None:
    assert parts(raw) == expected


def test_raw_value_and_version_are_kept() -> None:
    n = normalise(" inv/24-25/0045 ")
    assert n.raw == " inv/24-25/0045 "
    assert n.version == NORMALISER_VERSION


def test_zero_core_keeps_one_digit() -> None:
    assert normalise("INV-0000").core == "0"


def test_digit_groups_stay_separate_in_the_core() -> None:
    # "1/23" and "12/3" must not collapse into the same core "123".
    assert normalise("1/23").core != normalise("12/3").core
    assert normalise("12/0045").core == "12-45"


@pytest.mark.parametrize(
    "raw",
    [
        "INV/24-25",  # an FY-looking group with no number after it is the number itself
        "2425",
        "INV/2025/0045",  # a calendar year is not a financial year
        "INV/12-13/5",  # before GST (July 2017): not read as an FY
    ],
)
def test_fy_only_recognised_when_plausible(raw: str) -> None:
    assert normalise(raw).fy is None


def test_letters_only_number() -> None:
    n = normalise("ABC")
    assert (n.prefix, n.fy, n.core, n.suffix) == (None, None, "ABC", None)


def test_empty_number_has_empty_core() -> None:
    assert normalise(" / - ").core == ""


def test_digits_are_the_core_and_fy_digits() -> None:
    assert normalise("INV/24-25/0045").digits == ("2425", "45")
    assert normalise("45").digits == ("45",)
    assert normalise("GST-12/0045-B").digits == ("12", "45")


# ---- Compatibility ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("INV/24-25/0045", "INV-0045"),
        ("INV/24-25/0045", "0045"),
        ("INV/24-25/0045", "45"),
        ("INV-0045", "45"),
        ("INV/24-25/0045", "24-25/45"),
        ("INV/24-25/0045", "inv/2024-25/45"),
        ("INV/24-25/0045", "INV-24-25-0045"),
        ("A45", "A45"),
        ("GST-0045-B", "45B"),
    ],
)
def test_compatible(a: str, b: str) -> None:
    assert compare(normalise(a), normalise(b)) is Compatibility.COMPATIBLE
    assert compare(normalise(b), normalise(a)) is Compatibility.COMPATIBLE


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("INV/23-24/0045", "INV/24-25/0045"),  # different FY
        ("A45", "B45"),  # different series
        ("INV-0045", "SI-0045"),  # different prefix
        ("45A", "45B"),  # different suffix
        ("45A", "45"),  # suffix on one side only: could be a separate invoice
    ],
)
def test_conflict(a: str, b: str) -> None:
    assert compare(normalise(a), normalise(b)) is Compatibility.CONFLICT
    assert compare(normalise(b), normalise(a)) is Compatibility.CONFLICT


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("INV-0123", "INV-0124"),  # consecutive invoices
        ("45", "450"),
        ("12/0045", "120045"),  # conservative: different grouping is not the same core
    ],
)
def test_different(a: str, b: str) -> None:
    assert compare(normalise(a), normalise(b)) is Compatibility.DIFFERENT


def test_empty_cores_are_never_compatible() -> None:
    assert compare(normalise("/"), normalise("-")) is Compatibility.DIFFERENT


def test_values_are_frozen() -> None:
    n = normalise("45")
    assert isinstance(n, InvoiceNumber)
    with pytest.raises(AttributeError):
        n.core = "46"  # type: ignore[misc]
