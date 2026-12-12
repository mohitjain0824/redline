"""The append-only event log of a review. `seq` is what the SSE stream sends as the event id.

Writers take a per-review advisory lock before reading max(seq), and hold it until they commit, so
events become visible in seq order. A reader that resumes after seq N can never miss one.
"""

import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Event
from app.jobs.queue import advisory_key

# Events that end a review's stream.
TERMINAL_EVENTS = frozenset({"review.done", "review.failed", "review.cancelled"})

# SQLite has no advisory locks; its tests run in one process.
_sqlite_lock = threading.RLock()


def append(
    session: Session,
    review_id: uuid.UUID,
    type: str,  # noqa: A002 (the column is called type)
    payload: dict[str, Any] | None = None,
    *,
    key: str | None = None,
) -> int | None:
    """Add an event inside the caller's transaction; None when `key` is already there.

    Call it last: the lock is held until the caller commits.
    """
    session.flush()  # take row locks before the advisory lock, always in that order
    if session.get_bind().dialect.name == "postgresql":
        session.execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": advisory_key("events", review_id)}
        )
    if key is not None:
        exists = session.scalar(select(Event.seq).where(Event.review_id == review_id, Event.key == key))
        if exists is not None:
            return None
    seq = (session.scalar(select(func.max(Event.seq)).where(Event.review_id == review_id)) or 0) + 1
    session.add(Event(review_id=review_id, seq=seq, type=type, key=key, payload=payload or {}))
    session.flush()
    return seq


@contextmanager
def _serialised(session: Session) -> Iterator[None]:
    if session.get_bind().dialect.name == "postgresql":
        yield
    else:
        with _sqlite_lock:
            yield


def emit(
    session_factory: sessionmaker[Session],
    review_id: uuid.UUID,
    type: str,  # noqa: A002
    payload: dict[str, Any] | None = None,
    *,
    key: str | None = None,
) -> int | None:
    """Append one event in its own transaction."""
    with session_factory() as session, _serialised(session):
        seq = append(session, review_id, type, payload, key=key)
        session.commit()
    return seq


def read_after(session: Session, review_id: uuid.UUID, after: int = 0, limit: int = 500) -> list[Event]:
    return list(
        session.scalars(
            select(Event)
            .where(Event.review_id == review_id, Event.seq > after)
            .order_by(Event.seq)
            .limit(limit)
        )
    )
