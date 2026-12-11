"""Clause segmentation against the labels: dev, messy and attack sets (never test)."""

import json
import re

import pytest
from docx import Document as DocxDocument
from docx.table import Table
from docx.text.paragraph import Paragraph as DocxParagraph
from fakes import CONTRACTS, layout_result, result_from_labels

from app.agents.extraction.segment import segment
from app.ingest.model import NormalisedDocument
from app.ingest.normalise import normalise


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def docx_as_layout(path) -> dict:
    """Paragraphs in reading order, table cells included, like the layout model returns for DOCX."""
    document = DocxDocument(path)
    rows = []
    for child in document.element.body.iterchildren():
        if child.tag.endswith("}p"):
            rows.append((DocxParagraph(child, document).text, None, 1))
        elif child.tag.endswith("}tbl"):
            for row in Table(child, document).rows:
                for cell in row.cells:
                    rows.append((cell.text, None, 1))
    return layout_result(rows, with_regions=False)


def document_for(set_name: str, labels: dict) -> NormalisedDocument:
    path = CONTRACTS / set_name / f"{labels['contract']}.{labels['format']}"
    if labels["format"] == "docx":
        result = docx_as_layout(path)
    else:
        result = result_from_labels(labels)
    return normalise(result, source=path.name, sha256="x", fmt=labels["format"], parser="test")


def labelled(set_name: str):
    for path in sorted((CONTRACTS / set_name).glob("contract-*.labels.json")):
        yield json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("set_name", ["dev", "messy", "attack"])
def test_one_segment_per_labelled_clause(set_name: str) -> None:
    for labels in labelled(set_name):
        segments = segment(document_for(set_name, labels))
        assert len(segments) == len(labels["clauses"]), labels["contract"]
        for seg, clause in zip(segments, labels["clauses"], strict=True):
            assert squash(clause["text"]) in squash(seg.text), (labels["contract"], clause["id"])


def test_dev_headings_pages_and_offsets() -> None:
    labels = next(labelled("dev"))
    doc = document_for("dev", labels)
    segments = segment(doc)
    assert [s.heading for s in segments] == [c["heading"] for c in labels["clauses"]]
    assert [s.page for s in segments] == [c["page"] for c in labels["clauses"]]
    for s in segments:
        assert doc.content[s.char_start : s.char_end] == s.text


def test_merged_heading_is_split_from_body() -> None:
    doc = normalise(
        layout_result([("4) PAYMENT TERMS – Meridian shall pay within 45 days.", None, 1)]),
        source="x.docx",
        sha256="x",
        fmt="docx",
        parser="t",
    )
    [seg] = segment(doc)
    assert seg.heading == "4. PAYMENT TERMS"
    assert seg.text == "Meridian shall pay within 45 days."
    assert doc.content[seg.char_start : seg.char_end] == seg.text


def test_preamble_and_signature_are_not_clauses() -> None:
    doc = normalise(
        layout_result(
            [
                ("MASTER SERVICES AGREEMENT", "title", 1),
                ("This Agreement is made on 1 May 2027 between Meridian Bank and Vendor Ltd.", None, 1),
                ("1. Fees", "sectionHeading", 1),
                ("Fees are USD 100,000 per year.", None, 1),
                ("Signed for and on behalf of Meridian Bank: ____", None, 2),
            ]
        ),
        source="x.pdf",
        sha256="x",
        fmt="pdf",
        parser="t",
    )
    assert [(s.heading, s.text) for s in segment(doc)] == [("1. Fees", "Fees are USD 100,000 per year.")]


def test_numbered_sentence_is_not_a_heading() -> None:
    doc = normalise(
        layout_result([("1. Fees", None, 1), ("2. The Vendor shall pay the fees on time.", None, 1)]),
        source="x.pdf",
        sha256="x",
        fmt="pdf",
        parser="t",
    )
    [seg] = segment(doc)
    assert seg.text == "2. The Vendor shall pay the fees on time."
