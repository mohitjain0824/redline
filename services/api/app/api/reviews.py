"""Review read endpoint: totals, findings with the cited rule's text, and redlines with a word diff.

M06 adds the review list per contract and the Analyst decisions; M05 starts reviews from the worker.
"""

import uuid
from datetime import datetime
from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.api.contracts import SessionDep
from app.db.models import Finding, Redline, RedlineDecision, Review, ReviewStatus
from app.rag.chunks import RuleChunk, chunks_by_id

router = APIRouter(prefix="/reviews", tags=["reviews"])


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


class StepUsage(BaseModel):
    calls: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float | None
    models: list[str]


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
    findings: list[FindingOut]


@lru_cache(maxsize=1)
def playbook_rules() -> dict[str, RuleChunk]:
    """Rule text for the citation popover; empty where the playbook file is not shipped (API image)."""
    try:
        return chunks_by_id()
    except FileNotFoundError:
        return {}


def _rule(rule_id: str | None) -> RuleOut | None:
    chunk = playbook_rules().get(rule_id or "")
    return RuleOut.model_validate(chunk, from_attributes=True) if chunk else None


def _redline(r: Redline | None) -> RedlineOut | None:
    return RedlineOut.model_validate(r, from_attributes=True) if r else None


def _finding(f: Finding) -> FindingOut:
    return FindingOut(
        **{k: getattr(f, k) for k in FindingOut.model_fields if k not in ("rule", "redline")},
        rule=_rule(f.rule_id),
        redline=_redline(f.redline),
    )


@router.get("/{review_id}", operation_id="getReview", responses={404: {"description": "Not found"}})
def get_review(review_id: uuid.UUID, session: SessionDep) -> ReviewDetail:
    review = session.get(Review, review_id)
    if review is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review not found")
    return ReviewDetail(
        **{k: getattr(review, k) for k in ReviewDetail.model_fields if k not in ("usage", "findings")},
        usage=review.usage or {},
        findings=[_finding(f) for f in review.findings],
    )
