"""Per-clause workflow (LangGraph): assess -> (risky: redline -> verify, at most 2 rounds).

A clause that is low risk or not assessed ends after `assess`. A failed redline never loses the
finding: the error is recorded on the redline and the finding stays.

The same graph runs on its own (`review`, used by the CLI and evals) and as the clause subgraph of
the review workflow (app/graph/workflow.py), which plugs in `ClauseHooks` to store each result, report
progress and survive restarts.
"""

import logging
import operator
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from typing import Annotated, Any, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.compliance import ClauseInput, ComplianceAgent, Finding, unassessed
from app.agents.redline import RedlineAgent, RedlineResult
from app.agents.redline.agent import PROMPT_VERSION as REDLINE_VERSION
from app.agents.verifier import Verifier
from app.agents.verifier.agent import PROMPT_VERSION as VERIFIER_VERSION

log = logging.getLogger("app.graph.clause")


def build_reviewer(llm, retriever, *, redlines: bool = True) -> tuple[ComplianceAgent, "ClauseReviewer"]:  # type: ignore[no-untyped-def]
    """The compliance agent (for its batched `prepare`) and the per-clause reviewer around it."""
    compliance = ComplianceAgent(llm, retriever)
    rounds = llm.settings.redline_max_rounds
    if not redlines:
        return compliance, ClauseReviewer(compliance, None, None, rounds)
    return compliance, ClauseReviewer(compliance, RedlineAgent(llm), Verifier(llm), rounds)


class Assessor(Protocol):
    def assess(self, clause: ClauseInput) -> Finding: ...


class FindingRef(TypedDict):
    """A stored finding, as the workflow's state carries it (the finding itself is in the database)."""

    ordinal: int
    finding_id: str
    risk_level: str


class ClauseHooks(Protocol):
    """What the workflow adds around one clause."""

    def check(self) -> None:
        """Raise to stop a cancelled review."""

    def stored(self, clause: ClauseInput) -> FindingRef | None:
        """The finding already saved for this clause, if a previous run got that far."""

    def assessed(self, finding: Finding) -> None: ...

    def drafted(self, clause: ClauseInput, redline: RedlineResult) -> None: ...

    def verified(self, clause: ClauseInput, redline: RedlineResult) -> None: ...

    def persist(self, finding: Finding) -> FindingRef: ...

    def span(self, name: str, clause: ClauseInput | None = None) -> AbstractContextManager[Any]: ...


class ClauseState(TypedDict, total=False):
    clause: ClauseInput
    finding: Finding
    redline: RedlineResult
    issues: list[str]
    done: bool
    findings: Annotated[list[FindingRef], operator.add]


class ClauseInputState(TypedDict):
    clause: ClauseInput


class ClauseOutputState(TypedDict):
    findings: Annotated[list[FindingRef], operator.add]


class ClauseReviewer:
    """Assess a clause, then redline and verify it when it is risky (`review` is the per-clause step)."""

    def __init__(
        self,
        compliance: Assessor,
        redliner: RedlineAgent | None,
        verifier: Verifier | None,
        max_rounds: int = 2,
    ) -> None:
        self.compliance = compliance
        self.redliner = redliner
        self.verifier = verifier
        self.max_rounds = max_rounds
        self.graph = self.build_graph()

    # --- nodes -----------------------------------------------------------------------------

    def _assess(self, state: ClauseState, hooks: ClauseHooks | None) -> dict[str, Any]:
        clause = state["clause"]
        if hooks is None:
            return {"finding": self.compliance.assess(clause)}
        hooks.check()
        if ref := hooks.stored(clause):
            return {"findings": [ref]}
        try:
            finding = self.compliance.assess(clause)
        except Exception as err:  # noqa: BLE001 (one failing clause must not lose the others)
            log.warning("clause %s not assessed: %s", clause.ordinal, err)
            finding = unassessed(clause, f"{type(err).__name__}: {err}")
        hooks.assessed(finding)
        return {"finding": finding}

    def _wants_redline(self, finding: Finding) -> bool:
        return bool(self.redliner and self.verifier and finding.risky and finding.rule is not None)

    def _redline(self, state: ClauseState, hooks: ClauseHooks | None) -> dict[str, Any]:
        assert self.redliner is not None
        if hooks:
            hooks.check()
        clause, finding = state["clause"], state["finding"]
        result = state.get("redline") or RedlineResult(original_text=clause.text, rule_id=finding.rule_id)
        try:
            draft, stats = self.redliner.draft(
                clause.heading,
                clause.text,
                finding.rationale,
                finding.rule,
                previous=result.proposed_text,
                issues=state.get("issues"),
            )
        except Exception as err:  # noqa: BLE001 (the finding survives a failed redline)
            log.warning("clause %s redline failed: %s", clause.ordinal, err)
            result.error = f"{type(err).__name__}: {err}"
            return {"redline": result, "done": True}
        result.proposed_text, result.change_summary = draft.proposed_text, draft.change_summary
        result.model, result.prompt_version = stats.model, REDLINE_VERSION
        result.rounds += 1
        result.error = None
        if hooks:
            hooks.drafted(clause, result)
        return {"redline": result}

    def _verify(self, state: ClauseState, hooks: ClauseHooks | None) -> dict[str, Any]:
        assert self.verifier is not None
        if hooks:
            hooks.check()
        finding, result = state["finding"], state["redline"]
        try:
            verdict, stats = self.verifier.check(finding.rule, result.proposed_text or "")
        except Exception as err:  # noqa: BLE001
            log.warning("clause %s verification failed: %s", state["clause"].ordinal, err)
            result.error = f"{type(err).__name__}: {err}"
            return {"redline": result, "done": True}
        result.attempts.append(
            {
                "round": result.rounds,
                "proposed_text": result.proposed_text,
                "risk_level": verdict.risk_level,
                "passes": verdict.passes,
                "issues": verdict.issues,
            }
        )
        result.verified = verdict.passes
        result.verifier_risk_level = verdict.risk_level
        result.verifier_notes = "; ".join(verdict.issues) or None
        result.verifier_model, result.verifier_prompt_version = stats.model, VERIFIER_VERSION
        if hooks:
            hooks.verified(state["clause"], result)
        return {"redline": result, "issues": verdict.issues}

    def _another_round(self, state: ClauseState) -> bool:
        result = state["redline"]
        return not (state.get("done") or result.verified or result.rounds >= self.max_rounds)

    # --- graph -----------------------------------------------------------------------------

    def build_graph(self, hooks: ClauseHooks | None = None, *, subgraph: bool = False):  # type: ignore[no-untyped-def]
        """`hooks` adds the workflow's bookkeeping; `subgraph` narrows the input and output."""
        last = "persist" if hooks else END

        def after_assess(state: ClauseState) -> str:
            if "finding" not in state:  # already stored
                return END
            return "redline" if self._wants_redline(state["finding"]) else last

        def after_redline(state: ClauseState) -> str:
            return last if state.get("done") else "verify"

        def after_verify(state: ClauseState) -> str:
            return "redline" if self._another_round(state) else last

        def persist(state: ClauseState) -> dict[str, Any]:
            assert hooks is not None
            hooks.check()
            finding = state["finding"]
            finding.redline = state.get("redline")
            return {"findings": [hooks.persist(finding)]}

        if subgraph:
            graph = StateGraph(ClauseState, input_schema=ClauseInputState, output_schema=ClauseOutputState)
        else:
            graph = StateGraph(ClauseState)

        def node(name: str, step: Callable[..., dict[str, Any]]) -> Callable[[ClauseState], dict[str, Any]]:
            def run(state: ClauseState) -> dict[str, Any]:
                with hooks.span(name, state["clause"]) if hooks else nullcontext():
                    return step(state, hooks)

            return run

        graph.add_node("assess", node("assess", self._assess))
        graph.add_node("redline", node("redline", self._redline))
        graph.add_node("verify", node("verify", self._verify))
        graph.add_edge(START, "assess")
        ends = ["redline", END]
        if hooks:
            graph.add_node("persist", persist)
            graph.add_edge("persist", END)
            ends.append("persist")
        graph.add_conditional_edges("assess", after_assess, ends)
        graph.add_conditional_edges("redline", after_redline, ["verify", last])
        graph.add_conditional_edges("verify", after_verify, ["redline", last])
        return graph.compile()

    def review(self, clause: ClauseInput) -> Finding:
        state = self.graph.invoke({"clause": clause})
        finding = state["finding"]
        finding.redline = state.get("redline")
        return finding
