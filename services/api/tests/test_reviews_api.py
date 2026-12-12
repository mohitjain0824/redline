import threading
import uuid
from pathlib import Path

import pytest
from fakes import make_contract, signed_in
from fastapi.testclient import TestClient

from app import audit
from app.agents.redline.diff import word_diff
from app.api import reviews_events
from app.db import Contract, Finding, Redline, Review, ReviewStatus
from app.db.models import Base, ContractStatus, Job, JobKind
from app.jobs import events
from app.main import create_app
from app.settings import Settings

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


def _log(client: TestClient, review_id: uuid.UUID, *types: str) -> None:
    for name in types:
        events.emit(client.app.state.session_factory, review_id, name)


def _ids(body: str) -> list[int]:
    return [int(line.removeprefix("id: ")) for line in body.splitlines() if line.startswith("id: ")]


def test_the_stream_resumes_after_the_last_event_seen(client: TestClient) -> None:
    review_id = _seed(client)
    _log(client, review_id, "review.queued", "review.started", "clause.assessed", "review.done")
    url = f"/reviews/{review_id}/events"

    whole = client.get(url)
    assert whole.headers["content-type"].startswith("text/event-stream")
    assert _ids(whole.text) == [1, 2, 3, 4] and '"type":"review.done"' in whole.text

    assert _ids(client.get(url, headers={"Last-Event-ID": "2"}).text) == [3, 4]
    assert _ids(client.get(url, params={"last_event_id": 3}).text) == [4]
    # the newer of the two wins: a reconnecting EventSource keeps its old URL
    assert _ids(client.get(url, params={"last_event_id": 1}, headers={"Last-Event-ID": "3"}).text) == [4]
    assert client.get(url, params={"last_event_id": 4}).status_code == 204
    assert client.get(f"/reviews/{uuid.uuid4()}/events").status_code == 404


def test_the_stream_follows_a_running_review_until_it_ends(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reviews_events, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(reviews_events, "HEARTBEAT_SECONDS", 0.1)
    url = f"sqlite:///{(tmp_path / 'stream.db').as_posix()}"
    app = create_app(settings.model_copy(update={"database_url_override": url}))
    Base.metadata.create_all(app.state.engine)
    client = signed_in(app)
    with app.state.session_factory() as s:
        review = Review(contract=make_contract(s), status=ReviewStatus.running)
        s.add(review)
        s.commit()
        review_id = review.id
    _log(client, review_id, "review.started")
    later = threading.Timer(0.4, _log, args=(client, review_id, "clause.assessed", "review.done"))
    later.start()

    body = client.get(f"/reviews/{review_id}/events").text

    later.join()
    assert _ids(body) == [1, 2, 3]
    assert ": keep-alive" in body


def test_cancel_stops_the_review_and_its_queued_job(client: TestClient) -> None:
    with client.app.state.session_factory() as s:
        contract = make_contract(s)
    review_id = client.post("/reviews", json={"contract_id": str(contract.id)}).json()["id"]

    response = client.post(f"/reviews/{review_id}/cancel")

    assert response.status_code == 200 and response.json()["status"] == "cancelled"
    with client.app.state.session_factory() as s:
        assert s.query(Job).one().state == "cancelled"
        assert [e.type for e in events.read_after(s, uuid.UUID(review_id))] == [
            "review.queued",
            "review.cancelled",
        ]
        assert [a.action for a in audit.for_review(s, uuid.UUID(review_id))] == [
            "review.requested",
            "review.cancelled",
        ]
    assert client.post(f"/reviews/{review_id}/cancel").status_code == 409
    assert client.post(f"/reviews/{uuid.uuid4()}/cancel").status_code == 404
