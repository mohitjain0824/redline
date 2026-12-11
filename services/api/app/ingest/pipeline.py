"""Ingest one contract file: page guard, Document Intelligence layout, normalise, hidden-text check."""

import hashlib
import io
import logging
from pathlib import Path

from docx import Document as DocxDocument
from pypdf import PdfReader

from app.ingest.docintel import DocIntelClient, DocIntelError
from app.ingest.hidden_text import attach_flags, find_hidden_text
from app.ingest.model import Format, NormalisedDocument
from app.ingest.normalise import normalise

log = logging.getLogger("app.ingest")

DOCX_CHARS_PER_PAGE_UNIT = 3000
# DOCX text Document Intelligence must keep; below this share the result counts as truncated.
MIN_DOCX_COVERAGE = 0.9


class IngestError(RuntimeError):
    """The file cannot be ingested (unsupported, too long for the tier, or truncated)."""


def file_format(name: str) -> Format:
    suffix = Path(name).suffix.lower()
    if suffix == ".pdf":
        return "pdf"
    if suffix == ".docx":
        return "docx"
    raise IngestError(f"unsupported file type: {suffix or name}")


def pdf_page_count(data: bytes) -> int:
    return len(PdfReader(io.BytesIO(data)).pages)


def docx_text(data: bytes) -> str:
    document = DocxDocument(io.BytesIO(data))
    parts = [p.text for p in document.paragraphs]
    parts += [c.text for t in document.tables for row in t.rows for c in row.cells]
    return " ".join(" ".join(parts).split())


def page_units(data: bytes, fmt: Format) -> int:
    """Pages Document Intelligence bills for this file (DOCX: one unit per 3,000 characters)."""
    if fmt == "pdf":
        return pdf_page_count(data)
    return max(1, -(-len(docx_text(data)) // DOCX_CHARS_PER_PAGE_UNIT))


def ingest_bytes(data: bytes, name: str, client: DocIntelClient) -> NormalisedDocument:
    fmt = file_format(name)
    sha256 = hashlib.sha256(data).hexdigest()
    max_pages = client.settings.docintel_max_pages
    expected_pages = None
    if fmt == "pdf":
        try:
            expected_pages = pdf_page_count(data)
        except Exception as err:  # pypdf raises several types for broken files
            raise IngestError(f"{name}: not a readable PDF") from err
        if expected_pages > max_pages:
            raise IngestError(
                f"{name}: {expected_pages} pages; this Document Intelligence tier reads at most {max_pages}"
            )

    try:
        result, stats = client.analyze(data, sha256)
    except DocIntelError as err:
        raise IngestError(f"{name}: {err}") from err

    if expected_pages is not None and stats.pages < expected_pages:
        raise IngestError(f"{name}: Document Intelligence returned {stats.pages} of {expected_pages} pages")
    if fmt == "docx":
        source_chars = len(docx_text(data).replace(" ", ""))
        got_chars = len("".join((result.get("content") or "").split()))
        if source_chars and got_chars / source_chars < MIN_DOCX_COVERAGE:
            raise IngestError(
                f"{name}: Document Intelligence returned {got_chars} of {source_chars} characters"
            )

    pages = max(stats.pages, 1)
    # For a cached result this is the timing of the original call.
    seconds_per_page = round(stats.seconds / pages, 3)
    log.info(
        "ingested %s: %d pages, %.2f s/page%s", name, pages, seconds_per_page, " (cached)" * stats.cached
    )

    doc = normalise(
        result, source=name, sha256=sha256, fmt=fmt, parser=client.parser, seconds_per_page=seconds_per_page
    )
    return attach_flags(doc, find_hidden_text(data, fmt))
