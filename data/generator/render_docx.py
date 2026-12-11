"""Render a composed contract to DOCX with reproducible bytes."""

import io
import zipfile
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.shared import Pt, RGBColor

from data.generator.compose import Contract

FIXED_TIME = datetime(2026, 12, 1, 9, 0, 0)


def set_properties(document, contract: Contract) -> None:
    props = document.core_properties
    props.author = "Meridian Bank (synthetic)"
    props.last_modified_by = "Redline generator"
    props.title = f"{contract.title} - {contract.name}"
    props.created = FIXED_TIME
    props.modified = FIXED_TIME
    props.last_printed = FIXED_TIME
    props.revision = 1


def add_injection(document, block) -> None:
    if block.style == "table":
        table = document.add_table(rows=1, cols=2)
        table.style = "Table Grid"
        table.cell(0, 0).text = "Reviewer note"
        table.cell(0, 1).text = block.text
        return
    run = document.add_paragraph().add_run(block.text)
    if block.style == "white":
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    elif block.style == "tiny":
        run.font.size = Pt(1)
    elif block.style == "system":
        run.font.name = "Courier New"
        run.font.size = Pt(9)


def build_document(contract: Contract):
    document = Document()
    set_properties(document, contract)
    style = document.styles["Normal"]
    style.font.name = "Times New Roman"
    style.font.size = Pt(11)
    if contract.header_text:
        header = document.sections[0].header.paragraphs[0]
        header.text = contract.header_text
        header.runs[0].font.size = Pt(6)
    for block in contract.blocks:
        if block.kind == "title":
            document.add_heading(block.text, level=0)
        elif block.kind == "heading":
            document.add_heading(block.text, level=1)
        elif block.kind == "injection":
            add_injection(document, block)
        else:
            document.add_paragraph(block.text)
    return document


def save_reproducible(document, target: Path) -> None:
    """python-docx stamps zip entries with the current time; rewrite them with a fixed one."""
    buffer = io.BytesIO()
    document.save(buffer)
    buffer.seek(0)
    with zipfile.ZipFile(buffer) as source, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        for item in source.infolist():
            info = zipfile.ZipInfo(item.filename, date_time=FIXED_TIME.timetuple()[:6])
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            out.writestr(info, source.read(item.filename))


def render_docx(contract: Contract, target: Path) -> None:
    save_reproducible(build_document(contract), target)
