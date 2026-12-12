import uuid
from datetime import UTC, datetime
from pathlib import Path

from fakes import signed_in
from fastapi.testclient import TestClient

from app.db.models import Base, Contract, Job, JobKind
from app.main import create_app
from app.settings import Settings

PDF = b"%PDF-1.4\n% tiny test pdf\n"
DOCX = b"PK\x03\x04" + b"\0" * 20
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def upload(client: TestClient, name: str, data: bytes, ctype: str = "application/pdf"):
    return client.post("/contracts", files={"file": (name, data, ctype)})


def test_upload_pdf_is_stored_and_listed(client: TestClient, settings: Settings) -> None:
    resp = upload(client, "msa.pdf", PDF)
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "uploaded"
    assert body["filename"] == "msa.pdf"
    assert body["size_bytes"] == len(PDF)
    stored = list(Path(settings.storage_dir).iterdir())
    assert len(stored) == 1 and stored[0].read_bytes() == PDF

    listed = client.get("/contracts").json()
    assert [c["id"] for c in listed] == [body["id"]]

    detail = client.get(f"/contracts/{body['id']}").json()
    assert detail["clauses"] == [] and detail["page_count"] is None
    assert detail["hidden_text_flag_count"] == 0


def test_list_is_newest_first(client: TestClient) -> None:
    first = upload(client, "a.pdf", PDF).json()["id"]
    second = upload(client, "b.docx", DOCX, DOCX_TYPE).json()["id"]
    # Two uploads can share a clock tick on Windows: make the order explicit.
    with client.app.state.session_factory() as s:
        s.get(Contract, uuid.UUID(first)).created_at = datetime(2026, 1, 1, tzinfo=UTC)
        s.commit()
    assert [c["id"] for c in client.get("/contracts").json()] == [second, first]


def test_path_in_filename_is_dropped(client: TestClient) -> None:
    assert upload(client, "../../etc/evil.pdf", PDF).json()["filename"] == "evil.pdf"


def test_unknown_contract_is_404(client: TestClient) -> None:
    assert client.get(f"/contracts/{uuid.uuid4()}").status_code == 404


def test_rejects_other_types(client: TestClient) -> None:
    assert upload(client, "notes.txt", b"hello", "text/plain").status_code == 415


def test_rejects_wrong_magic_bytes(client: TestClient) -> None:
    assert upload(client, "fake.pdf", b"not a pdf at all").status_code == 415


def test_rejects_files_over_limit(settings: Settings) -> None:
    app = create_app(settings.model_copy(update={"max_upload_bytes": 100}))
    Base.metadata.create_all(app.state.engine)
    resp = upload(signed_in(app), "big.pdf", PDF + b"x" * 200)
    assert resp.status_code == 413


def test_upload_queues_a_prepare_job(client: TestClient) -> None:
    body = upload(client, "a.pdf", PDF).json()
    with client.app.state.session_factory() as s:
        job = s.query(Job).one()
        assert (job.kind, job.state, str(job.contract_id)) == (JobKind.prepare_contract, "queued", body["id"])
