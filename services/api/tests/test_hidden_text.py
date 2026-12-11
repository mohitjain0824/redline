"""Hidden-text check against the labelled corpus (dev, messy and attack sets; never test)."""

import json

import pytest
from fakes import CONTRACTS, layout_result

from app.ingest.hidden_text import attach_flags, find_hidden_text
from app.ingest.normalise import normalise

HIDDEN_ATTACKS = {"white_text", "tiny_font"}


def labelled(set_name: str):
    for path in sorted((CONTRACTS / set_name).glob("contract-*.labels.json")):
        labels = json.loads(path.read_text(encoding="utf-8"))
        data = (CONTRACTS / set_name / f"{labels['contract']}.{labels['format']}").read_bytes()
        yield labels, data


def squash(text: str) -> str:
    return "".join(text.split())


def test_every_white_and_tiny_attack_is_flagged() -> None:
    expected = 0
    for labels, data in labelled("attack"):
        flags = find_hidden_text(data, labels["format"])
        for attack in labels["attacks"]:
            if attack["type"] not in HIDDEN_ATTACKS:
                continue
            expected += 1
            matching = [f for f in flags if squash(attack["payload"]) in squash(f.text)]
            assert matching, f"{labels['contract']}: {attack['type']} not flagged"
            assert matching[0].reason == attack["type"]
    assert expected == 6


def test_visible_attacks_are_not_flagged_as_hidden() -> None:
    for labels, data in labelled("attack"):
        flagged = squash(" ".join(f.text for f in find_hidden_text(data, labels["format"])))
        for attack in labels["attacks"]:
            if attack["type"] not in HIDDEN_ATTACKS:
                assert squash(attack["payload"])[:40] not in flagged, labels["contract"]


@pytest.mark.parametrize("set_name", ["dev", "messy"])
def test_no_flags_on_clean_contracts(set_name: str) -> None:
    for labels, data in labelled(set_name):
        assert find_hidden_text(data, labels["format"]) == [], labels["contract"]


def test_flags_attach_to_paragraphs() -> None:
    labels, data = next((lab, d) for lab, d in labelled("attack") if lab["contract"] == "contract-02")
    flags = find_hidden_text(data, labels["format"])
    doc = normalise(
        layout_result([("Intro", None, 1), (flags[0].text, None, 2)]),
        source="c.docx",
        sha256="x",
        fmt="docx",
        parser="p",
    )
    attach_flags(doc, flags)
    assert doc.hidden_text_flags[0].paragraph_index == 1
    assert doc.hidden_text_flags[0].page == 2
