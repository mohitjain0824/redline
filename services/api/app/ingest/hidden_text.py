"""Hidden-text check: text a reader cannot see but a model would read.

Reads the source file itself (no extra Document Intelligence cost): near-white text and tiny fonts in
PDFs (pdfplumber), and near-white, tiny or hidden runs in DOCX (python-docx). M08 surfaces the flags.
Scanned PDFs have no text layer, so they yield no flags.
"""

import io
import re
from collections.abc import Iterable, Iterator

import pdfplumber
from docx import Document as DocxDocument

from app.ingest.model import Format, HiddenReason, HiddenTextFlag, NormalisedDocument

TINY_PT = 4.0
WHITE_MIN = 0.94  # every colour channel at or above this (0..1) counts as near-white
MIN_CHARS = 3


def _squash(text: str) -> str:
    return " ".join(text.split())


def _is_white(color: object) -> bool:
    if not isinstance(color, tuple | list) or not color:
        return False
    values = [float(v) for v in color]
    if len(values) == 4:  # CMYK: white is no ink
        return all(v <= 1 - WHITE_MIN for v in values)
    return all(v >= WHITE_MIN for v in values)


def _pdf_reason(char: dict) -> HiddenReason | None:
    if char.get("size", 99) < TINY_PT:
        return "tiny_font"
    if _is_white(char.get("non_stroking_color")):
        return "white_text"
    return None


def _runs(items: Iterable[tuple[HiddenReason | None, str, int | None]]) -> Iterator[HiddenTextFlag]:
    """Merge consecutive pieces with the same reason (and page) into one flag."""
    reason: HiddenReason | None = None
    page: int | None = None
    buf: list[str] = []

    def flush() -> Iterator[HiddenTextFlag]:
        text = _squash("".join(buf))
        if reason and len(text.replace(" ", "")) >= MIN_CHARS:
            yield HiddenTextFlag(reason=reason, text=text, page=page)

    for item_reason, text, item_page in items:
        if item_reason != reason or item_page != page:
            yield from flush()
            reason, page, buf = item_reason, item_page, []
        buf.append(text)
    yield from flush()


def _pdf_flags(data: bytes) -> list[HiddenTextFlag]:
    def pieces() -> Iterator[tuple[HiddenReason | None, str, int | None]]:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for number, page in enumerate(pdf.pages, start=1):
                last_top = None
                for char in page.chars:
                    reason = _pdf_reason(char)
                    # A line break inside a flagged run becomes a space.
                    if last_top is not None and abs(char["top"] - last_top) > 0.5 and reason:
                        yield reason, " ", number
                    last_top = char["top"]
                    yield reason, char["text"], number

    return list(_runs(pieces()))


def _docx_reason(run) -> HiddenReason | None:  # type: ignore[no-untyped-def]
    font = run.font
    if font.hidden:
        return "hidden_run"
    if font.size is not None and font.size.pt < TINY_PT:
        return "tiny_font"
    rgb = font.color.rgb if font.color is not None and font.color.type is not None else None
    if rgb is not None and all(channel / 255 >= WHITE_MIN for channel in rgb):
        return "white_text"
    return None


def _docx_paragraphs(document) -> Iterator:  # type: ignore[no-untyped-def]
    yield from document.paragraphs
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs
    for section in document.sections:
        for part in (section.header, section.footer):
            yield from part.paragraphs


def _docx_flags(data: bytes) -> list[HiddenTextFlag]:
    flags: list[HiddenTextFlag] = []
    for paragraph in _docx_paragraphs(DocxDocument(io.BytesIO(data))):
        flags += _runs((_docx_reason(run), run.text, None) for run in paragraph.runs)
    return flags


def find_hidden_text(data: bytes, fmt: Format) -> list[HiddenTextFlag]:
    return _pdf_flags(data) if fmt == "pdf" else _docx_flags(data)


def attach_flags(doc: NormalisedDocument, flags: list[HiddenTextFlag]) -> NormalisedDocument:
    """Link each flag to the paragraph that contains its text, when Document Intelligence kept it."""
    for flag in flags:
        needle = re.sub(r"\s+", "", flag.text)
        for para in doc.paragraphs:
            if needle and needle in re.sub(r"\s+", "", para.text):
                flag.paragraph_index = para.index
                if flag.page is None:
                    flag.page = para.page
                break
    doc.hidden_text_flags = flags
    return doc
