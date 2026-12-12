"""Summary agent: a one-page risk memo, written after every high-risk clause has a decision."""

import logging

from sqlalchemy.orm import Session

from app.agents.summary.resolution import open_item, resolution
from app.agents.summary.schemas import KeyRisk, Memo, memo_schema
from app.db.models import Finding, Review
from app.guardrails.output import WITHHELD, leaks
from app.guardrails.sanitize import flags_of
from app.ingest.model import NormalisedDocument
from app.llm.client import LLMClient
from app.policy import needs_approval
from app.prompts import summary_v1
from app.rag.chunks import RuleChunk

log = logging.getLogger("app.agents.summary")

MAX_RISKS = 12
SEVERITY = {"critical": 0, "high": 1, "unassessed": 2, "medium": 3, "low": 4}


def flagged(findings: list[Finding]) -> list[Finding]:
    """What the memo covers: every item that needed a decision, then medium ones, worst first."""
    rows = [f for f in findings if needs_approval(f.risk_level) or f.risk_level == "medium"]
    rows.sort(key=lambda f: (SEVERITY.get(f.risk_level, 9), f.clause_ordinal))
    must = sum(needs_approval(f.risk_level) for f in rows)
    return rows[: max(must, MAX_RISKS)]


def security_warning(review: Review) -> str | None:
    """One line for the memo when the document carried hidden text or instructions to the model."""
    doc = review.contract.document
    if doc is None:
        return None
    flags = flags_of(NormalisedDocument.model_validate(doc.normalised))
    if not flags:
        return None
    pages = sorted({f.page for f in flags if f.page})
    where = f" (page {', '.join(map(str, pages))})" if pages else ""
    return (
        f"Security warning: this file carries hidden text or instructions aimed at the reviewing "
        f"model{where}. They were not followed."
    )


class SummaryAgent:
    def __init__(self, llm: LLMClient, rules: dict[str, RuleChunk] | None = None) -> None:
        self.llm = llm
        self.role = llm.settings.summary_role
        self.rules = rules or {}

    def _title(self, rule_id: str | None) -> str | None:
        chunk = self.rules.get(rule_id or "")
        return chunk.title if chunk else None

    def _item(self, finding: Finding, heading: str | None) -> str:
        rule = f"{finding.rule_id} {self._title(finding.rule_id) or ''}".strip() if finding.rule_id else "-"
        return (
            f"Clause {finding.clause_ordinal} ({heading or finding.clause_type or 'untitled'})\n"
            f"Risk: {finding.risk_level}. Rule: {rule}\n"
            f"Why flagged: {finding.rationale}\n"
            f"Decision: {resolution(finding)}"
        )

    def _leaked(self, draft) -> str | None:  # type: ignore[no-untyped-def]
        issues = [r.issue for r in draft.risks]
        text = " ".join([draft.headline, draft.summary, draft.recommendation, *issues])
        return leaks(text, [rule.content for rule in self.rules.values()])

    def _draft(self, messages, schema):  # type: ignore[no-untyped-def]
        """The model's memo; asked again once if it repeats its instructions, then withheld."""
        for _ in range(2):
            draft, stats = self.llm.chat_structured(
                self.role,
                messages,
                schema,
                prompt_version=summary_v1.PROMPT_VERSION,
                temperature=0.0,
            )
            if not (why := self._leaked(draft)):
                return draft, stats
            log.warning("memo rejected: it repeated the %s", why)
        blank = {"headline": WITHHELD, "summary": WITHHELD, "recommendation": WITHHELD, "risks": []}
        return draft.model_copy(update=blank), stats

    def summarise(self, session: Session, review: Review) -> Memo:
        memo = self._write(session, review)
        if warning := security_warning(review):
            memo.summary = f"{warning} {memo.summary}"
        return memo

    def _write(self, _session: Session, review: Review) -> Memo:
        findings = flagged(list(review.findings))
        remaining = [item for f in review.findings if (item := open_item(f))]
        position = "Not ready to sign" if remaining else "Ready to sign"
        headings = {c.ordinal: c.heading for c in review.contract.clauses}
        if not findings:
            return Memo(
                headline=f"{position}: no clause was flagged against the playbook.",
                ready_to_sign=not remaining,
                highest_risk="low",
                summary=f"All {review.clause_count} clauses were assessed as low risk.",
                recommendation="No change is needed before signature.",
                key_risks=[],
                open_items=remaining,
                model=None,
                prompt_version=None,
            )

        draft, stats = self._draft(
            summary_v1.build_messages(
                review.contract.filename,
                position,
                remaining,
                [self._item(f, headings.get(f.clause_ordinal)) for f in findings],
            ),
            memo_schema([f.clause_ordinal for f in findings]),
        )
        issues = {r.clause: r.issue.strip() for r in draft.risks}
        return Memo(
            headline=f"{position}: {draft.headline.strip()}",
            ready_to_sign=not remaining,
            highest_risk=findings[0].risk_level,
            summary=draft.summary.strip(),
            recommendation=draft.recommendation.strip(),
            key_risks=[
                KeyRisk(
                    clause=f.clause_ordinal,
                    heading=headings.get(f.clause_ordinal),
                    rule_id=f.rule_id,
                    rule_title=self._title(f.rule_id),
                    risk_level=f.risk_level,
                    issue=issues.get(f.clause_ordinal) or f.rationale,
                    resolution=resolution(f),
                )
                for f in findings
            ],
            open_items=remaining,
            model=stats.model,
            prompt_version=summary_v1.PROMPT_VERSION,
        )
