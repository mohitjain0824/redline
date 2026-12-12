"""The queue's and event log's concurrency guarantees, which need a real Postgres."""

import threading
import uuid

import pytest
from fakes import make_contract
from sqlalchemy import select

from app.db.models import Base, JobKind, Review, ReviewStatus
from app.db.session import make_engine, make_session_factory
from app.jobs import events, queue


@pytest.fixture
def pg_sessions(pg_url: str):
    engine = make_engine(pg_url)
    Base.metadata.create_all(engine)
    yield make_session_factory(engine)
    engine.dispose()


def test_claim_skips_a_row_locked_by_another_claim(pg_sessions) -> None:
    with pg_sessions() as session:
        first = queue.enqueue(session, JobKind.review, make_contract(session).id)
        second = queue.enqueue(session, JobKind.review, make_contract(session).id)

    with pg_sessions() as holder:
        holder.execute(select(queue.Job).where(queue.Job.id == first.id).with_for_update())
        with pg_sessions() as session:
            assert queue.claim(session, "w2").id == second.id  # skipped, not blocked
        holder.rollback()


def test_advisory_lock_is_exclusive_per_contract(pg_sessions) -> None:
    engine = pg_sessions.kw["bind"]
    contract = uuid.uuid4()
    with queue.contract_lock(engine, contract) as first:
        with queue.contract_lock(engine, contract) as second:
            assert (first, second) == (True, False)
        with queue.contract_lock(engine, uuid.uuid4()) as other:
            assert other is True
    with queue.contract_lock(engine, contract) as again:
        assert again is True


def test_concurrent_writers_leave_no_gaps_and_commit_in_seq_order(pg_sessions) -> None:
    with pg_sessions() as session:
        review = Review(contract_id=make_contract(session).id, status=ReviewStatus.queued)
        session.add(review)
        session.commit()

    def writer(name: str) -> None:
        for n in range(25):
            events.emit(pg_sessions, review.id, "llm.call", {"writer": name, "n": n})

    seen: list[int] = []
    threads = [threading.Thread(target=writer, args=(f"t{i}",)) for i in range(4)]
    for thread in threads:
        thread.start()
    # A reader that tails by "seq > last seen" must end up with every event.
    while any(thread.is_alive() for thread in threads) or len(seen) < 100:
        with pg_sessions() as session:
            seen += [e.seq for e in events.read_after(session, review.id, after=seen[-1] if seen else 0)]
    for thread in threads:
        thread.join()

    assert seen == list(range(1, 101))
