"""Logs are PII-free: 0 of the seeded synthetic values may appear in what any handler writes (M08)."""

import io
import logging
import uuid

import pytest
from fastapi.testclient import TestClient
from test_llm_client import MESSAGES, Probe, Recorder, chat_reply, make_client

from app.db.models import Contract, ContractStatus
from app.observability.logging import PiiRedactingFilter, configure_logging
from app.processing import mark_failed
from app.settings import Settings

# Synthetic people and identifiers; none is real.
NAME = "John Smith"
EMAIL = "john.smith@example.com"
PHONE = "(415) 555-0132"
IBAN = "GB82 WEST 1234 5698 7654 32"
CARD = "4111 1111 1111 1111"
SSN = "219-09-9999"
ADDRESS = "203.0.113.42"
SEEDED = (NAME, EMAIL, PHONE, IBAN, CARD, SSN, ADDRESS)
EVERYTHING = f"contract signed by {NAME} ({EMAIL}, {PHONE}), account {IBAN}, card {CARD}, SSN {SSN}"


class Capture(logging.Handler):
    """Keeps what a normal formatter would write, plus the `extra=` fields an exporter would send."""

    def __init__(self) -> None:
        super().__init__()
        self.stream = io.StringIO()
        self.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        self.stream.write(self.format(record) + "\n")
        self.stream.write(" ".join(str(v) for k, v in vars(record).items() if k != "args") + "\n")

    @property
    def text(self) -> str:
        return self.stream.getvalue()


@pytest.fixture
def logs():
    handler = Capture()
    loggers = [logging.getLogger(), logging.getLogger("uvicorn.access")]
    levels = [logger.level for logger in loggers]
    for logger in loggers:
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    configure_logging()
    yield handler
    for logger, level in zip(loggers, levels, strict=True):
        logger.removeHandler(handler)
        logger.setLevel(level)


def assert_clean(text: str) -> None:
    leaked = [value for value in SEEDED if value in text]
    assert leaked == [], f"{len(leaked)} PII strings in the logs"


def failed_contract(client: TestClient, filename: str, error: str) -> None:
    with client.app.state.session_factory() as session:
        contract = Contract(
            id=uuid.uuid4(),
            filename=filename,
            content_type="application/pdf",
            sha256="0" * 64,
            size_bytes=1,
            storage_path="x",
            status=ContractStatus.ingesting,
        )
        session.add(contract)
        session.commit()
        contract_id = contract.id
    mark_failed(client.app.state.session_factory, contract_id, error)


def test_no_seeded_pii_reaches_the_logs(client: TestClient, settings: Settings, logs: Capture) -> None:
    # A failed sign-in, a failed contract named after a person, a model reply that will not validate,
    # an exception with personal data in its message, and uvicorn's access line.
    client.post("/auth/login", json={"username": EMAIL, "password": "wrong-password"})
    failed_contract(client, f"{NAME} contract.pdf", f"IngestError: {EVERYTHING}")
    llm = make_client(settings, Recorder(chat_reply(EVERYTHING), chat_reply(EVERYTHING), chat_reply("{}")))
    with pytest.raises(Exception, match="."):
        llm.chat_structured("main", MESSAGES, Probe, prompt_version="probe_v1")
    try:
        raise ValueError(EVERYTHING)
    except ValueError:
        logging.getLogger("app.jobs").warning("job failed: %s", EVERYTHING, exc_info=True)
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d', f"{ADDRESS}:5000", "GET", f"/contracts?owner={EMAIL}", "1.1", 200
    )

    assert "job failed" in logs.text and "<EMAIL_ADDRESS>" in logs.text  # it was captured, and masked
    assert "Traceback" in logs.text
    assert_clean(logs.text)


def test_ordinary_log_lines_are_left_alone(logs: Capture) -> None:
    lines = [
        "job 3f2c9a1e-1b2c-4d5e-8f90-123456789abc (review) attempt 1",
        "clause 7 cites SLA-05, not in retrieved ['SLA-01', 'SLA-02']",
        "rate limited by mistral-large-3, waiting 12.5 s (attempt 2)",
        "ingested contract-01.pdf: 2 pages, 7.00 s/page (cached)",
    ]
    for line in lines:
        logging.getLogger("app.test").info(line)

    for line in lines:
        assert f"INFO app.test {line}\n" in logs.text


def test_a_failing_redactor_withholds_the_line(logs: Capture, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_: str) -> str:
        raise RuntimeError("no model")

    monkeypatch.setattr("app.observability.logging.redact", broken)
    logging.getLogger("app.test").warning("signed by %s", NAME)

    assert "withheld" in logs.text and NAME not in logs.text


def test_access_log_drops_query_strings() -> None:
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("client", "GET", "/playbook/search?query=Priya+Raman", "1.1", 200),
        None,
    )
    PiiRedactingFilter().filter(record)

    assert "/playbook/search?..." in record.getMessage()
    assert "Raman" not in record.getMessage()
