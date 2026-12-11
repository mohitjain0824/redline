"""Scoring logic of make eval-retrieval and the golden set itself (no model or search calls)."""

import json

from evals.retrieval import (
    MODES,
    Case,
    ModeScore,
    best_mode,
    build_report,
    load_dev_cases,
    load_golden,
    render_markdown,
    score_cases,
)

RULES = json.loads(open("data/playbook/rules.json", encoding="utf-8").read())["rules"]
THRESHOLDS = {"m04_gate": {"retrieval_hit_at_3": 0.85}, "v1": {"retrieval_hit_at_3": 0.9}}


def test_golden_set_has_one_case_per_rule_with_matching_type() -> None:
    version, cases = load_golden()
    assert version == "retrieval_cases_v1"
    assert len(cases) == 60 and len({c.id for c in cases}) == 60
    types = {r["rule_id"]: r["clause_type"] for r in RULES}
    assert {c.rule_id for c in cases} == set(types)
    assert all(types[c.rule_id] == c.clause_type for c in cases)
    assert all(len(c.text.split()) >= 15 for c in cases)


def test_golden_cases_do_not_copy_rule_text() -> None:
    _, cases = load_golden()
    rule_text = " ".join(
        " ".join(r[k] for k in ("standard_position", "acceptable_fallback", "unacceptable_position"))
        for r in RULES
    ).casefold()
    for case in cases:
        words = case.text.casefold().split()
        shingles = {" ".join(words[i : i + 8]) for i in range(len(words) - 7)}
        assert not any(s in rule_text for s in shingles), case.id


def test_dev_cases_are_rule_labelled_dev_clauses_only() -> None:
    cases = load_dev_cases()
    assert len(cases) == 99
    assert all(c.id.startswith("contract-") and c.rule_id for c in cases)


def test_mode_score_hits_and_mrr() -> None:
    s = ModeScore("hybrid")
    s.add(Case("a", "LOL-01", "limitation_of_liability", "t"), ["LOL-01", "LOL-02", "LOL-03"])
    s.add(Case("b", "LOL-02", "limitation_of_liability", "t"), ["LOL-01", "LOL-03", "LOL-02"])
    s.add(Case("c", "LOL-04", "limitation_of_liability", "t"), ["LOL-01", "LOL-03", "LOL-02", "LOL-04"])
    assert (s.hit1, s.hit3, s.total) == (1, 2, 3)
    assert round(s.mrr, 4) == round((1 + 1 / 3) / 3, 4)
    assert s.misses == [{"case": "c", "expected": "LOL-04", "got": ["LOL-01", "LOL-03", "LOL-02"]}]


class FakeSearcher:
    def __init__(self, answers: dict[str, list[str]]) -> None:
        self.answers = answers

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        return [[0.0] for _ in texts]

    def ranked_rule_ids(self, mode: str, text: str, vector: list[float], clause_type: str) -> list[str]:
        return self.answers[mode]


def test_score_cases_best_mode_and_gate() -> None:
    cases = [Case("a", "LOL-01", "limitation_of_liability", "t")]
    answers = {"vector": ["X", "Y", "Z"], "hybrid": ["Y", "LOL-01"], "hybrid_filter": ["LOL-01"]}
    scores = score_cases(FakeSearcher(answers), cases)
    assert best_mode(scores) == "hybrid_filter"

    report = build_report(scores, scores, {"run_at": "t"}, THRESHOLDS)
    assert report["passed"] and report["best_mode"] == "hybrid_filter"
    md = render_markdown(report)
    assert "Best config: hybrid_filter, hit@3 100.0%" in md and "PASS" in md

    failing = score_cases(FakeSearcher(dict.fromkeys(MODES, ["X"])), cases)
    assert build_report(failing, failing, {}, THRESHOLDS)["passed"] is False


def test_ties_prefer_mrr_then_simpler_config() -> None:
    cases = [Case("a", "R", "t", "x")]
    tied = score_cases(FakeSearcher(dict.fromkeys(MODES, ["R"])), cases)
    assert best_mode(tied) == "vector"
