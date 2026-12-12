"""ORM models for contracts, reviews and findings, and the workflow's job queue and event log.

Column types are portable (Uuid, JSON with a JSONB variant on Postgres) so unit tests can use SQLite;
the migration test checks these models against the real Postgres schema.
"""

import enum
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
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
    queued = "queued"
    running = "running"
    # Paused at a LangGraph interrupt until a Manager decides every high-risk item.
    awaiting_approval = "awaiting_approval"
    done = "done"
    failed = "failed"
    cancelled = "cancelled"


FINISHED_REVIEW_STATUSES = frozenset({ReviewStatus.done, ReviewStatus.failed, ReviewStatus.cancelled})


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
    requested_by: Mapped[str | None] = mapped_column(String(120))
    # The summary agent's risk memo (app/agents/summary), with the model and prompt version that wrote it.
    memo: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    # W3C traceparent of the request that started the review; every run of it continues that trace.
    trace_context: Mapped[str | None] = mapped_column(String(64))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    contract: Mapped[Contract] = relationship(back_populates="reviews")
    findings: Mapped[list["Finding"]] = relationship(
        back_populates="review", cascade="all, delete-orphan", order_by="Finding.clause_ordinal"
    )


class Finding(Base):
    """The compliance result for one clause: risk level, cited rule, rationale, and who produced it."""

    __tablename__ = "findings"
    # One finding per clause and review, so a re-run step updates instead of duplicating.
    __table_args__ = (Index("uq_findings_review_clause", "review_id", "clause_ordinal", unique=True),)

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
    approval: Mapped["Approval | None"] = relationship(cascade="all, delete-orphan", uselist=False)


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


class JobKind(enum.StrEnum):
    prepare_contract = "prepare_contract"  # ingest and extract an uploaded contract
    review = "review"  # start (or continue) the review workflow
    resume = "resume"  # continue a review paused for approval


class JobState(enum.StrEnum):
    queued = "queued"
    running = "running"
    done = "done"
    failed = "failed"
    cancelled = "cancelled"


class Job(Base):
    """One row of the Postgres job queue (app/jobs/queue.py)."""

    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_state_run_after", "state", "run_after"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[JobKind] = mapped_column(Enum(JobKind, name="job_kind", native_enum=False, length=30))
    contract_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contracts.id", ondelete="CASCADE"), index=True)
    review_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("reviews.id", ondelete="CASCADE"), index=True
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    state: Mapped[JobState] = mapped_column(
        Enum(JobState, name="job_state", native_enum=False, length=20), default=JobState.queued
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_by: Mapped[str | None] = mapped_column(String(120))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Event(Base):
    """Append-only event stream of one review; `seq` is the SSE event id (app/jobs/events.py)."""

    __tablename__ = "events"
    # `key` makes a re-run step's events idempotent; events without one are never deduplicated.
    __table_args__ = (UniqueConstraint("review_id", "key", name="uq_events_review_key"),)

    review_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("reviews.id", ondelete="CASCADE"), primary_key=True
    )
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    type: Mapped[str] = mapped_column(String(40))
    key: Mapped[str | None] = mapped_column(String(160))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ApprovalDecision(enum.StrEnum):
    approve = "approve"
    edit = "edit"
    reject = "reject"


class Approval(Base):
    """A Manager's decision on a high or critical finding (one per finding, never changed)."""

    __tablename__ = "approvals"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    review_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reviews.id", ondelete="CASCADE"), index=True)
    finding_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), unique=True)
    decision: Mapped[ApprovalDecision] = mapped_column(
        Enum(ApprovalDecision, name="approval_decision", native_enum=False, length=20)
    )
    edited_text: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(40))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditEntry(Base):
    """Append-only: who did what to which target. A Postgres trigger refuses updates and deletes.

    No foreign keys, so an entry outlives whatever it describes.
    """

    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    actor: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(60))
    target_type: Mapped[str] = mapped_column(String(40))
    target_id: Mapped[str] = mapped_column(String(64))
    review_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    model: Mapped[str | None] = mapped_column(String(120))
    prompt_version: Mapped[str | None] = mapped_column(String(60))
    details: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
