"""Every model call of a review becomes an `llm.call` event, and the review's totals come from those.

Counting from the events (not from memory) means a restarted review loses none of its spend.
"""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Event
from app.jobs import events
from app.llm.client import CallStats, UsageLedger

_AGENTS = {
    "classify": "extraction",
    "keyfields": "extraction",
    "compliance": "compliance",
    "redline": "redline",
    "verifier": "verifier",
    "summary": "summary",
}


def agent_of(stats: CallStats) -> str:
    if stats.prompt_version is None:
        return "retrieval" if stats.role == "embed" else "llm"
    return _AGENTS.get(stats.prompt_version.rsplit("_", 1)[0], "llm")


class EventLedger(UsageLedger):
    """A usage ledger that also appends each call to the review's event log."""

    def __init__(self, session_factory: sessionmaker[Session], review_id: uuid.UUID) -> None:
        super().__init__()
        self._session_factory = session_factory
        self._review_id = review_id

    def add(self, stats: CallStats) -> None:
        super().add(stats)
        events.emit(
            self._session_factory,
            self._review_id,
            "llm.call",
            {**stats.model_dump(), "agent": agent_of(stats), "step": stats.prompt_version or stats.role},
        )


def review_usage(session: Session, review_id: uuid.UUID) -> dict[str, Any]:
    """UsageLedger.summary() over the review's llm.call events."""
    payloads = session.scalars(
        select(Event.payload)
        .where(Event.review_id == review_id, Event.type == "llm.call")
        .order_by(Event.seq)
    )
    fields = CallStats.model_fields
    ledger = UsageLedger(
        calls=[CallStats(**{k: v for k, v in payload.items() if k in fields}) for payload in payloads]
    )
    return ledger.summary()
