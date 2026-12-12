"""One connected trace per review: API request, worker jobs, graph nodes and model calls (M08)."""

import uuid

import pytest
from fakes import bearer
from fastapi.testclient import TestClient
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from test_workflow import Harness

from app.db.models import Review, ReviewStatus
from app.jobs.worker import Worker
from app.observability.tracing import configure_tracing
from app.settings import Settings

EXPORTER = InMemorySpanExporter()
PROVIDER = TracerProvider()
PROVIDER.add_span_processor(SimpleSpanProcessor(EXPORTER))


@pytest.fixture
def spans():
    if trace.get_tracer_provider() is not PROVIDER:  # the process's provider can be set only once
        trace.set_tracer_provider(PROVIDER)
    EXPORTER.clear()
    yield EXPORTER


def named(spans: InMemorySpanExporter, name: str) -> list[ReadableSpan]:
    return [s for s in spans.get_finished_spans() if s.name == name]


def test_a_review_is_one_trace_from_the_request_to_the_resumed_run(
    client: TestClient, session_factory, settings: Settings, spans: InMemorySpanExporter
) -> None:
    harness = Harness(session_factory, settings)
    with session_factory() as session:  # the review under test is the one the API starts
        session.get(Review, harness.review_id).status = ReviewStatus.cancelled
        session.commit()
    client.app.state.session_factory = session_factory
    FastAPIInstrumentor.instrument_app(client.app, tracer_provider=PROVIDER)
    worker = Worker(harness.services, worker_id="w1", retry_delay_seconds=0)

    response = client.post("/reviews", json={"contract_id": str(harness.contract_id)})
    assert response.status_code == 202, response.text
    harness.review_id = uuid.UUID(response.json()["id"])
    assert worker.run_until_idle() == 1
    manager = bearer(client.app, "manager")
    for item in harness.review().findings:  # the Manager decides; each decision is its own request
        if item.risk_level in ("high", "critical"):
            url = f"/reviews/{harness.review_id}/findings/{item.id}/approval"
            decided = client.post(url, json={"decision": "approve"}, headers=manager)
            assert decided.status_code == 201, decided.text
    worker.run_until_idle()
    assert harness.review().status == ReviewStatus.done

    [request] = named(spans, "POST /reviews")
    trace_id = request.context.trace_id
    runs = named(spans, "review.run")
    nodes = [s for s in spans.get_finished_spans() if s.name.startswith("graph.")]
    calls = named(spans, "llm.chat")
    assert len(runs) >= 2  # the first run, and the resume after the decisions
    assert {s.name for s in nodes} >= {"graph.ingest", "graph.assess", "graph.redline", "graph.summary"}
    assert len(calls) == harness.model.calls
    assert {s.context.trace_id for s in [*runs, *nodes, *calls]} == {trace_id}
    assert all(s.parent for s in [*runs, *nodes, *calls])
    assert request.parent is None  # the request that started the review is the root


def test_model_call_spans_carry_tokens_and_cost_but_no_text(
    session_factory, settings: Settings, spans: InMemorySpanExporter
) -> None:
    priced = settings.model_copy(
        update={"model_main_price_in_per_mtok": 0.5, "model_main_price_out_per_mtok": 1.5}
    )
    Harness(session_factory, priced).run()

    call = named(spans, "llm.chat")[0]
    assert call.attributes["gen_ai.request.model"] == "main-deployment"
    assert call.attributes["gen_ai.usage.input_tokens"] == 50
    assert call.attributes["redline.cost_usd"] > 0
    assert call.attributes["redline.prompt_version"]
    everything = " ".join(str(v) for s in spans.get_finished_spans() for v in (s.attributes or {}).values())
    assert "Clause number" not in everything


def test_without_a_connection_string_nothing_is_set_up(settings: Settings) -> None:
    assert configure_tracing("redline-api", settings) is False
