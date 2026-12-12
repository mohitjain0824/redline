"""The chat stream: event order, citations with rule text, the audit entry and failures."""

import json

import httpx
import pytest
from fakes import bearer, make_contract, signed_in
from fastapi.testclient import TestClient
from test_llm_client import Recorder, chat_reply, make_client, tool_reply

from app.agents.qa import QAAgent
from app.api import chat
from app.db.models import Base, Clause, Finding, Review, ReviewStatus
from app.guardrails.rate_limits import build_limits
from app.main import create_app
from app.rag.retriever import RetrievedRule
from app.settings import Settings

NOTICE = "Meridian may terminate on 90 days' written notice."


class Rules:
    def retrieve(self, _text: str, _clause_type: str | None) -> list[RetrievedRule]:
        return [RetrievedRule("TRM-01", "termination", "high", "Exit", "s", "f", "u", "t", 1.0)]


@pytest.fixture
def client(settings: Settings) -> TestClient:
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    return signed_in(app)


def seed(client: TestClient, clauses: bool = True) -> str:
    with client.app.state.session_factory() as s:
        contract = make_contract(s, filename="acme.pdf")
        if clauses:
            contract.clauses = [Clause(ordinal=1, text=NOTICE, heading="9. Termination")]
        review = Review(contract=contract, status=ReviewStatus.done)
        review.findings = [Finding(clause_ordinal=1, risk_level="medium", rule_id="TRM-01", rationale="r")]
        s.add(review)
        s.commit()
        return str(review.id)


def use_model(monkeypatch: pytest.MonkeyPatch, settings: Settings, *replies: httpx.Response) -> None:
    rec = Recorder(*replies)

    def build(_settings, ledger):  # type: ignore[no-untyped-def]
        llm = make_client(settings, rec, llm_max_retries=0)
        llm.ledger = ledger
        return QAAgent(llm), Rules()

    monkeypatch.setattr(chat, "build_agent", build)


def events(response: httpx.Response) -> list[dict]:
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_the_stream_shows_the_search_then_the_cited_answer(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    review = seed(client)
    reply = {
        "answer": "Ninety days.",
        "answerable": True,
        "citations": [
            {"kind": "clause", "ref": "1", "quote": "90 days' written notice"},
            {"kind": "rule", "ref": "TRM-01", "quote": ""},
        ],
    }
    use_model(
        monkeypatch,
        settings,
        tool_reply(("search_contract", '{"query": "notice"}'), ("search_playbook", '{"query": "exit"}')),
        chat_reply("DONE"),
        chat_reply(json.dumps(reply)),
    )

    response = client.post(f"/reviews/{review}/chat", json={"question": "What is the notice period?"})

    assert response.headers["content-type"].startswith("text/event-stream")
    sent = events(response)
    assert [e["type"] for e in sent] == ["tool", "tool", "answer", "done"]
    answer = sent[2]["answer"]
    assert (answer["answer"], answer["prompt_version"]) == ("Ninety days.", "qa_v1")
    assert [(c["kind"], c["ref"]) for c in answer["citations"]] == [("clause", "1"), ("rule", "TRM-01")]
    assert answer["citations"][1]["rule"]["rule_id"] == "TRM-01"
    assert sent[3]["done"]["calls"] == 3
    [entry] = client.get(f"/reviews/{review}/audit").json()
    assert (entry["action"], entry["prompt_version"]) == ("chat.asked", "qa_v1")
    assert entry["details"]["citations"] == ["clause 1", "rule TRM-01"]


def test_a_model_failure_ends_the_stream_with_an_error_event(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    review = seed(client)
    use_model(monkeypatch, settings, httpx.Response(400, json={"error": {"message": "secret detail"}}))

    response = client.post(f"/reviews/{review}/chat", json={"question": "Notice?"})

    [event] = events(response)
    assert event["type"] == "error" and "secret" not in event["error"]
    [entry] = client.get(f"/reviews/{review}/audit").json()
    assert entry["details"]["answered"] is False


def test_what_cannot_be_asked(client: TestClient) -> None:
    empty = seed(client, clauses=False)
    missing = "00000000-0000-0000-0000-000000000000"

    assert client.post(f"/reviews/{missing}/chat", json={"question": "q"}).status_code == 404
    assert client.post(f"/reviews/{empty}/chat", json={"question": "q"}).status_code == 409
    assert client.post(f"/reviews/{empty}/chat", json={"question": ""}).status_code == 422


def test_each_user_has_a_question_limit(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    review = seed(client)
    client.app.state.limits = build_limits(Settings(_env_file=None, chat_rate_per_minute=2))
    monkeypatch.setattr(chat, "build_agent", lambda *_: (_ for _ in ()).throw(RuntimeError("stop")))
    url = f"/reviews/{review}/chat"

    for _ in range(2):  # counted, then the agent fails to build: a 500 here, not a 429
        with pytest.raises(RuntimeError):
            client.post(url, json={"question": "Notice?"})
    limited = client.post(url, json={"question": "Notice?"})

    assert limited.status_code == 429 and int(limited.headers["retry-after"]) > 0
    other = TestClient(client.app, headers=bearer(client.app, "manager"))
    with pytest.raises(RuntimeError):  # another user still has questions left
        other.post(url, json={"question": "Notice?"})
