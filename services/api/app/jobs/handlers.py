"""What each job kind does. A handler returns when the job is done and raises to have it retried."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy.orm import Session, sessionmaker

from app.agents.summary import SummaryAgent
from app.db.models import FINISHED_REVIEW_STATUSES, Job, JobKind, Review, ReviewStatus
from app.graph.checkpoint import make_serde
from app.graph.usage import EventLedger
from app.graph.workflow import ReviewWorkflow, Summarise
from app.guardrails.prompt_shields import PromptShields, make_shields
from app.ingest.docintel import DocIntelClient
from app.ingest.pipeline import IngestError
from app.jobs import events
from app.llm.client import LLMClient, UsageLedger
from app.observability.tracing import context_from, current_traceparent, span
from app.processing import (
    Extractor,
    describe_error,
    lazy_extractor,
    make_docintel,
    mark_failed,
    prepare_contract,
)
from app.rag.chunks import RuleChunk, chunks_by_id
from app.rag.retriever import Retriever
from app.rag.search import SearchClient
from app.settings import Settings


def playbook_rules(settings: Settings) -> dict[str, RuleChunk]:
    """Rule titles for the memo; empty where the playbook file is not there."""
    path = settings.playbook_rules_path
    try:
        return chunks_by_id(Path(path)) if path else chunks_by_id()
    except FileNotFoundError:
        return {}


@dataclass
class Services:
    """What the handlers need, built once per worker. The factories are per job: each review's model
    calls go through its own client, so they are counted against that review."""

    session_factory: sessionmaker[Session]
    settings: Settings
    docintel: DocIntelClient
    extractor: Extractor | None
    llm_factory: Callable[[UsageLedger], LLMClient] | None = None
    retriever_factory: Callable[[LLMClient], Any] | None = None
    # Extraction and summary through the review's own client (None: `extractor`, and no memo).
    review_extractor: Callable[[LLMClient], Extractor] | None = None
    summarise_factory: Callable[[LLMClient], Summarise] | None = None
    # Screens document text for injected instructions (None: hidden-text flags only).
    shields: PromptShields | None = None
    # A LangGraph checkpoint saver. In memory unless the worker gives it Postgres.
    checkpointer: Any = field(default_factory=lambda: InMemorySaver(serde=make_serde()))


def build_services(session_factory: sessionmaker[Session], settings: Settings, **overrides: Any) -> Services:
    http = httpx.Client(timeout=settings.llm_timeout_seconds)
    search = SearchClient(settings)
    overrides.setdefault("shields", make_shields(settings))
    return Services(
        session_factory=session_factory,
        settings=settings,
        docintel=make_docintel(settings),
        extractor=lazy_extractor(settings),
        llm_factory=lambda ledger: LLMClient(settings, http_client=http, ledger=ledger),
        retriever_factory=lambda llm: Retriever(
            llm, search, settings.retrieval_mode, settings.retrieval_top_k
        ),
        review_extractor=lambda llm: lazy_extractor(settings, llm_factory=lambda: llm),
        summarise_factory=lambda llm: SummaryAgent(llm, playbook_rules(settings)).summarise,
        **overrides,
    )


def _prepare(services: Services, job: Job) -> None:
    with span("contract.prepare", attributes={"redline.contract_id": str(job.contract_id)}):
        try:
            prepare_contract(
                services.session_factory,
                job.contract_id,
                services.docintel,
                services.extractor,
                services.shields,
            )
        except IngestError as err:  # the file itself is the problem: retrying cannot help
            mark_failed(services.session_factory, job.contract_id, describe_error(err))


def _prepare_failed(services: Services, contract_id: uuid.UUID, _review_id: uuid.UUID | None, error: str):
    mark_failed(services.session_factory, contract_id, error)


def workflow_for(services: Services, review_id: uuid.UUID) -> ReviewWorkflow:
    assert services.llm_factory and services.retriever_factory, "no model services configured"
    llm = services.llm_factory(EventLedger(services.session_factory, review_id))
    return ReviewWorkflow(
        review_id=review_id,
        session_factory=services.session_factory,
        settings=services.settings,
        docintel=services.docintel,
        llm=llm,
        retriever=services.retriever_factory(llm),
        checkpointer=services.checkpointer,
        extractor=services.review_extractor(llm) if services.review_extractor else services.extractor,
        summarise=services.summarise_factory(llm) if services.summarise_factory else None,
        shields=services.shields,
    )


def _review(services: Services, job: Job) -> None:
    """Start, carry on or resume the review's graph (kinds `review` and `resume`)."""
    assert job.review_id is not None
    with services.session_factory() as session:
        review = session.get(Review, job.review_id)
        traceparent = review.trace_context if review else None
    attributes = {"redline.review_id": str(job.review_id), "redline.job_kind": job.kind.value}
    with span("review.run", parent=context_from(traceparent), attributes=attributes):
        if traceparent is None:  # started outside the API: later runs join this one
            _remember_trace(services, job.review_id)
        try:
            workflow_for(services, job.review_id).run()
        except IngestError as err:
            _review_failed(services, job.contract_id, job.review_id, describe_error(err))


def _remember_trace(services: Services, review_id: uuid.UUID) -> None:
    with services.session_factory() as session:
        review = session.get(Review, review_id)
        if review is not None and (traceparent := current_traceparent()):
            review.trace_context = traceparent
            session.commit()


def _review_failed(services: Services, contract_id: uuid.UUID, review_id: uuid.UUID | None, error: str):
    mark_failed(services.session_factory, contract_id, error)
    with services.session_factory() as session:
        review = session.get(Review, review_id)
        if review is None or review.status in FINISHED_REVIEW_STATUSES:
            return
        review.status = ReviewStatus.failed
        review.error = error
        review.finished_at = datetime.now(UTC)
        events.append(session, review.id, "review.failed", {"error": error}, key="failed")
        session.commit()


Handler = Callable[[Services, Job], None]
# Called once a job has used all its attempts.
FailureHandler = Callable[[Services, uuid.UUID, uuid.UUID | None, str], None]

HANDLERS: dict[JobKind, tuple[Handler, FailureHandler]] = {
    JobKind.prepare_contract: (_prepare, _prepare_failed),
    JobKind.review: (_review, _review_failed),
    JobKind.resume: (_review, _review_failed),
}
