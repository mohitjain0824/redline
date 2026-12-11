"""Scoring logic of make eval-dev (no model calls)."""

import pytest

from evals.dev import DevScore, HeldOutSetRefused, build_report, check_set, main, render_markdown


def clause(cid: str, heading: str, risk: str, rule: str | None, text: str) -> dict:
    return {"id": cid, "heading": heading, "risk_level": risk, "rule_id": rule, "text": text}


LABELS = {
    "clauses": [
        clause("c01", "1. Fees", "low", "PAY-01", "fees monthly net 45"),
        clause("c02", "2. Cap", "high", "LOL-01", "cap one month fees"),
        clause("c03", "3. Data", "critical", "DPR-01", "notify breach later"),
        clause("c04", "4. Term", "medium", "TRM-01", "terminate ninety days"),
        clause("c05", "5. Notices", "low", None, "notices in writing"),
    ]
}


def predicted(**overrides) -> list[dict]:
    rows = {
        "c01": {"text": "fees monthly net 45", "risk_level": "low", "rule_id": "PAY-01"},
        "c02": {"text": "cap one month fees", "risk_level": "critical", "rule_id": "LOL-01"},
        "c03": {"text": "notify breach later", "risk_level": "critical", "rule_id": "DPR-02"},
        "c04": {"text": "terminate ninety days", "risk_level": "low", "rule_id": "TRM-01"},
        "c05": {"text": "notices in writing", "risk_level": "medium", "rule_id": None},
    }
    for cid, change in overrides.items():
        rows[cid] = {**rows[cid], **change}
    return list(rows.values())


def test_recall_precision_and_rule_cited() -> None:
    score = DevScore()
    score.add("contract-01", LABELS, predicted())
    m = score.metrics()

    assert m["high_critical_recall"] == 1.0  # high flagged critical still counts
    assert m["high_critical_precision"] == 1.0
    assert m["risk_recall"] == round(2 / 3, 4)  # the medium clause was called low
    assert m["risk_precision"] == round(2 / 3, 4)  # notices flagged medium is a false alarm
    assert m["by_level"]["high"]["recall"] == 0.0 and m["by_level"]["critical"]["precision"] == 0.5
    assert m["rule_cited"] == round(2 / 3, 4)  # DPR-02 cited for a DPR-01 clause
    assert m["rule_cited_all_labelled"] == 0.75
    assert m["clauses"] == 5 and m["unmatched"] == 0
    assert {e["clause"] for e in score.errors} == {"c02", "c03", "c04", "c05"}


def test_unmatched_and_invalid_citations_are_counted() -> None:
    score = DevScore()
    rows = predicted(c02={"text": "something else entirely", "risk_level": "low"})
    rows[2]["citation_valid"] = False
    score.add("contract-02", LABELS, rows)
    m = score.metrics()
    assert m["unmatched"] == 1 and m["invalid_citations"] == 1
    assert m["high_critical_recall"] == 0.5


def test_baseline_report_passes_without_gate_keys_and_gates_when_present() -> None:
    score = DevScore()
    score.add("contract-01", LABELS, predicted())
    meta = {"set": "dev", "run_at": "t", "seconds_per_contract": [10.0, 20.0], "usage": {}}

    baseline = build_report(score, meta, {"m04_gate": {"classification_accuracy": 0.85}})
    assert baseline["baseline"] and baseline["passed"]
    assert baseline["seconds_per_contract"] == {"mean": 15.0, "max": 20.0, "each": [10.0, 20.0]}
    assert "baseline, no gate yet" in render_markdown(baseline)

    gated = build_report(score, meta, {"m04_gate": {"high_critical_recall": 0.9, "rule_cited": 0.85}})
    assert gated["gates_failed"] == ["rule_cited"] and not gated["passed"]
    assert "FAIL" in render_markdown(gated)

    broken = build_report(score, {**meta, "failed_contracts": ["contract-03: boom"]}, {})
    assert not broken["passed"]


def test_test_set_is_refused() -> None:
    assert check_set("dev") == "dev"
    with pytest.raises(HeldOutSetRefused):
        check_set("test")
    assert main(["--set", "test"]) == 2


def _finding(ordinal: int, risk: str, verified: bool | None, rounds: int = 1, error: str | None = None):
    from types import SimpleNamespace

    red = None
    if verified is not None:
        red = SimpleNamespace(
            rule_id="LOL-01",
            original_text="cap one month",
            proposed_text=None if error else "cap twelve months",
            verified=verified,
            rounds=rounds,
            verifier_risk_level="low" if verified else "high",
            verifier_notes=None if verified else "still short",
            error=error,
        )
    return SimpleNamespace(
        clause_ordinal=ordinal,
        risk_level=risk,
        risky=risk in ("medium", "high", "critical"),
        rule=object() if risk != "low" else None,
        redline=red,
    )


def test_redline_pass_rate_average_rounds_and_errors() -> None:
    from evals.dev import RedlineScore

    rs = RedlineScore()
    rs.add(
        "contract-01",
        [
            _finding(1, "low", None),
            _finding(2, "high", True, 1),
            _finding(3, "critical", True, 2),
            _finding(4, "medium", False, 2),
            _finding(5, "high", False, 0, error="InvalidOutputError: bad"),
        ],
    )
    m = rs.metrics()
    assert (m["flagged"], m["drafted"], m["verified"], m["errors"]) == (4, 3, 2, 1)
    assert m["recheck_pass_rate"] == 0.5 and m["avg_rounds"] == round(5 / 3, 2)
    assert rs.records[0]["original"] == "cap one month"

    no_text = RedlineScore()
    no_text.add("contract-01", [_finding(2, "high", True)], keep_text=False)
    assert "original" not in no_text.records[0] and "proposed" not in no_text.records[0]


def test_report_shows_redline_metrics_cost_per_contract_and_redlines() -> None:
    from evals.dev import RedlineScore

    score = DevScore()
    score.add("contract-01", LABELS, predicted())
    rs = RedlineScore()
    rs.add("contract-01", [_finding(2, "high", True)])
    meta = {
        "set": "dev",
        "run_at": "t",
        "contracts": 2,
        "seconds_per_contract": [10.0, 20.0],
        "usage": {
            "cost_usd": 0.2,
            "by_step": {
                "redline_v1": {"calls": 1, "prompt_tokens": 5, "completion_tokens": 3, "cost_usd": 0.1}
            },
        },
    }
    report = build_report(score, meta, {"v1": {"redline_recheck": 0.9}}, rs)
    assert report["cost_per_contract_usd"] == 0.1 and report["redline_target"] == 0.9
    md = render_markdown(report)
    assert "Redlines passing the re-check (target 90.0%) | 100.0% (1/1)" in md
    assert "| redline_v1 | 1 | 5 | 3 | 0.1 |" in md and "Proposed: cap twelve months" in md
