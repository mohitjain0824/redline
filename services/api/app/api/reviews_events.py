"""A review's event log, as JSON and as a Server-Sent Events stream.

`seq` is gap-free per review and is the SSE event id, so a client that reconnects with the last id it
saw (the Last-Event-ID header, or ?last_event_id= for a manual reconnect) gets exactly what it missed.
"""

import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session, sessionmaker

from app.api.contracts import SessionDep
from app.db.models import FINISHED_REVIEW_STATUSES, Event, Review
from app.jobs import events

router = APIRouter(prefix="/reviews", tags=["reviews"])

NOT_FOUND = {404: {"description": "Not found"}}
POLL_SECONDS = 0.5
HEARTBEAT_SECONDS = 15.0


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


def sse(event: ReviewEvent) -> str:
    return f"id: {event.seq}\ndata: {event.model_dump_json()}\n\n"


def _read(sessions: sessionmaker[Session], review_id: uuid.UUID, after: int) -> list[ReviewEvent]:
    with sessions() as session:
        return [event_out(e) for e in events.read_after(session, review_id, after)]


async def _stream(
    request: Request, sessions: sessionmaker[Session], review_id: uuid.UUID, after: int
) -> AsyncIterator[str]:
    yield "retry: 2000\n\n"
    quiet_since = time.monotonic()
    while not await request.is_disconnected():
        batch = await run_in_threadpool(_read, sessions, review_id, after)
        for event in batch:
            after = event.seq
            yield sse(event)
            if event.type in events.TERMINAL_EVENTS:
                return
        if batch:
            quiet_since = time.monotonic()
            continue
        if time.monotonic() - quiet_since >= HEARTBEAT_SECONDS:
            quiet_since = time.monotonic()
            yield ": keep-alive\n\n"
        await asyncio.sleep(POLL_SECONDS)


@router.get(
    "/{review_id}/events",
    operation_id="streamReviewEvents",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}, 204: {"description": "Nothing left"}} | NOT_FOUND,
)
def stream_review_events(
    review_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    last_event_id: int = 0,
    header: Annotated[int | None, Header(alias="Last-Event-ID", include_in_schema=False)] = None,
) -> Response:
    """Events as they happen; the stream ends after the review's final event."""
    review = require_review(session, review_id)
    after = max(last_event_id, header or 0)
    if review.status in FINISHED_REVIEW_STATUSES and not events.read_after(session, review_id, after, 1):
        return Response(status_code=status.HTTP_204_NO_CONTENT)  # tells EventSource to stop retrying
    session.close()  # the stream opens its own for each poll; an open one would pin a connection
    return StreamingResponse(
        _stream(request, request.app.state.session_factory, review_id, after),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
