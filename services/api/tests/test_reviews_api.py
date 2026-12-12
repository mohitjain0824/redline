import uuid

from fakes import make_contract
from fastapi.testclient import TestClient

from app.agents.redline.diff import word_diff
from app.db import Contract, Finding, Redline, Review, ReviewStatus
from app.db.models import ContractStatus, Job, JobKind
from app.jobs import events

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


def test_create_review_queues_a_job_and_the_first_event(client: TestClient) -> None:
    with client.app.state.session_factory() as s:
        contract = make_contract(s)

    response = client.post("/reviews", json={"contract_id": str(contract.id)})

    assert response.status_code == 202
    review_id = uuid.UUID(response.json()["id"])
    assert response.json()["status"] == "queued"
    with client.app.state.session_factory() as s:
        job = s.query(Job).one()
        assert (job.kind, job.review_id) == (JobKind.review, review_id)
        assert [e.type for e in events.read_after(s, review_id)] == ["review.queued"]
    detail = client.get(f"/reviews/{review_id}").json()
    assert (detail["status"], detail["findings"], detail["pending_approvals"]) == ("queued", [], [])

    again = client.post("/reviews", json={"contract_id": str(contract.id)})
    assert again.status_code == 409 and str(review_id) in again.json()["detail"]


def test_create_review_refuses_unknown_and_failed_contracts(client: TestClient) -> None:
    assert client.post("/reviews", json={"contract_id": str(uuid.uuid4())}).status_code == 404
    with client.app.state.session_factory() as s:
        failed = make_contract(s, status=ContractStatus.failed, error="too many pages")
    response = client.post("/reviews", json={"contract_id": str(failed.id)})
    assert response.status_code == 409 and "too many pages" in response.json()["detail"]


def test_the_event_log_is_read_from_a_position(client: TestClient) -> None:
    review_id = _seed(client)
    for name in ("review.queued", "review.started", "review.done"):
        events.emit(client.app.state.session_factory, review_id, name, {"n": name})

    body = client.get(f"/reviews/{review_id}/events/log", params={"after": 1}).json()

    assert [(e["seq"], e["type"]) for e in body] == [(2, "review.started"), (3, "review.done")]
    assert body[0]["data"] == {"n": "review.started"} and body[0]["at"].endswith(("Z", "+00:00"))
    assert client.get(f"/reviews/{uuid.uuid4()}/events/log").status_code == 404
