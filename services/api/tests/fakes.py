"""Test doubles: a Document Intelligence result builder and a fake DI client."""

import hashlib
from pathlib import Path
from typing import Any

from app.ingest.docintel import AnalyzeStats, DocIntelClient, DocIntelError
from app.settings import Settings

REPO = Path(__file__).resolve().parents[3]
CONTRACTS = REPO / "data" / "contracts"


def layout_result(
    paragraphs: list[tuple[str, str | None, int]],
    tables: list[dict[str, Any]] | None = None,
    with_regions: bool = True,
) -> dict[str, Any]:
    """Build an analyzeResult from (text, role, page) triples, as the layout model returns it."""
    content_parts, paras, page_spans = [], [], {}
    offset = 0
    for text, role, page in paragraphs:
        span = {"offset": offset, "length": len(text)}
        para: dict[str, Any] = {"content": text, "spans": [span]}
        if role:
            para["role"] = role
        if with_regions:
            para["boundingRegions"] = [{"pageNumber": page, "polygon": []}]
        paras.append(para)
        page_spans.setdefault(page, []).append(span)
        content_parts.append(text)
        offset += len(text) + 1
    pages = [
        {"pageNumber": n, "spans": [{"offset": min(s["offset"] for s in spans), "length": 1}]}
        for n, spans in sorted(page_spans.items())
    ]
    return {"content": "\n".join(content_parts), "pages": pages, "paragraphs": paras, "tables": tables or []}


def result_from_labels(labels: dict[str, Any], page_count: int = 2) -> dict[str, Any]:
    """A plausible layout result for a labelled contract: title, headings, bodies, footers."""
    rows: list[tuple[str, str | None, int]] = []
    for block in labels["text"].split("\n\n"):
        clause = next((c for c in labels["clauses"] if c["heading"] == block), None)
        if block == labels["title"].upper():
            rows.append((block, "title", 1))
        elif clause:
            rows.append((block, "sectionHeading", clause["page"] or 1))
        else:
            page = rows[-1][2] if rows else 1
            rows.append((block, None, page))
    for n in range(1, page_count + 1):
        rows.append((f"{labels['title']} | Meridian Bank and Vendor Page {n}", "pageFooter", n))
    return layout_result(rows)


class FakeDocIntel(DocIntelClient):
    """Returns canned results keyed by file hash; counts calls."""

    def __init__(self, settings: Settings, results: dict[str, dict[str, Any]] | None = None) -> None:
        super().__init__(settings)
        self.results = results or {}
        self.default: dict[str, Any] | None = None
        self.calls = 0

    def add(self, data: bytes, result: dict[str, Any]) -> None:
        self.results[hashlib.sha256(data).hexdigest()] = result

    def is_cached(self, data: bytes) -> bool:
        return False

    def analyze(self, data: bytes, sha256: str) -> tuple[dict[str, Any], AnalyzeStats]:
        self.calls += 1
        result = self.results.get(sha256, self.default)
        if result is None:
            raise DocIntelError("no canned Document Intelligence result for this file")
        return result, AnalyzeStats(seconds=1.5, cached=False, pages=len(result["pages"]))
