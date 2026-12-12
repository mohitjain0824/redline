"""The review workflow: routing, the approval gate, crash recovery, cancel and checkpoint types."""

import json
import re
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fakes import FakeDocIntel, FakeRetriever, chat_response, make_contract
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import select

from app import audit
from app.agents.compliance import ClauseInput, Finding
from app.agents.redline import RedlineResult
from app.agents.summary import Memo
from app.db.models import (
    Approval,
    ApprovalDecision,
    Base,
    Clause,
    Contract,
    ContractStatus,
    Document,
    Job,
    JobKind,
    JobState,
    Review,
    ReviewStatus,
)
from app.db.session import make_engine, make_session_factory
from app.graph.checkpoint import make_serde, postgres_checkpointer
from app.graph.usage import review_usage
from app.graph.workflow import pending_findings
from app.jobs import events, queue
from app.jobs.handlers import Services, workflow_for
from app.jobs.worker import Worker
from app.llm.client import CallStats, LLMClient
from app.rag.retriever import RetrievedRule
from app.settings import Settings

# (clause type, risk the fake model gives it, rule it cites); "other" is boilerplate: no model call.
CLAUSES = [
    ("other", None, None),
    ("limitation_of_liability", "high", "LOL-01"),
    ("payment_terms", "medium", "PAY-01"),
    ("termination", "low", "TRM-01"),
    ("data_protection", "critical", "DPR-01"),
]


class Model:
    """Answers each agent from the request itself, so the order of the calls does not matter."""

    def __init__(self) -> None:
        self.assessed: list[int] = []
        self.calls = 0
        self.on_assess: Callable[[int], None] | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        schema = body["response_format"]["json_schema"]["name"]
        user = body["messages"][1]["content"]
        self.calls += 1
        if schema == "ComplianceAssessment":
            ordinal = int(re.search(r"Clause number (\d+)", user)[1])
            self.assessed.append(ordinal)
            if self.on_assess:
                self.on_assess(ordinal)
            _type, risk, rule = CLAUSES[ordinal - 1]
            return chat_response(json.dumps({"rule_id": rule, "risk_level": risk, "rationale": "why"}))
        if schema == "RedlineDraft":
            return chat_response(json.dumps({"proposed_text": "Better wording.", "change_summary": "s"}))
        return chat_response(json.dumps({"risk_level": "low", "issues": []}))


def text_of(ordinal: int) -> str:
    return f"Clause number {ordinal} about {CLAUSES[ordinal - 1][0]}."


class Harness:
    def __init__(self, session_factory, settings: Settings, checkpointer: Any = None) -> None:
        self.sessions = session_factory
        self.model = Model()
        self.summaries: list[uuid.UUID] = []
        http = httpx.Client(transport=httpx.MockTransport(self.model))
        settings = settings.model_copy(update={"review_max_concurrency": 1})
        self.services = Services(
            session_factory,
            settings,
            FakeDocIntel(settings),
            None,
            llm_factory=lambda ledger: LLMClient(settings, http_client=http, ledger=ledger),
            retriever_factory=lambda _llm: FakeRetriever(),
            summarise_factory=lambda _llm: self._summarise,
            checkpointer=checkpointer or InMemorySaver(serde=make_serde()),
        )
        with session_factory() as session:
            contract = make_contract(session, status=ContractStatus.ready)
            contract.document = Document(
                page_count=1,
                content="",
                normalised={
                    "source": "c.pdf",
                    "sha256": "0" * 64,
                    "format": "pdf",
                    "page_count": 1,
                    "parser": "test",
                    "content": "",
                    "paragraphs": [],
                },
                parser="test",
            )
            contract.clauses = [
                Clause(ordinal=n, text=text_of(n), heading=f"{n}.", clause_type=CLAUSES[n - 1][0])
                for n in range(1, len(CLAUSES) + 1)
            ]
            review = Review(contract_id=contract.id, status=ReviewStatus.queued)
            session.add(review)
            session.commit()
            self.contract_id, self.review_id = contract.id, review.id

    def _summarise(self, _session, review: Review) -> Memo:
        self.summaries.append(review.id)
        return Memo(
            headline="memo",
            ready_to_sign=False,
            highest_risk="high",
            summary="s",
            recommendation="r",
            key_risks=[],
            open_items=[],
            model="main-deployment",
            prompt_version="summary_v1",
        )

    def run(self) -> None:
        """A fresh workflow each time, as a new job (or a restarted worker) would build."""
        workflow_for(self.services, self.review_id).run()

    def review(self) -> Review:
        with self.sessions() as session:
            review = session.get(Review, self.review_id)
            _ = [(f.redline, f.risk_level) for f in review.findings]
            return review

    def events(self) -> list[str]:
        with self.sessions() as session:
            return [e.type for e in events.read_after(session, self.review_id)]

    def decide(self, ordinal: int, decision: ApprovalDecision = ApprovalDecision.approve) -> None:
        with self.sessions() as session:
            finding = next(
                f for f in pending_findings(session, self.review_id) if f.clause_ordinal == ordinal
            )
            session.add(
                Approval(
                    review_id=self.review_id,
                    finding_id=finding.id,
                    decision=decision,
                    decided_by="m",
                    role="manager",
                )
            )
            session.commit()

    def pending(self) -> list[int]:
        with self.sessions() as session:
            return [f.clause_ordinal for f in pending_findings(session, self.review_id)]


@pytest.fixture
def harness(session_factory, settings: Settings) -> Harness:
    return Harness(session_factory, settings)


def test_risk_decides_the_path_and_high_risk_pauses(harness: Harness) -> None:
    harness.run()

    review = harness.review()
    assert review.status == ReviewStatus.awaiting_approval
    assert [(f.clause_ordinal, f.risk_level) for f in review.findings] == [
        (1, "low"),
        (2, "high"),
        (3, "medium"),
        (4, "low"),
        (5, "critical"),
    ]
    # Low and boilerplate clauses get no redline; medium and above do.
    assert [f.clause_ordinal for f in review.findings if f.redline] == [2, 3, 5]
    assert harness.pending() == [2, 5]
    assert (review.clause_count, review.finding_count) == (5, 3)
    assert review.memo is None and harness.summaries == []

    seen = harness.events()
    assert seen[:1] == ["review.started"] and seen[-1] == "review.paused"
    assert seen.count("clause.assessed") == 5 and seen.count("redline.verified") == 3
    assert seen.count("llm.call") == harness.model.calls == 10  # 4 assessments, 3 drafts, 3 checks
    with harness.sessions() as session:
        usage = review_usage(session, harness.review_id)
    assert review.prompt_tokens == usage["prompt_tokens"] == 500
    assert review.usage["compliance_v3"]["calls"] == 4


def test_decisions_in_any_order_resume_and_finish_the_review(harness: Harness) -> None:
    harness.run()

    harness.decide(5, ApprovalDecision.reject)
    harness.run()
    assert harness.review().status == ReviewStatus.awaiting_approval and harness.summaries == []

    harness.decide(2)
    harness.run()
    review = harness.review()
    assert review.status == ReviewStatus.done and review.finished_at
    assert review.memo["headline"] == "memo" and harness.summaries == [harness.review_id]
    with harness.sessions() as session:
        [entry] = audit.for_review(session, harness.review_id)
        assert (entry.action, entry.actor, entry.prompt_version) == (
            "summary.generated",
            "worker",
            "summary_v1",
        )
    finish = ["review.resumed", "step.started", "summary.done", "step.finished", "review.done"]
    assert harness.events()[-5:] == finish
    assert harness.model.calls == 10  # resuming assesses nothing again

    harness.run()  # a stale resume job changes nothing
    assert harness.events().count("review.done") == 1


@pytest.mark.parametrize("saved_before_the_crash", [False, True])
def test_a_review_that_crashes_half_way_resumes_without_repeating_saved_work(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, saved_before_the_crash: bool
) -> None:
    from app.graph.workflow import ReviewWorkflow

    real = ReviewWorkflow.persist
    crashed: list[int] = []

    def persist(self: ReviewWorkflow, finding: Finding):  # type: ignore[no-untyped-def]
        if finding.clause_ordinal == 3 and not crashed:
            crashed.append(3)
            if saved_before_the_crash:
                real(self, finding)
            raise RuntimeError("worker killed")
        return real(self, finding)

    monkeypatch.setattr(ReviewWorkflow, "persist", persist)
    with pytest.raises(RuntimeError, match="worker killed"):
        harness.run()
    assert harness.review().status == ReviewStatus.running

    harness.run()

    review = harness.review()
    assert review.status == ReviewStatus.awaiting_approval
    assert [f.clause_ordinal for f in review.findings] == [1, 2, 3, 4, 5]
    assert harness.model.assessed.count(2) == 1
    assert harness.model.assessed.count(3) == 1  # the clause's subgraph resumed from its checkpoint
    assert harness.events().count("clause.assessed") == 5


def test_a_cancelled_review_stops(harness: Harness) -> None:
    def cancel(_ordinal: int) -> None:
        with harness.sessions() as session:
            session.get(Review, harness.review_id).status = ReviewStatus.cancelled
            session.commit()

    harness.model.on_assess = cancel
    harness.run()

    assert harness.review().status == ReviewStatus.cancelled
    assert len(harness.model.assessed) == 1
    assert [f.clause_ordinal for f in harness.review().findings] == [1]  # saved before the cancel
    assert "review.done" not in harness.events()
    harness.run()  # and stays stopped
    assert len(harness.model.assessed) == 1


def test_the_worker_runs_the_review_job_and_records_a_final_failure(harness: Harness) -> None:
    with harness.sessions() as session:
        queue.enqueue(session, JobKind.review, harness.contract_id, review_id=harness.review_id)
    worker = Worker(harness.services, worker_id="w1", retry_delay_seconds=0)
    assert worker.run_until_idle() == 1
    assert harness.review().status == ReviewStatus.awaiting_approval

    def broken(_llm):  # type: ignore[no-untyped-def]
        raise RuntimeError("search is down")

    harness.services.retriever_factory = broken
    with harness.sessions() as session:
        queue.enqueue(
            session, JobKind.resume, harness.contract_id, review_id=harness.review_id, max_attempts=2
        )
    assert worker.run_until_idle() == 2

    review = harness.review()
    assert review.status == ReviewStatus.failed and review.error == "RuntimeError: search is down"
    assert harness.events()[-1] == "review.failed"
    with harness.sessions() as session:
        assert [j.state for j in session.scalars(select(Job).order_by(Job.created_at))] == [
            JobState.done,
            JobState.failed,
        ]
        assert session.get(Contract, harness.contract_id).status == ContractStatus.ready


def test_checkpoints_restore_the_state_types_and_nothing_else() -> None:
    rule = RetrievedRule("LOL-01", "t", "high", "T", "s", "f", "u", "a", 1.0)
    stats = CallStats(role="main", model="m", prompt_version="compliance_v3", prompt_tokens=3)
    finding = Finding(1, "t", "high", "LOL-01", "why", calls=[stats], rule=rule)
    finding.redline = RedlineResult(original_text="a", rule_id="LOL-01", attempts=[{"round": 1}])
    clause = ClauseInput(ordinal=1, text="x", clause_id=uuid.uuid4())
    serde = make_serde()

    for value in (clause, finding, finding.redline, rule, stats):
        assert serde.loads_typed(serde.dumps_typed(value)) == value

    refused = serde.loads_typed(serde.dumps_typed(Settings(_env_file=None)))
    assert not isinstance(refused, Settings)


def test_pause_and_resume_on_the_postgres_checkpointer(pg_url: str, settings: Settings) -> None:
    engine = make_engine(pg_url, pool_size=10)
    Base.metadata.create_all(engine)
    try:
        with postgres_checkpointer(pg_url) as saver:
            harness = Harness(make_session_factory(engine), settings, saver)
            harness.run()
            assert harness.review().status == ReviewStatus.awaiting_approval
            harness.decide(2)
            harness.decide(5)
            harness.run()
            assert harness.review().status == ReviewStatus.done
            assert harness.model.calls == 10
    finally:
        engine.dispose()
