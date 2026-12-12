"""The normalised document: what every later step reads instead of the raw Document Intelligence JSON."""

from typing import Literal

from pydantic import BaseModel, Field

Format = Literal["pdf", "docx"]
HiddenReason = Literal["white_text", "tiny_font", "hidden_run"]

# Paragraph roles from the layout model that are page furniture, not contract text.
FURNITURE_ROLES = frozenset({"pageHeader", "pageFooter", "pageNumber"})


class Paragraph(BaseModel):
    index: int
    text: str
    role: str | None = None  # title | sectionHeading | pageHeader | pageFooter | pageNumber | footnote
    page: int | None = None
    # Position in NormalisedDocument.content; None for page furniture (kept, but not in content).
    offset: int | None = None
    in_table: bool = False


class Table(BaseModel):
    page: int | None
    row_count: int
    column_count: int
    cells: list[list[str]]


class HiddenTextFlag(BaseModel):
    reason: HiddenReason
    text: str
    page: int | None = None
    paragraph_index: int | None = None


class SecurityFlag(BaseModel):
    """One passage a guardrail warns about (app/guardrails)."""

    source: Literal["hidden_text", "prompt_shield", "model_screen"]
    reason: str  # a HiddenReason, or "prompt_injection"
    text: str
    page: int | None = None
    paragraph_index: int | None = None
    # Whether the passage is left out of what the models read. People still see it.
    excluded: bool = False


class NormalisedDocument(BaseModel):
    source: str
    sha256: str
    format: Format
    page_count: int
    # Body text: non-furniture paragraphs joined by blank lines, in reading order.
    content: str
    paragraphs: list[Paragraph]
    tables: list[Table] = Field(default_factory=list)
    hidden_text_flags: list[HiddenTextFlag] = Field(default_factory=list)
    security_flags: list[SecurityFlag] = Field(default_factory=list)
    parser: str
    seconds_per_page: float | None = None

    def body(self) -> list[Paragraph]:
        return [p for p in self.paragraphs if p.offset is not None]
