"""Split a normalised document into clauses. Deterministic: numbered headings start clauses.

Handles headings as their own paragraph ("6. Charges and Invoicing"), Document Intelligence section
headings, "4) TERM" numbering, and badly formatted DOCX where the heading is merged into the body
("4) TERM – This Agreement ..."). Text before the first heading (title, preamble) and the signature
block are not clauses.
"""

import re
from dataclasses import dataclass

from app.ingest.model import NormalisedDocument, Paragraph

HEADING = re.compile(r"^\s*(\d{1,2})\s*[.)]\s+(\S.{0,90}?)\s*$")
MERGED = re.compile(r"^\s*(\d{1,2})\s*[.)]\s+([A-Z][A-Za-z ,&'/-]{2,80}?)\s+[–—-]\s+(\S.*)$", re.S)
SIGNATURE = re.compile(r"^\s*signed for and on behalf of", re.I)
MAX_HEADING_WORDS = 10


@dataclass
class Segment:
    ordinal: int
    heading: str
    text: str
    page: int | None
    char_start: int | None
    char_end: int | None


def _heading(para: Paragraph) -> str | None:
    match = HEADING.match(para.text)
    if not match:
        return None
    title = match.group(2)
    if len(title.split()) > MAX_HEADING_WORDS or title.endswith((".", ";", ",")):
        return None
    return f"{match.group(1)}. {title}"


def segment(doc: NormalisedDocument) -> list[Segment]:
    segments: list[Segment] = []
    current: dict | None = None

    def close() -> None:
        if current and current["parts"]:
            text = " ".join(current["parts"])
            segments.append(
                Segment(
                    ordinal=len(segments) + 1,
                    heading=current["heading"],
                    text=text,
                    page=current["page"],
                    char_start=current["start"],
                    char_end=current["end"],
                )
            )

    for para in doc.body():
        if SIGNATURE.match(para.text):
            break
        heading = _heading(para)
        merged = None if heading else MERGED.match(para.text)
        if heading or merged:
            close()
            if merged:
                body = merged.group(3).strip()
                current = {
                    "heading": f"{merged.group(1)}. {merged.group(2).strip()}",
                    "parts": [body],
                    "page": para.page,
                    "start": para.offset + len(para.text) - len(body),
                    "end": para.offset + len(para.text),
                }
            else:
                current = {"heading": heading, "parts": [], "page": para.page, "start": None, "end": None}
            continue
        if current is None:
            continue  # title and preamble
        if current["start"] is None:
            current["start"] = para.offset
        current["parts"].append(para.text)
        current["end"] = para.offset + len(para.text)
    close()
    return segments
