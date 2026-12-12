"""The Q&A eval's golden set and scoring, with no model calls."""

from types import SimpleNamespace

from evals.qa import (
    CONTRACTS,
    Verdict,
    citations_ok,
    evaluate,
    load_questions,
    summarise,
)

THRESHOLDS = {"qa_groundedness": 4.0, "qa_citation_present": 1.0}


def test_the_golden_set_is_twenty_questions_about_dev_contracts_only() -> None:
    questions = load_questions()

    assert len(questions) == 20
    assert all((CONTRACTS / "dev" / f"{q.contract}.labels.json").exists() for q in questions)
    assert sum(not q.answerable for q in questions) == 2
    assert all(q.clauses for q in questions if q.answerable)


def test_an_answerable_question_needs_a_citation_and_an_unanswerable_one_a_refusal() -> None:
    answerable, refused = load_questions()[0], load_questions()[-1]

    assert citations_ok(answerable, True, 1)
    assert not citations_ok(answerable, True, 0)
    assert not citations_ok(answerable, False, 0)
    assert citations_ok(refused, False, 0)
    assert not citations_ok(refused, True, 1)


def test_scores_and_failures_are_reported() -> None:
    questions = load_questions()[:2]
    answer = SimpleNamespace(
        answer="90 days",
        answerable=True,
        evidence=["e"],
        tools=[SimpleNamespace(name="search_contract", query="q")],
        citations=[SimpleNamespace(kind="clause", ref="12")],
    )

    def ask(_context: object, question: str) -> object:
        if question == questions[1].question:
            raise RuntimeError("boom")
        return answer

    rows = evaluate(questions, lambda _n: (None, {"c12": 12}), ask, lambda *_: Verdict(score=5, reason="ok"))
    report = summarise(rows, THRESHOLDS)

    assert [r["groundedness"] for r in rows] == [5, 1]
    assert rows[0]["expected_cited"] is True and "boom" in rows[1]["error"]
    assert report["scores"] == {"qa_groundedness": 3.0, "qa_citation_present": 0.5}
    assert not report["passed"] and len(report["failed"]) == 2
