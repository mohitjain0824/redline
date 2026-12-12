"""A review's event log. `seq` is gap-free per review, so a reader asks for "everything after N"."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.contracts import SessionDep
from app.db.models import Event, Review
from app.jobs import events

router = APIRouter(prefix="/reviews", tags=["reviews"])

NOT_FOUND = {404: {"description": "Not found"}}


class ReviewEvent(BaseModel):
    seq: int
    type: str
    at: datetime
    data: dict[str, Any]


def event_out(event: Event) -> ReviewEvent:
    at = event.created_at
    return ReviewEvent(
        seq=event.seq,
        type=event.type,
        at=at if at.tzinfo else at.replace(tzinfo=UTC),
        data=event.payload,
    )


def require_review(session: Session, review_id: uuid.UUID) -> Review:
    review = session.get(Review, review_id)
    if review is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review not found")
    return review


@router.get("/{review_id}/events/log", operation_id="listReviewEvents", responses=NOT_FOUND)
def list_review_events(review_id: uuid.UUID, session: SessionDep, after: int = 0) -> list[ReviewEvent]:
    """Events after `after`, oldest first, at most 500 per call."""
    require_review(session, review_id)
    return [event_out(e) for e in events.read_after(session, review_id, after)]
