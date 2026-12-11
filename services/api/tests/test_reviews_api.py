import uuid

from fastapi.testclient import TestClient

from app.agents.redline.diff import word_diff
from app.db import Contract, Finding, Redline, Review, ReviewStatus

ORIGINAL = "liability is capped at one month of fees"
PROPOSED = "liability is capped at twelve months of fees"


def _seed(client: TestClient) -> uuid.UUID:
    with client.app.state.session_factory() as s:
        contract = Contract(
            filename="a.pdf", content_type="application/pdf", sha256="0" * 64, size_bytes=1, storage_path="a"
        )
        review = Review(
            contract=contract,
            status=ReviewStatus.done,
            usage={
                "compliance_v1": {
                    "calls": 2,
                    "prompt_tokens": 20,
                    "completion_tokens": 4,
                    "cost_usd": 0.01,
                    "models": ["m"],
                }
            },
        )
        risky = Finding(clause_ordinal=1, risk_level="high", rule_id="LOL-01", rationale="one month")
        risky.redline = Redline(
            rule_id="LOL-01",
            original_text=ORIGINAL,
            proposed_text=PROPOSED,
            diff=word_diff(ORIGINAL, PROPOSED),
            rounds=1,
            verified=True,
            verifier_risk_level="low",
        )
        review.findings = [
            risky,
            Finding(clause_ordinal=2, risk_level="low", rule_id=None, rationale="boilerplate"),
        ]
        s.add(review)
        s.commit()
        return review.id


def test_review_detail_has_rule_text_redline_and_diff(client: TestClient) -> None:
    body = client.get(f"/reviews/{_seed(client)}").json()

    assert body["status"] == "done"
    assert body["usage"]["compliance_v1"]["calls"] == 2
    risky, low = body["findings"]
    assert risky["rule"]["rule_id"] == "LOL-01"
    assert "twelve months" in risky["rule"]["standard_position"]
    red = risky["redline"]
    assert (red["verified"], red["rounds"], red["decision"]) == (True, 1, None)
    assert {"op": "delete", "text": "one month"} in red["diff"]
    assert {"op": "insert", "text": "twelve months"} in red["diff"]
    assert low["rule"] is None and low["redline"] is None


def test_unknown_review_is_404(client: TestClient) -> None:
    assert client.get(f"/reviews/{uuid.uuid4()}").status_code == 404
