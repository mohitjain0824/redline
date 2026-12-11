"""Turn a Document Intelligence layout `analyzeResult` into a NormalisedDocument."""

import bisect
from typing import Any

from app.ingest.model import FURNITURE_ROLES, Format, NormalisedDocument, Paragraph, Table


def _page_index(result: dict[str, Any]) -> tuple[list[int], list[int]]:
    """Sorted page start offsets in the result content, with their page numbers."""
    starts: list[tuple[int, int]] = []
    for page in result.get("pages", []):
        spans = page.get("spans") or []
        if spans:
            starts.append((min(s["offset"] for s in spans), page["pageNumber"]))
    starts.sort()
    return [s for s, _ in starts], [n for _, n in starts]


def _page_of(paragraph: dict[str, Any], starts: list[int], numbers: list[int]) -> int | None:
    regions = paragraph.get("boundingRegions") or []
    if regions:
        return regions[0]["pageNumber"]
    spans = paragraph.get("spans") or []
    if not spans or not starts:
        return None
    i = bisect.bisect_right(starts, spans[0]["offset"]) - 1
    return numbers[max(i, 0)]


def _table_ranges(result: dict[str, Any]) -> list[tuple[int, int]]:
    ranges = []
    for table in result.get("tables", []):
        for span in table.get("spans") or []:
            ranges.append((span["offset"], span["offset"] + span["length"]))
    return ranges


def _tables(result: dict[str, Any]) -> list[Table]:
    tables = []
    for table in result.get("tables", []):
        rows, cols = table.get("rowCount", 0), table.get("columnCount", 0)
        cells = [["" for _ in range(cols)] for _ in range(rows)]
        for cell in table.get("cells", []):
            cells[cell["rowIndex"]][cell["columnIndex"]] = cell.get("content", "")
        regions = table.get("boundingRegions") or []
        page = regions[0]["pageNumber"] if regions else None
        tables.append(Table(page=page, row_count=rows, column_count=cols, cells=cells))
    return tables


def normalise(
    result: dict[str, Any],
    *,
    source: str,
    sha256: str,
    fmt: Format,
    parser: str,
    seconds_per_page: float | None = None,
) -> NormalisedDocument:
    starts, numbers = _page_index(result)
    table_ranges = _table_ranges(result)

    paragraphs: list[Paragraph] = []
    body: list[str] = []
    offset = 0
    for raw in result.get("paragraphs", []):
        text = " ".join((raw.get("content") or "").split())
        if not text:
            continue
        role = raw.get("role")
        spans = raw.get("spans") or []
        start = spans[0]["offset"] if spans else -1
        in_table = any(lo <= start < hi for lo, hi in table_ranges)
        para = Paragraph(
            index=len(paragraphs),
            text=text,
            role=role,
            page=_page_of(raw, starts, numbers),
            in_table=in_table,
        )
        if role not in FURNITURE_ROLES:
            para.offset = offset
            body.append(text)
            offset += len(text) + 2
        paragraphs.append(para)

    return NormalisedDocument(
        source=source,
        sha256=sha256,
        format=fmt,
        page_count=len(result.get("pages", [])),
        content="\n\n".join(body),
        paragraphs=paragraphs,
        tables=_tables(result),
        parser=parser,
        seconds_per_page=seconds_per_page,
    )
