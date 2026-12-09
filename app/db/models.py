"""Core schema for Phases 0 to 4. Later phases add their own tables via their own migrations.

Every table holding client data carries `firm_id` and is protected by row-level security
(see the initial migration). References between firm-scoped rows use composite foreign keys
on (firm_id, id), so a row can never point at another firm's row.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import MONEY, PERIOD, Base, Money, enum_check, period_check
from app.db.enums import DocumentType, FileType, InvoiceSource, UserRole
from app.recon.status import MatchMethod, MatchStatus, ReviewState

GSTIN_PATTERN = "^[0-9]{2}[A-Z0-9]{13}$"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _bigint_pk() -> Mapped[int]:
    return mapped_column(BigInteger, Identity(always=True), primary_key=True)


def _firm_id() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("firms.id", ondelete="RESTRICT"), nullable=False, index=True
    )


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


def _firm_fk(columns: list[str], target: str) -> ForeignKeyConstraint:
    """Composite FK (firm_id, <col>) -> <target>(firm_id, id)."""
    return ForeignKeyConstraint(
        ["firm_id", *columns], [f"{target}.firm_id", f"{target}.id"], ondelete="RESTRICT"
    )


class Firm(Base):
    __tablename__ = "firms"

    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = _created_at()


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("firm_id", "id"),
        Index("uq_users_email_lower", func.lower(text("email")), unique=True),
        enum_check("role", UserRole),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    firm_id: Mapped[uuid.UUID] = _firm_id()
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = _created_at()


class Client(Base):
    __tablename__ = "clients"
    __table_args__ = (
        UniqueConstraint("firm_id", "id"),
        UniqueConstraint("firm_id", "gstin"),
        CheckConstraint(f"gstin ~ '{GSTIN_PATTERN}'", name="gstin_format"),
        CheckConstraint("state_code = left(gstin, 2)", name="state_code_matches_gstin"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    firm_id: Mapped[uuid.UUID] = _firm_id()
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    gstin: Mapped[str] = mapped_column(String(15), nullable=False)
    state_code: Mapped[str] = mapped_column(String(2), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = _created_at()


class Document(Base):
    """An uploaded file (2B, purchase register, bill photo/PDF)."""

    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("firm_id", "id"),
        _firm_fk(["client_id"], "clients"),
        _firm_fk(["uploaded_by"], "users"),
        Index("ix_documents_firm_sha256", "firm_id", "sha256"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256_hex"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    firm_id: Mapped[uuid.UUID] = _firm_id()
    client_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(127), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = _created_at()


class ImportBatch(Base):
    """One upload of a period's 2B or books. Re-uploads supersede; rows are never deleted."""

    __tablename__ = "import_batches"
    __table_args__ = (
        UniqueConstraint("firm_id", "id"),
        _firm_fk(["client_id"], "clients"),
        _firm_fk(["document_id"], "documents"),
        _firm_fk(["uploaded_by"], "users"),
        _firm_fk(["superseded_by"], "import_batches"),
        Index("ix_import_batches_client_period", "firm_id", "client_id", "period", "file_type"),
        period_check("period"),
        enum_check("file_type", FileType),
        CheckConstraint("superseded_by IS NULL OR superseded_by <> id", name="not_self_superseded"),
        CheckConstraint(
            "NOT (is_active AND superseded_by IS NOT NULL)", name="active_not_superseded"
        ),
        # At most one active batch per client, period and file type: rows are never doubled.
        Index(
            "uq_import_batches_one_active",
            "firm_id",
            "client_id",
            "period",
            "file_type",
            unique=True,
            postgresql_where=text("is_active"),
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    firm_id: Mapped[uuid.UUID] = _firm_id()
    client_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    period: Mapped[str] = mapped_column(PERIOD, nullable=False)
    file_type: Mapped[str] = mapped_column(String(10), nullable=False)
    document_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    superseded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    # The ImportReport (rows read / valid, every issue in English and Hindi) as JSON.
    report: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created_at()


class ColumnMapping(Base):
    """A user-confirmed purchase register column mapping, per client and header layout.

    `columns` maps field -> normalised header (see app.importers.purchase_fields). Next
    month's upload with the same headers (same `signature`) maps without asking again.
    """

    __tablename__ = "column_mappings"
    __table_args__ = (
        UniqueConstraint("firm_id", "id"),
        UniqueConstraint("firm_id", "client_id", "signature"),
        _firm_fk(["client_id"], "clients"),
        _firm_fk(["confirmed_by"], "users"),
        CheckConstraint("signature ~ '^[0-9a-f]{64}$'", name="signature_hex"),
        CheckConstraint("date_order IN ('dmy', 'mdy')", name="date_order_valid"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    firm_id: Mapped[uuid.UUID] = _firm_id()
    client_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    signature: Mapped[str] = mapped_column(String(64), nullable=False)
    headers: Mapped[list[str]] = mapped_column(JSONB, nullable=False)  # as seen, for display
    columns: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False)
    ignored: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    date_order: Mapped[str] = mapped_column(String(3), nullable=False)
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    confirmed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = _created_at()


def _invoice_table_args(table: str) -> tuple[Any, ...]:
    return (
        UniqueConstraint("firm_id", "id"),
        _firm_fk(["client_id"], "clients"),
        _firm_fk(["batch_id"], "import_batches"),
        Index(f"ix_{table}_client_period", "firm_id", "client_id", "period"),
        Index(f"ix_{table}_supplier_inv", "firm_id", "supplier_gstin", "inv_core"),
        period_check("period"),
        enum_check("document_type", DocumentType),
        CheckConstraint(
            f"supplier_gstin IS NULL OR supplier_gstin ~ '{GSTIN_PATTERN}'",
            name="supplier_gstin_format",
        ),
        CheckConstraint(
            "inv_core IS NULL OR normaliser_version IS NOT NULL",
            name="normalised_has_version",
        ),
    )


class _InvoiceColumns:
    """Columns shared by book and 2B invoices. All money is NUMERIC(14,2)."""

    id: Mapped[int] = _bigint_pk()
    firm_id: Mapped[uuid.UUID] = _firm_id()
    client_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    source_row: Mapped[int] = mapped_column(Integer, nullable=False)  # row number in the file
    period: Mapped[str] = mapped_column(PERIOD, nullable=False)
    supplier_name: Mapped[str | None] = mapped_column(String(255))

    # Invoice number: raw value always kept; parts filled by the normaliser (Phase 3).
    invoice_number_raw: Mapped[str] = mapped_column(String(64), nullable=False)
    inv_prefix: Mapped[str | None] = mapped_column(String(32))
    inv_fy: Mapped[str | None] = mapped_column(String(8))
    inv_core: Mapped[str | None] = mapped_column(String(64))
    inv_suffix: Mapped[str | None] = mapped_column(String(32))
    normaliser_version: Mapped[str | None] = mapped_column(String(16))

    invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    taxable_value: Mapped[Money]
    igst: Mapped[Decimal] = mapped_column(MONEY, nullable=False, server_default=text("0"))
    cgst: Mapped[Decimal] = mapped_column(MONEY, nullable=False, server_default=text("0"))
    sgst: Mapped[Decimal] = mapped_column(MONEY, nullable=False, server_default=text("0"))
    cess: Mapped[Decimal] = mapped_column(MONEY, nullable=False, server_default=text("0"))
    total: Mapped[Money]
    document_type: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text(f"'{DocumentType.INVOICE.value}'")
    )
    # Import validation: an error holds the row back from matching; codes of every issue.
    held_back: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    import_issues: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    created_at: Mapped[datetime] = _created_at()


class PurchaseInvoice(_InvoiceColumns, Base):
    """A row from the client's books (purchase register)."""

    __tablename__ = "purchase_invoices"
    __table_args__ = (
        *_invoice_table_args("purchase_invoices"),
        enum_check("source", InvoiceSource),
    )

    # Nullable: purchases from unregistered suppliers have no GSTIN.
    supplier_gstin: Mapped[str | None] = mapped_column(String(15))
    # As typed (cleaned of spaces / case). supplier_gstin is set only when the format is
    # right, so a mistyped GSTIN is still stored, flagged and held back, never dropped.
    supplier_gstin_raw: Mapped[str | None] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    voucher_no: Mapped[str | None] = mapped_column(String(32))
    voucher_type: Mapped[str | None] = mapped_column(String(50))


class Gstr2bInvoice(_InvoiceColumns, Base):
    """A row from the GSTR-2B statement."""

    __tablename__ = "gstr2b_invoices"
    __table_args__ = (
        *_invoice_table_args("gstr2b_invoices"),
        period_check("supplier_period"),
        CheckConstraint(
            "place_of_supply IS NULL OR place_of_supply ~ '^[0-9]{2}$'", name="pos_format"
        ),
        CheckConstraint("section IN ('b2b', 'b2ba', 'cdnr')", name="section_valid"),
    )

    supplier_gstin: Mapped[str] = mapped_column(String(15), nullable=False)
    itc_available: Mapped[bool] = mapped_column(Boolean, nullable=False)  # itcavl
    itc_unavailable_reason: Mapped[str | None] = mapped_column(Text)  # rsn
    reverse_charge: Mapped[bool] = mapped_column(Boolean, nullable=False)  # rev
    place_of_supply: Mapped[str | None] = mapped_column(String(2))  # pos
    irn: Mapped[str | None] = mapped_column(String(64))
    supplier_filing_date: Mapped[date | None] = mapped_column(Date)  # supfildt
    supplier_period: Mapped[str | None] = mapped_column(PERIOD)  # supprd
    diff_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))  # diffprcnt
    section: Mapped[str] = mapped_column(String(4), nullable=False, server_default=text("'b2b'"))
    original_invoice_number: Mapped[str | None] = mapped_column(String(64))  # b2ba oinum
    original_invoice_date: Mapped[date | None] = mapped_column(Date)  # b2ba oidt


class MatchResult(Base):
    __tablename__ = "match_results"
    __table_args__ = (
        UniqueConstraint("firm_id", "id"),
        _firm_fk(["client_id"], "clients"),
        _firm_fk(["book_invoice_id"], "purchase_invoices"),
        _firm_fk(["gstr2b_invoice_id"], "gstr2b_invoices"),
        _firm_fk(["reviewed_by"], "users"),
        Index("ix_match_results_client_status", "firm_id", "client_id", "match_status"),
        Index("ix_match_results_book", "book_invoice_id"),
        Index("ix_match_results_2b", "gstr2b_invoice_id"),
        enum_check("match_status", MatchStatus),
        enum_check("review_state", ReviewState),
        enum_check("method", MatchMethod, nullable=True),
        period_check("book_period"),
        period_check("gstr2b_period"),
        CheckConstraint(
            "book_invoice_id IS NOT NULL OR gstr2b_invoice_id IS NOT NULL", name="has_a_side"
        ),
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 100)",
            name="confidence_range",
        ),
    )

    id: Mapped[int] = _bigint_pk()
    firm_id: Mapped[uuid.UUID] = _firm_id()
    client_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    book_invoice_id: Mapped[int | None] = mapped_column(BigInteger)
    gstr2b_invoice_id: Mapped[int | None] = mapped_column(BigInteger)
    match_status: Mapped[str] = mapped_column(String(30), nullable=False)
    review_state: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default=text(f"'{ReviewState.UNREVIEWED.value}'")
    )
    method: Mapped[str | None] = mapped_column(String(20))
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    reason: Mapped[str | None] = mapped_column(Text)
    book_period: Mapped[str | None] = mapped_column(PERIOD)
    gstr2b_period: Mapped[str | None] = mapped_column(PERIOD)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()


class FirmSettings(Base):
    """Per-firm reconciliation settings; one row per firm, created on first change.

    `amount_tolerance` is the ± allowed on taxable value and on each tax head (CA rule B2,
    decision 0015). No row means the defaults in app/recon/defaults.py.
    """

    __tablename__ = "firm_settings"
    __table_args__ = (
        _firm_fk(["updated_by"], "users"),
        CheckConstraint(
            "amount_tolerance >= 0 AND amount_tolerance <= 100", name="amount_tolerance_range"
        ),
    )

    firm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("firms.id", ondelete="RESTRICT"), primary_key=True
    )
    amount_tolerance: Mapped[Decimal] = mapped_column(
        MONEY, nullable=False, server_default=text("1.00")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AuditLog(Base):
    """Append-only. The app role has no UPDATE or DELETE on this table."""

    __tablename__ = "audit_log"
    __table_args__ = (
        _firm_fk(["user_id"], "users"),
        Index("ix_audit_log_entity", "firm_id", "entity_type", "entity_id"),
        enum_check("old_status", MatchStatus, nullable=True),
        enum_check("new_status", MatchStatus, nullable=True),
        enum_check("old_review_state", ReviewState, nullable=True),
        enum_check("new_review_state", ReviewState, nullable=True),
    )

    id: Mapped[int] = _bigint_pk()
    firm_id: Mapped[uuid.UUID] = _firm_id()
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # NULL = system
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    old_status: Mapped[str | None] = mapped_column(String(30))
    new_status: Mapped[str | None] = mapped_column(String(30))
    old_review_state: Mapped[str | None] = mapped_column(String(30))
    new_review_state: Mapped[str | None] = mapped_column(String(30))
    note: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


# Tables protected by row-level security. `firms` is keyed by `id`, the rest by `firm_id`.
RLS_TABLES: tuple[str, ...] = (
    "firms",
    "users",
    "clients",
    "documents",
    "import_batches",
    "purchase_invoices",
    "gstr2b_invoices",
    "match_results",
    "audit_log",
    "column_mappings",
    "firm_settings",
)
