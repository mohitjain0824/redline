"""Queue state transitions and the event log, on SQLite."""

import uuid
from datetime import timedelta

from fakes import make_contract

from app.db.models import Job, JobKind, JobState, Review, ReviewStatus, utcnow
from app.jobs import events, queue


def _job(session, **kwargs) -> Job:
    contract = make_contract(session)
    return queue.enqueue(session, JobKind.prepare_contract, contract.id, **kwargs)


def test_claim_takes_the_oldest_due_job_and_counts_the_attempt(session_factory) -> None:
    with session_factory() as session:
        first = _job(session)
        _job(session)
        _job(session, delay_seconds=60)

        claimed = queue.claim(session, "w1")
        assert claimed.id == first.id
        assert (claimed.state, claimed.attempts, claimed.locked_by) == (JobState.running, 1, "w1")

        assert queue.claim(session, "w1") is not None
        assert queue.claim(session, "w1") is None  # the delayed job is not due yet


def test_expired_lease_is_claimed_again(session_factory) -> None:
    with session_factory() as session:
        job = _job(session)
        queue.claim(session, "dead-worker", lease_seconds=30)

        assert queue.claim(session, "w2") is None
        again = queue.claim(session, "w2", now=utcnow() + timedelta(seconds=31))
        assert again.id == job.id
        assert (again.attempts, again.locked_by) == (2, "w2")
        # The dead worker lost the lease, so its late writes do nothing.
        assert queue.complete(session, job.id, "dead-worker") is False
        assert queue.heartbeat(session, job.id, "w2") is True


def test_one_contract_runs_one_job_at_a_time(session_factory) -> None:
    with session_factory() as session:
        contract = make_contract(session)
        first = queue.enqueue(session, JobKind.review, contract.id)
        second = queue.enqueue(session, JobKind.resume, contract.id)

        assert queue.claim(session, "w1").id == first.id
        assert queue.claim(session, "w2") is None
        queue.complete(session, first.id, "w1")
        assert queue.claim(session, "w2").id == second.id


def test_retry_fail_and_defer(session_factory) -> None:
    with session_factory() as session:
        job = _job(session)
        queue.claim(session, "w1")
        queue.defer(session, job.id, "w1", delay_seconds=0)
        session.refresh(job)
        assert (job.state, job.attempts) == (JobState.queued, 0)

        queue.claim(session, "w1")
        queue.retry(session, job.id, "w1", "boom", delay_seconds=0)
        session.refresh(job)
        assert (job.state, job.attempts, job.last_error) == (JobState.queued, 1, "boom")

        queue.claim(session, "w1")
        queue.fail(session, job.id, "w1", "boom again")
        session.refresh(job)
        assert job.state == JobState.failed
        assert queue.claim(session, "w1") is None


def test_release_owned_refunds_only_a_clean_shutdown(session_factory) -> None:
    with session_factory() as session:
        job = _job(session)
        queue.claim(session, "w1")
        assert queue.release_owned(session, "w1", refund=True) == 1
        session.refresh(job)
        assert (job.state, job.attempts, job.locked_by) == (JobState.queued, 0, None)

        queue.claim(session, "w1")
        assert queue.release_owned(session, "w1", refund=False) == 1
        session.refresh(job)
        assert job.attempts == 1


def _review(session) -> Review:
    contract = make_contract(session)
    review = Review(contract_id=contract.id, status=ReviewStatus.queued)
    session.add(review)
    session.commit()
    return review


def test_events_are_numbered_per_review_and_keys_are_idempotent(session_factory) -> None:
    with session_factory() as session:
        one, two = _review(session).id, _review(session).id

    assert events.emit(session_factory, one, "review.queued", key="queued") == 1
    assert events.emit(session_factory, one, "llm.call", {"n": 1}) == 2
    assert events.emit(session_factory, one, "review.queued", key="queued") is None
    assert events.emit(session_factory, two, "review.queued", key="queued") == 1

    with session_factory() as session:
        assert [e.type for e in events.read_after(session, one)] == ["review.queued", "llm.call"]
        assert [e.seq for e in events.read_after(session, one, after=1)] == [2]
        assert events.read_after(session, uuid.uuid4()) == []
