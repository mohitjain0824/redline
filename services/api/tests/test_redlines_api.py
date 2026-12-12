"""The Analyst's redline decisions: who and what may be decided, conflicts, and what follows from them."""

import io

import pytest
from docx import Document
from fakes import make_contract
from fastapi.testclient import TestClient

from app.agents.summary.resolution import decided_text, open_item, resolution
from app.db.models import Base, Clause, Finding, Redline, Review, ReviewStatus
from app.main import create_app
from app.settings import Settings

ANALYST = {"X-Dev-User": "arun", "X-Dev-Role": "analyst"}
FEES = "Fees are due in 45 days."


@pytest.fixture
def client(settings: Settings) -> TestClient:
    app = create_app(settings.model_copy(update={"dev_auth_enabled": True}))
    Base.metadata.create_all(app.state.engine)
    return TestClient(app)


def seed(client: TestClient, status: ReviewStatus = ReviewStatus.awaiting_approval) -> tuple[str, dict]:
    with client.app.state.session_factory() as s:
        contract = make_contract(s, filename="acme.pdf")
        contract.clauses = [Clause(ordinal=n, text=FEES, heading=f"H{n}") for n in (1, 2, 3)]
        review = Review(contract=contract, status=status, clause_count=3)
        medium = Finding(clause_ordinal=1, risk_level="medium", rule_id="PAY-01", rationale="r")
        medium.redline = Redline(
            original_text=FEES, proposed_text="Fees are due in 60 days.", model="m2", prompt_version="v1"
        )
        high = Finding(clause_ordinal=2, risk_level="high", rule_id="LOL-01", rationale="r")
        high.redline = Redline(original_text=FEES, proposed_text="x")
        undrafted = Finding(clause_ordinal=3, risk_level="medium", rule_id="PAY-01", rationale="r")
        undrafted.redline = Redline(original_text=FEES, error="no fallback")
        review.findings = [medium, high, undrafted]
        s.add(review)
        s.commit()
        return str(review.id), {f.clause_ordinal: str(f.id) for f in review.findings}


def put(client: TestClient, review: str, finding: str, decision: str, **body):  # type: ignore[no-untyped-def]
    url = f"/reviews/{review}/findings/{finding}/redline"
    return client.put(url, json={"decision": decision, **body}, headers=ANALYST)


def test_a_decision_is_stored_audited_and_streamed(client: TestClient) -> None:
    review, findings = seed(client)

    response = put(client, review, findings[1], "edited", edited_text="  Fees are due in 75 days. ")

    assert response.status_code == 200
    redline = response.json()["redline"]
    assert (redline["decision"], redline["edited_text"], redline["decided_by"]) == (
        "edited",
        "Fees are due in 75 days.",
        "arun",
    )
    [entry] = client.get(f"/reviews/{review}/audit").json()
    assert (entry["action"], entry["actor"], entry["model"]) == ("redline.edited", "arun", "m2")
    [event] = client.get(f"/reviews/{review}/events/log").json()
    assert (event["type"], event["data"]["decision"]) == ("redline.decided", "edited")


def test_a_stale_client_gets_the_current_decision_back(client: TestClient) -> None:
    review, findings = seed(client)
    first = put(client, review, findings[1], "accepted").json()["redline"]

    stale = put(client, review, findings[1], "rejected")

    assert stale.status_code == 409
    assert stale.json()["redline"]["decision"] == "accepted"
    again = put(client, review, findings[1], "rejected", expected_decided_at=first["decided_at"])
    assert (again.status_code, again.json()["redline"]["decision"]) == (200, "rejected")


def test_what_the_analyst_may_not_decide(client: TestClient) -> None:
    review, findings = seed(client)
    running, others = seed(client, ReviewStatus.running)

    assert put(client, review, findings[2], "accepted").status_code == 409  # the Manager's item
    assert put(client, review, findings[3], "accepted").status_code == 409  # nothing drafted
    assert put(client, review, findings[3], "rejected").status_code == 200
    assert put(client, running, others[1], "accepted").status_code == 409  # still being written
    assert put(client, running, findings[1], "accepted").status_code == 404  # another review's finding
    assert put(client, review, findings[1], "edited").status_code == 422
    assert put(client, review, findings[1], "accepted", edited_text="y").status_code == 422


@pytest.mark.parametrize(
    ("decision", "text", "expected", "still_open"),
    [
        ("accepted", None, "Fees are due in 60 days.", False),
        ("edited", "Fees are due in 75 days.", "Fees are due in 75 days.", False),
        ("rejected", None, None, True),
    ],
)
def test_the_memo_rules_and_the_docx_follow_the_decision(
    client: TestClient, decision: str, text: str | None, expected: str | None, still_open: bool
) -> None:
    review, findings = seed(client, ReviewStatus.done)
    body = {"edited_text": text} if text else {}
    assert put(client, review, findings[1], decision, **body).status_code == 200

    with client.app.state.session_factory() as s:
        finding = s.query(Finding).filter(Finding.clause_ordinal == 1).one()
        assert decided_text(finding) == expected
        assert "arun" in resolution(finding)
        assert bool(open_item(finding)) == still_open
    assert client.get(f"/reviews/{review}/events/log").json() == []  # the stream of a done review is over

    content = client.get(f"/reviews/{review}/export.docx").content
    inserted = "".join(
        t.text
        for change in Document(io.BytesIO(content)).element.body.iter()
        if change.tag.endswith("}ins")
        for t in change.iter()
        if t.tag.endswith("}t")
    )
    assert ("75" in inserted) == (decision == "edited")
    assert ("60" in inserted) == (decision == "accepted")


def test_the_contract_list_links_the_newest_review(client: TestClient) -> None:
    review, _ = seed(client, ReviewStatus.done)

    [row] = client.get("/contracts").json()

    assert (row["latest_review_id"], row["latest_review_status"]) == (review, "done")
