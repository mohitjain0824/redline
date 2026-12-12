import threading
import time

from app.agents.compliance import ClauseInput, Finding
from app.db import Base, Contract, ReviewStatus, make_engine, make_session_factory
from app.graph import run_review, save_review
from app.llm.client import CallStats, UsageLedger

CLAUSES = [ClauseInput(ordinal=n, text=f"clause {n}", clause_type="termination") for n in range(1, 9)]


def finding(clause: ClauseInput, risk: str = "low", rule: str | None = "TRM-01") -> Finding:
    return Finding(
        clause_ordinal=clause.ordinal,
        clause_type=clause.clause_type,
        risk_level=risk,
        rule_id=rule,
        rationale="r",
        retrieved_rule_ids=["TRM-01", "TRM-02", "TRM-03"],
        model="mistral-large-3",
        prompt_version="compliance_v1",
    )


def test_one_finding_per_clause_in_clause_order() -> None:
    def assess(c: ClauseInput) -> Finding:
        time.sleep(0.001 * (10 - c.ordinal))  # later clauses finish first
        return finding(c, "high" if c.ordinal % 2 else "low")

    result = run_review(CLAUSES, assess, max_concurrency=8, retrieval_mode="hybrid_filter")
    assert [f.clause_ordinal for f in result.findings] == list(range(1, 9))
    assert result.by_risk == {"critical": 0, "high": 4, "medium": 0, "low": 4, "unassessed": 0}
    assert result.model == "mistral-large-3" and result.prompt_version == "compliance_v1"
    assert result.retrieval_mode == "hybrid_filter"


def test_fan_out_respects_the_concurrency_limit() -> None:
    lock, active, peak = threading.Lock(), [0], [0]

    def assess(c: ClauseInput) -> Finding:
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.05)
        with lock:
            active[0] -= 1
        return finding(c)

    run_review(CLAUSES, assess, max_concurrency=3)
    assert 1 < peak[0] <= 3


def test_a_failing_clause_is_unassessed_and_the_rest_survive() -> None:
    def assess(c: ClauseInput) -> Finding:
        if c.ordinal == 3:
            raise TimeoutError("model timed out")
        return finding(c)

    result = run_review(CLAUSES, assess)
    failed = result.findings[2]
    assert failed.risk_level == "unassessed" and failed.error == "TimeoutError: model timed out"
    assert result.by_risk["unassessed"] == 1 and result.by_risk["low"] == 7


def test_no_clauses_still_reduces() -> None:
    result = run_review([], lambda c: finding(c))
    assert result.findings == [] and sum(result.by_risk.values()) == 0


def test_usage_comes_from_the_ledger_slice_of_this_review() -> None:
    ledger = UsageLedger()
    ledger.add(CallStats(role="cheap", model="x", prompt_tokens=999, cost_usd=1.0))  # extraction, before

    def assess(c: ClauseInput) -> Finding:
        ledger.add(CallStats(role="main", model="m", prompt_tokens=10, completion_tokens=2, cost_usd=0.01))
        return finding(c)

    def prepare(clauses: list[ClauseInput]) -> None:  # the batched query embedding counts too
        ledger.add(CallStats(role="embed", model="e", prompt_tokens=4, cost_usd=0.001))

    result = run_review(CLAUSES[:3], assess, ledger=ledger, prepare=prepare)
    usage = result.usage
    assert {k: usage[k] for k in ("calls", "prompt_tokens", "completion_tokens", "cost_usd")} == {
        "calls": 4,
        "prompt_tokens": 34,
        "completion_tokens": 6,
        "cost_usd": 0.031,
    }
    assert usage["by_step"]["embed"]["calls"] == 1 and usage["by_step"]["main"]["calls"] == 3


def test_save_review_writes_review_and_findings() -> None:
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = make_session_factory(engine)()
    contract = Contract(
        filename="a.pdf", content_type="application/pdf", sha256="0" * 64, size_bytes=1, storage_path="a"
    )
    session.add(contract)

    result = run_review(CLAUSES[:2], lambda c: finding(c, "critical" if c.ordinal == 1 else "low"))
    review = save_review(contract, result)
    session.commit()

    assert review.status is ReviewStatus.done and review.finished_at is not None
    assert (review.clause_count, review.finding_count) == (2, 1)
    assert review.usage == {}
    assert [f.risk_level for f in review.findings] == ["critical", "low"]
    assert (
        review.findings[0].model == "mistral-large-3" and review.findings[0].prompt_version == "compliance_v1"
    )
