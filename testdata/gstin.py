"""Generate fake but structurally valid GSTINs and PANs for synthetic data."""

import random
import string

from app.core.gstin import STATE_CODES, gstin_check_char

# 4th PAN character: type of holder. C company, F firm/LLP, P individual, H HUF,
# A association of persons, T trust, B body of individuals, L local authority,
# J artificial juridical person, G government.
PAN_HOLDER_TYPES = "CFPHATBLJG"

# Codes that real suppliers to a CA firm's clients are unlikely to have.
_SPECIAL_STATES = {"25", "28", "97", "99"}
SUPPLIER_STATES = tuple(code for code in STATE_CODES if code not in _SPECIAL_STATES)

_ENTITY_CHARS = "123456789" + string.ascii_uppercase


def make_gstin(state: str, pan: str, entity: str = "1") -> str:
    """State code + PAN + entity number + 'Z' + mod-36 check character."""
    if state not in STATE_CODES:
        raise ValueError(f"unknown state code {state!r}")
    if not (
        len(pan) == 10
        and pan[:5].isalpha()
        and pan[:5].isupper()
        and pan[5:9].isdigit()
        and pan[9].isalpha()
        and pan[9].isupper()
    ):
        raise ValueError(f"PAN must be 5 letters, 4 digits, 1 letter: {pan!r}")
    if len(entity) != 1 or entity not in _ENTITY_CHARS:
        raise ValueError(f"entity must be one of 1-9 or A-Z: {entity!r}")
    body = f"{state}{pan}{entity}Z"
    return body + gstin_check_char(body)


def random_pan(rng: random.Random, holder_type: str | None = None) -> str:
    if holder_type is None:
        holder_type = rng.choice(PAN_HOLDER_TYPES)
    elif holder_type not in PAN_HOLDER_TYPES:
        raise ValueError(f"unknown PAN holder type {holder_type!r}")
    letters = string.ascii_uppercase
    first3 = "".join(rng.choice(letters) for _ in range(3))
    fifth = rng.choice(letters)  # first letter of the surname / entity name
    digits = f"{rng.randrange(1, 10000):04d}"
    return f"{first3}{holder_type}{fifth}{digits}{rng.choice(letters)}"


def random_gstin(
    rng: random.Random, *, state: str | None = None, pan: str | None = None, entity: str = "1"
) -> str:
    return make_gstin(
        state if state is not None else rng.choice(SUPPLIER_STATES),
        pan if pan is not None else random_pan(rng),
        entity,
    )
