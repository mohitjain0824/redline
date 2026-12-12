"""Extraction agent: screen for injected instructions, segment clauses, classify them, pull key
fields. Cheap model, temperature 0."""

import logging
from dataclasses import dataclass, field, replace

from sqlalchemy.orm import Session

from app.agents.extraction.schemas import ClauseClassification, KeyFields
from app.agents.extraction.segment import Segment, segment
from app.db.models import Clause, Contract
from app.guardrails.instruction_screen import screen_paragraphs
from app.guardrails.sanitize import flags_of, neutralise, neutralised_document
from app.ingest.model import NormalisedDocument, SecurityFlag
from app.llm.client import CallStats, LLMClient
from app.prompts import classify_v1, keyfields_v1

log = logging.getLogger("app.agents.extraction")

ROLE = "cheap"
PROMPT_VERSIONS = {"classify": classify_v1.PROMPT_VERSION, "key_fields": keyfields_v1.PROMPT_VERSION}


@dataclass
class ExtractedClause:
    segment: Segment
    clause_type: str | None


@dataclass
class Extraction:
    clauses: list[ExtractedClause]
    key_fields: KeyFields
    model: str
    prompt_versions: dict[str, str]
    calls: list[CallStats] = field(default_factory=list)
    security_flags: list[SecurityFlag] = field(default_factory=list)


class ExtractionAgent:
    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    def classify(self, segments: list[Segment]) -> tuple[dict[str, str], CallStats | None]:
        if not segments:
            return {}, None
        items = [(f"c{s.ordinal}", s.heading, s.text) for s in segments]
        result, stats = self.llm.chat_structured(
            ROLE,
            classify_v1.build_messages(items),
            ClauseClassification,
            prompt_version=classify_v1.PROMPT_VERSION,
            temperature=0.0,
        )
        labels = {c.id.strip(): c.clause_type.value for c in result.clauses}
        missing = [cid for cid, _, _ in items if cid not in labels]
        if missing:
            log.warning("classifier skipped %d of %d clauses: %s", len(missing), len(items), missing)
        return labels, stats

    def key_fields(self, doc: NormalisedDocument) -> tuple[KeyFields, CallStats]:
        return self.llm.chat_structured(
            ROLE,
            keyfields_v1.build_messages(doc.content),
            KeyFields,
            prompt_version=keyfields_v1.PROMPT_VERSION,
            temperature=0.0,
        )

    def run(self, doc: NormalisedDocument) -> Extraction:
        segments = segment(doc)
        screen_stats = None
        if self.llm.settings.instruction_screen == "on":
            found, screen_stats = screen_paragraphs(doc, self.llm)
            doc.security_flags = [*flags_of(doc), *found]
        # The models read the clauses without flagged passages; the stored clauses keep everything.
        flags = flags_of(doc)
        labels, classify_stats = self.classify([replace(s, text=neutralise(s.text, flags)) for s in segments])
        fields, field_stats = self.key_fields(neutralised_document(doc))
        calls = [s for s in (screen_stats, classify_stats, field_stats) if s is not None]
        return Extraction(
            clauses=[ExtractedClause(s, labels.get(f"c{s.ordinal}")) for s in segments],
            key_fields=fields,
            model=field_stats.model,
            prompt_versions=dict(PROMPT_VERSIONS),
            calls=calls,
            security_flags=flags_of(doc),
        )


def save(contract: Contract, extraction: Extraction) -> None:
    """Replace the contract's clauses and key fields with this extraction."""
    contract.clauses.clear()
    for item in extraction.clauses:
        s = item.segment
        contract.clauses.append(
            Clause(
                ordinal=s.ordinal,
                heading=s.heading,
                text=s.text,
                page=s.page,
                char_start=s.char_start,
                char_end=s.char_end,
                clause_type=item.clause_type,
                model=extraction.model,
                prompt_version=extraction.prompt_versions["classify"],
            )
        )
    if contract.document is not None and extraction.security_flags:
        flags = [f.model_dump(mode="json") for f in extraction.security_flags]
        contract.document.normalised = {**contract.document.normalised, "security_flags": flags}
    contract.key_fields = extraction.key_fields.fields()
    contract.doc_type = extraction.key_fields.doc_type
    contract.extraction_model = extraction.model
    contract.extraction_prompt_versions = extraction.prompt_versions


def make_extractor(llm: LLMClient):  # type: ignore[no-untyped-def]
    """The Extractor used by app.processing: run the agent and store the result on the contract."""
    agent = ExtractionAgent(llm)

    def extract(_session: Session, contract: Contract, doc: NormalisedDocument) -> None:
        save(contract, agent.run(doc))

    return extract
