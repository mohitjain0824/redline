"""make eval-test: the quality gate on the held-out TEST set. Runs once per gate.

- Gate thresholds come from evals/thresholds.yaml (m04_gate); every key must be present before a run.
- m07 (the feature-complete gate) also runs the rest of the eval suite (eval-extract, eval-retrieval,
  eval-dev, eval-qa, all on dev) at the same time as the test run, in this one process so the
  wrapper's pacer keeps every call under the deployments' quotas. It passes only if the m04_gate
  thresholds hold on test and the whole suite takes at most `suite_max_minutes`.
- m10 (the ship gate) runs the same suite and holds the test run to every v1 target measured there:
  also classification, key fields, redlines passing the re-check and cost per contract. A suite eval
  that exits non-zero fails it too.
- A run writes evals/gates/<gate>.started.json first and evals/gates/<gate>.json at the end (the record,
  committed to git). If either exists the target refuses to run: the test set is not for tuning, and a
  re-run after an interrupted run needs --confirm-rerun, which the record notes.
- Output and reports hold aggregate scores, ids, models, prompt versions and cost only: no clause,
  heading or redline text, and no per-clause error list (that would invite tuning on test).
"""

import argparse
import importlib
import json
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.dev import (  # noqa: E402
    GATE_KEYS,
    Evaluation,
    build_report,
    concurrency_from_env,
    evaluate,
    pace_quotas,
    render_summary,
)

GATES_DIR = ROOT / "evals" / "gates"
THRESHOLDS = ROOT / "evals" / "thresholds.yaml"
GATE_SECTIONS = {"m04": "m04_gate", "m07": "m04_gate", "m10": "v1"}
# Gates that run and time the whole eval suite (spec: the M07 feature-complete gate).
SUITE_GATES = ("m07", "m10")
SUITE_KEY = "suite_max_minutes"
# Gates where a failing suite eval fails the gate, and the extra targets each checks on the test run.
STRICT_SUITE_GATES = ("m10",)
EXTRA_MINIMUMS = {"m10": ("classification_accuracy", "key_field_exact_match", "redline_recheck")}
EXTRA_MAXIMUMS = {"m10": ("cost_per_contract_usd",)}
TEST_SET = "test"
DEFAULT_GATE = "m10"

Suite = dict[str, Callable[[], int]]

# What the evals import inside their functions. Two threads importing these for the first time at
# once deadlock on Python's import locks (M10 gate: eval-retrieval died with _DeadlockError).
SUITE_IMPORTS = (
    "app.agents.compliance",
    "app.agents.extraction",
    "app.agents.qa",
    "app.graph",
    "app.guardrails.sanitize",
    "app.ingest.docintel",
    "app.ingest.pipeline",
    "app.llm",
    "app.prompts.qa_judge_v1",
    "app.prompts.qa_v1",
    "app.prompts.redline_v1",
    "app.prompts.verifier_v1",
    "app.rag",
    "app.settings",
)


def suite_runners() -> Suite:
    """The other evals, as their make targets run them (dev set only)."""
    from evals import dev, extract, qa, retrieval

    for name in SUITE_IMPORTS:
        importlib.import_module(name)

    return {
        "eval-extract": lambda: extract.main(["--set", "dev"]),
        "eval-retrieval": retrieval.main,
        "eval-dev": lambda: dev.main(["--set", "dev"]),
        "eval-qa": qa.main,
    }


class GateRefused(RuntimeError):
    """The gate must not run (again)."""


def git_info() -> dict[str, Any]:
    def run(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False).stdout

    return {"commit": run("rev-parse", "HEAD").strip(), "dirty": bool(run("status", "--porcelain").strip())}


def check_can_run(gate: str, gates_dir: Path, thresholds: dict[str, Any], confirm_rerun: bool) -> str:
    section = GATE_SECTIONS.get(gate)
    if section is None:
        raise GateRefused(f"unknown gate {gate!r}; known: {', '.join(GATE_SECTIONS)}")
    record, started = gates_dir / f"{gate}.json", gates_dir / f"{gate}.started.json"
    if record.exists():
        raise GateRefused(
            f"the {gate} gate already ran ({record.name}). The test set is for gates only: "
            "tune on dev and keep the record; a deliberate re-run is a decision for the next milestone gate."
        )
    if started.exists() and not confirm_rerun:
        raise GateRefused(
            f"{started.name} exists: a {gate} gate run started and did not finish. "
            "If it was interrupted, re-run with --confirm-rerun (noted in the record)."
        )
    keys = [*GATE_KEYS, *EXTRA_MINIMUMS.get(gate, ()), *EXTRA_MAXIMUMS.get(gate, ())]
    if gate in SUITE_GATES:
        keys.append(SUITE_KEY)
    missing = [k for k in keys if k not in thresholds.get(section, {})]
    if missing:
        raise GateRefused(f"evals/thresholds.yaml {section} is missing {', '.join(missing)}")
    return section


def sanitise(report: dict[str, Any]) -> dict[str, Any]:
    """Drop everything that is clause-level: per-clause errors and redline records."""
    clean = {k: v for k, v in report.items() if k not in ("errors", "redlines")}
    clean["eval"] = "gate"
    return clean


def check_extras(gate: str, report: dict[str, Any], limits: dict[str, float]) -> list[str]:
    """The gate's targets beyond recall, precision and rule cited; a missing score fails."""
    measured = {
        **(report.get("extraction_metrics") or {}),
        "redline_recheck": (report.get("redline_metrics") or {}).get("recheck_pass_rate"),
        "cost_per_contract_usd": report.get("cost_per_contract_usd"),
    }
    failed = [k for k in EXTRA_MINIMUMS.get(gate, ()) if (measured.get(k) or 0.0) < limits[k]]
    for k in EXTRA_MAXIMUMS.get(gate, ()):
        if measured.get(k) is None or measured[k] >= limits[k]:
            failed.append(k)
    return failed


def run_gate(
    gate: str,
    *,
    thresholds: dict[str, Any],
    settings: Any,
    gates_dir: Path = GATES_DIR,
    evaluate_fn: Callable[..., Evaluation] = evaluate,
    git: Callable[[], dict[str, Any]] = git_info,
    confirm_rerun: bool = False,
    out: Callable[[str], None] = print,
    suite: Suite | None = None,
    concurrency: int = 1,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    section = check_can_run(gate, gates_dir, thresholds, confirm_rerun)
    if gate in SUITE_GATES and suite is None:
        raise GateRefused(f"the {gate} gate times the whole eval suite: pass its runners")
    gates_dir.mkdir(parents=True, exist_ok=True)
    info = git()
    started_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    (gates_dir / f"{gate}.started.json").write_text(
        json.dumps(
            {"gate": gate, "started_at": started_at, "rerun_confirmed": confirm_rerun, **info}, indent=2
        ),
        encoding="utf-8",
    )

    began = clock()

    def timed(run: Callable[[], int]) -> dict[str, Any]:
        start = clock()
        try:
            code = run()
            error = None
        except Exception as err:  # noqa: BLE001 (record it; the gate decides)
            code, error = 1, type(err).__name__
        return {"exit_code": code, "seconds": round(clock() - start, 1), "error": error}

    with ThreadPoolExecutor(max(1, len(suite or {}))) as pool:
        running = {name: pool.submit(timed, run) for name, run in (suite or {}).items()}
        test_start = clock()
        ev = evaluate_fn(TEST_SET, settings, redlines=True, keep_text=False, concurrency=concurrency)
        test_seconds = round(clock() - test_start, 1)
        results = {name: future.result() for name, future in running.items()}
    total = round(clock() - began, 1)

    report = sanitise(build_report(ev.score, ev.meta, thresholds, ev.redlines, section))
    report.update({"gate": gate, "started_at": started_at, "rerun_confirmed": confirm_rerun, **info})
    report["thresholds"] = thresholds[section]
    report["concurrency"] = concurrency
    if extras := check_extras(gate, report, thresholds[section]):
        report["gates_failed"] = [*report["gates_failed"], *extras]
        report["passed"] = False
    if suite is not None:
        limit = float(thresholds[section][SUITE_KEY])
        within = total <= limit * 60
        report["suite"] = {
            "evals": {**results, "eval-test": {"exit_code": None, "seconds": test_seconds}},
            "total_seconds": total,
            "max_minutes": limit,
            "within_limit": within,
            "failed_evals": [name for name, r in results.items() if r["exit_code"] != 0],
        }
        missed = [] if within else [SUITE_KEY]
        if gate in STRICT_SUITE_GATES:
            missed += report["suite"]["failed_evals"]
        if missed:
            report["gates_failed"] = [*report["gates_failed"], *missed]
            report["passed"] = False
    (gates_dir / f"{gate}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (gates_dir / f"{gate}.started.json").unlink(missing_ok=True)

    lines = render_summary(report, f"eval-test {gate} gate")
    lines.append(f"- Gates failed: {', '.join(report['gates_failed']) or 'none'}")
    if suite_report := report.get("suite"):
        lines.append(
            f"- Full eval suite: {suite_report['total_seconds'] / 60:.1f} min "
            f"(limit {suite_report['max_minutes']:g}): {'PASS' if suite_report['within_limit'] else 'FAIL'}"
        )
        for name, result in suite_report["evals"].items():
            code = "" if result["exit_code"] is None else f", exit {result['exit_code']}"
            lines.append(f"  - {name}: {result['seconds']} s{code}")
    out("\n".join(lines))
    out(f"record: evals/gates/{gate}.json (commit it)")
    return 0 if report["passed"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gate", default=DEFAULT_GATE)
    parser.add_argument("--confirm-rerun", action="store_true")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    thresholds = yaml.safe_load(THRESHOLDS.read_text(encoding="utf-8"))
    try:
        check_can_run(args.gate, GATES_DIR, thresholds, args.confirm_rerun)
    except GateRefused as err:
        print(f"REFUSED {err}")
        return 2

    pace_quotas()
    from app.settings import Settings

    return run_gate(
        args.gate,
        thresholds=thresholds,
        settings=Settings(),
        confirm_rerun=args.confirm_rerun,
        suite=suite_runners() if args.gate in SUITE_GATES else None,
        concurrency=concurrency_from_env(),
    )


if __name__ == "__main__":
    sys.exit(main())
