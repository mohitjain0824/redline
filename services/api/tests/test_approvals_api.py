"""The approval queue: who may decide, what is refused, and what a decision records."""

import uuid

import pytest
from fakes import make_contract
from fastapi.testclient import TestClient

from app.db.models import Base, Finding, Job, JobKind, Redline, Review, ReviewStatus
from app.main import create_app
from app.settings import Settings

MANAGER = {"X-Dev-User": "priya", "X-Dev-Role": "manager"}


@pytest.fixture
def client(settings: Settings) -> TestClient:
    app = create_app(settings.model_copy(update={"dev_auth_enabled": True}))
    Base.metadata.create_all(app.state.engine)
    return TestClient(app)


def seed(client: TestClient, status: ReviewStatus = ReviewStatus.awaiting_approval) -> tuple[str, dict]:
    with client.app.state.session_factory() as s:
        review = Review(contract=make_contract(s, filename="acme.pdf"), status=status)
        high = Finding(clause_ordinal=1, risk_level="high", rule_id="LOL-01", rationale="r", model="m1")
        high.redline = Redline(original_text="a", proposed_text="b", model="m2", prompt_version="redline_v1")
        review.findings = [
            high,
            Finding(clause_ordinal=2, risk_level="critical", rule_id="DPR-01", rationale="r"),
            Finding(clause_ordinal=3, risk_level="medium", rule_id="PAY-01", rationale="r"),
        ]
        s.add(review)
        s.commit()
        return str(review.id), {f.clause_ordinal: str(f.id) for f in review.findings}


def decide(client: TestClient, review: str, finding: str, headers=MANAGER, **body):  # type: ignore[no-untyped-def]
    url = f"/reviews/{review}/findings/{finding}/approval"
    return client.post(url, json={"decision": "approve", **body}, headers=headers)


def test_the_queue_lists_undecided_high_risk_items(client: TestClient) -> None:
    review, findings = seed(client)
    seed(client, ReviewStatus.running)  # not paused: not in the queue

    queue = client.get("/approvals").json()

    assert [(i["review_id"], i["finding"]["clause_ordinal"], i["filename"]) for i in queue] == [
        (review, 1, "acme.pdf"),
        (review, 2, "acme.pdf"),
    ]
    assert queue[0]["finding"]["redline"]["proposed_text"] == "b"
    assert client.get(f"/reviews/{review}").json()["pending_approvals"] == [findings[1], findings[2]]


def test_a_decision_is_recorded_audited_and_resumes_the_review(client: TestClient) -> None:
    review, findings = seed(client)

    response = decide(
        client, review, findings[1], decision="edit", edited_text="  12 months  ", comment="tighten"
    )

    assert response.status_code == 201
    assert (response.json()["decided_by"], response.json()["remaining"]) == ("priya", 1)
    detail = client.get(f"/reviews/{review}").json()
    approval = detail["findings"][0]["approval"]
    assert (approval["decision"], approval["edited_text"]) == ("edit", "12 months")
    assert detail["pending_approvals"] == [findings[2]]
    [entry] = client.get(f"/reviews/{review}/audit").json()
    assert (entry["actor"], entry["role"], entry["action"], entry["target_id"]) == (
        "priya",
        "manager",
        "approval.edit",
        findings[1],
    )
    assert (entry["model"], entry["prompt_version"]) == ("m2", "redline_v1")
    [event] = client.get(f"/reviews/{review}/events/log").json()
    assert event["type"] == "approval.decided" and event["data"]["remaining"] == 1
    with client.app.state.session_factory() as s:
        job = s.query(Job).one()
        assert (job.kind, str(job.review_id)) == (JobKind.resume, review)

    assert decide(client, review, findings[1], decision="reject").status_code == 409


def test_only_a_manager_decides(client: TestClient) -> None:
    review, findings = seed(client)

    assert decide(client, review, findings[1], headers={}).status_code == 403
    assert decide(client, review, findings[1], headers={"X-Dev-Role": "analyst"}).status_code == 403
    assert decide(client, review, findings[1], headers={"X-Dev-Role": "admin"}).status_code == 400
    assert client.get(f"/reviews/{review}/audit").json() == []


def test_the_dev_headers_are_ignored_unless_enabled(settings: Settings) -> None:
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    client = TestClient(app)
    review, findings = seed(client)

    assert decide(client, review, findings[1]).status_code == 403


def test_refused_decisions(client: TestClient) -> None:
    review, findings = seed(client)
    running, others = seed(client, ReviewStatus.running)

    assert decide(client, review, findings[3]).status_code == 409  # medium needs no approval
    assert decide(client, running, others[1]).status_code == 409  # not paused
    assert decide(client, review, others[1]).status_code == 404  # another review's finding
    assert decide(client, review, str(uuid.uuid4())).status_code == 404
    assert decide(client, review, findings[1], decision="edit").status_code == 422
    assert decide(client, review, findings[1], edited_text="x").status_code == 422
