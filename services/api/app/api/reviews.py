"""Reviews: queue one, and read its state, findings (with the cited rule's text) and redlines.

POST only queues a job; the worker (app/jobs) runs the workflow. Analyst decisions are in redlines.py.
"""

import uuid
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import select

from app import audit
from app.agents.summary.schemas import Memo
from app.api.contracts import SessionDep
from app.auth.deps import CurrentUser
from app.db.models import (
    FINISHED_REVIEW_STATUSES,
    ApprovalDecision,
    Contract,
    ContractStatus,
    Finding,
    JobKind,
    Redline,
    RedlineDecision,
    Review,
    ReviewStatus,
)
from app.guardrails.rate_limits import rate_limited
from app.guardrails.sanitize import contains, flags_of
from app.ingest.model import NormalisedDocument
from app.jobs import events, queue
from app.observability.tracing import current_traceparent
from app.policy import needs_approval
from app.rag.chunks import RULES_JSON, RuleChunk, chunks_by_id

router = APIRouter(prefix="/reviews", tags=["reviews"])

EXCERPT_CHARS = 300


class RuleOut(BaseModel):
    rule_id: str
    title: str
    risk_level: str
    standard_position: str
    acceptable_fallback: str
    unacceptable_position: str
    source: str


class DiffOpOut(BaseModel):
    op: Literal["equal", "insert", "delete"]
    text: str


class RedlineOut(BaseModel):
    id: uuid.UUID
    rule_id: str | None
    original_text: str
    proposed_text: str | None
    change_summary: str | None
    diff: list[DiffOpOut]
    rounds: int
    verified: bool
    verifier_risk_level: str | None
    verifier_notes: str | None
    model: str | None
    prompt_version: str | None
    verifier_model: str | None
    verifier_prompt_version: str | None
    error: str | None
    decision: RedlineDecision | None
    edited_text: str | None
    decided_by: str | None
    decided_at: datetime | None


class ApprovalOut(BaseModel):
    decision: ApprovalDecision
    edited_text: str | None
    comment: str | None
    decided_by: str
    decided_at: datetime


class AuditOut(BaseModel):
    actor: str
    role: str
    action: str
    target_type: str
    target_id: str
    model: str | None
    prompt_version: str | None
    details: dict[str, Any]
    at: datetime


class FindingOut(BaseModel):
    id: uuid.UUID
    clause_id: uuid.UUID | None
    clause_ordinal: int
    clause_type: str | None
    risk_level: str
    rule_id: str | None
    rationale: str
    retrieved_rule_ids: list[str]
    citation_valid: bool
    error: str | None
    model: str | None
    prompt_version: str | None
    rule: RuleOut | None
    redline: RedlineOut | None
    # The Manager's decision on a high or critical item.
    approval: ApprovalOut | None = None


class StepUsage(BaseModel):
    calls: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float | None
    models: list[str]


class ReviewRequest(BaseModel):
    contract_id: uuid.UUID


class ReviewCreated(BaseModel):
    id: uuid.UUID
    contract_id: uuid.UUID
    status: ReviewStatus


class SecurityFlagOut(BaseModel):
    source: Literal["hidden_text", "prompt_shield", "model_screen"]
    reason: str
    page: int | None
    # The clause the passage sits in, when it is part of one.
    clause_ordinal: int | None
    excerpt: str
    # Whether the passage was left out of what the models read.
    excluded: bool


class SecurityOut(BaseModel):
    """What the guardrails found in the contract's file."""

    injection_count: int = 0
    hidden_text_count: int = 0
    flags: list[SecurityFlagOut] = []


class ReviewDetail(BaseModel):
    id: uuid.UUID
    contract_id: uuid.UUID
    status: ReviewStatus
    retrieval_mode: str | None
    model: str | None
    prompt_version: str | None
    clause_count: int
    finding_count: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float | None
    latency_ms: int | None
    usage: dict[str, StepUsage]
    started_at: datetime
    finished_at: datetime | None
    error: str | None
    # Findings a Manager still has to decide; empty unless the review is awaiting approval.
    pending_approvals: list[uuid.UUID]
    findings: list[FindingOut]
    # The summary agent's risk memo, once the review is done.
    memo: Memo | None = None
    security: SecurityOut = SecurityOut()


@lru_cache(maxsize=4)
def playbook_rules(path: str | None = None) -> dict[str, RuleChunk]:
    """Rule text for the citation popover; empty where the playbook file is not there."""
    try:
        return chunks_by_id(Path(path) if path else RULES_JSON)
    except FileNotFoundError:
        return {}


def rule_out(rule_id: str | None, rules: dict[str, RuleChunk]) -> RuleOut | None:
    chunk = rules.get(rule_id or "")
    return RuleOut.model_validate(chunk, from_attributes=True) if chunk else None


def _redline(r: Redline | None) -> RedlineOut | None:
    return RedlineOut.model_validate(r, from_attributes=True) if r else None


def finding_out(f: Finding, rules: dict[str, RuleChunk]) -> FindingOut:
    computed = ("rule", "redline", "approval")
    return FindingOut(
        **{k: getattr(f, k) for k in FindingOut.model_fields if k not in computed},
        rule=rule_out(f.rule_id, rules),
        redline=_redline(f.redline),
        approval=ApprovalOut.model_validate(f.approval, from_attributes=True) if f.approval else None,
    )


def security_out(contract: Contract) -> SecurityOut:
    if contract.document is None:
        return SecurityOut()
    flags = flags_of(NormalisedDocument.model_validate(contract.document.normalised))
    out = [
        SecurityFlagOut(
            source=flag.source,
            reason=flag.reason,
            page=flag.page,
            clause_ordinal=next((c.ordinal for c in contract.clauses if contains(c.text, flag.text)), None),
            excerpt=flag.text[:EXCERPT_CHARS],
            excluded=flag.excluded,
        )
        for flag in flags
    ]
    hidden = sum(f.source == "hidden_text" for f in out)
    # One passage found by both screens counts once.
    injected = len({(f.page, f.excerpt) for f in out if f.source != "hidden_text"})
    return SecurityOut(injection_count=injected, hidden_text_count=hidden, flags=out)


def pending_approvals(review: Review) -> list[uuid.UUID]:
    if review.status != ReviewStatus.awaiting_approval:
        return []
    return [f.id for f in review.findings if needs_approval(f.risk_level) and f.approval is None]


@router.post(
    "",
    operation_id="createReview",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(rate_limited("review"))],
    responses={
        404: {"description": "No such contract"},
        409: {"description": "Cannot review it now"},
        429: {"description": "Too many reviews started this minute"},
    },
)
def create_review(body: ReviewRequest, session: SessionDep, user: CurrentUser) -> ReviewCreated:
    contract = session.get(Contract, body.contract_id)
    if contract is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contract not found")
    if contract.status == ContractStatus.failed:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Contract could not be processed: {contract.error}")
    active = session.scalar(
        select(Review.id).where(
            Review.contract_id == contract.id, Review.status.not_in(FINISHED_REVIEW_STATUSES)
        )
    )
    if active is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Review {active} of this contract is not finished")

    review = Review(
        contract_id=contract.id,
        status=ReviewStatus.queued,
        requested_by=user.name,
        trace_context=current_traceparent(),
    )
    session.add(review)
    session.flush()
    queue.enqueue(session, JobKind.review, contract.id, review_id=review.id, commit=False)
    audit.record(
        session,
        "review.requested",
        actor=user.name,
        role=user.role,
        target_type="review",
        target_id=review.id,
        review_id=review.id,
        details={"contract_id": str(contract.id), "filename": contract.filename},
    )
    events.append(session, review.id, "review.queued", {"contract": contract.filename}, key="queued")
    session.commit()
    return ReviewCreated(id=review.id, contract_id=contract.id, status=review.status)


@router.get("/{review_id}", operation_id="getReview", responses={404: {"description": "Not found"}})
def get_review(review_id: uuid.UUID, request: Request, session: SessionDep) -> ReviewDetail:
    review = session.get(Review, review_id)
    if review is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review not found")
    rules = playbook_rules(request.app.state.settings.playbook_rules_path)
    computed = ("usage", "findings", "pending_approvals", "security")
    return ReviewDetail(
        security=security_out(review.contract),
        **{k: getattr(review, k) for k in ReviewDetail.model_fields if k not in computed},
        usage=review.usage or {},
        pending_approvals=pending_approvals(review),
        findings=[finding_out(f, rules) for f in review.findings],
    )


@router.post(
    "/{review_id}/cancel",
    operation_id="cancelReview",
    responses={
        403: {"description": "Only a Manager cancels a review waiting for approval"},
        404: {"description": "Not found"},
        409: {"description": "Already finished"},
    },
)
def cancel_review(review_id: uuid.UUID, session: SessionDep, user: CurrentUser) -> ReviewCreated:
    """Stop a review. A running job notices at its next step and stops."""
    review = session.get(Review, review_id, with_for_update=True)
    if review is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review not found")
    if review.status in FINISHED_REVIEW_STATUSES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"The review is already {review.status}")
    if review.status == ReviewStatus.awaiting_approval and user.role != "manager":
        # Cancelling would end the review around the approval queue.
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only a Manager can cancel a review waiting for approval"
        )
    review.status = ReviewStatus.cancelled
    review.finished_at = datetime.now(UTC)
    queue.cancel_for_review(session, review.id, commit=False)
    audit.record(
        session,
        "review.cancelled",
        actor=user.name,
        role=user.role,
        target_type="review",
        target_id=review.id,
        review_id=review.id,
    )
    events.append(session, review.id, "review.cancelled", {"by": user.name}, key="cancelled")
    session.commit()
    return ReviewCreated(id=review.id, contract_id=review.contract_id, status=review.status)


@router.get(
    "/{review_id}/audit", operation_id="listReviewAudit", responses={404: {"description": "Not found"}}
)
def list_review_audit(review_id: uuid.UUID, session: SessionDep) -> list[AuditOut]:
    if session.get(Review, review_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review not found")
    return [AuditOut.model_validate(e, from_attributes=True) for e in audit.for_review(session, review_id)]
