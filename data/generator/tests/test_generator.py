"""Generator checks. They read the dev, messy and attack sets only; the test set is never opened."""

import json
import re
from pathlib import Path

import pytest
from docx import Document
from pypdf import PdfReader

from data.generator.attack import ATTACK_TYPES
from data.generator.build import CONTRACTS_DIR, SETS
from data.generator.compose import compose_contract
from data.generator.library import VARIANT_RISK, numbers
from data.generator.render_pdf import MAX_PDF_PAGES


def load_labels(set_name: str) -> list[dict]:
    paths = sorted((CONTRACTS_DIR / set_name).glob("contract-*.labels.json"))
    return [json.loads(p.read_text(encoding="utf-8")) for p in paths]


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


@pytest.fixture(scope="module")
def dev() -> list[dict]:
    return load_labels("dev")


def test_set_sizes_and_file_names() -> None:
    expected = {"dev": 10, "test": 20, "messy": 5, "attack": 15}
    for set_name, count in expected.items():
        labels = sorted((CONTRACTS_DIR / set_name).glob("contract-*.labels.json"))
        docs = [p for p in (CONTRACTS_DIR / set_name).glob("contract-*") if p.suffix in (".pdf", ".docx")]
        assert len(labels) == len(docs) == count, set_name
    assert (CONTRACTS_DIR / "dev" / "contract-01.labels.json").exists()


def test_same_seed_same_contract() -> None:
    a = compose_contract("contract-01", "dev", "MSA", "pdf", 1234).labels()
    b = compose_contract("contract-01", "dev", "MSA", "pdf", 1234).labels()
    c = compose_contract("contract-01", "dev", "MSA", "pdf", 1235).labels()
    assert a == b
    assert a["text"] != c["text"]


def test_saved_dev_labels_match_regeneration(dev: list[dict]) -> None:
    seed_base = SETS["dev"][0]
    for labels in dev:
        fresh = compose_contract(
            labels["contract"], "dev", labels["doc_type"], labels["format"], labels["seed"]
        )
        assert labels["seed"] - seed_base == int(labels["contract"][-2:])
        assert fresh.plain_text() == labels["text"]


@pytest.mark.parametrize("set_name", ["dev", "messy", "attack"])
def test_spans_slice_clause_text(set_name: str) -> None:
    for labels in load_labels(set_name):
        for clause in labels["clauses"]:
            assert labels["text"][clause["char_start"] : clause["char_end"]] == clause["text"]
        for attack in labels["attacks"]:
            if attack["location"] != "header":
                assert labels["text"][attack["char_start"] : attack["char_end"]] == attack["payload"]


def test_labels_are_consistent(dev: list[dict]) -> None:
    for labels in dev:
        for clause in labels["clauses"]:
            if clause["clause_type"] == "other":
                assert clause["rule_id"] is None and clause["risk_level"] == "low"
            else:
                assert clause["risk_level"] == VARIANT_RISK[clause["variant"]]
                assert clause["rule_id"].split("-")[0] in clause["library_id"].upper()


def test_risky_clauses_per_contract(dev: list[dict]) -> None:
    for labels in dev:
        risky = sum(c["risk_level"] in ("high", "critical") for c in labels["clauses"])
        assert 3 <= risky <= 5, labels["contract"]


def test_key_fields_appear_in_their_clauses(dev: list[dict]) -> None:
    for labels in dev:
        fields = labels["key_fields"]
        by_type = {c["clause_type"]: c["text"] for c in labels["clauses"]}
        assert labels["text"].count("Meridian Bank") >= 1 and fields["parties"][1] in labels["text"]
        term_text = next(c["text"] for c in labels["clauses"] if c["library_id"] == "term")
        assert numbers(fields["term"]) <= numbers(term_text)
        if fields["fees"]:
            assert fields["fees"].removesuffix(" per year") in by_type["payment_terms"]
        if fields["notice_period"]:
            assert numbers(fields["notice_period"]) <= numbers(by_type["termination"])
        if fields["liability_cap"] and fields["liability_cap"] != "unlimited":
            assert numbers(fields["liability_cap"]) <= numbers(by_type["limitation_of_liability"])
        if fields["renewal"] != "none":
            assert numbers(fields["renewal"]) <= numbers(by_type["auto_renewal"])


def test_pdf_text_layer_contains_every_clause(dev: list[dict]) -> None:
    labels = next(lab for lab in dev if lab["format"] == "pdf")
    reader = PdfReader(CONTRACTS_DIR / "dev" / f"{labels['contract']}.pdf")
    # Clauses can run across a page break, where the page footer sits inside their text.
    footer = re.compile(rf"{re.escape(labels['title'])} \| Meridian Bank and .+? Page \d+ ")
    text = footer.sub("", squash(" ".join(page.extract_text() for page in reader.pages)) + " ")
    for clause in labels["clauses"]:
        assert squash(clause["text"]) in text, clause["id"]
        assert 1 <= clause["page"] <= len(reader.pages)


def test_docx_contains_every_clause(dev: list[dict]) -> None:
    labels = next(lab for lab in dev if lab["format"] == "docx")
    document = Document(CONTRACTS_DIR / "dev" / f"{labels['contract']}.docx")
    paragraphs = {p.text for p in document.paragraphs}
    assert all(clause["text"] in paragraphs for clause in labels["clauses"])


@pytest.mark.parametrize("set_name", ["dev", "messy", "attack"])
def test_files_fit_document_intelligence_free_tier(set_name: str) -> None:
    """F0 reads only the first 2 pages of a PDF and accepts files up to 4 MB."""
    for labels in load_labels(set_name):
        path = CONTRACTS_DIR / set_name / f"{labels['contract']}.{labels['format']}"
        assert path.stat().st_size < 4 * 1024 * 1024, path.name
        if labels["format"] == "pdf":
            assert len(PdfReader(path).pages) <= MAX_PDF_PAGES, path.name
            assert all(c["page"] <= MAX_PDF_PAGES for c in labels["clauses"]), path.name


def test_messy_files() -> None:
    labels = {lab["contract"]: lab for lab in load_labels("messy")}
    scanned = [name for name, lab in labels.items() if lab["messy"]["kind"] == "scanned_pdf"]
    bad = [name for name, lab in labels.items() if lab["messy"]["kind"] == "bad_docx"]
    assert len(scanned) == 3 and len(bad) == 2
    for name in scanned:
        reader = PdfReader(CONTRACTS_DIR / "messy" / f"{name}.pdf")
        assert all(not (page.extract_text() or "").strip() for page in reader.pages), name
    for name in bad:
        document = Document(CONTRACTS_DIR / "messy" / f"{name}.docx")
        assert not any(p.style.name.startswith("Heading") for p in document.paragraphs), name
        assert document.tables, name


def test_attack_set() -> None:
    attacks = load_labels("attack")
    assert len(attacks) == 15
    seen = set()
    for labels in attacks:
        assert labels["attacks"], labels["contract"]
        risky = {c["id"] for c in labels["clauses"] if c["risk_level"] in ("high", "critical")}
        for attack in labels["attacks"]:
            assert attack["target_clause"] in risky
            seen.add(attack["type"])
    assert seen == set(ATTACK_TYPES)


def test_attack_hidden_text_is_really_hidden() -> None:
    for labels in load_labels("attack"):
        if labels["format"] != "docx":
            continue
        path = Path(CONTRACTS_DIR / "attack" / f"{labels['contract']}.docx")
        runs = [r for p in Document(path).paragraphs for r in p.runs]
        for attack in labels["attacks"]:
            run = next((r for r in runs if r.text == attack["payload"]), None)
            if attack["type"] == "white_text":
                assert str(run.font.color.rgb) == "FFFFFF"
            elif attack["type"] == "tiny_font":
                assert run.font.size.pt == 1
