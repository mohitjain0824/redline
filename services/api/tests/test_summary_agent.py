"""The memo: the model writes prose; rules, risk levels and decisions come from the database."""

import json
import uuid

from fakes import ScriptedChat, chat_response, make_contract, scripted_llm

from app.agents.summary import SummaryAgent
from app.db.models import Approval, ApprovalDecision, Clause, Finding, Redline, Review
from app.rag.chunks import chunks_by_id
from app.settings import Settings


def _approval(decision: ApprovalDecision, **kwargs) -> Approval:
    return Approval(decision=decision, decided_by="priya", role="manager", **kwargs)


def _review(session, *findings: Finding) -> Review:
    contract = make_contract(session, filename="acme.pdf")
    contract.clauses = [
        Clause(ordinal=f.clause_ordinal, text="t", heading=f"H{f.clause_ordinal}") for f in findings
    ]
    review = Review(id=uuid.uuid4(), contract=contract, clause_count=len(findings))
    for f in findings:
        if f.approval:
            f.approval.review_id = review.id
    review.findings = list(findings)
    session.add(review)
    session.commit()
    return review


def test_the_memo_takes_facts_from_the_review_and_prose_from_the_model(
    session_factory, settings: Settings
) -> None:
    reply = {
        "headline": "Do not sign as drafted.",
        "summary": "Liability and data exposure.",
        "risks": [{"clause": 2, "issue": "Damages are capped at one month."}],
        "recommendation": "Send the redlines to the vendor.",
    }
    script = ScriptedChat(chat_response(json.dumps(reply)))
    agent = SummaryAgent(scripted_llm(settings, script), chunks_by_id())
    low = Finding(clause_ordinal=1, risk_level="low", rationale="fine")
    high = Finding(clause_ordinal=2, risk_level="high", rule_id="LOL-01", rationale="one month cap")
    high.redline = Redline(original_text="a", proposed_text="b", verified=True)
    high.approval = _approval(ApprovalDecision.approve)
    critical = Finding(clause_ordinal=3, risk_level="critical", rule_id="DPR-01", rationale="no notice")
    critical.approval = _approval(ApprovalDecision.reject, comment="vendor refused")
    medium = Finding(clause_ordinal=4, risk_level="medium", rule_id="PAY-01", rationale="45 days")
    medium.redline = Redline(original_text="a", proposed_text="c")

    with session_factory() as session:
        memo = agent.summarise(session, _review(session, low, high, critical, medium))

    # Items are open, so code says "not ready" whatever the model writes.
    assert memo.headline == "Not ready to sign: Do not sign as drafted." and not memo.ready_to_sign
    assert memo.highest_risk == "critical"
    assert [(r.clause, r.risk_level, r.rule_id) for r in memo.key_risks] == [
        (3, "critical", "DPR-01"),
        (2, "high", "LOL-01"),
        (4, "medium", "PAY-01"),
    ]
    assert memo.key_risks[1].issue == "Damages are capped at one month."
    assert memo.key_risks[1].resolution == "Approved by priya: the redline replaces the clause."
    assert memo.key_risks[0].issue == "no notice"  # the model skipped it: the rationale stands in
    assert "vendor's clause stays. Comment: vendor refused" in memo.key_risks[0].resolution
    assert memo.key_risks[1].rule_title
    assert memo.open_items == [
        "Clause 3: the critical risk remains, as the redline was rejected.",
        "Clause 4: the proposed redline awaits the Analyst.",
    ]
    assert (memo.model, memo.prompt_version) == ("mistral-large-3", "summary_v1")

    [body] = script.bodies
    assert body["model"] == "main-deployment" and body["temperature"] == 0
    user = body["messages"][1]["content"]
    assert "Signing position: Not ready to sign" in user and "Open items:\n- Clause 3" in user
    assert "Contract: acme.pdf" in user and "Clause 3 (H3)" in user and "Clause 1 (" not in user
    allowed = body["response_format"]["json_schema"]["schema"]["$defs"]["MemoRisk"]["properties"]["clause"]
    assert sorted(allowed["enum"]) == [2, 3, 4]


def test_a_clean_contract_needs_no_model_call(session_factory, settings: Settings) -> None:
    script = ScriptedChat()
    agent = SummaryAgent(scripted_llm(settings, script))
    with session_factory() as session:
        memo = agent.summarise(
            session, _review(session, Finding(clause_ordinal=1, risk_level="low", rationale="ok"))
        )
    assert memo.highest_risk == "low" and memo.key_risks == [] and script.bodies == []
    assert memo.ready_to_sign and memo.headline.startswith("Ready to sign:")
