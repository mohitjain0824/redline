"""What each job kind does. A handler returns when the job is done and raises to have it retried."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Job, JobKind
from app.ingest.docintel import DocIntelClient
from app.ingest.pipeline import IngestError
from app.processing import (
    Extractor,
    describe_error,
    lazy_extractor,
    make_docintel,
    mark_failed,
    prepare_contract,
)
from app.settings import Settings


@dataclass
class Services:
    """What the handlers need, built once per worker."""

    session_factory: sessionmaker[Session]
    settings: Settings
    docintel: DocIntelClient
    extractor: Extractor | None


def build_services(session_factory: sessionmaker[Session], settings: Settings) -> Services:
    return Services(
        session_factory=session_factory,
        settings=settings,
        docintel=make_docintel(settings),
        extractor=lazy_extractor(settings),
    )


def _prepare(services: Services, job: Job) -> None:
    try:
        prepare_contract(services.session_factory, job.contract_id, services.docintel, services.extractor)
    except IngestError as err:  # the file itself is the problem: retrying cannot help
        mark_failed(services.session_factory, job.contract_id, describe_error(err))


def _prepare_failed(services: Services, contract_id: uuid.UUID, _review_id: uuid.UUID | None, error: str):
    mark_failed(services.session_factory, contract_id, error)


Handler = Callable[[Services, Job], None]
# Called once a job has used all its attempts.
FailureHandler = Callable[[Services, uuid.UUID, uuid.UUID | None, str], None]

HANDLERS: dict[JobKind, tuple[Handler, FailureHandler]] = {
    JobKind.prepare_contract: (_prepare, _prepare_failed),
}
