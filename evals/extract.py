"""make eval-extract: clause classification accuracy and key-field exact match on the DEV set only.

Reads data/ingested/dev/<name>.json (from make ingest; missing files are ingested through the cache),
runs the extraction agent, compares with the labels and writes a report to evals/runs/.
Exits 1 when classification accuracy is below evals/thresholds.yaml m04_gate.
The test set is refused: it runs only at the M04, M07 and M10 gates.
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONTRACTS = ROOT / "data" / "contracts"
INGESTED = ROOT / "data" / "ingested"
RUNS = ROOT / "evals" / "runs"
THRESHOLDS = ROOT / "evals" / "thresholds.yaml"
ALLOWED_SETS = ("dev",)
FIELDS = ("parties", "effective_date", "term", "renewal", "notice_period", "fees", "liability_cap")
MIN_OVERLAP = 0.5

NUMBER_WORDS = {
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "eleven": "11",
    "twelve": "12",
    "fifteen": "15",
    "twenty": "20",
    "thirty": "30",
    "forty": "40",
    "forty-five": "45",
    "sixty": "60",
    "ninety": "90",
}


class HeldOutSetRefused(ValueError):
    """Tuning evals never run on the test set."""


def check_set(name: str) -> str:
    if name not in ALLOWED_SETS:
        raise HeldOutSetRefused(
            f"eval-extract runs on dev only, not {name!r}: the test set is for gates only"
        )
    return name


def load_thresholds(path: Path = THRESHOLDS) -> dict[str, dict[str, float]]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


# --- clause alignment and classification ------------------------------------------------------


def tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.casefold()))


def overlap(a: str, b: str) -> float:
    """Share of the labelled clause's words found in the predicted clause."""
    ta, tb = tokens(a), tokens(b)
    return len(ta & tb) / len(ta) if ta else 0.0


def align(labelled: list[dict], predicted: list[dict]) -> list[int | None]:
    """For each labelled clause, the index of the best-matching predicted clause (or None)."""
    matches: list[int | None] = []
    for clause in labelled:
        scores = [overlap(clause["text"], p["text"]) for p in predicted]
        best = max(range(len(scores)), key=scores.__getitem__, default=None)
        matches.append(best if best is not None and scores[best] >= MIN_OVERLAP else None)
    return matches


@dataclass
class ClassificationScore:
    total: int = 0
    correct: int = 0
    by_type: dict[str, list[int]] = field(default_factory=lambda: defaultdict(lambda: [0, 0]))
    confusion: Counter = field(default_factory=Counter)
    errors: list[dict[str, Any]] = field(default_factory=list)

    def add(self, contract: str, clause: dict, predicted: str | None) -> None:
        truth = clause["clause_type"]
        ok = predicted == truth
        self.total += 1
        self.correct += ok
        self.by_type[truth][0] += ok
        self.by_type[truth][1] += 1
        if not ok:
            self.confusion[(truth, predicted or "unmatched")] += 1
            self.errors.append(
                {
                    "contract": contract,
                    "clause": clause["id"],
                    "heading": clause["heading"],
                    "truth": truth,
                    "predicted": predicted or "unmatched",
                }
            )

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 0.0


def score_classification(
    score: ClassificationScore, contract: str, labels: dict, predicted: list[dict]
) -> None:
    for clause, match in zip(labels["clauses"], align(labels["clauses"], predicted), strict=True):
        score.add(contract, clause, None if match is None else predicted[match]["clause_type"])


# --- key fields -------------------------------------------------------------------------------


def normalise_value(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).casefold().strip()
    if text in ("", "none", "null", "n/a"):
        return None
    text = re.sub(r"\((\d+)\)", "", text)  # "ninety (90) days" -> "ninety days"
    for word, digits in sorted(NUMBER_WORDS.items(), key=lambda kv: -len(kv[0])):
        text = re.sub(rf"\b{word}\b", digits, text)
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)  # thousands separators
    text = re.sub(r"[-â€“]", " ", text)
    text = re.sub(r"[^a-z0-9. ]", " ", text)
    text = re.sub(r"\bmonth\b", "months", re.sub(r"\bday\b", "days", text))
    return " ".join(text.split()).strip(" .")


def field_matches(name: str, truth: Any, predicted: Any) -> bool:
    if name == "parties":
        norm = lambda values: sorted(filter(None, (normalise_value(v) for v in values or [])))  # noqa: E731
        return norm(truth) == norm(predicted)
    return normalise_value(truth) == normalise_value(predicted)


@dataclass
class FieldScore:
    matched: Counter = field(default_factory=Counter)
    total: Counter = field(default_factory=Counter)
    errors: list[dict[str, Any]] = field(default_factory=list)

    def add(self, contract: str, truth: dict, predicted: dict) -> None:
        for name in FIELDS:
            self.total[name] += 1
            if field_matches(name, truth.get(name), predicted.get(name)):
                self.matched[name] += 1
            else:
                self.errors.append(
                    {
                        "contract": contract,
                        "field": name,
                        "truth": truth.get(name),
                        "predicted": predicted.get(name),
                    }
                )

    def rate(self, name: str) -> float:
        return self.matched[name] / self.total[name] if self.total[name] else 0.0

    @property
    def overall(self) -> float:
        total = sum(self.total.values())
        return sum(self.matched.values()) / total if total else 0.0


# --- report -----------------------------------------------------------------------------------


def build_report(
    set_name: str,
    classification: ClassificationScore,
    fields: FieldScore,
    meta: dict[str, Any],
    thresholds: dict[str, dict[str, float]],
) -> dict[str, Any]:
    gate = thresholds["m04_gate"]["classification_accuracy"]
    return {
        "eval": "extract",
        "set": set_name,
        "run_at": meta.get("run_at"),
        "model": meta.get("model"),
        "deployment": meta.get("deployment"),
        "prompt_versions": meta.get("prompt_versions"),
        "contracts": meta.get("contracts"),
        "usage": meta.get("usage"),
        "classification": {
            "accuracy": round(classification.accuracy, 4),
            "correct": classification.correct,
            "total": classification.total,
            "by_type": {
                t: {"correct": c, "total": n, "accuracy": round(c / n, 4)}
                for t, (c, n) in sorted(classification.by_type.items())
            },
            "confusion": [
                {"truth": t, "predicted": p, "count": n}
                for (t, p), n in classification.confusion.most_common()
            ],
            "errors": classification.errors,
        },
        "key_fields": {
            "exact_match": round(fields.overall, 4),
            "by_field": {n: round(fields.rate(n), 4) for n in FIELDS},
            "errors": fields.errors,
        },
        "thresholds": {"classification_accuracy (m04_gate)": gate, "v1": thresholds.get("v1", {})},
        "passed": classification.accuracy >= gate,
    }


def render_markdown(report: dict[str, Any]) -> str:
    c, k = report["classification"], report["key_fields"]
    usage = report.get("usage") or {}
    lines = [
        f"# eval-extract ({report['set']}), {report['run_at']}",
        "",
        f"- Model: `{report['model']}` (deployment `{report['deployment']}`)",
        f"- Prompts: {', '.join(f'`{v}`' for v in (report['prompt_versions'] or {}).values())}",
        f"- Contracts: {report['contracts']}; calls {usage.get('calls')}, tokens "
        f"{usage.get('prompt_tokens')} in / {usage.get('completion_tokens')} out, "
        f"cost USD {usage.get('cost_usd')}",
        f"- **Classification accuracy: {c['accuracy']:.1%}** ({c['correct']}/{c['total']}); "
        f"gate {report['thresholds']['classification_accuracy (m04_gate)']:.0%}: "
        f"{'PASS' if report['passed'] else 'FAIL'}",
        f"- **Key-field exact match: {k['exact_match']:.1%}** (baseline, not gated in M02)",
        "",
        "| Clause type | Correct | Total | Accuracy |",
        "| --- | --- | --- | --- |",
    ]
    lines += [
        f"| {t} | {v['correct']} | {v['total']} | {v['accuracy']:.0%} |" for t, v in c["by_type"].items()
    ]
    lines += ["", "| Field | Exact match |", "| --- | --- |"]
    lines += [f"| {n} | {r:.0%} |" for n, r in k["by_field"].items()]
    if c["confusion"]:
        lines += ["", "Classification errors (truth â†’ predicted):", ""]
        lines += [f"- {e['truth']} â†’ {e['predicted']}: {e['count']}" for e in c["confusion"]]
    return "\n".join(lines) + "\n"


# --- run --------------------------------------------------------------------------------------


def load_document(set_name: str, name: str, fmt: str):  # type: ignore[no-untyped-def]
    from app.ingest.model import NormalisedDocument

    path = INGESTED / set_name / f"{name}.json"
    if path.exists():
        return NormalisedDocument.model_validate_json(path.read_text(encoding="utf-8"))
    from app.ingest.docintel import DocIntelClient
    from app.ingest.pipeline import ingest_bytes
    from app.settings import Settings

    client = DocIntelClient(Settings(), cache_dir=ROOT / ".cache" / "docintel")
    doc = ingest_bytes((CONTRACTS / set_name / f"{name}.{fmt}").read_bytes(), f"{name}.{fmt}", client)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc.model_dump_json(indent=1), encoding="utf-8")
    return doc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", default="dev")
    args = parser.parse_args(argv)
    try:
        set_name = check_set(args.set)
    except HeldOutSetRefused as err:
        print(f"REFUSED {err}")
        return 2

    from app.agents.extraction import ExtractionAgent
    from app.llm import LLMClient
    from app.settings import Settings

    settings = Settings()
    llm = LLMClient(settings)
    agent = ExtractionAgent(llm)
    thresholds = load_thresholds()
    classification, fields = ClassificationScore(), FieldScore()
    model, prompt_versions, contracts = None, None, 0

    for label_path in sorted((CONTRACTS / set_name).glob("contract-*.labels.json")):
        labels = json.loads(label_path.read_text(encoding="utf-8"))
        doc = load_document(set_name, labels["contract"], labels["format"])
        result = agent.run(doc)
        predicted = [{"text": c.segment.text, "clause_type": c.clause_type} for c in result.clauses]
        score_classification(classification, labels["contract"], labels, predicted)
        fields.add(labels["contract"], labels["key_fields"], result.key_fields.fields())
        model, prompt_versions, contracts = result.model, result.prompt_versions, contracts + 1
        print(f"{labels['contract']}: {len(predicted)} clauses (labels {len(labels['clauses'])})")

    run_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta = {
        "run_at": run_at,
        "model": model,
        "deployment": settings.deployment("cheap"),
        "prompt_versions": prompt_versions,
        "contracts": contracts,
        "usage": llm.ledger.summary(),
    }
    report = build_report(set_name, classification, fields, meta, thresholds)
    RUNS.mkdir(parents=True, exist_ok=True)
    stem = RUNS / f"extract-{set_name}-{run_at.replace(':', '').replace('-', '')}"
    stem.with_suffix(".json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    stem.with_suffix(".md").write_text(render_markdown(report), encoding="utf-8")

    print(render_markdown(report))
    print(f"report: {stem.relative_to(ROOT).as_posix()}.{{json,md}}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
