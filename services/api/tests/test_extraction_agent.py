import json
import logging

import httpx
import pytest
from fakes import layout_result

from app.agents.extraction import ExtractionAgent, save
from app.agents.extraction.schemas import ClauseClassification, KeyFields
from app.db.models import Contract
from app.ingest.normalise import normalise
from app.llm.client import LLMClient
from app.settings import Settings

DOC = normalise(
    layout_result(
        [
            ("STATEMENT OF WORK", "title", 1),
            ("Made on 1 January 2027 between Meridian Bank and Brightwater Software Ltd.", None, 1),
            ("1. Charges", "sectionHeading", 1),
            ("Meridian shall pay fees of USD 1,160,000 per year.", None, 1),
            ("2. Liability", "sectionHeading", 2),
            ("Liability is capped at 12 months of fees.", None, 2),
        ]
    ),
    source="sow.pdf",
    sha256="x",
    fmt="pdf",
    parser="t",
)

KEY_FIELDS = {
    "doc_type": "SOW",
    "parties": ["Meridian Bank", "Brightwater Software Ltd"],
    "effective_date": "2027-01-01",
    "term": "24 months",
    "renewal": "none",
    "notice_period": None,
    "fees": "USD 1,160,000 per year",
    "liability_cap": "12 months of fees",
}
CLASSIFIED = {
    "clauses": [
        {"id": "c1", "clause_type": "payment_terms"},
        {"id": "c2", "clause_type": "limitation_of_liability"},
    ]
}


def reply(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "x",
            "object": "chat.completion",
            "created": 0,
            "model": "gpt-oss-120b",
            "choices": [
                {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
            ],
            "usage": {"prompt_tokens": 50, "completion_tokens": 10, "total_tokens": 60},
        },
    )


class Scripted:
    def __init__(self, *responses: httpx.Response) -> None:
        self.responses = list(responses)
        self.bodies: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        return self.responses.pop(0)


def agent(settings: Settings, script: Scripted) -> ExtractionAgent:
    http = httpx.Client(transport=httpx.MockTransport(script))
    s = settings.model_copy(update={"model_cheap_reasoning_effort": "low"})
    return ExtractionAgent(LLMClient(s, http_client=http, sleep=lambda _s: None))


def test_run_classifies_and_extracts_with_cheap_model_at_temperature_zero(settings: Settings) -> None:
    script = Scripted(reply(json.dumps(CLASSIFIED)), reply(json.dumps(KEY_FIELDS)))
    result = agent(settings, script).run(DOC)

    assert [(c.segment.heading, c.clause_type) for c in result.clauses] == [
        ("1. Charges", "payment_terms"),
        ("2. Liability", "limitation_of_liability"),
    ]
    assert result.key_fields.fees == "USD 1,160,000 per year"
    assert result.model == "gpt-oss-120b"
    assert result.prompt_versions == {"classify": "classify_v1", "key_fields": "keyfields_v1"}
    assert [c.prompt_version for c in result.calls] == ["classify_v1", "keyfields_v1"]

    classify_body, fields_body = script.bodies
    for body in script.bodies:
        assert body["model"] == "cheap-deployment"
        assert body["temperature"] == 0
        assert body["reasoning_effort"] == "low"
        assert body["response_format"]["json_schema"]["strict"] is True
    assert classify_body["response_format"]["json_schema"]["name"] == ClauseClassification.__name__
    assert fields_body["response_format"]["json_schema"]["name"] == KeyFields.__name__
    assert "[c1] 1. Charges" in classify_body["messages"][1]["content"]


def test_invalid_output_is_retried_and_logged(settings: Settings, caplog: pytest.LogCaptureFixture) -> None:
    script = Scripted(
        reply('{"clauses": [{"id": "c1", "clause_type": "not_a_type"}]}'),
        reply(json.dumps(CLASSIFIED)),
        reply(json.dumps(KEY_FIELDS)),
    )
    with caplog.at_level(logging.WARNING, logger="app.llm"):
        result = agent(settings, script).run(DOC)
    assert result.calls[0].invalid_retries == 1
    assert any("invalid structured output" in r.message for r in caplog.records)
    assert len(script.bodies) == 3


def test_missing_clause_ids_stay_unclassified(settings: Settings) -> None:
    partial = {"clauses": [{"id": "c2", "clause_type": "limitation_of_liability"}]}
    script = Scripted(reply(json.dumps(partial)), reply(json.dumps(KEY_FIELDS)))
    result = agent(settings, script).run(DOC)
    assert [c.clause_type for c in result.clauses] == [None, "limitation_of_liability"]


def test_save_writes_clauses_and_key_fields(settings: Settings) -> None:
    script = Scripted(reply(json.dumps(CLASSIFIED)), reply(json.dumps(KEY_FIELDS)))
    result = agent(settings, script).run(DOC)
    contract = Contract(
        filename="sow.pdf", content_type="application/pdf", sha256="x", size_bytes=1, storage_path="p"
    )
    save(contract, result)
    assert contract.doc_type == "SOW"
    assert contract.key_fields["parties"] == ["Meridian Bank", "Brightwater Software Ltd"]
    assert "doc_type" not in contract.key_fields
    assert contract.extraction_prompt_versions["classify"] == "classify_v1"
    assert [(c.ordinal, c.clause_type, c.page, c.model) for c in contract.clauses] == [
        (1, "payment_terms", 1, "gpt-oss-120b"),
        (2, "limitation_of_liability", 2, "gpt-oss-120b"),
    ]
