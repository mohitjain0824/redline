"""Process an uploaded contract: ingest, then extract. Status moves uploaded → ingesting → extracting → ready.

Temporary until M05: this runs in FastAPI BackgroundTasks inside the API process. M05 moves it to the
Postgres job queue and the worker, which make it durable across restarts.
"""

import logging
import uuid
from collections.abc import Callable
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Contract, ContractStatus, Document
from app.ingest.docintel import DocIntelClient
from app.ingest.model import NormalisedDocument
from app.ingest.pipeline import IngestError, ingest_bytes
from app.settings import Settings

log = logging.getLogger("app.processing")

# Writes clauses and key fields for the contract (the extraction agent); None skips extraction.
Extractor = Callable[[Session, Contract, NormalisedDocument], None]


ContractProcessor = Callable[[uuid.UUID], None]
ProcessorFactory = Callable[[sessionmaker[Session], Settings], ContractProcessor]


def default_processor(session_factory: sessionmaker[Session], settings: Settings) -> ContractProcessor:
    docintel = DocIntelClient(settings, cache_dir=Path(settings.storage_dir) / "docintel-cache")
    return make_processor(session_factory, docintel, extractor=_lazy_extractor(settings))


def _lazy_extractor(settings: Settings) -> Extractor:
    """Build the LLM client on first use, so the API starts without model settings."""
    built: list[Extractor] = []

    def extract(session: Session, contract: Contract, doc: NormalisedDocument) -> None:
        if not built:
            from app.agents.extraction import make_extractor
            from app.llm import LLMClient

            built.append(make_extractor(LLMClient(settings)))
        built[0](session, contract, doc)

    return extract


def make_processor(
    session_factory: sessionmaker[Session],
    docintel: DocIntelClient,
    extractor: Extractor | None,
) -> Callable[[uuid.UUID], None]:
    def process(contract_id: uuid.UUID) -> None:
        with session_factory() as session:
            contract = session.get(Contract, contract_id)
            if contract is None:
                return
            try:
                _run(session, contract, docintel, extractor)
            except Exception as err:  # noqa: BLE001 (any failure must land on the contract row)
                session.rollback()
                contract = session.get(Contract, contract_id)
                contract.status = ContractStatus.failed
                contract.error = str(err) if isinstance(err, IngestError) else f"{type(err).__name__}: {err}"
                session.commit()
                log.warning("contract %s failed: %s", contract_id, contract.error)

    return process


def _run(session: Session, contract: Contract, docintel: DocIntelClient, extractor: Extractor | None) -> None:
    contract.status = ContractStatus.ingesting
    session.commit()

    doc = ingest_bytes(Path(contract.storage_path).read_bytes(), contract.filename, docintel)
    contract.document = Document(
        page_count=doc.page_count,
        content=doc.content,
        normalised=doc.model_dump(mode="json"),
        hidden_text_flags=[f.model_dump(mode="json") for f in doc.hidden_text_flags],
        parser=doc.parser,
        seconds_per_page=doc.seconds_per_page,
    )
    contract.status = ContractStatus.extracting
    session.commit()

    if extractor is not None:
        extractor(session, contract, doc)
        contract.status = ContractStatus.ready
        session.commit()
