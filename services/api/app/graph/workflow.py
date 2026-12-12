"""The review workflow (LangGraph): a fixed graph, checkpointed, with a human gate.

ingest -> extract -> prepare -> one `clause` subgraph per clause (Send) -> collect
    -> approval_gate (interrupt while a high-risk finding has no decision) -> summary -> finalize

Every step is safe to run again. Finished stages are skipped, findings are stored once per clause and
events are keyed, so a review resumed after a crash repeats no work it had already saved.
"""

import logging
import operator
import uuid
from collections import Counter
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Send, interrupt
from opentelemetry.context import Context
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app import audit
from app.agents.compliance import ClauseInput, Finding
from app.agents.redline import RedlineResult
from app.agents.summary.schemas import Memo
from app.db.models import (
    FINISHED_REVIEW_STATUSES,
    Approval,
    Contract,
    Review,
    ReviewStatus,
)
from app.db.models import Finding as FindingRow
from app.graph.clause import FindingRef, build_reviewer
from app.graph.review import RISK_ORDER, _finding_row
from app.graph.usage import review_usage
from app.guardrails.prompt_shields import PromptShields
from app.guardrails.sanitize import flags_of, neutralise
from app.ingest.docintel import DocIntelClient
from app.jobs import events
from app.llm.client import LLMClient
from app.observability import tracing
from app.policy import needs_approval
from app.processing import Extractor, extract_contract, ingest_contract
from app.settings import Settings

log = logging.getLogger("app.graph.workflow")

# Writes the memo of a review whose flagged clauses are all resolved (app/agents/summary).
Summarise = Callable[[Session, Review], Memo]


class ReviewCancelled(Exception):
    """The review was cancelled while the graph was running."""


class WorkflowState(TypedDict, total=False):
    review_id: str
    contract_id: str
    clauses: list[ClauseInput]
    findings: Annotated[list[FindingRef], operator.add]


def pending_findings(session: Session, review_id: uuid.UUID) -> list[FindingRow]:
    """High-risk (and unassessed) findings that have no Manager decision yet."""
    decided = select(Approval.finding_id).where(Approval.review_id == review_id)
    rows = session.scalars(
        select(FindingRow)
        .where(FindingRow.review_id == review_id, FindingRow.id.not_in(decided))
        .order_by(FindingRow.clause_ordinal)
    )
    return [f for f in rows if needs_approval(f.risk_level)]


class ReviewWorkflow:
    """One review's graph. Built per job, so each job has its own LLM client and usage ledger."""

    def __init__(
        self,
        *,
        review_id: uuid.UUID,
        session_factory: sessionmaker[Session],
        settings: Settings,
        docintel: DocIntelClient,
        llm: LLMClient,
        retriever,  # type: ignore[no-untyped-def]  # app.rag.Retriever or a test double
        checkpointer,  # type: ignore[no-untyped-def]  # a LangGraph checkpoint saver
        extractor: Extractor | None,
        summarise: Summarise | None = None,
        shields: PromptShields | None = None,
    ) -> None:
        self.review_id = review_id
        self.sessions = session_factory
        self.settings = settings
        self.docintel = docintel
        self.extractor = extractor
        self.summarise = summarise
        self.shields = shields
        self._trace: Context | None = None
        self.compliance, reviewer = build_reviewer(llm, retriever)
        self.clause_graph = reviewer.build_graph(self, subgraph=True)
        self.graph = self._build().compile(checkpointer=checkpointer)
        self.config = {
            "configurable": {"thread_id": str(review_id)},
            "max_concurrency": settings.review_max_concurrency,
        }

    # --- helpers ---------------------------------------------------------------------------

    def _emit(self, type: str, payload: dict[str, Any] | None = None, *, key: str | None = None) -> None:  # noqa: A002
        events.emit(self.sessions, self.review_id, type, payload, key=key)

    def _step(self, name: str, state: str, **payload: Any) -> None:
        self._emit(f"step.{state}", {"step": name, **payload}, key=f"step:{name}:{state}")

    def _review(self, session: Session) -> Review:
        review = session.get(Review, self.review_id)
        if review is None or review.status == ReviewStatus.cancelled:
            raise ReviewCancelled(str(self.review_id))
        return review

    def _pending_ids(self) -> list[str]:
        with self.sessions() as session:
            return [str(f.id) for f in pending_findings(session, self.review_id)]

    # --- clause hooks (app.graph.clause.ClauseHooks) ---------------------------------------

    def span(self, name: str, clause: ClauseInput | None = None) -> AbstractContextManager[Any]:
        """`graph.<name>` under the run's span: clause nodes run on LangGraph's own threads."""
        attributes = {"redline.clause": clause.ordinal} if clause else None
        return tracing.span(f"graph.{name}", parent=self._trace, attributes=attributes)

    def _node(self, name: str, step: Callable[[WorkflowState], Any]) -> Callable[[WorkflowState], Any]:
        def run(state: WorkflowState) -> Any:
            with self.span(name):
                return step(state)

        return run

    def check(self) -> None:
        with self.sessions() as session:
            self._review(session)

    def stored(self, clause: ClauseInput) -> FindingRef | None:
        with self.sessions() as session:
            row = session.scalar(
                select(FindingRow).where(
                    FindingRow.review_id == self.review_id, FindingRow.clause_ordinal == clause.ordinal
                )
            )
            return _ref(row) if row else None

    def assessed(self, finding: Finding) -> None:
        self._emit(
            "clause.assessed",
            {
                "clause": finding.clause_ordinal,
                "clause_type": finding.clause_type,
                "risk_level": finding.risk_level,
                "rule_id": finding.rule_id,
            },
            key=f"clause:{finding.clause_ordinal}:assessed",
        )

    def drafted(self, clause: ClauseInput, redline: RedlineResult) -> None:
        self._emit(
            "redline.drafted",
            {"clause": clause.ordinal, "rule_id": redline.rule_id, "round": redline.rounds},
            key=f"clause:{clause.ordinal}:draft:{redline.rounds}",
        )

    def verified(self, clause: ClauseInput, redline: RedlineResult) -> None:
        self._emit(
            "redline.verified",
            {"clause": clause.ordinal, "passed": redline.verified, "round": redline.rounds},
            key=f"clause:{clause.ordinal}:verify:{redline.rounds}",
        )

    def persist(self, finding: Finding) -> FindingRef:
        if existing := self.stored(ClauseInput(ordinal=finding.clause_ordinal, text="")):
            return existing
        with self.sessions() as session:
            row = _finding_row(finding)
            row.review_id = self.review_id
            session.add(row)
            session.commit()
            return _ref(row)

    # --- nodes -----------------------------------------------------------------------------

    def _ingest(self, state: WorkflowState) -> dict[str, Any]:
        self.check()
        self._step("ingest", "started")
        with self.sessions() as session:
            contract = session.get(Contract, uuid.UUID(state["contract_id"]))
            doc = ingest_contract(session, contract, self.docintel, self.shields)
        self._step("ingest", "finished", pages=doc.page_count)
        return {}

    def _extract(self, state: WorkflowState) -> dict[str, Any]:
        self.check()
        self._step("extract", "started")
        with self.sessions() as session:
            contract = session.get(Contract, uuid.UUID(state["contract_id"]))
            doc = ingest_contract(session, contract, self.docintel, self.shields)
            extract_contract(session, contract, doc, self.extractor)
            flags = flags_of(doc)  # the extraction's model screen added to them
            clauses = [
                ClauseInput(
                    ordinal=c.ordinal,
                    text=neutralise(c.text, flags),
                    heading=c.heading,
                    clause_type=c.clause_type,
                    clause_id=c.id,
                )
                for c in contract.clauses
            ]
            review = self._review(session)
            review.clause_count = len(clauses)
            session.commit()
        self._step("extract", "finished", clauses=len(clauses))
        if flags:
            hidden = sum(f.source == "hidden_text" for f in flags)
            injected = len({f.text for f in flags if f.source != "hidden_text"})
            counts = {"injection": injected, "hidden_text": hidden}
            self._emit("security.warning", counts, key="security")
        return {"clauses": clauses}

    def _prepare(self, state: WorkflowState) -> dict[str, Any]:
        self.check()
        self._step("compliance", "started", clauses=len(state["clauses"]))
        self.compliance.prepare(state["clauses"])
        return {}

    def _fan_out(self, state: WorkflowState) -> list[Send] | str:
        clauses = state.get("clauses", [])
        return [Send("clause", {"clause": c}) for c in clauses] if clauses else "collect"

    def _collect(self, state: WorkflowState) -> dict[str, Any]:
        with self.sessions() as session:
            review = self._review(session)
            rows = review.findings
            counts = Counter(f.risk_level for f in rows)
            review.finding_count = sum(f.risk_level in ("medium", "high", "critical") for f in rows)
            review.model = next((f.model for f in rows if f.model), None)
            review.prompt_version = next((f.prompt_version for f in rows if f.model), None)
            review.retrieval_mode = self.settings.retrieval_mode
            session.commit()
        self._step("compliance", "finished", by_risk={level: counts.get(level, 0) for level in RISK_ORDER})
        return {}

    def _approval_gate(self, state: WorkflowState) -> dict[str, Any]:
        self.check()
        if pending := self._pending_ids():
            # Pauses the run here. A decision resumes it: the node starts again and re-reads them.
            interrupt({"pending": pending})
            return {}
        with self.sessions() as session:
            review = self._review(session)
            resumed = review.status == ReviewStatus.awaiting_approval
            if resumed:
                review.status = ReviewStatus.running
                session.commit()
        if resumed:
            self._emit("review.resumed", key="resumed")
        return {}

    def _after_gate(self, state: WorkflowState) -> str:
        return "approval_gate" if self._pending_ids() else "summary"

    def _summary(self, state: WorkflowState) -> dict[str, Any]:
        self.check()
        with self.sessions() as session:
            review = self._review(session)
            if self.summarise is None or review.memo is not None:
                return {}
        self._step("summary", "started")
        with self.sessions() as session:
            review = self._review(session)
            # Refuse to write a memo over an undecided item, whatever route led here.
            if pending_findings(session, review.id):
                raise RuntimeError("summary reached with high-risk items still undecided")
            memo = self.summarise(session, review)
            review.memo = memo.model_dump(mode="json")
            audit.record(
                session,
                "summary.generated",
                actor=audit.SYSTEM_ACTOR,
                role=audit.SYSTEM_ROLE,
                target_type="review",
                target_id=review.id,
                review_id=review.id,
                model=memo.model,
                prompt_version=memo.prompt_version,
            )
            session.commit()
        self._emit("summary.done", key="summary")
        self._step("summary", "finished")
        return {}

    def _finalize(self, state: WorkflowState) -> dict[str, Any]:
        with self.sessions() as session:
            review = self._review(session)
            _set_totals(session, review)
            review.status = ReviewStatus.done
            review.finished_at = datetime.now(UTC)
            session.flush()
            events.append(
                session,
                review.id,
                "review.done",
                {"findings": review.finding_count, "cost_usd": review.cost_usd},
                key="done",
            )
            session.commit()
        return {}

    def _build(self) -> StateGraph:
        graph = StateGraph(WorkflowState)
        graph.add_node("ingest", self._node("ingest", self._ingest))
        graph.add_node("extract", self._node("extract", self._extract))
        graph.add_node("prepare", self._node("prepare", self._prepare))
        graph.add_node("clause", self.clause_graph)
        graph.add_node("collect", self._node("collect", self._collect))
        graph.add_node("approval_gate", self._node("approval_gate", self._approval_gate))
        graph.add_node("summary", self._node("summary", self._summary))
        graph.add_node("finalize", self._node("finalize", self._finalize))
        graph.add_edge(START, "ingest")
        graph.add_edge("ingest", "extract")
        graph.add_edge("extract", "prepare")
        graph.add_conditional_edges("prepare", self._fan_out, ["clause", "collect"])
        graph.add_edge("clause", "collect")
        graph.add_edge("collect", "approval_gate")
        graph.add_conditional_edges("approval_gate", self._after_gate, ["approval_gate", "summary"])
        graph.add_edge("summary", "finalize")
        graph.add_edge("finalize", END)
        return graph

    # --- running ---------------------------------------------------------------------------

    def run(self) -> None:
        """Start the review, carry it on after a crash, or resume it after a decision."""
        self._trace = tracing.current_context()
        with self.sessions() as session:
            review = session.get(Review, self.review_id)
            if review is None or review.status in FINISHED_REVIEW_STATUSES:
                return
            contract_id = review.contract_id
            if review.status == ReviewStatus.queued:
                review.status = ReviewStatus.running
                session.commit()

        snapshot = self.graph.get_state(self.config)
        if snapshot.interrupts:
            graph_input: Any = Command(resume=True)
        elif snapshot.next:  # a previous run stopped half way: finish the remaining steps
            graph_input = None
        elif snapshot.values:  # the graph already ran to the end
            return
        else:
            graph_input = {"review_id": str(self.review_id), "contract_id": str(contract_id), "findings": []}
        self._emit("review.started", key="started")

        try:
            if snapshot.next and (clauses := snapshot.values.get("clauses")):
                self._reprepare(clauses)
            self.graph.invoke(graph_input, self.config)
            if self.graph.get_state(self.config).interrupts:
                self._pause()
        except ReviewCancelled:
            log.info("review %s was cancelled", self.review_id)

    def _reprepare(self, clauses: list[ClauseInput]) -> None:
        """Embed the clauses still to do in one call: the first run's cache died with its process."""
        with self.sessions() as session:
            done = set(
                session.scalars(
                    select(FindingRow.clause_ordinal).where(FindingRow.review_id == self.review_id)
                )
            )
        self.compliance.prepare([c for c in clauses if c.ordinal not in done])

    def _pause(self) -> None:
        with self.sessions() as session:
            review = self._review(session)
            if review.status != ReviewStatus.running:
                return  # already paused: a decision resumed it and others are still open
            _set_totals(session, review)
            review.status = ReviewStatus.awaiting_approval
            pending = [str(f.id) for f in pending_findings(session, review.id)]
            events.append(session, review.id, "review.paused", {"pending": pending}, key="paused")
            session.commit()


def workflow_diagram():  # type: ignore[no-untyped-def]  # langchain_core's drawable graph
    """The graph's shape, clause subgraph expanded (make graph). Needs no model, database or keys."""
    settings = Settings(_env_file=None)
    workflow = ReviewWorkflow(
        review_id=uuid.UUID(int=0),
        session_factory=None,  # type: ignore[arg-type]
        settings=settings,
        docintel=None,  # type: ignore[arg-type]
        llm=SimpleNamespace(settings=settings),  # type: ignore[arg-type]
        retriever=None,
        checkpointer=None,
        extractor=None,
    )
    return workflow.graph.get_graph(xray=True)


def _ref(row: FindingRow) -> FindingRef:
    return {"ordinal": row.clause_ordinal, "finding_id": str(row.id), "risk_level": row.risk_level}


def _set_totals(session: Session, review: Review) -> None:
    """Tokens and cost so far. Latency is the time to the first pause (or to the end), not the wait."""
    usage = review_usage(session, review.id)
    review.prompt_tokens = usage["prompt_tokens"]
    review.completion_tokens = usage["completion_tokens"]
    review.cost_usd = usage["cost_usd"]
    review.usage = usage["by_step"]
    if review.latency_ms is None:
        started = review.started_at
        started = started if started.tzinfo else started.replace(tzinfo=UTC)
        review.latency_ms = int((datetime.now(UTC) - started).total_seconds() * 1000)
