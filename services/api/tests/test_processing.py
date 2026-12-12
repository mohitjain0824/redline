"""Upload → the worker's prepare job (ingest, extraction) → status, with fake Document Intelligence."""

import json

from fakes import CONTRACTS, FakeDocIntel, bearer, result_from_labels
from fastapi.testclient import TestClient

from app.db.models import Base, Clause, Contract, Document, Job
from app.jobs.handlers import Services
from app.jobs.worker import Worker
from app.main import create_app
from app.settings import Settings


def dev(name: str) -> tuple[dict, bytes]:
    labels = json.loads((CONTRACTS / "dev" / f"{name}.labels.json").read_text(encoding="utf-8"))
    return labels, (CONTRACTS / "dev" / f"{name}.{labels['format']}").read_bytes()


class Processed(TestClient):
    """A client whose uploads are prepared by a worker before the response is handed back."""

    def __init__(self, app, worker: Worker) -> None:  # type: ignore[no-untyped-def]
        super().__init__(app, headers=bearer(app))
        self.worker = worker

    def post(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        response = super().post(*args, **kwargs)
        self.worker.run_until_idle()
        return response


def app_with(settings: Settings, docintel: FakeDocIntel, extractor=None) -> Processed:
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    services = Services(app.state.session_factory, settings, docintel, extractor)
    return Processed(app, Worker(services, worker_id="test", retry_delay_seconds=0))


def test_upload_is_ingested_into_documents(settings: Settings) -> None:
    labels, data = dev("contract-01")
    docintel = FakeDocIntel(settings)
    docintel.add(data, result_from_labels(labels))
    client = app_with(settings, docintel)

    created = client.post("/contracts", files={"file": ("c1.pdf", data, "application/pdf")}).json()
    detail = client.get(f"/contracts/{created['id']}").json()
    assert detail["status"] == "extracting"  # no extractor wired in this test
    assert detail["page_count"] == 2 and detail["error"] is None
    with client.app.state.session_factory() as s:
        doc = s.query(Document).one()
        assert doc.parser == "docintel/prebuilt-layout/2024-11-30"
        assert doc.normalised["format"] == "pdf"
        assert labels["clauses"][3]["text"] in doc.content


def test_extractor_runs_and_marks_ready(settings: Settings) -> None:
    labels, data = dev("contract-01")
    docintel = FakeDocIntel(settings)
    docintel.add(data, result_from_labels(labels))

    def extractor(session, contract: Contract, doc) -> None:
        contract.clauses.append(Clause(ordinal=1, text=doc.content[:20], clause_type="other"))
        contract.key_fields = {"term": "24 months"}

    client = app_with(settings, docintel, extractor)
    created = client.post("/contracts", files={"file": ("c1.pdf", data, "application/pdf")}).json()
    detail = client.get(f"/contracts/{created['id']}").json()
    assert detail["status"] == "ready"
    assert len(detail["clauses"]) == 1 and detail["key_fields"] == {"term": "24 months"}


def test_ingest_failure_marks_contract_failed(settings: Settings) -> None:
    _, data = dev("contract-01")
    client = app_with(settings, FakeDocIntel(settings))  # no canned result: DI "fails"
    created = client.post("/contracts", files={"file": ("c1.pdf", data, "application/pdf")}).json()
    detail = client.get(f"/contracts/{created['id']}").json()
    assert detail["status"] == "failed"
    assert "no canned Document Intelligence result" in detail["error"]


def test_extractor_error_marks_failed(settings: Settings) -> None:
    labels, data = dev("contract-01")
    docintel = FakeDocIntel(settings)
    docintel.add(data, result_from_labels(labels))

    def broken(*_args) -> None:
        raise RuntimeError("model unavailable")

    client = app_with(settings, docintel, broken)
    created = client.post("/contracts", files={"file": ("c1.pdf", data, "application/pdf")}).json()
    detail = client.get(f"/contracts/{created['id']}").json()
    assert detail["status"] == "failed" and detail["error"] == "RuntimeError: model unavailable"


def test_a_transient_error_is_retried_without_parsing_again(settings: Settings) -> None:
    labels, data = dev("contract-01")
    docintel = FakeDocIntel(settings)
    docintel.add(data, result_from_labels(labels))
    attempts: list[int] = []

    def flaky(session, contract: Contract, doc) -> None:
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("429")
        contract.clauses.append(Clause(ordinal=1, text=doc.content[:20], clause_type="other"))

    client = app_with(settings, docintel, flaky)
    created = client.post("/contracts", files={"file": ("c1.pdf", data, "application/pdf")}).json()

    detail = client.get(f"/contracts/{created['id']}").json()
    assert (detail["status"], detail["error"], len(attempts)) == ("ready", None, 2)
    with client.app.state.session_factory() as s:
        job = s.query(Job).one()
        assert (job.state, job.attempts) == ("done", 2)
        assert s.query(Document).count() == 1
