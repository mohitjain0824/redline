"""make eval-test: the quality gate on the held-out TEST set. Runs once per gate.

- Gate thresholds come from evals/thresholds.yaml (m04_gate); every key must be present before a run.
- A run writes evals/gates/<gate>.started.json first and evals/gates/<gate>.json at the end (the record,
  committed to git). If either exists the target refuses to run: the test set is not for tuning, and a
  re-run after an interrupted run needs --confirm-rerun, which the record notes.
- Output and reports hold aggregate scores, ids, models, prompt versions and cost only: no clause,
  heading or redline text, and no per-clause error list (that would invite tuning on test).
"""

import argparse
import json
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.dev import GATE_KEYS, Evaluation, build_report, evaluate, render_summary  # noqa: E402

GATES_DIR = ROOT / "evals" / "gates"
THRESHOLDS = ROOT / "evals" / "thresholds.yaml"
GATE_SECTIONS = {"m04": "m04_gate"}
TEST_SET = "test"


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
    missing = [k for k in GATE_KEYS if k not in thresholds.get(section, {})]
    if missing:
        raise GateRefused(f"evals/thresholds.yaml {section} is missing {', '.join(missing)}")
    return section


def sanitise(report: dict[str, Any]) -> dict[str, Any]:
    """Drop everything that is clause-level: per-clause errors and redline records."""
    clean = {k: v for k, v in report.items() if k not in ("errors", "redlines")}
    clean["eval"] = "gate"
    return clean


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
) -> int:
    section = check_can_run(gate, gates_dir, thresholds, confirm_rerun)
    gates_dir.mkdir(parents=True, exist_ok=True)
    info = git()
    started_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    (gates_dir / f"{gate}.started.json").write_text(
        json.dumps(
            {"gate": gate, "started_at": started_at, "rerun_confirmed": confirm_rerun, **info}, indent=2
        ),
        encoding="utf-8",
    )

    ev = evaluate_fn(TEST_SET, settings, redlines=True, keep_text=False)
    report = sanitise(build_report(ev.score, ev.meta, thresholds, ev.redlines))
    report.update({"gate": gate, "started_at": started_at, "rerun_confirmed": confirm_rerun, **info})
    report["thresholds"] = thresholds[section]
    (gates_dir / f"{gate}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (gates_dir / f"{gate}.started.json").unlink(missing_ok=True)

    lines = render_summary(report, f"eval-test {gate} gate")
    out("\n".join(lines))
    out(f"record: evals/gates/{gate}.json (commit it)")
    return 0 if report["passed"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gate", default="m04")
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

    from app.settings import Settings

    return run_gate(args.gate, thresholds=thresholds, settings=Settings(), confirm_rerun=args.confirm_rerun)


if __name__ == "__main__":
    sys.exit(main())
