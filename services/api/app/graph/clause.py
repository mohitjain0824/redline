"""Per-clause workflow (LangGraph): assess -> (risky: redline -> verify, at most 2 rounds).

A clause that is low risk or not assessed ends after `assess`. A failed redline never loses the
finding: the error is recorded on the redline and the finding stays. M05 puts this subgraph inside the
full workflow (interrupts, approvals).
"""

import logging
from typing import Any, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.compliance import ClauseInput, ComplianceAgent, Finding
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


class ClauseState(TypedDict, total=False):
    clause: ClauseInput
    finding: Finding
    redline: RedlineResult
    issues: list[str]
    done: bool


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
        self.graph = self._build()

    # --- nodes -----------------------------------------------------------------------------

    def _assess(self, state: ClauseState) -> dict[str, Any]:
        return {"finding": self.compliance.assess(state["clause"])}

    def _after_assess(self, state: ClauseState) -> str:
        finding = state["finding"]
        wanted = self.redliner and self.verifier and finding.risky and finding.rule is not None
        return "redline" if wanted else END

    def _redline(self, state: ClauseState) -> dict[str, Any]:
        assert self.redliner is not None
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
        return {"redline": result}

    def _verify(self, state: ClauseState) -> dict[str, Any]:
        assert self.verifier is not None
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
        return {"redline": result, "issues": verdict.issues}

    def _after_verify(self, state: ClauseState) -> str:
        result = state["redline"]
        stop = state.get("done") or result.verified or result.rounds >= self.max_rounds
        return END if stop else "redline"

    def _after_redline(self, state: ClauseState) -> str:
        return END if state.get("done") else "verify"

    def _build(self):  # type: ignore[no-untyped-def]
        graph = StateGraph(ClauseState)
        graph.add_node("assess", self._assess)
        graph.add_node("redline", self._redline)
        graph.add_node("verify", self._verify)
        graph.add_edge(START, "assess")
        graph.add_conditional_edges("assess", self._after_assess, ["redline", END])
        graph.add_conditional_edges("redline", self._after_redline, ["verify", END])
        graph.add_conditional_edges("verify", self._after_verify, ["redline", END])
        return graph.compile()

    def review(self, clause: ClauseInput) -> Finding:
        state = self.graph.invoke({"clause": clause})
        finding = state["finding"]
        finding.redline = state.get("redline")
        return finding
