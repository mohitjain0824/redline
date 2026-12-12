"""The job queue: rows in `jobs`, claimed with SELECT ... FOR UPDATE SKIP LOCKED and held on a lease.

A worker that dies stops renewing its lease, so another claim picks the job up again. Every claim
counts as an attempt; the worker gives up once a job has used all of them. Functions here commit.
"""

import hashlib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta

from sqlalchemy import Engine, and_, or_, select, text, update
from sqlalchemy.orm import Session, aliased

from app.db.models import Job, JobKind, JobState, utcnow

LEASE_SECONDS = 30


def enqueue(
    session: Session,
    kind: JobKind,
    contract_id: uuid.UUID,
    *,
    review_id: uuid.UUID | None = None,
    payload: dict | None = None,
    max_attempts: int = 3,
    delay_seconds: float = 0,
    commit: bool = True,
) -> Job:
    job = Job(
        kind=kind,
        contract_id=contract_id,
        review_id=review_id,
        payload=payload or {},
        max_attempts=max_attempts,
        run_after=utcnow() + timedelta(seconds=delay_seconds),
    )
    session.add(job)
    if commit:
        session.commit()
    else:
        session.flush()
    return job


def claim(
    session: Session, worker_id: str, *, lease_seconds: float = LEASE_SECONDS, now: datetime | None = None
) -> Job | None:
    """Take the oldest job that is due: queued, or running with an expired lease.

    A contract that already has a running job with a live lease is skipped: its jobs run one at a time.
    """
    now = now or utcnow()
    other = aliased(Job)
    busy = (
        select(other.id)
        .where(
            other.contract_id == Job.contract_id,
            other.id != Job.id,
            other.state == JobState.running,
            other.lease_until >= now,
        )
        .exists()
    )
    due = or_(
        and_(Job.state == JobState.queued, Job.run_after <= now),
        and_(Job.state == JobState.running, Job.lease_until < now),
    )
    job = session.scalars(
        select(Job)
        .where(due, ~busy)
        .order_by(Job.run_after, Job.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).first()
    if job is None:
        session.rollback()
        return None
    job.state = JobState.running
    job.attempts += 1
    job.locked_by = worker_id
    job.lease_until = now + timedelta(seconds=lease_seconds)
    session.commit()
    return job


def _owned(job_id: uuid.UUID, worker_id: str):  # type: ignore[no-untyped-def]
    """Only the worker that holds a job may change it (a lost lease means someone else has it)."""
    return update(Job).where(Job.id == job_id, Job.locked_by == worker_id, Job.state == JobState.running)


def _apply(session: Session, statement) -> bool:  # type: ignore[no-untyped-def]
    changed = session.execute(statement.execution_options(synchronize_session=False)).rowcount
    session.commit()
    return changed > 0


def heartbeat(
    session: Session, job_id: uuid.UUID, worker_id: str, *, lease_seconds: float = LEASE_SECONDS
) -> bool:
    lease = utcnow() + timedelta(seconds=lease_seconds)
    return _apply(session, _owned(job_id, worker_id).values(lease_until=lease))


def complete(session: Session, job_id: uuid.UUID, worker_id: str) -> bool:
    return _apply(
        session, _owned(job_id, worker_id).values(state=JobState.done, lease_until=None, last_error=None)
    )


def retry(session: Session, job_id: uuid.UUID, worker_id: str, error: str, *, delay_seconds: float) -> bool:
    return _apply(
        session,
        _owned(job_id, worker_id).values(
            state=JobState.queued,
            run_after=utcnow() + timedelta(seconds=delay_seconds),
            lease_until=None,
            locked_by=None,
            last_error=error,
        ),
    )


def fail(session: Session, job_id: uuid.UUID, worker_id: str, error: str) -> bool:
    return _apply(
        session,
        _owned(job_id, worker_id).values(state=JobState.failed, lease_until=None, last_error=error),
    )


def defer(session: Session, job_id: uuid.UUID, worker_id: str, *, delay_seconds: float) -> bool:
    """Put a job back untouched (its contract is busy); the claim does not count as an attempt."""
    return _apply(
        session,
        _owned(job_id, worker_id).values(
            state=JobState.queued,
            attempts=Job.attempts - 1,
            run_after=utcnow() + timedelta(seconds=delay_seconds),
            lease_until=None,
            locked_by=None,
        ),
    )


def release_owned(session: Session, worker_id: str, *, refund: bool) -> int:
    """Requeue the jobs this worker still holds.

    `refund` is for a clean shutdown: the attempt was not the job's fault. After a crash (called at
    start-up) the attempt stays counted, so a job that kills the process cannot loop for ever.
    """
    values: dict = {
        "state": JobState.queued,
        "run_after": utcnow(),
        "lease_until": None,
        "locked_by": None,
    }
    if refund:
        values["attempts"] = Job.attempts - 1
    changed = session.execute(
        update(Job)
        .where(Job.locked_by == worker_id, Job.state == JobState.running)
        .values(**values)
        .execution_options(synchronize_session=False)
    ).rowcount
    session.commit()
    return changed


def cancel_for_review(session: Session, review_id: uuid.UUID, *, commit: bool = True) -> int:
    """Drop a review's queued jobs. A running one notices the cancelled review and stops itself."""
    changed = session.execute(
        update(Job)
        .where(Job.review_id == review_id, Job.state == JobState.queued)
        .values(state=JobState.cancelled)
        .execution_options(synchronize_session=False)
    ).rowcount
    if commit:
        session.commit()
    return changed


def advisory_key(namespace: str, value: uuid.UUID) -> int:
    """A signed 64-bit key for pg_advisory locks."""
    digest = hashlib.sha256(f"{namespace}:{value}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


@contextmanager
def contract_lock(engine: Engine, contract_id: uuid.UUID) -> Iterator[bool]:
    """Session-level advisory lock on a contract; yields False when another worker holds it.

    Postgres drops it when the connection goes away, so a killed worker never leaves it behind.
    SQLite (tests) has one worker, so it always succeeds.
    """
    if engine.dialect.name != "postgresql":
        yield True
        return
    key = {"key": advisory_key("contract", contract_id)}
    with engine.connect() as conn:
        locked = bool(conn.execute(text("SELECT pg_try_advisory_lock(:key)"), key).scalar())
        conn.commit()
        try:
            yield locked
        finally:
            if locked:
                conn.execute(text("SELECT pg_advisory_unlock(:key)"), key)
                conn.commit()
