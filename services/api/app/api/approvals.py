"""The Manager's approval queue. A decision is recorded, audited, and resumes the review's graph."""

import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import audit
from app.api.contracts import SessionDep
from app.api.reviews import FindingOut, finding_out, playbook_rules
from app.auth.deps import ManagerUser
from app.db.models import Approval, ApprovalDecision, Contract, Finding, JobKind, Review, ReviewStatus
from app.jobs import events, queue
from app.policy import needs_approval

router = APIRouter(tags=["approvals"])


class ApprovalItem(BaseModel):
    review_id: uuid.UUID
    contract_id: uuid.UUID
    filename: str
    requested_by: str | None
    started_at: datetime
    finding: FindingOut


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: ApprovalDecision
    edited_text: str | None = Field(default=None, max_length=20_000, description="Required to edit")
    comment: str | None = Field(default=None, max_length=2_000)

    @model_validator(mode="after")
    def text_goes_with_edit(self) -> "ApprovalRequest":
        text = (self.edited_text or "").strip()
        if (self.decision == ApprovalDecision.edit) != bool(text):
            raise ValueError("edited_text is required to edit, and only allowed then")
        self.edited_text = text or None
        return self


class ApprovalResult(BaseModel):
    id: uuid.UUID
    finding_id: uuid.UUID
    decision: ApprovalDecision
    decided_by: str
    decided_at: datetime
    # Findings of this review still waiting for a decision.
    remaining: int


def _pending(review: Review) -> list[Finding]:
    return [f for f in review.findings if needs_approval(f.risk_level) and f.approval is None]


@router.get("/approvals", operation_id="listApprovals", responses={403: {"description": "Manager only"}})
def list_approvals(request: Request, session: SessionDep, _: ManagerUser) -> list[ApprovalItem]:
    """Every high-risk item waiting for a decision, oldest review first. Manager only."""
    rules = playbook_rules(request.app.state.settings.playbook_rules_path)
    reviews = session.execute(
        select(Review, Contract.filename)
        .join(Contract, Review.contract_id == Contract.id)
        .where(Review.status == ReviewStatus.awaiting_approval)
        .order_by(Review.started_at)
    ).all()
    return [
        ApprovalItem(
            review_id=review.id,
            contract_id=review.contract_id,
            filename=filename,
            requested_by=review.requested_by,
            started_at=review.started_at,
            finding=finding_out(finding, rules),
        )
        for review, filename in reviews
        for finding in _pending(review)
    ]


@router.post(
    "/reviews/{review_id}/findings/{finding_id}/approval",
    operation_id="decideFinding",
    status_code=status.HTTP_201_CREATED,
    responses={
        403: {"description": "Only a Manager decides"},
        404: {"description": "Not found"},
        409: {"description": "Already decided, or not waiting for a decision"},
    },
)
def decide_finding(
    review_id: uuid.UUID,
    finding_id: uuid.UUID,
    body: ApprovalRequest,
    session: SessionDep,
    user: ManagerUser,
) -> ApprovalResult:
    if user.role != "manager":  # ManagerUser checks already; kept so a refactor cannot drop it
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a Manager can decide a high-risk item")
    review = session.get(Review, review_id, with_for_update=True)  # one decision at a time per review
    finding = session.get(Finding, finding_id)
    if review is None or finding is None or finding.review_id != review.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Finding not found")
    if review.status != ReviewStatus.awaiting_approval:
        raise HTTPException(status.HTTP_409_CONFLICT, f"The review is {review.status}, not awaiting approval")
    if not needs_approval(finding.risk_level):
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {finding.risk_level} item needs no approval")

    approval = Approval(
        review_id=review.id,
        finding_id=finding.id,
        decision=body.decision,
        edited_text=body.edited_text,
        comment=body.comment,
        decided_by=user.name,
        role=user.role,
    )
    session.add(approval)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This item has already been decided") from None

    drafted = finding.redline if finding.redline and finding.redline.model else finding
    audit.record(
        session,
        f"approval.{body.decision}",
        actor=user.name,
        role=user.role,
        target_type="finding",
        target_id=finding.id,
        review_id=review.id,
        model=drafted.model,
        prompt_version=drafted.prompt_version,
        details={
            "clause": finding.clause_ordinal,
            "rule_id": finding.rule_id,
            "risk_level": finding.risk_level,
            "comment": body.comment,
            "edited_text": body.edited_text,
        },
    )
    queue.enqueue(session, JobKind.resume, review.contract_id, review_id=review.id, commit=False)
    session.expire(review, ["findings"])
    remaining = len(_pending(review))
    events.append(
        session,
        review.id,
        "approval.decided",
        {
            "clause": finding.clause_ordinal,
            "decision": body.decision,
            "by": user.name,
            "remaining": remaining,
        },
        key=f"approval:{finding.id}",
    )
    session.commit()
    return ApprovalResult(
        id=approval.id,
        finding_id=finding.id,
        decision=approval.decision,
        decided_by=approval.decided_by,
        decided_at=approval.decided_at,
        remaining=remaining,
    )
