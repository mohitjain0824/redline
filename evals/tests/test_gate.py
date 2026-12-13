"""The eval-test gate refuses repeat runs and never emits clause text (no model calls, no test files)."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from evals.dev import DevScore, Evaluation, RedlineScore
from evals.gate import GateRefused, check_can_run, main, run_gate, sanitise

THRESHOLDS = {"m04_gate": {"high_critical_recall": 0.9, "risk_precision": 0.75, "rule_cited": 0.85}}
LABELS = {
    "clauses": [
        {
            "id": "c02",
            "heading": "SECRET HEADING",
            "risk_level": "high",
            "rule_id": "LOL-01",
            "text": "secret text",
        },
        {"id": "c03", "heading": "Other", "risk_level": "low", "rule_id": None, "text": "other text"},
    ]
}


def fake_evaluate(
    set_name: str, settings: object, *, redlines: bool = True, keep_text: bool = True, concurrency: int = 1
) -> Evaluation:
    assert set_name == "test" and redlines and keep_text is False
    score = DevScore()
    score.add(
        "contract-21",
        LABELS,
        [
            {"text": "secret text", "risk_level": "low", "rule_id": "LOL-02"},
            {"text": "other text", "risk_level": "low", "rule_id": None},
        ],
    )
    meta = {
        "set": "test",
        "run_at": "t",
        "contracts": 1,
        "seconds_per_contract": [5.0],
        "usage": {"cost_usd": 0.01},
    }
    return Evaluation(score, RedlineScore(), meta)


def gate(tmp_path, **kw):
    out: list[str] = []
    code = run_gate(
        "m04",
        thresholds=THRESHOLDS,
        settings=object(),
        gates_dir=tmp_path,
        evaluate_fn=fake_evaluate,
        git=lambda: {"commit": "abc123", "dirty": False},
        out=out.append,
        **kw,
    )
    return code, "\n".join(out)


def test_run_writes_the_record_and_fails_a_missed_gate(tmp_path) -> None:
    code, text = gate(tmp_path)
    record = json.loads((tmp_path / "m04.json").read_text(encoding="utf-8"))

    assert code == 1 and record["passed"] is False
    assert record["gates_failed"] == ["high_critical_recall", "risk_precision", "rule_cited"]
    assert record["gate"] == "m04" and record["commit"] == "abc123" and record["set"] == "test"
    assert record["thresholds"] == THRESHOLDS["m04_gate"]
    assert not (tmp_path / "m04.started.json").exists()
    assert "FAIL" in text and "record: evals/gates/m04.json" in text


def test_output_and_record_contain_no_clause_level_text(tmp_path) -> None:
    _, text = gate(tmp_path)
    raw = (tmp_path / "m04.json").read_text(encoding="utf-8")
    for leaked in ("SECRET HEADING", "secret text", "other text", "c02"):
        assert leaked not in text and leaked not in raw
    record = json.loads(raw)
    assert "errors" not in record and "redlines" not in record


def test_a_second_run_is_refused(tmp_path) -> None:
    gate(tmp_path)
    with pytest.raises(GateRefused, match="already ran"):
        check_can_run("m04", tmp_path, THRESHOLDS, confirm_rerun=True)  # even a confirmed re-run
    with pytest.raises(GateRefused):
        gate(tmp_path)


def test_an_interrupted_run_needs_an_explicit_confirmation(tmp_path) -> None:
    (tmp_path / "m04.started.json").write_text("{}", encoding="utf-8")
    with pytest.raises(GateRefused, match="did not finish"):
        check_can_run("m04", tmp_path, THRESHOLDS, confirm_rerun=False)
    code, _ = gate(tmp_path, confirm_rerun=True)
    assert json.loads((tmp_path / "m04.json").read_text(encoding="utf-8"))["rerun_confirmed"] is True
    assert code == 1


def test_missing_threshold_keys_and_unknown_gates_are_refused(tmp_path) -> None:
    with pytest.raises(GateRefused, match="missing rule_cited"):
        check_can_run(
            "m04", tmp_path, {"m04_gate": {"high_critical_recall": 0.9, "risk_precision": 0.75}}, False
        )
    with pytest.raises(GateRefused, match="unknown gate"):
        check_can_run("m99", tmp_path, THRESHOLDS, False)


def test_sanitise_drops_clause_level_fields() -> None:
    assert sanitise({"errors": [1], "redlines": [2], "metrics": {}}) == {"metrics": {}, "eval": "gate"}


def test_cli_refuses_when_the_committed_record_exists(monkeypatch, capsys, tmp_path) -> None:
    import evals.gate as g

    (tmp_path / "m04.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(g, "GATES_DIR", tmp_path)
    assert main(["--gate", "m04"]) == 2
    assert "REFUSED the m04 gate already ran" in capsys.readouterr().out


M07 = {"m04_gate": {**THRESHOLDS["m04_gate"], "suite_max_minutes": 15}}


class Clock:
    """Each eval 'takes' the seconds it is given; the test eval takes `test` seconds."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def suite_gate(tmp_path, *, test_seconds: float, suite_codes=None, evaluate_fn=fake_evaluate):  # type: ignore[no-untyped-def]
    clock = Clock()
    ran: list[str] = []

    def runner(name: str, code: int):  # type: ignore[no-untyped-def]
        def run() -> int:
            ran.append(name)
            return code

        return run

    def timed_evaluate(*args, **kw):  # type: ignore[no-untyped-def]
        assert kw["concurrency"] == 4
        clock.now += test_seconds
        return evaluate_fn(*args, **kw)

    codes = suite_codes or {"eval-extract": 0, "eval-retrieval": 0, "eval-dev": 0, "eval-qa": 0}
    out: list[str] = []
    code = run_gate(
        "m07",
        thresholds=M07,
        settings=object(),
        gates_dir=tmp_path,
        evaluate_fn=timed_evaluate,
        git=lambda: {"commit": "abc123", "dirty": False},
        out=out.append,
        suite={name: runner(name, c) for name, c in codes.items()},
        concurrency=4,
        clock=clock,
    )
    return code, json.loads((tmp_path / "m07.json").read_text(encoding="utf-8")), "\n".join(out), ran


def passing_evaluate(*args, **kw):  # type: ignore[no-untyped-def]
    ev = fake_evaluate(*args, **kw)
    score = DevScore()
    score.add(
        "contract-21",
        LABELS,
        [
            {"text": "secret text", "risk_level": "high", "rule_id": "LOL-01"},
            {"text": "other text", "risk_level": "low", "rule_id": None},
        ],
    )
    return Evaluation(score, ev.redlines, ev.meta)


def test_m07_runs_the_whole_suite_and_passes_within_the_time(tmp_path) -> None:
    code, record, text, ran = suite_gate(tmp_path, test_seconds=600, evaluate_fn=passing_evaluate)

    assert code == 0 and record["passed"] is True
    assert sorted(ran) == ["eval-dev", "eval-extract", "eval-qa", "eval-retrieval"]
    suite = record["suite"]
    assert suite["within_limit"] is True and suite["total_seconds"] == 600 and suite["failed_evals"] == []
    assert suite["evals"]["eval-test"]["seconds"] == 600
    assert "Full eval suite: 10.0 min (limit 15): PASS" in text
    assert record["thresholds"]["suite_max_minutes"] == 15


def test_m07_fails_when_the_suite_is_too_slow(tmp_path) -> None:
    code, record, text, _ = suite_gate(
        tmp_path, test_seconds=16 * 60, evaluate_fn=passing_evaluate, suite_codes={"eval-qa": 1}
    )

    assert code == 1 and record["passed"] is False
    assert record["gates_failed"] == ["suite_max_minutes"]
    assert record["suite"]["failed_evals"] == ["eval-qa"]
    assert "FAIL" in text


def test_m07_needs_its_time_limit_and_its_suite(tmp_path) -> None:
    with pytest.raises(GateRefused, match="missing suite_max_minutes"):
        check_can_run("m07", tmp_path, THRESHOLDS, False)
    with pytest.raises(GateRefused, match="whole eval suite"):
        run_gate("m07", thresholds=M07, settings=object(), gates_dir=tmp_path, evaluate_fn=fake_evaluate)
    assert not (tmp_path / "m07.started.json").exists()


def test_the_m04_record_does_not_block_m07(tmp_path) -> None:
    (tmp_path / "m04.json").write_text("{}", encoding="utf-8")
    assert check_can_run("m07", tmp_path, M07, False) == "m04_gate"


V1 = {
    "v1": {
        "high_critical_recall": 0.95,
        "risk_precision": 0.8,
        "rule_cited": 0.9,
        "classification_accuracy": 0.92,
        "key_field_exact_match": 0.9,
        "redline_recheck": 0.9,
        "cost_per_contract_usd": 0.25,
        "suite_max_minutes": 15,
    }
}


def ship_gate(tmp_path, *, cost: float = 0.01, classification: float = 0.99, qa_exit: int = 0):  # type: ignore[no-untyped-def]
    def evaluate_fn(*args, **kw):  # type: ignore[no-untyped-def]
        ev = passing_evaluate(*args, **kw)
        ev.redlines.flagged = ev.redlines.verified = 1
        ev.meta["usage"] = {"cost_usd": cost}
        ev.meta["extraction_metrics"] = {
            "classification_accuracy": classification,
            "key_field_exact_match": 0.95,
        }
        return ev

    code = run_gate(
        "m10",
        thresholds=V1,
        settings=object(),
        gates_dir=tmp_path,
        evaluate_fn=evaluate_fn,
        git=lambda: {"commit": "abc123", "dirty": False},
        out=lambda _line: None,
        suite={"eval-qa": lambda: qa_exit},
    )
    return code, json.loads((tmp_path / "m10.json").read_text(encoding="utf-8"))


def test_the_ship_gate_reads_v1_and_passes_on_target(tmp_path) -> None:
    code, record = ship_gate(tmp_path)
    assert code == 0 and record["gates_failed"] == [] and record["gate_section"] == "v1"
    assert record["thresholds"] == V1["v1"] and record["gates"]["high_critical_recall"] == 0.95
    assert record["extraction_metrics"]["classification_accuracy"] == 0.99
    with pytest.raises(GateRefused, match="already ran"):
        check_can_run("m10", tmp_path, V1, False)


def test_the_ship_gate_fails_on_cost_classification_and_a_suite_eval(tmp_path) -> None:
    code, record = ship_gate(tmp_path, cost=0.3, classification=0.91, qa_exit=1)
    assert code == 1 and record["passed"] is False
    assert record["gates_failed"] == ["classification_accuracy", "cost_per_contract_usd", "eval-qa"]


def test_the_ship_gate_needs_every_v1_threshold(tmp_path) -> None:
    partial = {"v1": {k: v for k, v in V1["v1"].items() if k != "redline_recheck"}}
    with pytest.raises(GateRefused, match="missing redline_recheck"):
        check_can_run("m10", tmp_path, partial, False)


def test_the_committed_thresholds_allow_the_ship_gate(tmp_path) -> None:
    import yaml

    from evals.gate import THRESHOLDS as path

    assert check_can_run("m10", tmp_path, yaml.safe_load(path.read_text(encoding="utf-8")), False) == "v1"


def test_the_suite_imports_everything_before_its_threads_start() -> None:
    """A fresh interpreter: after suite_runners() no eval has a first import left to race on."""
    code = (
        "import sys; from evals.gate import SUITE_IMPORTS, suite_runners; "
        "assert 'app.rag' not in sys.modules; suite_runners(); "
        "missing = [m for m in SUITE_IMPORTS if m not in sys.modules]; assert not missing, missing"
    )
    root = Path(__file__).resolve().parents[2]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(root), str(root / "services" / "api")])}
    done = subprocess.run([sys.executable, "-c", code], cwd=root, env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]
