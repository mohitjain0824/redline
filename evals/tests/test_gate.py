"""The eval-test gate refuses repeat runs and never emits clause text (no model calls, no test files)."""

import json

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
    set_name: str, settings: object, *, redlines: bool = True, keep_text: bool = True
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
    assert main([]) == 2
    assert "REFUSED the m04 gate already ran" in capsys.readouterr().out
