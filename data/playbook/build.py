"""Generate rules.json and the three policy PDFs from the Markdown sources in data/playbook/src/.

Run with: uv run --project services/api data/playbook/build.py  (make contracts runs it too)
"""

import html
import re
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from data.playbook.rules import PLAYBOOK_DIR, RULES_JSON, SOURCE, render_rules_json  # noqa: E402

DOCUMENTS = (
    "vendor-contract-playbook",
    "infosec-data-protection-standard",
    "third-party-risk-management-policy",
)

_BASE = getSampleStyleSheet()
STYLES = {
    "h1": ParagraphStyle("h1", parent=_BASE["Title"], fontSize=20, leading=25, alignment=TA_LEFT),
    "h2": ParagraphStyle("h2", parent=_BASE["Heading1"], fontSize=15, leading=19, spaceBefore=14),
    "h3": ParagraphStyle("h3", parent=_BASE["Heading2"], fontSize=12.5, leading=16, spaceBefore=10),
    "body": ParagraphStyle("body", parent=_BASE["BodyText"], fontSize=10.5, leading=15, spaceAfter=6),
}


def inline(text: str) -> str:
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"`(.+?)`", r'<font face="Courier">\1</font>', text)
    return re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", text)


def markdown_flowables(markdown: str) -> list:
    flowables: list = []
    bullets: list[str] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            flowables.append(Paragraph(inline(" ".join(paragraph)), STYLES["body"]))
            paragraph.clear()
        if bullets:
            items = [ListItem(Paragraph(inline(b), STYLES["body"]), leftIndent=12) for b in bullets]
            flowables.append(ListFlowable(items, bulletType="bullet", start="•", leftIndent=12))
            bullets.clear()

    for raw in markdown.splitlines():
        line = raw.rstrip()
        heading = re.match(r"^(#{1,3}) (.+)$", line)
        if heading:
            flush()
            level = len(heading.group(1))
            flowables.append(Paragraph(inline(heading.group(2)), STYLES[f"h{level}"]))
        elif line.startswith("- "):
            if paragraph:
                flush()
            bullets.append(line[2:])
        elif not line.strip():
            flush()
        else:
            if bullets:
                flush()
            paragraph.append(line.strip())
    flush()
    return flowables


def render_pdf(source: Path, target: Path) -> None:
    markdown = source.read_text(encoding="utf-8")
    title = markdown.splitlines()[0].lstrip("# ").strip()

    def footer(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.grey)
        canvas.drawString(20 * mm, 12 * mm, f"{title}  |  Synthetic document for Redline")
        canvas.drawRightString(A4[0] - 20 * mm, 12 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        str(target),
        pagesize=A4,
        leftMargin=22 * mm,
        rightMargin=22 * mm,
        topMargin=20 * mm,
        bottomMargin=22 * mm,
        title=title,
        author="Meridian Bank (synthetic)",
        invariant=1,
    )
    doc.build(markdown_flowables(markdown), onFirstPage=footer, onLaterPages=footer)


def build() -> dict[str, int]:
    RULES_JSON.write_text(
        render_rules_json(SOURCE.read_text(encoding="utf-8")), encoding="utf-8", newline="\n"
    )
    pages = {}
    for name in DOCUMENTS:
        target = PLAYBOOK_DIR / f"{name}.pdf"
        render_pdf(PLAYBOOK_DIR / "src" / f"{name}.md", target)
        pages[name] = len(re.findall(rb"/Type\s*/Page[^s]", target.read_bytes()))
    return pages


if __name__ == "__main__":
    for name, count in build().items():
        print(f"OK playbook {name}.pdf: {count} pages")
