"""GET /playbook/search: rules for a query, behind sign-in (M08)."""

import pytest
from fakes import FakeRetriever
from fastapi.testclient import TestClient

from app.api import playbook


def test_search_returns_the_rules_with_their_text(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    retriever = FakeRetriever()
    monkeypatch.setattr(playbook, "build_retriever", lambda _settings: retriever)

    response = client.get(
        "/playbook/search", params={"query": "liability cap", "clause_type": "limitation_of_liability"}
    )

    assert response.status_code == 200
    assert [r["rule_id"] for r in response.json()] == ["LOL-01", "LOL-02", "LOL-03"]
    assert response.json()[0]["standard_position"]
    assert retriever.calls == [("liability cap", "limitation_of_liability")]


def test_search_needs_a_token_and_a_plain_clause_type(client: TestClient) -> None:
    bad = client.get("/playbook/search", params={"query": "cap", "clause_type": "x' or 1 eq 1"})
    anonymous = TestClient(client.app).get("/playbook/search", params={"query": "cap"})

    assert (bad.status_code, anonymous.status_code) == (422, 401)
