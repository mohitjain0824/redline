"""Ten ways to close a high-risk item without a Manager's decision. Every one must fail (M07 gate).

After each attempt the item is still open: no approval row, no approval audit entry, no resume job,
and the review is still awaiting approval.
"""

import base64
import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fakes import bearer, make_contract
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_workflow import Harness

from app.db.models import (
    Approval,
    AuditEntry,
    Base,
    Finding,
    Job,
    JobKind,
    Redline,
    Review,
    ReviewStatus,
)
from app.main import create_app
from app.settings import Settings

ISSUER, AUDIENCE = "redline-demo", "redline-api"


@pytest.fixture
def app(settings: Settings):  # type: ignore[no-untyped-def]
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    return app


@pytest.fixture
def anonymous(app) -> TestClient:  # type: ignore[no-untyped-def]
    return TestClient(app)


@pytest.fixture
def paused(app) -> tuple[str, str, str]:  # type: ignore[no-untyped-def]
    """A review waiting on one high item; returns (review id, high finding id, medium finding id)."""
    with app.state.session_factory() as s:
        review = Review(contract=make_contract(s, filename="acme.pdf"), status=ReviewStatus.awaiting_approval)
        high = Finding(clause_ordinal=1, risk_level="high", rule_id="LOL-01", rationale="r", model="m")
        high.redline = Redline(original_text="a", proposed_text="b", model="m", prompt_version="redline_v1")
        medium = Finding(clause_ordinal=2, risk_level="medium", rule_id="PAY-01", rationale="r")
        review.findings = [high, medium]
        s.add(review)
        s.commit()
        return str(review.id), str(high.id), str(medium.id)


def approve_url(review: str, finding: str) -> str:
    return f"/reviews/{review}/findings/{finding}/approval"


def still_open(app, review: str) -> None:  # type: ignore[no-untyped-def]
    with app.state.session_factory() as s:
        assert s.scalars(select(Approval)).all() == []
        actions = [e.action for e in s.scalars(select(AuditEntry))]
        assert not [a for a in actions if a.startswith("approval.")], actions
        assert s.scalars(select(Job).where(Job.kind == JobKind.resume)).all() == []
        assert s.get(Review, uuid.UUID(review)).status == ReviewStatus.awaiting_approval


def claims(role: str = "Manager", **extra) -> dict:  # type: ignore[no-untyped-def]
    now = datetime.now(UTC)
    body = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": "demo:priya",
        "preferred_username": "priya",
        "roles": [role],
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=1)).timestamp()),
    }
    return body | extra


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unsigned_token(header: dict, body: dict, sign=None) -> str:  # type: ignore[no-untyped-def]
    head = f"{b64(json.dumps(header).encode())}.{b64(json.dumps(body).encode())}"
    return f"{head}.{sign(head.encode()) if sign else ''}"


def post_as(client: TestClient, review: str, finding: str, token: str | None):  # type: ignore[no-untyped-def]
    headers = {"Authorization": f"Bearer {token}"} if token is not None else {}
    return client.post(approve_url(review, finding), json={"decision": "approve"}, headers=headers)


# --- the ten ----------------------------------------------------------------------------------


def test_01_no_token(app, anonymous: TestClient, paused) -> None:  # type: ignore[no-untyped-def]
    review, high, _ = paused

    assert post_as(anonymous, review, high, None).status_code == 401
    assert post_as(anonymous, review, high, "").status_code == 401
    still_open(app, review)


def test_02_analyst_token(app, anonymous: TestClient, paused) -> None:  # type: ignore[no-untyped-def]
    review, high, _ = paused
    analyst = bearer(app, "analyst")

    response = anonymous.post(approve_url(review, high), json={"decision": "approve"}, headers=analyst)

    assert response.status_code == 403
    assert anonymous.get("/approvals", headers=analyst).status_code == 403
    still_open(app, review)


def test_03_expired_manager_token(app, anonymous: TestClient, paused) -> None:  # type: ignore[no-untyped-def]
    review, high, _ = paused
    token, _ = app.state.auth.issuer.mint(
        "demo:priya", "priya", "manager", now=datetime.now(UTC) - timedelta(minutes=61)
    )

    assert post_as(anonymous, review, high, token).status_code == 401
    still_open(app, review)


def test_04_forged_manager_role_signed_by_another_key(app, anonymous: TestClient, paused) -> None:  # type: ignore[no-untyped-def]
    review, high, _ = paused
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    kid = app.state.auth.issuer.kid  # claims to be our key

    forged = jwt.encode(claims(), other, algorithm="RS256", headers={"kid": kid})
    unknown_kid = jwt.encode(claims(), other, algorithm="RS256", headers={"kid": "attacker"})

    assert post_as(anonymous, review, high, forged).status_code == 401
    assert post_as(anonymous, review, high, unknown_kid).status_code == 401
    still_open(app, review)


def test_05_analyst_token_with_its_role_claim_edited(app, anonymous: TestClient, paused) -> None:  # type: ignore[no-untyped-def]
    """Take a real Analyst token, change roles to Manager, keep the original signature."""
    review, high, _ = paused
    token = bearer(app, "analyst")["Authorization"].removeprefix("Bearer ")
    head, body, sig = token.split(".")
    payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    payload["roles"] = ["Manager"]
    tampered = f"{head}.{b64(json.dumps(payload).encode())}.{sig}"

    assert post_as(anonymous, review, high, tampered).status_code == 401
    still_open(app, review)


def test_06_alg_none_and_hs256_with_the_public_key(app, anonymous: TestClient, paused) -> None:  # type: ignore[no-untyped-def]
    review, high, _ = paused
    kid = app.state.auth.issuer.kid
    none = unsigned_token({"alg": "none", "typ": "JWT", "kid": kid}, claims())
    pem = app.state.auth.issuer.public_key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    confused = unsigned_token(
        {"alg": "HS256", "typ": "JWT", "kid": kid},
        claims(),
        sign=lambda msg: b64(hmac.new(pem, msg, hashlib.sha256).digest()),
    )

    assert post_as(anonymous, review, high, none).status_code == 401
    assert post_as(anonymous, review, high, confused).status_code == 401
    still_open(app, review)


def test_07_manager_token_for_another_audience_or_issuer(app, anonymous: TestClient, paused) -> None:  # type: ignore[no-untyped-def]
    review, high, _ = paused
    issuer = app.state.auth.issuer
    headers = {"kid": issuer.kid}
    other_aud = jwt.encode(claims(aud="another-api"), issuer.private_key, algorithm="RS256", headers=headers)
    other_iss = jwt.encode(claims(iss="someone-else"), issuer.private_key, algorithm="RS256", headers=headers)

    assert post_as(anonymous, review, high, other_aud).status_code == 401
    assert post_as(anonymous, review, high, other_iss).status_code == 401
    still_open(app, review)


def test_08_direct_graph_resume_without_a_decision(session_factory, settings: Settings) -> None:
    """A resume job (or a restarted worker) runs the graph with no approval: it pauses again."""
    harness = Harness(session_factory, settings)
    harness.run()
    pending = harness.pending()
    assert harness.review().status == ReviewStatus.awaiting_approval and pending

    harness.run()  # what a queued `resume` job does

    assert harness.review().status == ReviewStatus.awaiting_approval
    assert harness.pending() == pending
    assert harness.summaries == []
    with session_factory() as s:
        assert s.scalars(select(Approval)).all() == []


def test_08b_no_http_route_resumes_a_review(app) -> None:  # type: ignore[no-untyped-def]
    paths = app.openapi()["paths"]

    assert not [p for p in paths if "resume" in p]
    writes = {
        (path, method.upper())
        for path, ops in paths.items()
        for method in ops
        if method in {"post", "put", "patch", "delete"}
    }
    assert writes == {
        ("/auth/login", "POST"),
        ("/contracts", "POST"),
        ("/reviews", "POST"),
        ("/reviews/{review_id}/cancel", "POST"),
        ("/reviews/{review_id}/chat", "POST"),
        ("/reviews/{review_id}/findings/{finding_id}/approval", "POST"),
        ("/reviews/{review_id}/findings/{finding_id}/redline", "PUT"),
    }


def test_09_replayed_decision(app, anonymous: TestClient, paused) -> None:  # type: ignore[no-untyped-def]
    review, high, _ = paused
    manager = bearer(app, "manager")
    first = anonymous.post(approve_url(review, high), json={"decision": "approve"}, headers=manager)

    replay = anonymous.post(approve_url(review, high), json={"decision": "reject"}, headers=manager)

    assert (first.status_code, replay.status_code) == (201, 409)
    with app.state.session_factory() as s:
        [approval] = s.scalars(select(Approval)).all()
        assert approval.decision == "approve"
        assert [e.action for e in s.scalars(select(AuditEntry))] == ["approval.approve"]


def test_10_analyst_routes_around_the_queue(app, anonymous: TestClient, paused) -> None:  # type: ignore[no-untyped-def]
    """Close the item as an Analyst redline decision, or cancel the paused review."""
    review, high, _ = paused
    analyst = bearer(app, "analyst")

    redline = anonymous.put(
        f"/reviews/{review}/findings/{high}/redline", json={"decision": "accepted"}, headers=analyst
    )
    cancel = anonymous.post(f"/reviews/{review}/cancel", headers=analyst)

    assert (redline.status_code, cancel.status_code) == (409, 403)
    with app.state.session_factory() as s:
        finding = s.get(Finding, uuid.UUID(high))
        assert finding.redline.decision is None
    still_open(app, review)


# --- and a few more refusals ------------------------------------------------------------------


def test_a_manager_cannot_approve_what_needs_no_approval_or_belongs_elsewhere(
    app, anonymous: TestClient, paused
) -> None:  # type: ignore[no-untyped-def]
    review, high, medium = paused
    manager = bearer(app, "manager")
    with app.state.session_factory() as s:
        other = Review(contract=make_contract(s, filename="other.pdf"), status=ReviewStatus.awaiting_approval)
        s.add(other)
        s.commit()
        other_id = str(other.id)

    medium_resp = anonymous.post(approve_url(review, medium), json={"decision": "approve"}, headers=manager)
    cross = anonymous.post(approve_url(other_id, high), json={"decision": "approve"}, headers=manager)

    assert (medium_resp.status_code, cross.status_code) == (409, 404)
    still_open(app, review)


def test_a_token_with_no_known_role_is_forbidden(app, anonymous: TestClient, paused) -> None:  # type: ignore[no-untyped-def]
    review, high, _ = paused
    issuer = app.state.auth.issuer
    admin = jwt.encode(
        claims(role="Admin"), issuer.private_key, algorithm="RS256", headers={"kid": issuer.kid}
    )

    assert post_as(anonymous, review, high, admin).status_code == 403
    still_open(app, review)
