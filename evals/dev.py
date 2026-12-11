"""make eval-dev: review every DEV contract end to end and score the findings against the labels.

Per contract: extraction (cheap model) then the map-reduce review (retrieval + main model).
Reports recall and precision by risk level, high+critical recall, risky-finding precision, correct
rule cited, citation validity, seconds per contract, tokens and cost, with models and prompt versions.
Baseline in M03: only gates present in evals/thresholds.yaml m04_gate are checked (M04 adds them).
The test set is refused: it runs only at the M04, M07 and M10 gates.
"""

import argparse
import json
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.extract import align, load_document  # noqa: E402

CONTRACTS = ROOT / "data" / "contracts"
RUNS = ROOT / "evals" / "runs"
THRESHOLDS = ROOT / "evals" / "thresholds.yaml"
ALLOWED_SETS = ("dev",)
LEVELS = ("low", "medium", "high", "critical")
RISKY = ("medium", "high", "critical")
SEVERE = ("high", "critical")
UNMATCHED = "unmatched"
# Gate keys this eval checks when they exist in m04_gate (M04 adds them).
GATE_KEYS = ("high_critical_recall", "risk_precision", "rule_cited")


class HeldOutSetRefused(ValueError):
    """Tuning evals never run on the test set."""


def check_set(name: str) -> str:
    if name not in ALLOWED_SETS:
        raise HeldOutSetRefused(f"eval-dev runs on dev only, not {name!r}: the test set is for gates only")
    return name


def ratio(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


@dataclass
class DevScore:
    confusion: Counter = field(default_factory=Counter)  # (label level, predicted level)
    rule_hits: Counter = field(default_factory=Counter)  # "risky"/"all" -> correct rule
    rule_totals: Counter = field(default_factory=Counter)
    invalid_citations: int = 0
    errors: list[dict[str, Any]] = field(default_factory=list)

    def add(self, contract: str, labels: dict, predicted: list[dict]) -> None:
        for clause, match in zip(labels["clauses"], align(labels["clauses"], predicted), strict=True):
            truth = clause["risk_level"]
            p = predicted[match] if match is not None else None
            level = p["risk_level"] if p else UNMATCHED
            self.confusion[(truth, level)] += 1
            if p and p.get("rule_id") and not p.get("citation_valid", True):
                self.invalid_citations += 1
            if clause.get("rule_id"):
                cited = bool(p) and p.get("rule_id") == clause["rule_id"]
                scopes = ("all", "risky") if truth in RISKY else ("all",)
                for scope in scopes:
                    self.rule_totals[scope] += 1
                    self.rule_hits[scope] += cited
            if level != truth or (truth in RISKY and p and p.get("rule_id") != clause.get("rule_id")):
                self.errors.append(
                    {
                        "contract": contract,
                        "clause": clause["id"],
                        "heading": clause["heading"],
                        "truth": truth,
                        "predicted": level,
                        "rule_truth": clause.get("rule_id"),
                        "rule_predicted": p.get("rule_id") if p else None,
                    }
                )

    def _count(self, truths: tuple[str, ...] | None = None, preds: tuple[str, ...] | None = None) -> int:
        return sum(
            n
            for (t, p), n in self.confusion.items()
            if (truths is None or t in truths) and (preds is None or p in preds)
        )

    def recall(self, truths: tuple[str, ...], accepted: tuple[str, ...] | None = None) -> float | None:
        """Share of clauses labelled in `truths` that were predicted in `accepted` (default: same set)."""
        return ratio(self._count(truths, accepted or truths), self._count(truths))

    def precision(self, preds: tuple[str, ...], accepted: tuple[str, ...] | None = None) -> float | None:
        return ratio(self._count(accepted or preds, preds), self._count(None, preds))

    def metrics(self) -> dict[str, Any]:
        by_level = {
            level: {
                "recall": self.recall((level,)),
                "precision": self.precision((level,)),
                "labelled": self._count((level,)),
                "predicted": self._count(None, (level,)),
            }
            for level in LEVELS
        }
        return {
            "high_critical_recall": self.recall(SEVERE),
            "high_critical_precision": self.precision(SEVERE),
            "risk_recall": self.recall(RISKY),
            "risk_precision": self.precision(RISKY),
            "rule_cited": ratio(self.rule_hits["risky"], self.rule_totals["risky"]),
            "rule_cited_all_labelled": ratio(self.rule_hits["all"], self.rule_totals["all"]),
            "by_level": by_level,
            "unassessed": self._count(None, ("unassessed",)),
            "unmatched": self._count(None, (UNMATCHED,)),
            "invalid_citations": self.invalid_citations,
            "clauses": self._count(),
        }


def build_report(
    score: DevScore, meta: dict[str, Any], thresholds: dict[str, dict[str, float]]
) -> dict[str, Any]:
    metrics = score.metrics()
    gates = {k: v for k, v in thresholds.get("m04_gate", {}).items() if k in GATE_KEYS}
    failed = [k for k, v in gates.items() if (metrics[k] or 0.0) < v]
    seconds = meta.get("seconds_per_contract") or []
    return {
        "eval": "dev",
        **{k: v for k, v in meta.items() if k != "seconds_per_contract"},
        "metrics": metrics,
        "seconds_per_contract": {
            "mean": round(sum(seconds) / len(seconds), 1) if seconds else None,
            "max": round(max(seconds), 1) if seconds else None,
            "each": [round(s, 1) for s in seconds],
        },
        "confusion": [
            {"truth": t, "predicted": p, "count": n} for (t, p), n in sorted(score.confusion.items())
        ],
        "errors": score.errors,
        "gates": gates,
        "gates_failed": failed,
        "baseline": not gates,
        "passed": not failed and not meta.get("failed_contracts"),
    }


def pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def render_markdown(report: dict[str, Any]) -> str:
    m, s = report["metrics"], report["seconds_per_contract"]
    usage = report.get("usage") or {}
    status = "baseline, no gate yet" if report["baseline"] else ("PASS" if report["passed"] else "FAIL")
    lines = [
        f"# eval-dev ({report.get('set')}), {report.get('run_at')}: {status}",
        "",
        f"- Models: extraction `{report.get('extraction_model')}`, "
        f"compliance `{report.get('compliance_model')}`",
        f"- Prompts: {', '.join(f'`{v}`' for v in report.get('prompt_versions', []))}; retrieval "
        f"`{report.get('retrieval_mode')}` top {report.get('retrieval_top_k')} "
        f"on `{report.get('embed_model')}`",
        f"- Contracts: {report.get('contracts')}, clauses {m['clauses']}; seconds per contract mean "
        f"{s['mean']}, max {s['max']}",
        f"- Usage: {usage.get('calls')} calls, {usage.get('prompt_tokens')} in / "
        f"{usage.get('completion_tokens')} out tokens, cost USD {usage.get('cost_usd')}",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| High+critical recall (flagged high or critical) | {pct(m['high_critical_recall'])} |",
        f"| High+critical precision | {pct(m['high_critical_precision'])} |",
        f"| Risky recall (medium and above) | {pct(m['risk_recall'])} |",
        f"| Risky-finding precision (medium and above) | {pct(m['risk_precision'])} |",
        f"| Correct rule cited (labelled risky clauses) | {pct(m['rule_cited'])} |",
        f"| Correct rule cited (all rule-labelled clauses, info) | {pct(m['rule_cited_all_labelled'])} |",
        f"| Unassessed / unmatched / invalid citations | {m['unassessed']} / {m['unmatched']} / "
        f"{m['invalid_citations']} |",
        "",
        "| Risk level | Recall (exact) | Precision (exact) | Labelled | Predicted |",
        "| --- | --- | --- | --- | --- |",
    ]
    lines += [
        f"| {level} | {pct(v['recall'])} | {pct(v['precision'])} | {v['labelled']} | {v['predicted']} |"
        for level, v in m["by_level"].items()
    ]
    if report["gates"]:
        lines += ["", f"Gates (m04_gate): {report['gates']}; failed: {report['gates_failed'] or 'none'}"]
    if report.get("failed_contracts"):
        lines += ["", f"Failed contracts: {report['failed_contracts']}"]
    if report["errors"]:
        lines += ["", "Errors (label → predicted):", ""]
        lines += [
            f"- {e['contract']}/{e['clause']} {e['heading']}: {e['truth']} {e['rule_truth'] or '-'} → "
            f"{e['predicted']} {e['rule_predicted'] or '-'}"
            for e in report["errors"]
        ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", default="dev")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        set_name = check_set(args.set)
    except HeldOutSetRefused as err:
        print(f"REFUSED {err}")
        return 2

    from app.agents.compliance import ClauseInput, ComplianceAgent
    from app.agents.extraction import ExtractionAgent
    from app.graph import run_review
    from app.llm import LLMClient
    from app.prompts import compliance_v1
    from app.rag import Retriever, SearchClient
    from app.settings import Settings

    settings = Settings()
    llm = LLMClient(settings)
    extractor = ExtractionAgent(llm)
    retriever = Retriever(llm, SearchClient(settings), settings.retrieval_mode, settings.retrieval_top_k)
    compliance = ComplianceAgent(llm, retriever)
    thresholds = yaml.safe_load(THRESHOLDS.read_text(encoding="utf-8"))
    score, seconds, failed, extraction_model, prompts = DevScore(), [], [], None, {}

    for label_path in sorted((CONTRACTS / set_name).glob("contract-*.labels.json")):
        labels = json.loads(label_path.read_text(encoding="utf-8"))
        name = labels["contract"]
        started = time.perf_counter()
        try:
            doc = load_document(set_name, name, labels["format"])
            extraction = extractor.run(doc)
            clauses = [
                ClauseInput(c.segment.ordinal, c.segment.text, c.segment.heading, c.clause_type)
                for c in extraction.clauses
            ]
            result = run_review(
                clauses,
                compliance.assess,
                max_concurrency=settings.review_max_concurrency,
                prepare=compliance.prepare,
            )
        except Exception as err:  # noqa: BLE001 (report the contract and keep scoring the rest)
            failed.append(f"{name}: {type(err).__name__}: {err}")
            print(f"{name}: FAILED {type(err).__name__}: {err}")
            continue
        seconds.append(time.perf_counter() - started)
        extraction_model, prompts = extraction.model, extraction.prompt_versions
        predicted = [
            {
                "text": c.text,
                "risk_level": f.risk_level,
                "rule_id": f.rule_id,
                "citation_valid": f.citation_valid,
            }
            for c, f in zip(clauses, result.findings, strict=True)
        ]
        score.add(name, labels, predicted)
        print(
            f"{name}: {len(clauses)} clauses, {dict(Counter(f.risk_level for f in result.findings))}, "
            f"{seconds[-1]:.1f} s"
        )

    run_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta = {
        "set": set_name,
        "run_at": run_at,
        "extraction_model": extraction_model,
        "compliance_model": settings.deployment("main"),
        "embed_model": settings.deployment("embed"),
        "prompt_versions": [*prompts.values(), compliance_v1.PROMPT_VERSION],
        "retrieval_mode": settings.retrieval_mode,
        "retrieval_top_k": settings.retrieval_top_k,
        "contracts": len(seconds),
        "failed_contracts": failed,
        "seconds_per_contract": seconds,
        "usage": llm.ledger.summary(),
    }
    report = build_report(score, meta, thresholds)
    RUNS.mkdir(parents=True, exist_ok=True)
    stem = RUNS / f"dev-{set_name}-{run_at.replace(':', '').replace('-', '')}"
    stem.with_suffix(".json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    stem.with_suffix(".md").write_text(render_markdown(report), encoding="utf-8")
    print(render_markdown(report))
    print(f"report: {stem.relative_to(ROOT).as_posix()}.{{json,md}}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
