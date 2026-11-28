"""Declarative base, naming convention and shared column types."""

from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from sqlalchemy import CheckConstraint, MetaData, Numeric, String
from sqlalchemy.orm import DeclarativeBase, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# Money is NUMERIC(14,2) in the DB and Decimal in Python. Never float.
MONEY = Numeric(14, 2, asdecimal=True)
Money = Annotated[Decimal, mapped_column(MONEY, nullable=False)]
MoneyOptional = Annotated[Decimal | None, mapped_column(MONEY, nullable=True)]

# Tax period, YYYYMM.
PERIOD = String(6)


def period_check(column: str) -> CheckConstraint:
    return CheckConstraint(f"{column} ~ '^[0-9]{{4}}(0[1-9]|1[0-2])$'", name=f"{column}_is_yyyymm")


def enum_check(column: str, enum: type[StrEnum], *, nullable: bool = False) -> CheckConstraint:
    """Store enums as text with a CHECK, so adding a value is a one-line migration."""
    values = ", ".join(f"'{member.value}'" for member in enum)
    expr = f"{column} IN ({values})"
    if nullable:
        expr = f"{column} IS NULL OR {expr}"
    return CheckConstraint(expr, name=f"{column}_valid")
