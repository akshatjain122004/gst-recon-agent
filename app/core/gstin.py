"""GSTIN validation: structure, state code and the mod-36 check character.

Scope: regular-taxpayer GSTINs (state code + PAN + entity + any char + check char), which
is what suppliers on purchase invoices have. UINs, TDS/TCS and OIDAR registrations use
other layouts and are reported as invalid here; importers flag them for review.

The validator is strict: callers strip and uppercase input themselves, so a cleaned value
is always visible in the import report rather than silently accepted.
"""

import re
from typing import Literal

GSTIN_CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_VALUE = {ch: i for i, ch in enumerate(GSTIN_CHARSET)}

# GST state / UT codes. 25 (Daman & Diu) and 28 (old Andhra Pradesh) are legacy codes that
# still appear on older registrations.
STATE_CODES: dict[str, str] = {
    "01": "Jammu and Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "25": "Daman and Diu (legacy)",
    "26": "Dadra and Nagar Haveli and Daman and Diu",
    "27": "Maharashtra",
    "28": "Andhra Pradesh (legacy)",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman and Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh",
    "38": "Ladakh",
    "97": "Other Territory",
    "99": "Centre Jurisdiction",
}

_PAN_RE = re.compile(r"[A-Z]{5}[0-9]{4}[A-Z]")

GstinProblem = Literal["length", "charset", "state", "pan", "entity", "checksum"]


def gstin_check_char(first14: str) -> str:
    """Mod-36 check character for the first 14 characters of a GSTIN.

    Weights alternate 1, 2 from the left; each product contributes quotient + remainder
    of division by 36; the check char brings the sum to a multiple of 36.
    """
    if len(first14) != 14:
        raise ValueError("need exactly 14 characters")
    total = 0
    for i, ch in enumerate(first14):
        if ch not in _VALUE:
            raise ValueError(f"invalid GSTIN character {ch!r}")
        product = _VALUE[ch] * (2 if i % 2 else 1)
        total += product // 36 + product % 36
    return GSTIN_CHARSET[(36 - total % 36) % 36]


def gstin_problem(gstin: str) -> GstinProblem | None:
    """The first thing wrong with a GSTIN, or None if it is valid. For import reports."""
    if len(gstin) != 15:
        return "length"
    if any(ch not in _VALUE for ch in gstin):
        return "charset"
    if gstin[:2] not in STATE_CODES:
        return "state"
    if not _PAN_RE.fullmatch(gstin[2:12]):
        return "pan"
    if gstin[12] == "0":
        return "entity"
    if gstin_check_char(gstin[:14]) != gstin[14]:
        return "checksum"
    return None


def is_valid_gstin(gstin: str) -> bool:
    return gstin_problem(gstin) is None


def pan_of(gstin: str) -> str:
    """Characters 3-12: the PAN. Same PAN + different GSTIN = same business, other branch."""
    return gstin[2:12]


def same_pan(a: str, b: str) -> bool:
    return pan_of(a) == pan_of(b)
