"""The DOCX: memo first, then tracked changes that Word can accept or reject."""

import io
import uuid

from docx import Document
from docx.oxml.ns import qn
from fakes import make_contract
from fastapi.testclient import TestClient

from app.agents.redline.diff import word_diff
from app.db.models import Approval, ApprovalDecision, Clause, Finding, Redline, Review, ReviewStatus

CAP = "Liability is capped at one month of fees."
BETTER = "Liability is capped at twelve months of fees."
NOTICE = "We may tell you about breaches\x0bwhen convenient."
MEMO = {
    "headline": "Do not sign as drafted.",
    "highest_risk": "critical",
    "summary": "Two clauses are unacceptable.",
    "recommendation": "Send the redlines.",
    "key_risks": [
        {
            "clause": 2,
            "heading": "Liability",
            "rule_id": "LOL-01",
            "rule_title": "Cap",
            "risk_level": "high",
            "issue": "One month cap.",
            "resolution": "Approved.",
        }
    ],
    "open_items": ["Clause 3: the risk remains."],
}


def _finding(n: int, level: str, text: str, proposed: str | None, **approval) -> Finding:  # type: ignore[no-untyped-def]
    finding = Finding(clause_ordinal=n, risk_level=level, rule_id="LOL-01", rationale="why")
    if proposed:
        finding.redline = Redline(original_text=text, proposed_text=proposed, diff=word_diff(text, proposed))
    if approval:
        finding.approval = Approval(decided_by="priya", role="manager", **approval)
    return finding


def _seed(client: TestClient, status: ReviewStatus = ReviewStatus.done) -> uuid.UUID:
    texts = ["Notices go by email.", CAP, NOTICE, "Fees are due in 45 days.", "Audit once a year."]
    with client.app.state.session_factory() as s:
        contract = make_contract(s, filename="Acme Ünited.pdf")
        contract.clauses = [Clause(ordinal=n, text=t, heading=f"H{n}") for n, t in enumerate(texts, 1)]
        review = Review(
            id=uuid.uuid4(), contract=contract, status=status, memo=MEMO, clause_count=5, finding_count=4
        )
        findings = [
            _finding(1, "low", texts[0], None),
            _finding(2, "high", CAP, BETTER, decision=ApprovalDecision.approve),
            _finding(3, "critical", NOTICE, "Notice within 24 hours.", decision=ApprovalDecision.reject),
            _finding(4, "medium", texts[3], "Fees are due in 60 days."),
            _finding(
                5, "high", texts[4], None, decision=ApprovalDecision.edit, edited_text="Audit twice a year."
            ),
        ]
        for finding in findings:
            if finding.approval:
                finding.approval.review_id = review.id
        review.findings = findings
        s.add(review)
        s.commit()
        return review.id


def _changed(document, tag: str) -> str:  # type: ignore[no-untyped-def]
    text = "w:delText" if tag == "w:del" else "w:t"
    return "|".join(
        "".join(t.text for t in change.iter(qn(text))) for change in document.element.body.iter(qn(tag))
    )


def test_the_export_has_the_memo_and_tracked_changes(client: TestClient) -> None:
    review_id = _seed(client)

    response = client.get(f"/reviews/{review_id}/export.docx")

    assert response.status_code == 200
    assert "filename*=UTF-8''Acme%20%C3%9Cnited-redlines.docx" in response.headers["content-disposition"]
    document = Document(io.BytesIO(response.content))
    text = "\n".join(p.text for p in document.paragraphs)
    assert text.index("Risk memo") < text.index("Contract with redlines")
    assert MEMO["headline"] in text and "Clause 3: the risk remains." in text
    assert document.tables[0].rows[1].cells[2].text == "One month cap."

    # Approved (2), pending medium (4) and Manager-edited (5) are tracked; the rejected one (3) is not.
    assert _changed(document, "w:ins") == "twelve months|60|twice"
    assert _changed(document, "w:del") == "one month|45|once"
    changes = list(document.element.body.iter(qn("w:ins"))) + list(document.element.body.iter(qn("w:del")))
    assert {c.get(qn("w:author")) for c in changes} == {"Redline"}
    assert len({c.get(qn("w:id")) for c in changes}) == len(changes)
    comments = [c.text for c in document.comments]
    assert len(comments) == 4  # one per flagged clause
    assert any("Redline rejected by priya" in c for c in comments)

    [entry] = client.get(f"/reviews/{review_id}/audit").json()
    assert entry["action"] == "export.docx"


def test_only_a_finished_review_can_be_exported(client: TestClient) -> None:
    review_id = _seed(client, ReviewStatus.awaiting_approval)

    assert client.get(f"/reviews/{review_id}/export.docx").status_code == 409
    assert client.get(f"/reviews/{uuid.uuid4()}/export.docx").status_code == 404
