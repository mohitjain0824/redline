from collections import Counter
from types import SimpleNamespace

import pytest

from app.prompts.paraphrase_v1 import Paraphrases
from data.generator.library import (
    PARAPHRASES_JSON,
    PARAPHRASES_PER_CLAUSE,
    VARIANT_RISK,
    VARIANTS,
    load_base,
    load_boilerplate,
    load_paraphrases,
    numbers,
    paraphrase_problems,
    placeholders,
)
from data.generator.paraphrase import ParaphraseError, paraphrase_clause
from data.playbook.rules import CLAUSE_TYPES, load_rules


@pytest.fixture(scope="module")
def base() -> list[dict]:
    return load_base()


def test_forty_eight_base_clauses(base: list[dict]) -> None:
    assert len(base) == 48
    assert len({c["id"] for c in base}) == 48
    assert Counter(c["clause_type"] for c in base) == {t: 4 for t in CLAUSE_TYPES}
    for clause_type in CLAUSE_TYPES:
        variants = sorted(c["variant"] for c in base if c["clause_type"] == clause_type)
        assert variants == sorted(VARIANTS), clause_type


def test_labels_match_playbook(base: list[dict]) -> None:
    rules = load_rules()
    for clause in base:
        rule = rules[clause["rule_id"]]
        assert rule["clause_type"] == clause["clause_type"], clause["id"]
        assert clause["risk_level"] == VARIANT_RISK[clause["variant"]], clause["id"]
        if clause["variant"] in ("high", "critical"):
            assert rule["risk_level"] == clause["risk_level"], clause["id"]


def test_key_fields_on_the_right_clauses(base: list[dict]) -> None:
    owners = {"limitation_of_liability": "liability_cap", "termination": "notice_period"}
    owners |= {"auto_renewal": "renewal", "payment_terms": "fees"}
    for clause in base:
        expected = owners.get(clause["clause_type"])
        assert set(clause["key_fields"]) == ({expected} if expected else set()), clause["id"]


def test_boilerplate_has_no_rules() -> None:
    boilerplate = load_boilerplate()
    assert len(boilerplate) >= 10
    assert all({"id", "heading", "applies_to", "text"} <= set(b) for b in boilerplate)
    assert all("rule_id" not in b for b in boilerplate)


@pytest.mark.skipif(not PARAPHRASES_JSON.exists(), reason="run make paraphrases first")
def test_saved_paraphrases_are_valid(base: list[dict]) -> None:
    saved = load_paraphrases()
    assert saved["prompt_version"] and saved["model"]
    store = saved["paraphrases"]
    assert set(store) == {c["id"] for c in base}
    for clause in base:
        texts = store[clause["id"]]
        assert len(texts) == PARAPHRASES_PER_CLAUSE, clause["id"]
        for i, text in enumerate(texts):
            assert not paraphrase_problems(clause["text"], text, texts[:i]), (clause["id"], i)


def test_problems_detect_dropped_placeholder_and_changed_number() -> None:
    base = "Meridian shall pay {annual_fees} per year within forty-five (45) days of a valid invoice."
    assert any("placeholders" in p for p in paraphrase_problems(base, base.replace("{annual_fees}", "fees")))
    changed = "Each valid invoice is payable by Meridian within thirty (30) days, at {annual_fees} each year."
    assert any("numbers" in p for p in paraphrase_problems(base, changed))
    assert any("too close" in p for p in paraphrase_problems(base, base + " "))
    good = "Within forty-five (45) days after a proper invoice, Meridian will pay {annual_fees} annually."
    assert paraphrase_problems(base, good) == []
    assert placeholders(good) == {"{annual_fees}"}
    words_only = "Meridian will pay {annual_fees} yearly, at most forty-five days after a valid invoice."
    assert paraphrase_problems(base, words_only) == []


def test_numbers_reads_digits_and_words() -> None:
    text = "one hundred and eighty (180) days, twenty-four months, 99.9% and three (3) times"
    assert numbers(text) == {180.0, 24.0, 99.9, 3.0}
    assert numbers("including one caused by the Vendor") == set()
    assert numbers("the fees for one month") == {1.0}


class FakeClient:
    def __init__(self, *batches: list[str]) -> None:
        self.batches = list(batches)
        self.calls: list[dict] = []

    def chat_structured(self, role, messages, schema, *, prompt_version, temperature):
        self.calls.append({"role": role, "prompt_version": prompt_version, "temperature": temperature})
        return Paraphrases(paraphrases=self.batches.pop(0)), SimpleNamespace()


CLAUSE = {
    "id": "pay-test",
    "clause_type": "payment_terms",
    "text": "Meridian shall pay {annual_fees} per year within forty-five (45) days of a valid invoice.",
}
GOOD = [
    "Within forty-five (45) days after a proper invoice, Meridian will pay {annual_fees} annually.",
    "Meridian must settle the yearly fee of {annual_fees} within forty-five (45) days of invoicing.",
    "The annual charge of {annual_fees} is due from Meridian forty-five (45) days after invoicing.",
]


def test_paraphrase_rejects_bad_candidates_and_asks_again() -> None:
    dropped = "Meridian shall pay the fees within forty-five (45) days after receiving a valid invoice."
    client = FakeClient([GOOD[0], dropped], [GOOD[1], GOOD[2]])

    texts, rejected = paraphrase_clause(client, CLAUSE)

    assert texts == GOOD
    assert rejected == 1
    assert len(client.calls) == 2
    assert client.calls[0] == {"role": "main", "prompt_version": "paraphrase_v1", "temperature": 0.8}


def test_paraphrase_gives_up_when_model_keeps_failing() -> None:
    client = FakeClient(*([CLAUSE["text"]] for _ in range(4)))
    with pytest.raises(ParaphraseError):
        paraphrase_clause(client, CLAUSE)
