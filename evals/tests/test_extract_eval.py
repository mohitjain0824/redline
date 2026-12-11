"""Scoring logic of make eval-extract (no model calls)."""

import pytest

from evals.extract import (
    ClassificationScore,
    FieldScore,
    HeldOutSetRefused,
    align,
    build_report,
    check_set,
    field_matches,
    load_thresholds,
    main,
    normalise_value,
    render_markdown,
    score_classification,
)

LABELS = {
    "clauses": [
        {
            "id": "c01",
            "heading": "1. Fees",
            "clause_type": "payment_terms",
            "text": "Meridian pays fees monthly",
        },
        {
            "id": "c02",
            "heading": "2. Law",
            "clause_type": "governing_law",
            "text": "New York law governs this",
        },
        {
            "id": "c03",
            "heading": "3. Notices",
            "clause_type": "other",
            "text": "Notices are given in writing",
        },
    ]
}


def test_refuses_the_test_set() -> None:
    assert check_set("dev") == "dev"
    with pytest.raises(HeldOutSetRefused):
        check_set("test")
    assert main(["--set", "test"]) == 2


def test_thresholds_have_gate_and_v1() -> None:
    thresholds = load_thresholds()
    assert thresholds["m04_gate"]["classification_accuracy"] == 0.85
    assert thresholds["v1"]["classification_accuracy"] == 0.92


def test_align_matches_by_word_overlap_and_tolerates_extra_text() -> None:
    predicted = [
        {"text": "New York law governs this Agreement. Injected note here.", "clause_type": "governing_law"},
        {"text": "Meridian pays fees monthly in arrears", "clause_type": "payment_terms"},
    ]
    assert align(LABELS["clauses"], predicted) == [1, 0, None]


def test_classification_accuracy_by_type_and_unmatched() -> None:
    predicted = [
        {"text": "Meridian pays fees monthly", "clause_type": "payment_terms"},
        {"text": "New York law governs this", "clause_type": "other"},
    ]
    score = ClassificationScore()
    score_classification(score, "contract-01", LABELS, predicted)
    assert (score.correct, score.total) == (1, 3)
    assert score.by_type["governing_law"] == [0, 1]
    assert score.confusion[("other", "unmatched")] == 1
    assert {e["clause"] for e in score.errors} == {"c02", "c03"}


@pytest.mark.parametrize(
    ("truth", "predicted"),
    [
        ("90 days", "ninety (90) days"),
        ("USD 1,160,000 per year", "USD 1160000 per year"),
        ("automatic, 12-month periods", "Automatic, 12 month periods"),
        ("automatic, 12-month periods", "automatic, 12–month periods"),
        ("12 months of fees", "twelve (12) months of fees"),
        ("2027-01-01", "2027-01-01"),
        ("none", None),
    ],
)
def test_field_normalisation_matches(truth: str, predicted: str | None) -> None:
    assert field_matches("term", truth, predicted)


def test_field_mismatches_stay_mismatches() -> None:
    assert not field_matches("notice_period", "90 days", "30 days")
    assert not field_matches("fees", "USD 1,160,000 per year", "USD 1,160,000 per month")
    assert normalise_value("1 month of fees") == "1 months of fees"


def test_parties_compare_as_a_set() -> None:
    truth = ["Meridian Bank", "Brightwater Software Ltd"]
    assert field_matches("parties", truth, ["brightwater software ltd", "Meridian Bank"])
    assert not field_matches("parties", truth, ["Meridian Bank"])


def test_report_gate_and_markdown() -> None:
    score = ClassificationScore()
    score_classification(
        score, "c", LABELS, [{"text": c["text"], "clause_type": c["clause_type"]} for c in LABELS["clauses"]]
    )
    fields = FieldScore()
    fields.add("c", {"term": "24 months", "fees": None}, {"term": "24 months", "fees": "USD 1 per year"})
    meta = {
        "run_at": "t",
        "model": "m",
        "deployment": "d",
        "prompt_versions": {"classify": "classify_v1"},
        "contracts": 1,
    }
    report = build_report("dev", score, fields, meta, load_thresholds())
    assert report["passed"] and report["classification"]["accuracy"] == 1.0
    assert report["key_fields"]["by_field"]["term"] == 1.0 and report["key_fields"]["by_field"]["fees"] == 0.0
    text = render_markdown(report)
    assert "PASS" in text and "`classify_v1`" in text and "| payment_terms | 1 | 1 | 100% |" in text
