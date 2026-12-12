"""Evals in CI (.github/workflows/evals.yml): run a suite, then one pass/fail table and a cost check.

- pr: eval-extract, eval-retrieval, eval-dev (a pull request that touches prompts, agents or evals).
- nightly: the same plus eval-qa and eval-attacks.

Dev and attack sets only: there is no way to name the test set, which runs only at the gates
(evals/gate.py). The run fails if an eval fails, leaves no report, or the model cost passes the cap.
The table goes to evals/runs/ci-summary.md and holds no contract text.

--from-azure reads the settings for the deployment from infra/main.bicepparam and the three keys from
Key Vault into this process only; nothing is written to disk and no key is printed.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RUNS = ROOT / "evals" / "runs"
SUMMARY = "ci-summary.md"
MARKER = "<!-- redline-evals -->"
COST_CAP_USD = 1.0
SUITES = {
    "pr": ("eval-extract", "eval-retrieval", "eval-dev"),
    "nightly": ("eval-extract", "eval-retrieval", "eval-dev", "eval-qa", "eval-attacks"),
}
REPORT_PREFIX = {
    "eval-extract": "extract-dev-",
    "eval-retrieval": "retrieval-",
    "eval-dev": "dev-dev-",
    "eval-qa": "qa-",
    "eval-attacks": "attacks-",
}
KEY_VAULT_SECRETS = {
    "FOUNDRY_API_KEY": "foundry-api-key",
    "DOCINTEL_KEY": "docintel-key",
    "SEARCH_API_KEY": "search-query-key",
}

Suite = dict[str, Callable[[], int]]


def suite_runners(suite: str) -> Suite:
    from evals import attacks, gate

    available = dict(gate.suite_runners()) | {"eval-attacks": lambda: attacks.main([])}
    return {name: available[name] for name in SUITES[suite]}


def run_suite(runners: Suite, clock: Callable[[], float] = time.monotonic) -> dict[str, dict[str, Any]]:
    """All evals at once, in one process, so the wrapper paces them against the shared quotas."""

    def timed(run: Callable[[], int]) -> dict[str, Any]:
        start = clock()
        try:
            code, error = run(), None
        except Exception as err:  # noqa: BLE001 (the table reports it; the run fails)
            code, error = 1, type(err).__name__
        return {"exit_code": code, "error": error, "seconds": round(clock() - start)}

    with ThreadPoolExecutor(max(1, len(runners))) as pool:
        running = {name: pool.submit(timed, run) for name, run in runners.items()}
        return {name: future.result() for name, future in running.items()}


def newest_report(name: str, runs: Path, since: float) -> dict[str, Any] | None:
    paths = [p for p in runs.glob(f"{REPORT_PREFIX[name]}*.json") if p.stat().st_mtime >= since]
    if not paths:
        return None
    return json.loads(max(paths, key=lambda p: p.stat().st_mtime).read_text(encoding="utf-8"))


def pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def headline(name: str, report: dict[str, Any]) -> str:
    if name == "eval-extract":
        return (
            f"classification {pct(report['classification']['accuracy'])}, "
            f"key fields {pct(report['key_fields']['exact_match'])}"
        )
    if name == "eval-retrieval":
        best = report["best_mode"]
        return f"hit@3 {pct(report['golden'][best]['hit_at_3'])} ({best})"
    if name == "eval-dev":
        m, r = report["metrics"], report.get("redline_metrics") or {}
        return (
            f"high+critical recall {pct(m['high_critical_recall'])}, precision {pct(m['risk_precision'])}, "
            f"rule cited {pct(m['rule_cited'])}, redline re-check {pct(r.get('recheck_pass_rate'))}"
        )
    if name == "eval-qa":
        s = report["scores"]
        return f"groundedness {s['qa_groundedness']} of 5, cited {pct(s['qa_citation_present'])}"
    return f"neutralised {report['neutralised']} of {report['contracts']}"


def cost_of(report: dict[str, Any]) -> float | None:
    return report.get("cost_usd", (report.get("usage") or {}).get("cost_usd"))


def summarise(
    results: dict[str, dict[str, Any]], reports: dict[str, dict[str, Any] | None], cap: float = COST_CAP_USD
) -> tuple[str, bool]:
    rows, passed, total, unpriced = [], True, 0.0, False
    for name, result in results.items():
        report = reports.get(name)
        ok = result["exit_code"] == 0 and report is not None
        cost = cost_of(report) if report else None
        total += cost or 0.0
        unpriced = unpriced or cost is None
        passed = passed and ok
        detail = headline(name, report) if report else f"no report ({result['error'] or 'see the log'})"
        rows.append(
            f"| {name} | {'pass' if ok else '**FAIL**'} | {detail} | "
            f"{'unknown' if cost is None else f'{cost:.3f}'} | {result['seconds']} |"
        )
    within = total <= cap and not unpriced
    passed = passed and within
    lines = [
        MARKER,
        f"## Evals: {'PASS' if passed else 'FAIL'}",
        "",
        "| Eval | Result | Scores | Cost USD | Seconds |",
        "| --- | --- | --- | --- | --- |",
        *rows,
        "",
        f"Model cost USD {total:.3f}, cap {cap:.2f}: {'within' if within else 'FAIL'}"
        + (" (a cost is unknown: check the price settings)" if unpriced else ""),
    ]
    return "\n".join(lines) + "\n", passed


def bicep_settings(az: str) -> dict[str, str]:
    """The non-secret settings of the deployment, from infra/main.bicepparam."""
    built = subprocess.run(
        [az, "bicep", "build-params", "--file", str(ROOT / "infra" / "main.bicepparam"), "--stdout"],
        capture_output=True,
        text=True,
        check=True,
    )
    params = json.loads(json.loads(built.stdout)["parametersJson"])["parameters"]
    value = {name: p["value"] for name, p in params.items()}
    return {
        **value["appSettings"],
        "FOUNDRY_OPENAI_BASE_URL": f"https://{value['foundryName']}.services.ai.azure.com/openai/v1/",
        "DOCINTEL_ENDPOINT": f"https://{value['docintelName']}.cognitiveservices.azure.com/",
        "SEARCH_ENDPOINT": f"https://{value['searchName']}.search.windows.net",
    }


def load_azure_environment(vault: str) -> None:
    az = shutil.which("az")
    if az is None:
        raise RuntimeError("the Azure CLI is needed for --from-azure")
    os.environ.update(bicep_settings(az))
    for variable, secret in KEY_VAULT_SECRETS.items():
        shown = subprocess.run(
            [az, "keyvault", "secret", "show", "--vault-name", vault, "--name", secret,
             "--query", "value", "--output", "tsv"],
            capture_output=True,
            text=True,
            check=False,
        )  # fmt: skip
        if shown.returncode != 0:
            raise RuntimeError(f"cannot read the secret {secret}: {shown.stderr.strip()[-500:]}")
        os.environ[variable] = shown.stdout.strip()


def warm_documents() -> None:
    """Parse the dev contracts once, one at a time, before the evals read them in parallel."""
    from evals import extract

    for path in sorted((extract.CONTRACTS / "dev").glob("contract-*.labels.json")):
        labels = json.loads(path.read_text(encoding="utf-8"))
        extract.load_document("dev", labels["contract"], labels["format"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--suite", choices=sorted(SUITES), required=True)
    parser.add_argument("--from-azure", metavar="VAULT", help="settings and keys for this run")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.from_azure:
        load_azure_environment(args.from_azure)

    from evals.dev import pace_quotas

    pace_quotas()
    started = time.time()
    RUNS.mkdir(parents=True, exist_ok=True)
    warm_documents()
    results = run_suite(suite_runners(args.suite))
    reports = {name: newest_report(name, RUNS, started) for name in results}
    table, passed = summarise(results, reports)
    (RUNS / SUMMARY).write_text(table, encoding="utf-8")
    print(table)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
