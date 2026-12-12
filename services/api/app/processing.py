"""Prepare an uploaded contract: ingest, then extract. Status moves uploaded → ingesting → extracting → ready.

Run by the worker (the `prepare_contract` job, and the first two steps of a review). Re-running is
safe: a stage that already finished is skipped. Errors propagate, so the job queue can retry;
`mark_failed` records the final one on the contract.
"""

import logging
import uuid
from collections.abc import Callable
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Contract, ContractStatus, Document
from app.guardrails.prompt_shields import PromptShields
from app.guardrails.sanitize import screen_document
from app.ingest.docintel import DocIntelClient
from app.ingest.model import NormalisedDocument
from app.ingest.pipeline import IngestError, ingest_bytes
from app.settings import Settings

log = logging.getLogger("app.processing")

# Writes clauses and key fields for the contract (the extraction agent); None skips extraction.
Extractor = Callable[[Session, Contract, NormalisedDocument], None]


def make_docintel(settings: Settings) -> DocIntelClient:
    cache = settings.docintel_cache_dir or str(Path(settings.storage_dir) / "docintel-cache")
    return DocIntelClient(settings, cache_dir=Path(cache))


def lazy_extractor(settings: Settings, llm_factory: Callable[[], object] | None = None) -> Extractor:
    """Build the LLM client on first use, so a worker starts without model settings."""

    def extract(session: Session, contract: Contract, doc: NormalisedDocument) -> None:
        from app.agents.extraction import make_extractor
        from app.llm import LLMClient

        llm = llm_factory() if llm_factory else LLMClient(settings)
        make_extractor(llm)(session, contract, doc)

    return extract


def ingest_contract(
    session: Session,
    contract: Contract,
    docintel: DocIntelClient,
    shields: PromptShields | None = None,
) -> NormalisedDocument:
    """The normalised document, parsing the file only when the contract does not have one yet."""
    if contract.document is not None:
        return NormalisedDocument.model_validate(contract.document.normalised)
    contract.status = ContractStatus.ingesting
    contract.error = None
    session.commit()

    doc = ingest_bytes(Path(contract.storage_path).read_bytes(), contract.filename, docintel)
    doc = screen_document(doc, shields)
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
    return doc


def extract_contract(
    session: Session, contract: Contract, doc: NormalisedDocument, extractor: Extractor | None
) -> None:
    """Clauses and key fields, stored together with the `ready` status (all or nothing)."""
    if contract.status == ContractStatus.ready or extractor is None:
        return
    extractor(session, contract, doc)
    contract.status = ContractStatus.ready
    contract.error = None
    session.commit()


def prepare_contract(
    session_factory: sessionmaker[Session],
    contract_id: uuid.UUID,
    docintel: DocIntelClient,
    extractor: Extractor | None,
    shields: PromptShields | None = None,
) -> None:
    with session_factory() as session:
        contract = session.get(Contract, contract_id)
        if contract is None or contract.status == ContractStatus.ready:
            return
        doc = ingest_contract(session, contract, docintel, shields)
        extract_contract(session, contract, doc, extractor)


def describe_error(err: Exception) -> str:
    return str(err) if isinstance(err, IngestError) else f"{type(err).__name__}: {err}"


def mark_failed(session_factory: sessionmaker[Session], contract_id: uuid.UUID, error: str) -> None:
    with session_factory() as session:
        contract = session.get(Contract, contract_id)
        if contract is None or contract.status == ContractStatus.ready:
            return
        contract.status = ContractStatus.failed
        contract.error = error
        session.commit()
    log.warning("contract %s failed: %s", contract_id, error)
