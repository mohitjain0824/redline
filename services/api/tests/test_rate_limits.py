"""Per-user limits on upload, review and chat (M08)."""

from fakes import bearer
from fastapi.testclient import TestClient

from app.auth.limits import RateLimiter
from app.db.models import Contract, ContractStatus
from app.guardrails.rate_limits import RateLimits

PDF = ("contract.pdf", b"%PDF-1.7 test", "application/pdf")


def small_limits(client: TestClient, clock=lambda: 0.0) -> None:
    client.app.state.limits = RateLimits(
        upload=RateLimiter(2, 60.0, clock),
        review=RateLimiter(1, 60.0, clock),
        chat=RateLimiter(6, 60.0, clock),
        search=RateLimiter(6, 60.0, clock),
    )


def upload(client: TestClient):
    return client.post("/contracts", files={"file": PDF})


def test_uploads_are_limited_per_user_and_reopen_after_a_minute(client: TestClient) -> None:
    now = [0.0]
    small_limits(client, clock=lambda: now[0])

    assert [upload(client).status_code for _ in range(2)] == [201, 201]
    limited = upload(client)

    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) == 61
    manager = TestClient(client.app, headers=bearer(client.app, "manager"))
    assert upload(manager).status_code == 201
    now[0] = 61.0
    assert upload(client).status_code == 201


def test_starting_reviews_is_limited(client: TestClient) -> None:
    small_limits(client)
    ids = [upload(client).json()["id"] for _ in range(2)]
    with client.app.state.session_factory() as session:
        for contract in session.query(Contract):
            contract.status = ContractStatus.ready
        session.commit()

    first = client.post("/reviews", json={"contract_id": ids[0]})
    second = client.post("/reviews", json={"contract_id": ids[1]})

    assert first.status_code == 202
    assert second.status_code == 429 and "retry-after" in second.headers


def test_the_default_limits(client: TestClient) -> None:
    limits = client.app.state.limits

    assert (limits.upload.limit, limits.review.limit, limits.chat.limit) == (20, 20, 6)
