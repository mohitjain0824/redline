"""ORM models for contracts, their normalised documents and extracted clauses.

Column types are portable (Uuid, JSON with a JSONB variant on Postgres) so unit tests can use SQLite;
the migration test checks these models against the real Postgres schema.
"""

import enum
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Enum, Float, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class ContractStatus(enum.StrEnum):
    uploaded = "uploaded"
    ingesting = "ingesting"
    extracting = "extracting"
    ready = "ready"
    failed = "failed"


TERMINAL_STATUSES = frozenset({ContractStatus.ready, ContractStatus.failed})


class Contract(Base):
    __tablename__ = "contracts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(120))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size_bytes: Mapped[int] = mapped_column(Integer)
    storage_path: Mapped[str] = mapped_column(String(500))
    doc_type: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[ContractStatus] = mapped_column(
        Enum(ContractStatus, name="contract_status", native_enum=False, length=20),
        default=ContractStatus.uploaded,
    )
    error: Mapped[str | None] = mapped_column(Text)
    # Placeholder until Entra ID sign-in (M07).
    uploaded_by: Mapped[str] = mapped_column(String(120), default="analyst")
    key_fields: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    extraction_model: Mapped[str | None] = mapped_column(String(120))
    extraction_prompt_versions: Mapped[dict[str, str] | None] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    document: Mapped["Document | None"] = relationship(
        back_populates="contract", cascade="all, delete-orphan", uselist=False
    )
    clauses: Mapped[list["Clause"]] = relationship(
        back_populates="contract", cascade="all, delete-orphan", order_by="Clause.ordinal"
    )


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    contract_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("contracts.id", ondelete="CASCADE"), unique=True
    )
    page_count: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    normalised: Mapped[dict[str, Any]] = mapped_column(JSONType)
    hidden_text_flags: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    parser: Mapped[str] = mapped_column(String(120))
    seconds_per_page: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    contract: Mapped[Contract] = relationship(back_populates="document")


class Clause(Base):
    __tablename__ = "clauses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    contract_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contracts.id", ondelete="CASCADE"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    heading: Mapped[str | None] = mapped_column(String(500))
    text: Mapped[str] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer)
    char_start: Mapped[int | None] = mapped_column(Integer)
    char_end: Mapped[int | None] = mapped_column(Integer)
    clause_type: Mapped[str | None] = mapped_column(String(60))
    model: Mapped[str | None] = mapped_column(String(120))
    prompt_version: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    contract: Mapped[Contract] = relationship(back_populates="clauses")
