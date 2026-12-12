"""The worker process: claims jobs, runs them on a thread pool and keeps their leases alive.

Run with `python -m app.jobs.worker`. On SIGTERM it puts its jobs back in the queue and exits; after a
crash it does the same at start-up, so a restarted worker carries on at once. A second worker takes
over a dead one's jobs when their leases expire.
"""

import logging
import os
import random
import signal
import socket
import tempfile
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.db.models import Job
from app.db.session import make_engine, make_session_factory
from app.graph.checkpoint import postgres_checkpointer
from app.jobs import queue
from app.jobs.handlers import HANDLERS, Services, build_services
from app.observability.logging import configure_logging
from app.observability.tracing import configure_tracing, shutdown_tracing
from app.processing import describe_error
from app.settings import Settings

log = logging.getLogger("app.jobs.worker")

HEARTBEAT_SECONDS = 10
POLL_SECONDS = 0.5
BUSY_DELAY_SECONDS = 2
# Touched on every poll; the Compose healthcheck looks at its age.
ALIVE_FILE = Path(tempfile.gettempdir()) / "redline-worker.alive"


class Worker:
    def __init__(
        self,
        services: Services,
        *,
        worker_id: str,
        concurrency: int = 4,
        handlers=HANDLERS,  # type: ignore[no-untyped-def]
        retry_delay_seconds: float = 5,
    ) -> None:
        self.services = services
        self.worker_id = worker_id
        self.concurrency = concurrency
        self.handlers = handlers
        self.retry_delay_seconds = retry_delay_seconds
        self.engine = services.session_factory.kw["bind"]
        self._running: set[uuid.UUID] = set()
        self._lock = threading.Lock()

    # --- one job ------------------------------------------------------------------------------

    def claim(self) -> Job | None:
        with self.services.session_factory() as session:
            return queue.claim(session, self.worker_id)

    def run(self, job: Job) -> None:
        with self._lock:
            self._running.add(job.id)
        try:
            with queue.contract_lock(self.engine, job.contract_id) as locked:
                if locked:
                    self._execute(job)
                else:
                    self._update(queue.defer, job.id, delay_seconds=BUSY_DELAY_SECONDS)
        finally:
            with self._lock:
                self._running.discard(job.id)

    def _execute(self, job: Job) -> None:
        handle, give_up = self.handlers[job.kind]
        if job.attempts > job.max_attempts:  # every earlier attempt died with the process
            error = job.last_error or "the worker died on every attempt"
            give_up(self.services, job.contract_id, job.review_id, error)
            self._update(queue.fail, job.id, error)
            return
        log.info("job %s (%s) attempt %d", job.id, job.kind, job.attempts)
        try:
            handle(self.services, job)
        except Exception as err:  # noqa: BLE001 (every failure is retried or recorded)
            error = describe_error(err)
            log.warning("job %s (%s) failed: %s", job.id, job.kind, error, exc_info=True)
            if job.attempts >= job.max_attempts:
                give_up(self.services, job.contract_id, job.review_id, error)
                self._update(queue.fail, job.id, error)
            else:
                # Jitter, so jobs that failed together do not all come back together.
                delay = self.retry_delay_seconds * 2 ** (job.attempts - 1) * (1 + random.random() / 2)
                self._update(queue.retry, job.id, error, delay_seconds=delay)
            return
        self._update(queue.complete, job.id)

    def _update(self, change, job_id: uuid.UUID, *args, **kwargs) -> None:  # type: ignore[no-untyped-def]
        with self.services.session_factory() as session:
            change(session, job_id, self.worker_id, *args, **kwargs)

    def run_until_idle(self, limit: int = 100) -> int:
        """Run due jobs one after another until there are none (tests and scripts)."""
        done = 0
        while done < limit and (job := self.claim()) is not None:
            self.run(job)
            done += 1
        return done

    # --- the loop -----------------------------------------------------------------------------

    def release(self, *, refund: bool) -> int:
        with self.services.session_factory() as session:
            return queue.release_owned(session, self.worker_id, refund=refund)

    def heartbeat(self) -> None:
        with self._lock:
            running = list(self._running)
        for job_id in running:
            self._update(queue.heartbeat, job_id)

    def _beat(self, stop: threading.Event) -> None:
        while not stop.wait(HEARTBEAT_SECONDS):
            try:
                self.heartbeat()
            except Exception:  # noqa: BLE001 (a database blip must not end the heartbeat)
                log.warning("heartbeat failed", exc_info=True)

    def run_forever(self, stop: threading.Event) -> None:
        slots = threading.Semaphore(self.concurrency)
        pool = ThreadPoolExecutor(max_workers=self.concurrency, thread_name_prefix="job")
        threading.Thread(target=self._beat, args=(stop,), daemon=True).start()

        def run_and_free(job: Job) -> None:
            try:
                self.run(job)
            except Exception:  # noqa: BLE001 (the lease expires and the job is claimed again)
                log.exception("job %s aborted", job.id)
            finally:
                slots.release()

        while not stop.is_set():
            ALIVE_FILE.touch()
            job = None
            if slots.acquire(blocking=False):
                try:
                    job = self.claim()
                except Exception:  # noqa: BLE001
                    log.warning("could not claim a job", exc_info=True)
                if job is None:
                    slots.release()
                else:
                    pool.submit(run_and_free, job)
            if job is None:
                stop.wait(POLL_SECONDS)


def serve(worker: Worker, stop: threading.Event) -> None:
    if held := worker.release(refund=False):
        log.warning("requeued %d job(s) left over from a previous run", held)
    log.info("worker %s ready, concurrency %d", worker.worker_id, worker.concurrency)
    worker.run_forever(stop)

    released = worker.release(refund=True)
    log.info("stopping: %d job(s) put back in the queue", released)


def main() -> None:
    configure_logging()
    settings = Settings()
    configure_tracing("redline-worker", settings)
    concurrency = settings.worker_concurrency
    # Each job holds a lock connection and opens short sessions from the clause threads.
    threads = concurrency * settings.review_max_concurrency
    engine = make_engine(settings.database_url, pool_size=concurrency + threads)

    stop = threading.Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())

    with postgres_checkpointer(settings.database_url, max_size=concurrency + threads) as saver:
        services = build_services(make_session_factory(engine), settings, checkpointer=saver)
        serve(Worker(services, worker_id=socket.gethostname(), concurrency=concurrency), stop)
        shutdown_tracing()
        logging.shutdown()
        os._exit(0)  # job threads may sit in a model call; their checkpoints are already saved


if __name__ == "__main__":
    main()
