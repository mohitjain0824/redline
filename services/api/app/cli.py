"""Redline command line. make review FILE=path runs: python -m app.cli review --file path

review: ingest (Document Intelligence, cached by file hash in .cache/docintel), extract clauses and key
fields (cheap model), assess every clause against the playbook (retrieval + main model, LangGraph
map-reduce), then print the findings table. --save also stores contract, clauses, review and findings
in Postgres (needs make up). Files from the held-out test set are refused.
"""

import argparse
import hashlib
import sys
import textwrap
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from app.agents.compliance import ClauseInput
from app.agents.extraction import ExtractionAgent
from app.agents.extraction import save as save_extraction
from app.graph import ReviewResult, build_reviewer, run_review, save_review
from app.guardrails.prompt_shields import make_shields
from app.guardrails.sanitize import neutralise, screen_document
from app.ingest.docintel import DocIntelClient
from app.ingest.model import NormalisedDocument
from app.ingest.pipeline import IngestError, ingest_bytes
from app.llm import LLMClient
from app.settings import Settings

CACHE_DIR = Path(".cache") / "docintel"
RISK_MARK = {
    "critical": "CRITICAL",
    "high": "HIGH",
    "medium": "MEDIUM",
    "low": "low",
    "unassessed": "UNASSESSED",
}


class HeldOutFileRefused(ValueError):
    """The test set runs only at the M04, M07 and M10 gates."""


def check_not_test_set(path: Path) -> None:
    parts = [p.casefold() for p in path.resolve().parts]
    for i in range(len(parts) - 2):
        if parts[i : i + 3] == ["data", "contracts", "test"]:
            raise HeldOutFileRefused(f"{path} is in the held-out test set: it runs only at the gates")


@dataclass
class ReviewRun:
    name: str
    doc: NormalisedDocument
    clauses: list[ClauseInput]
    headings: dict[int, str]
    extraction_model: str
    extraction_prompts: dict[str, str]
    result: ReviewResult
    seconds: float


def review_file(
    path: Path,
    *,
    settings: Settings,
    llm: LLMClient,
    docintel: DocIntelClient,
    retriever,  # type: ignore[no-untyped-def]  # app.rag.Retriever or a test double
    session=None,  # type: ignore[no-untyped-def]  # SQLAlchemy Session for --save
) -> ReviewRun:
    check_not_test_set(path)
    started = time.perf_counter()
    data = path.read_bytes()
    doc = screen_document(ingest_bytes(data, path.name, docintel), make_shields(settings))
    extraction = ExtractionAgent(llm).run(doc)

    clause_ids: dict[int, object] = {}
    contract = None
    if session is not None:
        from app.db.models import Contract, ContractStatus, Document

        contract = Contract(
            filename=path.name,
            content_type="application/pdf" if path.suffix == ".pdf" else "application/octet-stream",
            sha256=hashlib.sha256(data).hexdigest(),
            size_bytes=len(data),
            storage_path=path.as_posix(),
            status=ContractStatus.ready,
            uploaded_by="cli",
        )
        contract.document = Document(
            page_count=doc.page_count,
            content=doc.content,
            normalised=doc.model_dump(mode="json"),
            hidden_text_flags=[f.model_dump(mode="json") for f in doc.hidden_text_flags],
            parser=doc.parser,
            seconds_per_page=doc.seconds_per_page,
        )
        save_extraction(contract, extraction)
        session.add(contract)
        session.flush()
        clause_ids = {c.ordinal: c.id for c in contract.clauses}

    clauses = [
        ClauseInput(
            ordinal=c.segment.ordinal,
            text=neutralise(c.segment.text, extraction.security_flags),
            heading=c.segment.heading,
            clause_type=c.clause_type,
            clause_id=clause_ids.get(c.segment.ordinal),  # type: ignore[arg-type]
        )
        for c in extraction.clauses
    ]
    compliance, reviewer = build_reviewer(llm, retriever)
    result = run_review(
        clauses,
        reviewer.review,
        prepare=compliance.prepare,
        max_concurrency=settings.review_max_concurrency,
        ledger=llm.ledger,
        retrieval_mode=settings.retrieval_mode,
    )
    if session is not None and contract is not None:
        save_review(contract, result)
        session.commit()

    return ReviewRun(
        name=path.name,
        doc=doc,
        clauses=clauses,
        headings={c.ordinal: c.heading or "" for c in clauses},
        extraction_model=extraction.model,
        extraction_prompts=extraction.prompt_versions,
        result=result,
        seconds=time.perf_counter() - started,
    )


def print_review(run: ReviewRun, llm: LLMClient, out: TextIO = sys.stdout) -> None:
    def line(text: str = "") -> None:
        print(text, file=out)

    r = run.result
    line(f"Review of {run.name}: {run.doc.page_count} pages, {len(run.clauses)} clauses")
    line()
    line(f"{'#':>3}  {'Clause':<34} {'Type':<24} {'Risk':<10} {'Rule':<7} Rationale")
    line(f"{'-' * 3}  {'-' * 34} {'-' * 24} {'-' * 10} {'-' * 7} {'-' * 40}")
    indent = " " * 83
    for f in r.findings:
        heading = run.headings.get(f.clause_ordinal, "")[:34]
        rationale = f.rationale if not f.error else f"{f.rationale} ({f.error})"
        wrapped = textwrap.wrap(rationale, 100) or [""]
        line(
            f"{f.clause_ordinal:>3}  {heading:<34} {(f.clause_type or '-'):<24} "
            f"{RISK_MARK.get(f.risk_level, f.risk_level):<10} {(f.rule_id or '-'):<7} {wrapped[0]}"
        )
        for extra in wrapped[1:]:
            line(f"{indent}{extra}")
    redlines = [f for f in r.findings if f.redline]
    if redlines:
        line()
        line("Redlines (verified = the re-check says the proposed text meets the rule):")
        for f in redlines:
            red = f.redline
            state = "verified" if red.verified else f"NOT verified ({red.error or red.verifier_notes or '-'})"
            line(f"  Clause {f.clause_ordinal} [{red.rule_id}] {state}, {red.rounds} round(s)")
            for text in textwrap.wrap(red.proposed_text or "(no draft)", 100):
                line(f"      {text}")
    line()
    counts = ", ".join(f"{level} {n}" for level, n in r.by_risk.items() if n)
    line(f"Risk: {counts}")
    invalid = [f.clause_ordinal for f in r.findings if f.model and not f.citation_valid]
    exceptions = f" except clauses {invalid}" if invalid else ""
    line(f"Citations: every assessed finding cites a retrieved rule{exceptions}")
    prompts = ", ".join(run.extraction_prompts.values())
    line(f"Extraction: {run.extraction_model} ({prompts})")
    line(f"Compliance: {r.model or '-'} ({r.prompt_version or '-'}), retrieval {r.retrieval_mode}")
    usage = llm.ledger.summary()
    line(
        f"Usage: {usage['calls']} calls, {usage['prompt_tokens']} in / {usage['completion_tokens']} out "
        f"tokens, cost USD {usage['cost_usd']}; review {r.latency_ms / 1000:.1f} s, total {run.seconds:.1f} s"
    )
    steps = "; ".join(
        f"{step} {s['calls']} calls USD {s['cost_usd']}" for step, s in usage["by_step"].items()
    )
    line(f"By step: {steps}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="redline", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    review = sub.add_parser("review", help="Review one contract and print the findings")
    review.add_argument("--file", required=True, type=Path)
    review.add_argument("--save", action="store_true", help="Store the review in Postgres (needs make up)")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if not args.file.exists():
        print(f"FAIL {args.file}: no such file")
        return 2
    try:
        check_not_test_set(args.file)
    except HeldOutFileRefused as err:
        print(f"REFUSED {err}")
        return 2

    from app.rag import Retriever, SearchClient

    settings = Settings()
    llm = LLMClient(settings)
    docintel = DocIntelClient(settings, cache_dir=CACHE_DIR)
    retriever = Retriever(llm, SearchClient(settings), settings.retrieval_mode, settings.retrieval_top_k)

    session = None
    if args.save:
        from app.db import make_engine, make_session_factory

        session = make_session_factory(make_engine(settings.database_url))()
    try:
        run = review_file(
            args.file, settings=settings, llm=llm, docintel=docintel, retriever=retriever, session=session
        )
    except IngestError as err:
        print(f"FAIL {err}")
        return 1
    finally:
        if session is not None:
            session.close()
    print_review(run, llm)
    if args.save:
        print("Saved: contract, clauses, review and findings stored in Postgres")
    return 0


if __name__ == "__main__":
    sys.exit(main())
