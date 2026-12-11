import json
from pathlib import Path

import pytest
from fakes import CONTRACTS, FakeDocIntel, layout_result, result_from_labels

from app.ingest.batch import contract_files, ingest_corpus, summary
from app.ingest.pipeline import IngestError, ingest_bytes, page_units
from app.settings import Settings


def dev_file(name: str) -> tuple[dict, bytes]:
    labels = json.loads((CONTRACTS / "dev" / f"{name}.labels.json").read_text(encoding="utf-8"))
    return labels, (CONTRACTS / "dev" / f"{name}.{labels['format']}").read_bytes()


def test_ingests_a_dev_pdf(settings: Settings) -> None:
    labels, data = dev_file("contract-01")
    client = FakeDocIntel(settings)
    client.add(data, result_from_labels(labels))
    doc = ingest_bytes(data, "contract-01.pdf", client)
    assert doc.format == "pdf" and doc.page_count == 2
    assert doc.seconds_per_page == 0.75
    assert doc.hidden_text_flags == []
    assert labels["clauses"][0]["heading"] in doc.content
    assert "Page 1" not in doc.content  # footers are not body text


def test_refuses_pdf_over_page_limit(settings: Settings) -> None:
    _, data = dev_file("contract-01")
    client = FakeDocIntel(settings.model_copy(update={"docintel_max_pages": 1}))
    with pytest.raises(IngestError, match="2 pages"):
        ingest_bytes(data, "contract-01.pdf", client)
    assert client.calls == 0


def test_detects_dropped_pages(settings: Settings) -> None:
    labels, data = dev_file("contract-01")
    client = FakeDocIntel(settings)
    client.add(data, layout_result([("Only page one", None, 1)]))
    with pytest.raises(IngestError, match="1 of 2 pages"):
        ingest_bytes(data, "contract-01.pdf", client)


def test_detects_truncated_docx(settings: Settings) -> None:
    labels, data = dev_file("contract-05")
    assert labels["format"] == "docx"
    client = FakeDocIntel(settings)
    client.add(data, layout_result([(labels["text"][:2000], None, 1)]))
    with pytest.raises(IngestError, match="characters"):
        ingest_bytes(data, "contract-05.docx", client)


def test_page_units() -> None:
    _, pdf = dev_file("contract-01")
    labels, docx = dev_file("contract-05")
    assert page_units(pdf, "pdf") == 2
    assert page_units(docx, "docx") == -(-len(" ".join(labels["text"].split())) // 3000)


def test_unsupported_type(settings: Settings) -> None:
    with pytest.raises(IngestError, match="unsupported"):
        ingest_bytes(b"hello", "notes.txt", FakeDocIntel(settings))


def test_broken_pdf_is_a_plain_error(settings: Settings) -> None:
    client = FakeDocIntel(settings)
    with pytest.raises(IngestError, match="broken.pdf: not a readable PDF"):
        ingest_bytes(b"%PDF-1.4\n% truncated\n", "broken.pdf", client)
    assert client.calls == 0


def test_batch_writes_json_and_counts(settings: Settings, tmp_path: Path) -> None:
    client = FakeDocIntel(settings)
    files = contract_files(CONTRACTS, ("dev",))
    assert len(files) == 10
    for _set_name, path in files[:9]:
        labels = json.loads(path.with_name(f"{path.stem}.labels.json").read_text(encoding="utf-8"))
        client.add(path.read_bytes(), result_from_labels(labels))
    lines: list[str] = []
    result = ingest_corpus(files, client, tmp_path, echo=lines.append)
    assert result.parsed == 9 and result.failed == ["dev/contract-10.pdf"]
    assert (tmp_path / "dev" / "contract-01.json").exists()
    assert result.page_units >= 18
    text = summary(result)
    assert "parsed 9 of 10 files" in text and "seconds per page: mean" in text
    assert any(line.startswith("FAIL") for line in lines)
