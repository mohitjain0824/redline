"""The Analyst's decision on a proposed redline: accept it, edit it or reject it.

High and critical items (and unassessed ones) are the Manager's to decide (api/approvals.py), so they
are refused here. A client sends back the `decided_at` it last saw; if someone else has decided since,
it gets 409 with the current redline instead of silently overwriting it.
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app import audit
from app.api.contracts import SessionDep
from app.api.reviews import FindingOut, RedlineOut, finding_out, playbook_rules
from app.auth.deps import CurrentUser
from app.db.models import Finding, RedlineDecision, Review, ReviewStatus
from app.jobs import events
from app.policy import needs_approval

router = APIRouter(prefix="/reviews", tags=["reviews"])

# Redlines can be decided once they exist and are not going to be rewritten by the workflow.
DECIDABLE = frozenset({ReviewStatus.awaiting_approval, ReviewStatus.done})


class RedlineDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: RedlineDecision
    edited_text: str | None = Field(default=None, max_length=20_000, description="Required to edit")
    expected_decided_at: datetime | None = Field(
        default=None, description="decided_at of the decision the client last saw; null for none"
    )

    @model_validator(mode="after")
    def text_goes_with_edit(self) -> "RedlineDecisionRequest":
        text = (self.edited_text or "").strip()
        if (self.decision == RedlineDecision.edited) != bool(text):
            raise ValueError("edited_text is required to edit, and only allowed then")
        self.edited_text = text or None
        return self


class RedlineConflict(BaseModel):
    detail: str
    # What is stored now.
    redline: RedlineOut


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


@router.put(
    "/{review_id}/findings/{finding_id}/redline",
    operation_id="decideRedline",
    response_model=FindingOut,
    responses={
        404: {"description": "Not found"},
        409: {"model": RedlineConflict, "description": "Changed since it was read, or not decidable"},
    },
)
def decide_redline(
    review_id: uuid.UUID,
    finding_id: uuid.UUID,
    body: RedlineDecisionRequest,
    request: Request,
    session: SessionDep,
    user: CurrentUser,
) -> FindingOut | JSONResponse:
    review = session.get(Review, review_id, with_for_update=True)  # one decision at a time per review
    finding = session.get(Finding, finding_id)
    if review is None or finding is None or finding.review_id != review.id or finding.redline is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Redline not found")
    if review.status not in DECIDABLE:
        raise HTTPException(status.HTTP_409_CONFLICT, f"The review is {review.status}")
    if needs_approval(finding.risk_level):
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"A Manager decides {finding.risk_level} items in the approval queue"
        )
    redline = finding.redline
    if _utc(redline.decided_at) != _utc(body.expected_decided_at):
        conflict = RedlineConflict(
            detail=f"{redline.decided_by or 'Someone'} has changed this decision since you read it",
            redline=RedlineOut.model_validate(redline, from_attributes=True),
        )
        return JSONResponse(conflict.model_dump(mode="json"), status.HTTP_409_CONFLICT)
    if body.decision == RedlineDecision.accepted and not redline.proposed_text:
        raise HTTPException(status.HTTP_409_CONFLICT, "No redline was drafted: edit or reject")

    redline.decision = body.decision
    redline.edited_text = body.edited_text
    redline.decided_by = user.name
    redline.decided_at = datetime.now(UTC)
    audit.record(
        session,
        f"redline.{body.decision}",
        actor=user.name,
        role=user.role,
        target_type="finding",
        target_id=finding.id,
        review_id=review.id,
        model=redline.model,
        prompt_version=redline.prompt_version,
        details={
            "clause": finding.clause_ordinal,
            "rule_id": finding.rule_id,
            "risk_level": finding.risk_level,
            "edited_text": body.edited_text,
        },
    )
    # A finished review's stream has ended; only the audit log records a later decision.
    if review.status != ReviewStatus.done:
        events.append(
            session,
            review.id,
            "redline.decided",
            {"clause": finding.clause_ordinal, "decision": body.decision, "by": user.name},
        )
    session.commit()
    return finding_out(finding, playbook_rules(request.app.state.settings.playbook_rules_path))
