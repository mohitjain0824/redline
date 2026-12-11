from fakes import layout_result

from app.ingest.normalise import normalise


def _doc(result, fmt="pdf"):
    return normalise(result, source="x.pdf", sha256="ab", fmt=fmt, parser="docintel/test")


def test_body_excludes_page_furniture_and_keeps_offsets() -> None:
    result = layout_result(
        [
            ("MASTER SERVICES AGREEMENT", "title", 1),
            ("1. Fees", "sectionHeading", 1),
            ("Meridian shall pay   the fees\nmonthly.", None, 1),
            ("Master Services Agreement | Page 1", "pageFooter", 1),
            ("2. Term", "sectionHeading", 2),
            ("Runs for 24 months.", None, 2),
            ("2", "pageNumber", 2),
        ]
    )
    doc = _doc(result)
    assert doc.page_count == 2
    assert doc.content == (
        "MASTER SERVICES AGREEMENT\n\n1. Fees\n\nMeridian shall pay the fees monthly.\n\n2. Term\n\n"
        "Runs for 24 months."
    )
    for p in doc.body():
        assert doc.content[p.offset : p.offset + len(p.text)] == p.text
    footer = next(p for p in doc.paragraphs if p.role == "pageFooter")
    assert footer.offset is None and footer.page == 1
    assert [p.page for p in doc.body()] == [1, 1, 1, 2, 2]


def test_pages_from_spans_when_no_bounding_regions() -> None:
    # DOCX results carry no bounding regions; pages come from page spans.
    result = layout_result([("a", None, 1), ("b", None, 1), ("c", None, 2)], with_regions=False)
    assert [p.page for p in _doc(result, "docx").paragraphs] == [1, 1, 2]


def test_tables_and_in_table_paragraphs() -> None:
    result = layout_result([("Intro", None, 1), ("Reviewer note", None, 1), ("Cell text", None, 1)])
    start = result["paragraphs"][1]["spans"][0]["offset"]
    end = result["paragraphs"][2]["spans"][0]["offset"] + len("Cell text")
    result["tables"] = [
        {
            "rowCount": 1,
            "columnCount": 2,
            "cells": [
                {"rowIndex": 0, "columnIndex": 0, "content": "Reviewer note"},
                {"rowIndex": 0, "columnIndex": 1, "content": "Cell text"},
            ],
            "boundingRegions": [{"pageNumber": 1, "polygon": []}],
            "spans": [{"offset": start, "length": end - start}],
        }
    ]
    doc = _doc(result)
    assert [p.in_table for p in doc.paragraphs] == [False, True, True]
    assert doc.tables[0].cells == [["Reviewer note", "Cell text"]]
    assert doc.tables[0].page == 1


def test_empty_paragraphs_are_dropped() -> None:
    doc = _doc(layout_result([("  ", None, 1), ("Text", None, 1)]))
    assert [p.text for p in doc.paragraphs] == ["Text"]
    assert doc.paragraphs[0].index == 0
