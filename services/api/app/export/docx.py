"""The review as a Word document: the risk memo, then the contract with its redlines.

Redlines are real tracked changes (w:ins / w:del by "Redline"), so Word's Review pane lists them and
each can be accepted or rejected there. A rejected redline is not applied; its clause keeps a comment.
The body is rebuilt from the extracted clauses, so the vendor's own layout is not preserved.
"""

import io
import itertools
import re
from collections.abc import Iterator
from datetime import UTC, datetime

from docx import Document
from docx.document import Document as WordDocument
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from app.agents.redline.diff import word_diff
from app.agents.summary.resolution import decided_text, resolution
from app.db.models import Finding, Review

AUTHOR = "Redline"
# Characters XML 1.0 cannot hold (parsed PDFs sometimes carry them).
_ILLEGAL = re.compile(r"[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]")


def _clean(text: str) -> str:
    return _ILLEGAL.sub("", text).replace("\r\n", "\n").replace("\r", "\n")


def _text_run(text: str, tag: str = "w:t"):  # type: ignore[no-untyped-def]  # an lxml element
    """A w:r holding `text`; newlines become line breaks."""
    run = OxmlElement("w:r")
    for i, line in enumerate(text.split("\n")):
        if i:
            run.append(OxmlElement("w:br"))
        element = OxmlElement(tag)
        element.set(qn("xml:space"), "preserve")
        element.text = line
        run.append(element)
    return run


class _Changes:
    """Writes tracked insertions and deletions, numbering them as Word requires."""

    def __init__(self, when: datetime) -> None:
        self.ids: Iterator[int] = itertools.count(1000)
        self.date = when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    def add(self, paragraph: Paragraph, op: str, text: str) -> Run:
        run = _text_run(text, "w:delText" if op == "delete" else "w:t")
        if op == "equal":
            paragraph._p.append(run)
        else:
            change = OxmlElement("w:del" if op == "delete" else "w:ins")
            change.set(qn("w:id"), str(next(self.ids)))
            change.set(qn("w:author"), AUTHOR)
            change.set(qn("w:date"), self.date)
            change.append(run)
            paragraph._p.append(change)
        return Run(run, paragraph)


def _bold_line(document: WordDocument, label: str, text: str) -> None:
    paragraph = document.add_paragraph()
    paragraph.add_run(f"{label}: ").bold = True
    paragraph.add_run(_clean(text))


def _memo(document: WordDocument, review: Review) -> None:
    memo = review.memo or {}
    document.add_heading("Risk memo", level=1)
    meta = document.add_paragraph(
        f"{review.contract.filename} · review {review.id} · "
        f"{review.clause_count} clauses, {review.finding_count} flagged"
    )
    meta.runs[0].font.size = Pt(9)
    meta.runs[0].font.color.rgb = RGBColor(0x60, 0x60, 0x60)
    if not memo:
        document.add_paragraph("No memo was written for this review.")
        return
    document.add_paragraph().add_run(_clean(memo["headline"])).bold = True
    _bold_line(document, "Highest risk", memo["highest_risk"])
    document.add_paragraph(_clean(memo["summary"]))
    if memo["key_risks"]:
        table = document.add_table(rows=1, cols=4)
        table.style = "Light Grid Accent 1"
        for cell, title in zip(table.rows[0].cells, ("Clause", "Risk", "Issue", "Resolution"), strict=True):
            cell.text = title
        for risk in memo["key_risks"]:
            rule = " ".join(x for x in (risk["rule_id"], risk["rule_title"]) if x)
            values = (
                f"{risk['clause']}. {risk['heading'] or ''}".strip(),
                f"{risk['risk_level']}\n{rule}".strip(),
                risk["issue"],
                risk["resolution"],
            )
            for cell, value in zip(table.add_row().cells, values, strict=True):
                cell.text = _clean(value)
                cell.paragraphs[0].runs[0].font.size = Pt(9)
    _bold_line(document, "Recommendation", memo["recommendation"])
    if memo["open_items"]:
        document.add_paragraph().add_run("Open items").bold = True
        for item in memo["open_items"]:
            document.add_paragraph(_clean(item), style="List Bullet")


def _comment(document: WordDocument, runs: list[Run], finding: Finding) -> None:
    rule = f"[{finding.rule_id}] " if finding.rule_id else ""
    text = f"{rule}{finding.risk_level} risk. {finding.rationale}\n{resolution(finding)}"
    document.add_comment(runs, text=_clean(text), author=AUTHOR, initials="RL")


def _clause(document: WordDocument, changes: _Changes, text: str, finding: Finding | None) -> None:
    paragraph = document.add_paragraph()
    flagged = finding is not None and finding.risk_level != "low"
    new_text = decided_text(finding) if flagged else None
    if not new_text:
        run = changes.add(paragraph, "equal", _clean(text))
        if flagged:
            _comment(document, [run], finding)
        return
    runs = [changes.add(paragraph, op["op"], op["text"]) for op in word_diff(_clean(text), _clean(new_text))]
    _comment(document, [runs[0], runs[-1]], finding)


def build_docx(review: Review, *, when: datetime | None = None) -> bytes:
    document = Document()
    document.styles["Normal"].font.size = Pt(10.5)
    _memo(document, review)

    document.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    document.add_heading("Contract with redlines", level=1)
    changes = _Changes(when or datetime.now(UTC))
    findings = {f.clause_ordinal: f for f in review.findings}
    for clause in review.contract.clauses:
        if clause.heading:
            document.add_heading(_clean(clause.heading), level=2)
        _clause(document, changes, clause.text, findings.get(clause.ordinal))

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
