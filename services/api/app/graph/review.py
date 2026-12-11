"""Map-reduce review over a contract's clauses (LangGraph).

fan-out: one Send("assess_clause") per clause, run at most `max_concurrency` at a time;
reduce: findings back in clause order, counts by risk level, tokens and cost from the usage ledger.
M05 adds the full workflow (routing, redlines, interrupts) and a Postgres checkpointer around this.
"""

import logging
import operator
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from app.agents.compliance import ClauseInput, Finding, unassessed
from app.db.models import Contract, Review, ReviewStatus
from app.db.models import Finding as FindingRow
from app.db.models import Redline as RedlineRow
from app.llm.client import CallStats, UsageLedger

log = logging.getLogger("app.graph")

Assess = Callable[[ClauseInput], Finding]
RISK_ORDER = ("critical", "high", "medium", "low", "unassessed")


class ReviewState(TypedDict, total=False):
    clauses: list[ClauseInput]
    findings: Annotated[list[Finding], operator.add]
    by_risk: dict[str, int]


class ClauseTask(TypedDict):
    clause: ClauseInput


def build_review_graph(assess: Assess):  # type: ignore[no-untyped-def]
    def fan_out(state: ReviewState) -> list[Send] | str:
        clauses = state.get("clauses", [])
        return [Send("assess_clause", {"clause": c}) for c in clauses] if clauses else "reduce"

    def assess_clause(task: ClauseTask) -> dict[str, list[Finding]]:
        clause = task["clause"]
        try:
            finding = assess(clause)
        except Exception as err:  # noqa: BLE001 (one failing clause must not lose the others)
            log.warning("clause %s not assessed: %s", clause.ordinal, err)
            finding = unassessed(clause, f"{type(err).__name__}: {err}")
        return {"findings": [finding]}

    def reduce(state: ReviewState) -> dict[str, dict[str, int]]:
        counts = Counter(f.risk_level for f in state.get("findings", []))
        return {"by_risk": {level: counts.get(level, 0) for level in RISK_ORDER}}

    graph = StateGraph(ReviewState)
    graph.add_node("assess_clause", assess_clause)
    graph.add_node("reduce", reduce)
    graph.add_conditional_edges(START, fan_out, ["assess_clause", "reduce"])
    graph.add_edge("assess_clause", "reduce")
    graph.add_edge("reduce", END)
    return graph.compile()


@dataclass
class ReviewResult:
    findings: list[Finding]
    by_risk: dict[str, int]
    latency_ms: int
    calls: list[CallStats] = field(default_factory=list)
    retrieval_mode: str | None = None
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    @property
    def usage(self) -> dict[str, Any]:
        ledger = UsageLedger(calls=list(self.calls))
        return ledger.summary()

    @property
    def model(self) -> str | None:
        return next((f.model for f in self.findings if f.model), None)

    @property
    def prompt_version(self) -> str | None:
        return next((f.prompt_version for f in self.findings if f.model), None)


def run_review(
    clauses: list[ClauseInput],
    assess: Assess,
    *,
    max_concurrency: int = 4,
    ledger: UsageLedger | None = None,
    retrieval_mode: str | None = None,
    prepare: Callable[[list[ClauseInput]], None] | None = None,
) -> ReviewResult:
    """Run the map-reduce graph. `ledger` (the LLM client's) supplies tokens and cost for this review.

    `prepare` (the compliance agent's batched query embedding) runs inside the review, so its cost and
    time count towards it.
    """
    first_call = len(ledger.calls) if ledger else 0
    started_at = datetime.now(UTC)
    started = time.perf_counter()
    if prepare is not None:
        prepare(clauses)
    state = build_review_graph(assess).invoke(
        {"clauses": clauses, "findings": []}, config={"max_concurrency": max_concurrency}
    )
    return ReviewResult(
        findings=sorted(state["findings"], key=lambda f: f.clause_ordinal),
        by_risk=state["by_risk"],
        latency_ms=int((time.perf_counter() - started) * 1000),
        calls=list(ledger.calls[first_call:]) if ledger else [],
        retrieval_mode=retrieval_mode,
        started_at=started_at,
    )


def save_review(contract: Contract, result: ReviewResult) -> Review:
    """Store the review and its findings on the contract (the caller commits)."""
    usage = result.usage
    review = Review(
        status=ReviewStatus.done,
        retrieval_mode=result.retrieval_mode,
        model=result.model,
        prompt_version=result.prompt_version,
        clause_count=len(result.findings),
        finding_count=sum(f.risky for f in result.findings),
        prompt_tokens=usage["prompt_tokens"],
        completion_tokens=usage["completion_tokens"],
        cost_usd=usage["cost_usd"],
        latency_ms=result.latency_ms,
        usage=usage["by_step"],
        started_at=result.started_at,
        finished_at=datetime.now(UTC),
    )
    review.findings = [_finding_row(f) for f in result.findings]
    contract.reviews.append(review)
    return review


def _finding_row(f: Finding) -> FindingRow:
    row = FindingRow(
        clause_id=f.clause_id,
        clause_ordinal=f.clause_ordinal,
        clause_type=f.clause_type,
        risk_level=f.risk_level,
        rule_id=f.rule_id,
        rationale=f.rationale,
        retrieved_rule_ids=f.retrieved_rule_ids,
        citation_valid=f.citation_valid,
        error=f.error,
        model=f.model,
        prompt_version=f.prompt_version,
    )
    if r := f.redline:
        row.redline = RedlineRow(
            rule_id=r.rule_id,
            original_text=r.original_text,
            proposed_text=r.proposed_text,
            change_summary=r.change_summary,
            diff=r.diff,
            rounds=r.rounds,
            verified=r.verified,
            verifier_risk_level=r.verifier_risk_level,
            verifier_notes=r.verifier_notes,
            attempts=r.attempts,
            model=r.model,
            prompt_version=r.prompt_version,
            verifier_model=r.verifier_model,
            verifier_prompt_version=r.verifier_prompt_version,
            error=r.error,
        )
    return row
