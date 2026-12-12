"""Evals in CI: the table, the cost cap, and what can be run."""

import json
from pathlib import Path

import pytest

from evals import ci

REPORTS = {
    "eval-extract": {
        "classification": {"accuracy": 1.0},
        "key_fields": {"exact_match": 0.971},
        "usage": {"cost_usd": 0.01},
    },
    "eval-retrieval": {
        "best_mode": "hybrid",
        "golden": {"hybrid": {"hit_at_3": 0.983}},
        "usage": {"cost_usd": 0.001},
    },
    "eval-dev": {
        "metrics": {"high_critical_recall": 1.0, "risk_precision": 0.98, "rule_cited": 0.93},
        "redline_metrics": {"recheck_pass_rate": 0.95},
        "usage": {"cost_usd": 0.093},
    },
}
OK = {name: {"exit_code": 0, "error": None, "seconds": 60} for name in REPORTS}


def test_all_passing_evals_pass_with_their_scores_and_total_cost() -> None:
    table, passed = ci.summarise(OK, REPORTS)

    assert passed and table.startswith(ci.MARKER) and "## Evals: PASS" in table
    assert "hit@3 98.3%" in table and "rule cited 93.0%" in table
    assert "Model cost USD 0.104, cap 1.00: within" in table


def test_one_failing_eval_fails_the_run() -> None:
    results = OK | {"eval-dev": {"exit_code": 1, "error": None, "seconds": 60}}

    table, passed = ci.summarise(results, REPORTS)

    assert not passed and "| eval-dev | **FAIL** |" in table


def test_a_missing_report_fails_the_run() -> None:
    results = OK | {"eval-dev": {"exit_code": 1, "error": "TimeoutError", "seconds": 60}}

    table, passed = ci.summarise(results, REPORTS | {"eval-dev": None})

    assert not passed and "no report (TimeoutError)" in table


@pytest.mark.parametrize("usage", [{"cost_usd": 2.0}, {"cost_usd": None}])
def test_cost_over_the_cap_or_unknown_fails(usage: dict) -> None:
    reports = REPORTS | {"eval-dev": REPORTS["eval-dev"] | {"usage": usage}}

    _, passed = ci.summarise(OK, reports)

    assert not passed


def test_an_eval_that_raises_is_recorded_not_propagated() -> None:
    def broken() -> int:
        raise ValueError("boom")

    results = ci.run_suite({"good": lambda: 0, "bad": broken})

    assert results["good"]["exit_code"] == 0
    assert (results["bad"]["exit_code"], results["bad"]["error"]) == (1, "ValueError")


def test_only_reports_written_by_this_run_are_read(tmp_path: Path) -> None:
    (tmp_path / "dev-dev-old.json").write_text(json.dumps({"n": 1}), encoding="utf-8")
    old = (tmp_path / "dev-dev-old.json").stat().st_mtime

    assert ci.newest_report("eval-dev", tmp_path, old + 60) is None
    assert ci.newest_report("eval-dev", tmp_path, old - 60) == {"n": 1}


def test_the_test_set_cannot_be_named() -> None:
    for argv in (["--suite", "pr", "--set", "test"], ["--suite", "test"]):
        with pytest.raises(SystemExit) as refused:
            ci.main(argv)
        assert refused.value.code == 2


def test_the_suites_run_dev_and_attack_evals_only() -> None:
    runners = ci.suite_runners("nightly")

    assert list(runners) == list(ci.SUITES["nightly"])
    assert "eval-test" not in {name for suite in ci.SUITES.values() for name in suite}
