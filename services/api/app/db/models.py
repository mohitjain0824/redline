"""ORM models for contracts, their normalised documents and extracted clauses.

Column types are portable (Uuid, JSON with a JSONB variant on Postgres) so unit tests can use SQLite;
the migration test checks these models against the real Postgres schema.
"""

import enum
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Enum, Float, ForeignKey, Integer, String, Text, Uuid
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
    reviews: Mapped[list["Review"]] = relationship(
        back_populates="contract", cascade="all, delete-orphan", order_by="Review.started_at"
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


class ReviewStatus(enum.StrEnum):
    running = "running"
    done = "done"
    failed = "failed"


class Review(Base):
    """One run of the review workflow over a contract, with its totals."""

    __tablename__ = "reviews"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    contract_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contracts.id", ondelete="CASCADE"), index=True)
    status: Mapped[ReviewStatus] = mapped_column(
        Enum(ReviewStatus, name="review_status", native_enum=False, length=20),
        default=ReviewStatus.running,
    )
    retrieval_mode: Mapped[str | None] = mapped_column(String(40))
    model: Mapped[str | None] = mapped_column(String(120))
    prompt_version: Mapped[str | None] = mapped_column(String(60))
    clause_count: Mapped[int] = mapped_column(Integer, default=0)
    finding_count: Mapped[int] = mapped_column(Integer, default=0)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float | None] = mapped_column(Float)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    # Calls, tokens and cost per step (prompt version), from the LLM client's usage ledger.
    usage: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    contract: Mapped[Contract] = relationship(back_populates="reviews")
    findings: Mapped[list["Finding"]] = relationship(
        back_populates="review", cascade="all, delete-orphan", order_by="Finding.clause_ordinal"
    )


class Finding(Base):
    """The compliance result for one clause: risk level, cited rule, rationale, and who produced it."""

    __tablename__ = "findings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    review_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reviews.id", ondelete="CASCADE"), index=True)
    clause_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clauses.id", ondelete="SET NULL"))
    clause_ordinal: Mapped[int] = mapped_column(Integer)
    clause_type: Mapped[str | None] = mapped_column(String(60))
    risk_level: Mapped[str] = mapped_column(String(20))
    rule_id: Mapped[str | None] = mapped_column(String(20))
    rationale: Mapped[str] = mapped_column(Text)
    retrieved_rule_ids: Mapped[list[str]] = mapped_column(JSONType, default=list)
    citation_valid: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(120))
    prompt_version: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    review: Mapped[Review] = relationship(back_populates="findings")
    redline: Mapped["Redline | None"] = relationship(
        back_populates="finding", cascade="all, delete-orphan", uselist=False
    )


class RedlineDecision(enum.StrEnum):
    accepted = "accepted"
    edited = "edited"
    rejected = "rejected"


class Redline(Base):
    """Proposed replacement text for a risky finding, the verifier's re-check, and the Analyst decision."""

    __tablename__ = "redlines"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    finding_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), unique=True)
    rule_id: Mapped[str | None] = mapped_column(String(20))
    original_text: Mapped[str] = mapped_column(Text)
    proposed_text: Mapped[str | None] = mapped_column(Text)
    change_summary: Mapped[str | None] = mapped_column(Text)
    # Word-level diff of original vs proposed: [{"op": "equal"|"insert"|"delete", "text": ...}].
    diff: Mapped[list[dict[str, str]]] = mapped_column(JSONType, default=list)
    rounds: Mapped[int] = mapped_column(Integer, default=0)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verifier_risk_level: Mapped[str | None] = mapped_column(String(20))
    verifier_notes: Mapped[str | None] = mapped_column(Text)
    # One entry per round: proposed text and the verifier's verdict.
    attempts: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    model: Mapped[str | None] = mapped_column(String(120))
    prompt_version: Mapped[str | None] = mapped_column(String(60))
    verifier_model: Mapped[str | None] = mapped_column(String(120))
    verifier_prompt_version: Mapped[str | None] = mapped_column(String(60))
    error: Mapped[str | None] = mapped_column(Text)
    # Analyst decision (M06): accepted, edited (with edited_text) or rejected.
    decision: Mapped[RedlineDecision | None] = mapped_column(
        Enum(RedlineDecision, name="redline_decision", native_enum=False, length=20)
    )
    edited_text: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[str | None] = mapped_column(String(120))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    finding: Mapped[Finding] = relationship(back_populates="redline")
