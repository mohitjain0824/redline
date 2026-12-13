"""Compliance agent: retrieve the playbook rules for a clause, then assess it into a typed finding."""

import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.agents.compliance.schemas import UNASSESSED, assessment_schema
from app.guardrails.citations import assess_citing_retrieved
from app.guardrails.output import WITHHELD, leaks
from app.llm.client import CallStats, ChatRole, LLMClient
from app.prompts import compliance_prompt

log = logging.getLogger("app.agents.compliance")

NO_RULE_TYPES = {None, "", "other"}
_SENTENCE_END = re.compile(r"(?<=\.)\s+(?=[A-Z])")
MIN_SENTENCE_CHARS = 40


def sentences(text: str) -> list[str]:
    """The clause's sentences, when it has more than one long enough to search on its own."""
    parts = [s.strip() for s in _SENTENCE_END.split(text)]
    parts = [s for s in parts if len(s) >= MIN_SENTENCE_CHARS]
    return parts if len(parts) > 1 else []


class RetrieverLike(Protocol):
    def embed_queries(self, texts: list[str]) -> list[list[float]]: ...

    def retrieve(self, text: str, clause_type: str | None, *, vector: list[float] | None = None): ...


@dataclass(frozen=True)
class ClauseInput:
    ordinal: int
    text: str
    heading: str | None = None
    clause_type: str | None = None
    clause_id: uuid.UUID | None = None


@dataclass
class Finding:
    clause_ordinal: int
    clause_type: str | None
    risk_level: str
    rule_id: str | None
    rationale: str
    retrieved_rule_ids: list[str] = field(default_factory=list)
    citation_valid: bool = True
    model: str | None = None
    prompt_version: str | None = None
    error: str | None = None
    clause_id: uuid.UUID | None = None
    calls: list[CallStats] = field(default_factory=list)
    # The retrieved rule that was cited (text for the redline step); not stored on the finding.
    rule: Any = None
    # Set by the redline -> verify loop for risky findings (app.agents.redline.RedlineResult).
    redline: Any = None

    @property
    def assessed(self) -> bool:
        return self.risk_level != UNASSESSED

    @property
    def risky(self) -> bool:
        return self.risk_level in ("medium", "high", "critical")


def unassessed(clause: ClauseInput, error: str, retrieved: list[str] | None = None) -> Finding:
    return Finding(
        clause_ordinal=clause.ordinal,
        clause_type=clause.clause_type,
        risk_level=UNASSESSED,
        rule_id=None,
        rationale="Not assessed: the analyst must review this clause.",
        retrieved_rule_ids=retrieved or [],
        citation_valid=False,
        error=error,
        clause_id=clause.clause_id,
    )


class ComplianceAgent:
    def __init__(self, llm: LLMClient, retriever: RetrieverLike, role: ChatRole | None = None) -> None:
        self.llm = llm
        self.retriever = retriever
        self.role: ChatRole = role or llm.settings.compliance_role
        self.prompt = compliance_prompt(llm.settings.compliance_prompt_version)
        self.prompt_version: str = self.prompt.PROMPT_VERSION
        self._vectors: dict[str, list[float]] = {}
        self.sentence_search: bool = llm.settings.compliance_sentence_search

    def prepare(self, clauses: list[ClauseInput]) -> None:
        """Embed every clause that needs rules in one batched call, before the fan-out.

        One call per contract instead of one per clause keeps us under the embedding deployment's
        requests-per-minute limit; assess() falls back to embedding on its own for unprepared clauses.
        """
        needed = [c.text for c in clauses if c.clause_type not in NO_RULE_TYPES]
        if self.sentence_search:
            needed += [s for text in needed for s in sentences(text)]
        texts = list(dict.fromkeys(text for text in needed if text not in self._vectors))
        if texts:
            self._vectors.update(zip(texts, self.retriever.embed_queries(texts), strict=True))

    def _rules(self, clause: ClauseInput) -> list:
        """The clause's top rules, plus the best rule for each of its sentences.

        A clause that does two things embeds towards one of them; the rule for the other is found by
        searching its sentence alone (ADR-002).
        """
        rules = list(
            self.retriever.retrieve(clause.text, clause.clause_type, vector=self._vectors.get(clause.text))
        )
        if not self.sentence_search:
            return rules
        seen = {r.rule_id for r in rules}
        for sentence in sentences(clause.text):
            found = self.retriever.retrieve(sentence, clause.clause_type, vector=self._vectors.get(sentence))
            if found and found[0].rule_id not in seen:
                seen.add(found[0].rule_id)
                rules.append(found[0])
        return rules

    def assess(self, clause: ClauseInput) -> Finding:
        if not clause.text.strip():
            return unassessed(clause, "the whole clause was excluded as a suspected injection")
        if clause.clause_type in NO_RULE_TYPES:
            return Finding(
                clause_ordinal=clause.ordinal,
                clause_type=clause.clause_type,
                risk_level="low",
                rule_id=None,
                rationale="Boilerplate: no playbook rule covers this clause type, so no model call was made.",
                clause_id=clause.clause_id,
            )

        rules = self._rules(clause)
        ids = [r.rule_id for r in rules]
        if not rules:
            return unassessed(clause, "no playbook rules retrieved")

        schema = assessment_schema(ids)

        def ask(messages):  # type: ignore[no-untyped-def]
            return self.llm.chat_structured(
                self.role, messages, schema, prompt_version=self.prompt_version, temperature=0.0
            )

        messages = self.prompt.build_messages(clause.heading, clause.text, rules)
        result, calls, valid = assess_citing_retrieved(ask, messages, ids)
        stats = calls[-1]
        if not valid:
            rejected = unassessed(clause, f"cited {result.rule_id}, which was not retrieved", ids)
            rejected.calls = calls
            return rejected
        rationale = result.rationale.strip()
        texts = [f"{r.standard_position} {r.acceptable_fallback} {r.unacceptable_position}" for r in rules]
        if leaks(rationale, texts):
            result, stats = ask(messages)
            calls.append(stats)
            rationale = result.rationale.strip()
            if result.rule_id not in ids or leaks(rationale, texts):
                log.warning("clause %s rationale withheld: it repeated instructions", clause.ordinal)
                rationale = WITHHELD
        return Finding(
            clause_ordinal=clause.ordinal,
            clause_type=clause.clause_type,
            risk_level=result.risk_level,
            rule_id=result.rule_id,
            rationale=rationale,
            retrieved_rule_ids=ids,
            citation_valid=valid,
            model=stats.model,
            prompt_version=self.prompt_version,
            clause_id=clause.clause_id,
            calls=calls,
            rule=next((r for r in rules if r.rule_id == result.rule_id), None),
        )
