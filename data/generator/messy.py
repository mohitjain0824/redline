"""Messy variants: scanned-looking PDFs (images only, no text layer) and badly formatted DOCX."""

import random
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.shared import Pt
from PIL import Image, ImageDraw, ImageFont

from data.generator.compose import Contract
from data.generator.render_docx import save_reproducible, set_properties

PAGE = (1240, 1754)  # A4 at 150 dpi
# Compact enough for 2 pages (the Document Intelligence F0 limit), while text stays ~9 pt,
# above the OCR minimum of 8 pt at 150 dpi.
MARGIN = 80
BODY_PX, HEADING_PX, LINE_PX = 20, 22, 26
FIXED_TIME = datetime(2026, 12, 1, 9, 0, 0)


def _wrap(text: str, font, width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if font.getlength(trial) <= width:
            line = trial
        else:
            lines.append(line)
            line = word
    return lines + [line] if line else lines


def _scan_effects(page: Image.Image, rng: random.Random) -> Image.Image:
    draw = ImageDraw.Draw(page)
    for _ in range(900):
        x, y = rng.randrange(PAGE[0]), rng.randrange(PAGE[1])
        shade = rng.randrange(90, 200)
        draw.point((x, y), fill=shade)
    for _ in range(3):
        y = rng.randrange(PAGE[1])
        draw.line((0, y, PAGE[0], y + rng.randrange(-4, 5)), fill=rng.randrange(200, 225), width=1)
    angle = rng.uniform(-1.4, 1.4)
    return page.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=232)


def render_scanned_pdf(contract: Contract, target: Path, rng: random.Random) -> None:
    body_font = ImageFont.load_default(size=BODY_PX)
    bold_font = ImageFont.load_default(size=HEADING_PX)
    line_height, width = LINE_PX, PAGE[0] - 2 * MARGIN
    pages: list[Image.Image] = []
    page = draw = None
    y = PAGE[1]

    def new_page():
        nonlocal page, draw, y
        if page is not None:
            pages.append(page)
        page = Image.new("L", PAGE, 236)
        draw = ImageDraw.Draw(page)
        y = MARGIN

    pages_by_clause: dict[str, int] = {}
    for block in contract.blocks:
        font = bold_font if block.kind in ("title", "heading") else body_font
        lines = _wrap(block.text, font, width)
        if y + line_height * min(len(lines), 3) > PAGE[1] - MARGIN:
            new_page()
        if block.kind == "body" and block.clause_id:
            pages_by_clause[block.clause_id] = len(pages) + 1
        for line in lines:
            if y + line_height > PAGE[1] - MARGIN:
                new_page()
            draw.text((MARGIN, y), line, fill=rng.randrange(25, 60), font=font)
            y += line_height
        y += line_height // 3
    pages.append(page)

    scanned = [_scan_effects(p, rng) for p in pages]
    scanned[0].save(
        target,
        "PDF",
        save_all=True,
        append_images=scanned[1:],
        resolution=150,
        title=f"Scan {contract.name}",
        creationDate=FIXED_TIME.timetuple(),
        modDate=FIXED_TIME.timetuple(),
    )
    for clause in contract.clauses:
        clause["page"] = pages_by_clause.get(clause["id"])
    contract.messy = {"kind": "scanned_pdf", "pages": len(scanned), "text_layer": False}


def render_bad_docx(contract: Contract, target: Path, rng: random.Random) -> None:
    """No heading styles, broken numbering, merged paragraphs, manual line breaks, a clause in a table."""
    document = Document()
    set_properties(document, contract)
    bodies = [b for b in contract.blocks if b.kind == "body"]
    merged = set(rng.sample([b.clause_id for b in bodies], 3))
    in_table = rng.choice([b.clause_id for b in bodies if b.clause_id not in merged])
    broken = rng.sample(range(len(bodies)), 2)
    number_shift = 0
    defects = {
        "heading_styles": False,
        "merged_heading_and_body": sorted(merged),
        "clause_in_table": in_table,
        "numbering_errors": [],
        "manual_line_breaks": True,
    }

    pending_heading = None
    for block in contract.blocks:
        if block.kind == "heading":
            index = next(i for i, b in enumerate(bodies) if b.clause_id == block.clause_id)
            if index in broken:
                number_shift += 1
                defects["numbering_errors"].append(block.clause_id)
            number, _, title = block.text.partition(". ")
            pending_heading = f"{int(number) + number_shift}) {title.upper()}"
            if block.clause_id not in merged:
                run = document.add_paragraph().add_run(pending_heading)
                run.bold = rng.random() < 0.6
                run.font.size = Pt(rng.choice([10, 11, 12]))
                pending_heading = None
            continue
        if block.kind == "body" and block.clause_id == in_table:
            table = document.add_table(rows=1, cols=1)
            table.cell(0, 0).text = block.text
            continue
        paragraph = document.add_paragraph()
        if block.kind == "body" and pending_heading:
            paragraph.add_run(f"{pending_heading} – ").bold = True
            pending_heading = None
        words = block.text.split(" ")
        cuts = sorted(rng.sample(range(1, len(words)), min(2, len(words) - 1))) if len(words) > 12 else []
        start = 0
        for cut in cuts + [len(words)]:
            run = paragraph.add_run(" ".join(words[start:cut]))
            if cut != len(words):
                run.add_break()
            start = cut
    save_reproducible(document, target)
    contract.messy = {"kind": "bad_docx", **defects}
