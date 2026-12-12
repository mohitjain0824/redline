"""The worker: retries, giving up, and the polling loop."""

import threading
import uuid

from fakes import FakeDocIntel, make_contract

from app.db.models import Job, JobKind, JobState
from app.jobs import queue
from app.jobs.handlers import Services
from app.jobs.worker import Worker
from app.settings import Settings


def _worker(session_factory, settings: Settings, handle, given_up: list) -> Worker:
    def give_up(_services, _contract_id, _review_id, error: str) -> None:
        given_up.append(error)

    services = Services(session_factory, settings, FakeDocIntel(settings), None)
    return Worker(
        services,
        worker_id="w1",
        handlers={JobKind.prepare_contract: (handle, give_up)},
        retry_delay_seconds=0,
    )


def _enqueue(session_factory, **kwargs) -> uuid.UUID:
    with session_factory() as session:
        return queue.enqueue(session, JobKind.prepare_contract, make_contract(session).id, **kwargs).id


def _job(session_factory, job_id: uuid.UUID) -> Job:
    with session_factory() as session:
        return session.get(Job, job_id)


def test_a_job_that_keeps_failing_is_given_up(session_factory, settings: Settings) -> None:
    given_up: list[str] = []

    def broken(*_args) -> None:
        raise RuntimeError("boom")

    job_id = _enqueue(session_factory, max_attempts=2)
    assert _worker(session_factory, settings, broken, given_up).run_until_idle() == 2

    job = _job(session_factory, job_id)
    assert (job.state, job.attempts) == (JobState.failed, 2)
    assert given_up == ["RuntimeError: boom"]


def test_a_job_that_killed_every_worker_is_not_run_again(session_factory, settings: Settings) -> None:
    ran: list[int] = []
    given_up: list[str] = []
    job_id = _enqueue(session_factory, max_attempts=1)
    worker = _worker(session_factory, settings, lambda *_: ran.append(1), given_up)

    worker.claim()  # the process dies here
    worker.release(refund=False)
    worker.run_until_idle()

    assert ran == [] and len(given_up) == 1
    assert _job(session_factory, job_id).state == JobState.failed


def test_the_loop_runs_queued_jobs_and_stops(session_factory, settings: Settings) -> None:
    done = threading.Event()
    stop = threading.Event()
    job_id = _enqueue(session_factory)
    worker = _worker(session_factory, settings, lambda *_: done.set(), [])

    loop = threading.Thread(target=worker.run_forever, args=(stop,))
    loop.start()
    try:
        assert done.wait(10)
        for _ in range(100):
            if _job(session_factory, job_id).state == JobState.done:
                break
            stop.wait(0.05)
    finally:
        stop.set()
        loop.join(10)

    assert _job(session_factory, job_id).state == JobState.done
    worker.heartbeat()  # nothing is running any more
    assert worker.release(refund=True) == 0
