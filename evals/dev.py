"""make eval-dev: review every DEV contract end to end and score the findings against the labels.

Per contract: extraction (cheap model), then the review: retrieval + compliance (main model), and for
every flagged clause a redline that the verifier re-checks (at most 2 rounds).
Reports recall and precision by risk level, high+critical recall, risky-finding precision, correct rule
cited, citation validity, the redline re-check pass rate and average rounds, seconds per contract,
tokens and cost (also per step), with models and prompt versions.
Gates present in evals/thresholds.yaml m04_gate are checked (high_critical_recall, risk_precision,
rule_cited). --skip-redlines runs compliance only, for fast tuning iterations.
The test set is refused here: it runs only through make eval-test, at the M04, M07 and M10 gates.
"""

import argparse
import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.extract import (  # noqa: E402
    FIELDS,
    ClassificationScore,
    FieldScore,
    align,
    load_document,
    score_classification,
)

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


# Contracts reviewed at once. Calls stay under each deployment's quota through the wrapper's
# per-process pacer (MODEL_*_RPM), which pace_quotas() turns on when .env leaves it blank.
DEFAULT_CONCURRENCY = 4
QUOTA_RPM = {"MODEL_MAIN_RPM": "20", "MODEL_EMBED_RPM": "20"}


def pace_quotas() -> None:
    """Pace main and embed calls at their deployments' 20 requests a minute unless .env says otherwise."""
    for name, value in QUOTA_RPM.items():
        if not os.environ.get(name):
            os.environ[name] = value


def concurrency_from_env() -> int:
    return max(1, int(os.environ.get("EVAL_CONCURRENCY") or DEFAULT_CONCURRENCY))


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


@dataclass
class RedlineScore:
    """Re-check results of the redline -> verify loop over every flagged finding."""

    flagged: int = 0  # risky findings with a cited rule: each should get a verified redline
    drafted: int = 0
    verified: int = 0
    errors: int = 0
    rounds: list[int] = field(default_factory=list)
    records: list[dict[str, Any]] = field(default_factory=list)

    def add(self, contract: str, findings: list, *, keep_text: bool = True) -> None:
        for f in findings:
            if not f.risky or f.rule is None:
                continue
            self.flagged += 1
            red = f.redline
            if red is None:
                continue
            self.drafted += bool(red.proposed_text)
            self.verified += red.verified
            self.errors += bool(red.error)
            if red.proposed_text:
                self.rounds.append(red.rounds)
            record = {
                "contract": contract,
                "ordinal": f.clause_ordinal,
                "risk_level": f.risk_level,
                "rule_id": red.rule_id,
                "verified": red.verified,
                "rounds": red.rounds,
                "verifier_risk_level": red.verifier_risk_level,
                "error": red.error,
            }
            if keep_text:
                record |= {
                    "original": red.original_text,
                    "proposed": red.proposed_text,
                    "issues": red.verifier_notes,
                }
            self.records.append(record)

    def metrics(self) -> dict[str, Any]:
        return {
            "flagged": self.flagged,
            "drafted": self.drafted,
            "verified": self.verified,
            "errors": self.errors,
            "recheck_pass_rate": ratio(self.verified, self.flagged),
            "avg_rounds": round(sum(self.rounds) / len(self.rounds), 2) if self.rounds else None,
        }


def build_report(
    score: DevScore,
    meta: dict[str, Any],
    thresholds: dict[str, dict[str, float]],
    redlines: RedlineScore | None = None,
    section: str = "m04_gate",
) -> dict[str, Any]:
    metrics = score.metrics()
    gates = {k: v for k, v in thresholds.get(section, {}).items() if k in GATE_KEYS}
    failed = [k for k, v in gates.items() if (metrics[k] or 0.0) < v]
    seconds = meta.get("seconds_per_contract") or []
    contracts = meta.get("contracts") or 0
    cost = (meta.get("usage") or {}).get("cost_usd")
    return {
        "eval": "dev",
        **{k: v for k, v in meta.items() if k != "seconds_per_contract"},
        "metrics": metrics,
        "redline_metrics": redlines.metrics() if redlines else None,
        "redline_target": thresholds.get("v1", {}).get("redline_recheck"),
        "cost_per_contract_usd": round(cost / contracts, 5) if cost is not None and contracts else None,
        "seconds_per_contract": {
            "mean": round(sum(seconds) / len(seconds), 1) if seconds else None,
            "max": round(max(seconds), 1) if seconds else None,
            "each": [round(s, 1) for s in seconds],
        },
        "confusion": [
            {"truth": t, "predicted": p, "count": n} for (t, p), n in sorted(score.confusion.items())
        ],
        "errors": score.errors,
        "redlines": redlines.records if redlines else [],
        "gates": gates,
        "gate_section": section,
        "gates_failed": failed,
        "baseline": not gates,
        "passed": not failed and not meta.get("failed_contracts"),
    }


def pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def render_summary(report: dict[str, Any], title: str) -> list[str]:
    """Headline lines and metric tables shared by eval-dev and eval-test (no clause text)."""
    m, s = report["metrics"], report["seconds_per_contract"]
    usage = report.get("usage") or {}
    status = "baseline, no gate yet" if report["baseline"] else ("PASS" if report["passed"] else "FAIL")
    lines = [
        f"# {title} ({report.get('set')}), {report.get('run_at')}: {status}",
        "",
        f"- Models: extraction `{report.get('extraction_model')}`, "
        f"compliance `{report.get('compliance_model')}`, redline `{report.get('redline_model')}`, "
        f"verifier `{report.get('verifier_model')}`",
        f"- Prompts: {', '.join(f'`{v}`' for v in report.get('prompt_versions', []))}; retrieval "
        f"`{report.get('retrieval_mode')}` top {report.get('retrieval_top_k')} "
        f"on `{report.get('embed_model')}`",
        f"- Contracts: {report.get('contracts')}, clauses {m['clauses']}; seconds per contract mean "
        f"{s['mean']}, max {s['max']}",
        f"- Usage: {usage.get('calls')} calls, {usage.get('prompt_tokens')} in / "
        f"{usage.get('completion_tokens')} out tokens, cost USD {usage.get('cost_usd')} "
        f"(USD {report.get('cost_per_contract_usd')} per contract)",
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
    ]
    if r := report.get("redline_metrics"):
        lines += [
            f"| Redlines passing the re-check (target {pct(report.get('redline_target'))}) | "
            f"{pct(r['recheck_pass_rate'])} ({r['verified']}/{r['flagged']}) |",
            f"| Average redline rounds / redline errors | {r['avg_rounds']} / {r['errors']} |",
        ]
    lines += [
        "",
        "| Risk level | Recall (exact) | Precision (exact) | Labelled | Predicted |",
        "| --- | --- | --- | --- | --- |",
    ]
    lines += [
        f"| {level} | {pct(v['recall'])} | {pct(v['precision'])} | {v['labelled']} | {v['predicted']} |"
        for level, v in m["by_level"].items()
    ]
    steps = usage.get("by_step") or {}
    if steps:
        lines += [
            "",
            "| Step | Calls | In tokens | Out tokens | Cost USD |",
            "| --- | --- | --- | --- | --- |",
        ]
        lines += [
            f"| {k} | {v['calls']} | {v['prompt_tokens']} | {v['completion_tokens']} | {v['cost_usd']} |"
            for k, v in steps.items()
        ]
    if e := report.get("extraction_metrics"):
        lines += [
            "",
            f"Extraction: classification accuracy {pct(e['classification_accuracy'])}, "
            f"key-field exact match {pct(e['key_field_exact_match'])}",
        ]
    if report["gates"]:
        lines += [
            "",
            f"Gates ({report['gate_section']}): {report['gates']}; "
            f"failed: {report['gates_failed'] or 'none'}",
        ]
    if report.get("failed_contracts"):
        lines += ["", f"Failed contracts: {report['failed_contracts']}"]
    return lines


def render_markdown(report: dict[str, Any]) -> str:
    lines = render_summary(report, "eval-dev")
    if report["errors"]:
        lines += ["", "Errors (label → predicted):", ""]
        lines += [
            f"- {e['contract']}/{e['clause']} {e['heading']}: {e['truth']} {e['rule_truth'] or '-'} → "
            f"{e['predicted']} {e['rule_predicted'] or '-'}"
            for e in report["errors"]
        ]
    if report["redlines"]:
        lines += ["", "## Redlines", ""]
        for r in report["redlines"]:
            state = "verified" if r["verified"] else f"NOT verified ({r['error'] or r['issues'] or '-'})"
            lines += [
                f"### {r['contract']} clause {r['ordinal']} [{r['rule_id']}] {r['risk_level']}: {state}, "
                f"{r['rounds']} round(s)",
                "",
                f"- Original: {r['original']}",
                f"- Proposed: {r['proposed']}",
                "",
            ]
    return "\n".join(lines) + "\n"


@dataclass
class Evaluation:
    score: DevScore
    redlines: RedlineScore
    meta: dict[str, Any]


def evaluate(
    set_name: str,
    settings: Any,
    *,
    redlines: bool = True,
    keep_text: bool = True,
    concurrency: int = 1,
) -> Evaluation:
    """Review every contract of a set against its labels. The caller decides which sets are allowed.

    With `concurrency` > 1 contracts are reviewed in parallel threads; they share one LLM client, so
    usage is counted once and the per-deployment pacer spaces all their calls. Scoring stays in order.
    """
    from app.agents.compliance import ClauseInput
    from app.agents.extraction import ExtractionAgent
    from app.graph import build_reviewer, run_review
    from app.guardrails.sanitize import neutralise
    from app.llm import LLMClient
    from app.prompts import redline_v1, verifier_v1
    from app.rag import Retriever, SearchClient

    llm = LLMClient(settings)
    extractor = ExtractionAgent(llm)
    retriever = Retriever(llm, SearchClient(settings), settings.retrieval_mode, settings.retrieval_top_k)
    compliance, reviewer = build_reviewer(llm, retriever, redlines=redlines)
    score, red_score = DevScore(), RedlineScore()
    seconds, failed, extraction_model, prompts = [], [], None, {}
    classification, fields = ClassificationScore(), FieldScore()

    def review_one(label_path: Path) -> tuple[dict, Any, list, Any, float] | tuple[dict, str]:
        labels = json.loads(label_path.read_text(encoding="utf-8"))
        started = time.perf_counter()
        try:
            doc = load_document(set_name, labels["contract"], labels["format"])
            extraction = extractor.run(doc)
            clauses = [
                ClauseInput(
                    c.segment.ordinal,
                    neutralise(c.segment.text, extraction.security_flags),  # as the product does
                    c.segment.heading,
                    c.clause_type,
                )
                for c in extraction.clauses
            ]
            result = run_review(
                clauses,
                reviewer.review,
                max_concurrency=settings.review_max_concurrency,
                prepare=compliance.prepare,
            )
        except Exception as err:  # noqa: BLE001 (report the contract and keep scoring the rest)
            return labels, f"{type(err).__name__}: {err}"
        return labels, extraction, clauses, result, time.perf_counter() - started

    paths = sorted((CONTRACTS / set_name).glob("contract-*.labels.json"))
    with ThreadPoolExecutor(max(1, concurrency)) as pool:
        outcomes = list(pool.map(review_one, paths))

    for outcome in outcomes:
        labels, name = outcome[0], outcome[0]["contract"]
        if len(outcome) == 2:
            failed.append(f"{name}: {outcome[1]}")
            print(f"{name}: FAILED {outcome[1]}")
            continue
        _, extraction, clauses, result, took = outcome
        seconds.append(took)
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
        typed = [{"text": c.segment.text, "clause_type": c.clause_type} for c in extraction.clauses]
        score_classification(classification, name, labels, typed)
        fields.add(name, labels["key_fields"], extraction.key_fields.fields())
        red_score.add(name, result.findings, keep_text=keep_text)
        verified = sum(1 for f in result.findings if f.redline and f.redline.verified)
        made = sum(1 for f in result.findings if f.redline)
        print(
            f"{name}: {len(clauses)} clauses, {dict(Counter(f.risk_level for f in result.findings))}, "
            f"redlines verified {verified}/{made}, {took:.1f} s",
            flush=True,
        )

    versions = [*prompts.values(), settings.compliance_prompt_version]
    if redlines:
        versions += [redline_v1.PROMPT_VERSION, verifier_v1.PROMPT_VERSION]
    meta = {
        "set": set_name,
        "run_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "extraction_model": extraction_model,
        "compliance_model": settings.deployment(settings.compliance_role),
        "redline_model": settings.deployment(settings.redline_role) if redlines else None,
        "verifier_model": settings.deployment(settings.verifier_role) if redlines else None,
        "embed_model": settings.deployment("embed"),
        "prompt_versions": versions,
        "retrieval_mode": settings.retrieval_mode,
        "retrieval_top_k": settings.retrieval_top_k,
        "contracts": len(seconds),
        "concurrency": max(1, concurrency),
        "failed_contracts": failed,
        "seconds_per_contract": seconds,
        "usage": llm.ledger.summary(),
        # Aggregates only: this meta goes into the gate record, which holds nothing clause-level.
        "extraction_metrics": {
            "classification_accuracy": round(classification.accuracy, 4),
            "key_field_exact_match": round(fields.overall, 4),
            "by_field": {name: round(fields.rate(name), 4) for name in FIELDS},
        },
    }
    return Evaluation(score, red_score if redlines else None, meta)  # type: ignore[arg-type]


def write_report(report: dict[str, Any], stem: Path, markdown: str) -> None:
    stem.parent.mkdir(parents=True, exist_ok=True)
    stem.with_suffix(".json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    stem.with_suffix(".md").write_text(markdown, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", default="dev")
    parser.add_argument("--skip-redlines", action="store_true", help="compliance only (fast tuning runs)")
    parser.add_argument("--tag", default="", help="label added to the report file name")
    parser.add_argument("--concurrency", type=int, default=None, help="contracts at once (EVAL_CONCURRENCY)")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        set_name = check_set(args.set)
    except HeldOutSetRefused as err:
        print(f"REFUSED {err}")
        return 2

    pace_quotas()
    from app.settings import Settings

    settings = Settings()
    thresholds = yaml.safe_load(THRESHOLDS.read_text(encoding="utf-8"))
    concurrency = args.concurrency or concurrency_from_env()
    ev = evaluate(set_name, settings, redlines=not args.skip_redlines, concurrency=concurrency)
    report = build_report(ev.score, ev.meta, thresholds, ev.redlines)
    report["skip_redlines"] = args.skip_redlines
    stem = RUNS / f"dev-{set_name}-{report['run_at'].replace(':', '').replace('-', '')}{args.tag}"
    write_report(report, stem, render_markdown(report))
    print(render_markdown(report))
    print(f"report: {stem.relative_to(ROOT).as_posix()}.{{json,md}}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
