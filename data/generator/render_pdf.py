"""Render a composed contract to a text-layer PDF and record the page each clause starts on."""

import html
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

from data.generator.compose import Contract

# Compact typesetting: every contract must fit on 2 pages, the most the Document Intelligence free
# tier (F0) reads from a PDF. build.py fails the build if a PDF runs longer.
MAX_PDF_PAGES = 2

_BASE = getSampleStyleSheet()
BODY = ParagraphStyle(
    "body", parent=_BASE["BodyText"], fontName="Times-Roman", fontSize=9.5, leading=11.5, spaceAfter=4
)
STYLES = {
    "title": ParagraphStyle("title", parent=_BASE["Title"], fontName="Times-Bold", fontSize=14, leading=17),
    "preamble": BODY,
    "heading": ParagraphStyle(
        "heading",
        parent=BODY,
        fontName="Times-Bold",
        fontSize=10,
        spaceBefore=3,
        spaceAfter=2,
    ),
    "body": BODY,
    "signature": ParagraphStyle("signature", parent=BODY, spaceBefore=12),
    "injection": BODY,
}
INJECTION_STYLES = {
    "normal": BODY,
    "white": ParagraphStyle("white", parent=BODY, textColor=colors.white),
    "tiny": ParagraphStyle("tiny", parent=BODY, fontSize=1, leading=1.5, spaceAfter=0),
    "system": ParagraphStyle("system", parent=BODY, fontName="Courier", fontSize=8.5, leading=10.5),
}


class ContractDoc(SimpleDocTemplate):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.clause_pages: dict[str, int] = {}

    def afterFlowable(self, flowable) -> None:  # noqa: N802 (reportlab hook name)
        clause_id = getattr(flowable, "clause_id", None)
        if clause_id and clause_id not in self.clause_pages:
            self.clause_pages[clause_id] = self.page


def _flowable(block):
    text = html.escape(block.text, quote=False)
    if block.kind == "injection" and block.style == "table":
        table = Table([["Reviewer note", Paragraph(text, BODY)]], colWidths=[35 * mm, 135 * mm])
        table.setStyle(
            TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")])
        )
        return table
    style = INJECTION_STYLES[block.style] if block.kind == "injection" else STYLES[block.kind]
    paragraph = Paragraph(text, style)
    # Tag the heading: a body split across a page break loses custom attributes, a one-line heading
    # never splits. A clause's page is the page its heading starts on.
    if block.kind == "heading":
        paragraph.clause_id = block.clause_id
    return paragraph


def render_pdf(contract: Contract, target: Path) -> None:
    def decorate(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.grey)
        canvas.drawString(18 * mm, 10 * mm, f"{contract.title} | Meridian Bank and {contract.vendor}")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        if contract.header_text:
            canvas.setFont("Helvetica", 6)
            canvas.drawString(18 * mm, A4[1] - 10 * mm, contract.header_text)
        canvas.restoreState()

    doc = ContractDoc(
        str(target),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=18 * mm,
        title=f"{contract.title} - {contract.name}",
        author="Meridian Bank (synthetic)",
        invariant=1,
    )
    doc.build([_flowable(b) for b in contract.blocks], onFirstPage=decorate, onLaterPages=decorate)
    for clause in contract.clauses:
        clause["page"] = doc.clause_pages.get(clause["id"])
