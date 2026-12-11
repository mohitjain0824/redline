"""make eval-retrieval: clause-to-rule hit@3 over 3 retrieval configs (vector, hybrid, hybrid + type filter).

Gate set: the 60 golden cases in evals/golden/retrieval.yaml (one per playbook rule).
Info only: the rule-labelled clauses of the DEV contracts (never test).
The semantic ranker is not available on the AI Search Free tier, so it is not a config here.
Exits 1 when the best config's hit@3 on the golden set is below evals/thresholds.yaml m04_gate.
"""

import json
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import yaml

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "evals" / "golden" / "retrieval.yaml"
DEV = ROOT / "data" / "contracts" / "dev"
RUNS = ROOT / "evals" / "runs"
THRESHOLDS = ROOT / "evals" / "thresholds.yaml"
MODES = ("vector", "hybrid", "hybrid_filter")
K = 3


@dataclass(frozen=True)
class Case:
    id: str
    rule_id: str
    clause_type: str
    text: str


class Searcher(Protocol):
    def embed_queries(self, texts: list[str]) -> list[list[float]]: ...

    def ranked_rule_ids(self, mode: str, text: str, vector: list[float], clause_type: str) -> list[str]: ...


def load_golden(path: Path = GOLDEN) -> tuple[str, list[Case]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    cases = [
        Case(c["id"], c["rule_id"], c["clause_type"], " ".join(c["text"].split())) for c in data["cases"]
    ]
    return data["version"], cases


def load_dev_cases(dev_dir: Path = DEV) -> list[Case]:
    """Every rule-labelled clause of the dev contracts (info only, not gated)."""
    cases = []
    for path in sorted(dev_dir.glob("contract-*.labels.json")):
        labels = json.loads(path.read_text(encoding="utf-8"))
        for c in labels["clauses"]:
            if c.get("rule_id"):
                cases.append(
                    Case(f"{labels['contract']}/{c['id']}", c["rule_id"], c["clause_type"], c["text"])
                )
    return cases


@dataclass
class ModeScore:
    mode: str
    total: int = 0
    hit1: int = 0
    hit3: int = 0
    reciprocal_rank: float = 0.0
    misses: list[dict[str, Any]] = field(default_factory=list)

    def add(self, case: Case, ranked: list[str]) -> None:
        self.total += 1
        top = ranked[:K]
        rank = top.index(case.rule_id) + 1 if case.rule_id in top else None
        if rank:
            self.hit3 += 1
            self.hit1 += rank == 1
            self.reciprocal_rank += 1 / rank
        else:
            self.misses.append({"case": case.id, "expected": case.rule_id, "got": top})

    @property
    def hit_at_1(self) -> float:
        return self.hit1 / self.total if self.total else 0.0

    @property
    def hit_at_3(self) -> float:
        return self.hit3 / self.total if self.total else 0.0

    @property
    def mrr(self) -> float:
        return self.reciprocal_rank / self.total if self.total else 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "hit_at_1": round(self.hit_at_1, 4),
            "hit_at_3": round(self.hit_at_3, 4),
            "mrr_at_3": round(self.mrr, 4),
            "hits": self.hit3,
            "total": self.total,
            "misses": self.misses,
        }


def score_cases(
    searcher: Searcher, cases: list[Case], modes: tuple[str, ...] = MODES
) -> dict[str, ModeScore]:
    vectors = searcher.embed_queries([c.text for c in cases])
    scores = {m: ModeScore(m) for m in modes}
    for case, vector in zip(cases, vectors, strict=True):
        for mode in modes:
            scores[mode].add(case, searcher.ranked_rule_ids(mode, case.text, vector, case.clause_type))
    return scores


def best_mode(scores: dict[str, ModeScore]) -> str:
    """Highest hit@3, then MRR, then the simpler config (MODES order) on a tie."""
    return max(scores, key=lambda m: (scores[m].hit_at_3, scores[m].mrr, -MODES.index(m)))


def build_report(
    golden: dict[str, ModeScore],
    dev: dict[str, ModeScore],
    meta: dict[str, Any],
    thresholds: dict[str, dict[str, float]],
) -> dict[str, Any]:
    gate = thresholds["m04_gate"]["retrieval_hit_at_3"]
    best = best_mode(golden)
    return {
        "eval": "retrieval",
        **meta,
        "k": K,
        "semantic_ranker": "not available on the AI Search Free tier",
        "golden": {m: s.as_dict() for m, s in golden.items()},
        "dev_info": {m: s.as_dict() for m, s in dev.items()},
        "best_mode": best,
        "thresholds": {
            "retrieval_hit_at_3 (m04_gate)": gate,
            "retrieval_hit_at_3 (v1)": thresholds.get("v1", {}).get("retrieval_hit_at_3"),
        },
        "passed": golden[best].hit_at_3 >= gate,
    }


def render_markdown(report: dict[str, Any]) -> str:
    gate = report["thresholds"]["retrieval_hit_at_3 (m04_gate)"]
    best = report["best_mode"]
    lines = [
        f"# eval-retrieval, {report.get('run_at')}",
        "",
        f"- Embeddings: `{report.get('embed_model')}`; index `{report.get('index')}` "
        f"(AI Search API {report.get('search_api_version')}); golden set `{report.get('cases_version')}`",
        f"- Semantic ranker: {report['semantic_ranker']}",
        f"- Review default (RETRIEVAL_MODE): `{report.get('retrieval_mode')}`; see ADR-002",
        f"- Usage: {report.get('usage')}",
        f"- **Best config: {best}, hit@3 {report['golden'][best]['hit_at_3']:.1%}**; gate {gate:.0%}: "
        f"{'PASS' if report['passed'] else 'FAIL'}",
        "",
        "| Config | Golden hit@1 | Golden hit@3 | Golden MRR@3 | Dev hit@3 (info) |",
        "| --- | --- | --- | --- | --- |",
    ]
    for mode, g in report["golden"].items():
        d = report["dev_info"].get(mode, {})
        dev_hit = f"{d['hit_at_3']:.1%} ({d['hits']}/{d['total']})" if d else "n/a"
        lines.append(
            f"| {mode} | {g['hit_at_1']:.1%} | {g['hit_at_3']:.1%} ({g['hits']}/{g['total']}) | "
            f"{g['mrr_at_3']:.3f} | {dev_hit} |"
        )
    misses = report["golden"][best]["misses"]
    if misses:
        lines += ["", f"Golden misses ({best}):", ""]
        lines += [f"- {m['case']}: expected {m['expected']}, got {', '.join(m['got'])}" for m in misses]
    return "\n".join(lines) + "\n"


class LiveSearcher:
    def __init__(self, settings: Any) -> None:
        from app.llm import LLMClient
        from app.rag import Retriever, SearchClient

        self.llm = LLMClient(settings)
        self.retriever = Retriever(self.llm, SearchClient(settings), settings.retrieval_mode, k=K)

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        return self.retriever.embed_queries(texts)

    def ranked_rule_ids(self, mode: str, text: str, vector: list[float], clause_type: str) -> list[str]:
        rules = self.retriever.retrieve(text, clause_type, vector=vector, mode=mode)  # type: ignore[arg-type]
        return [r.rule_id for r in rules]


def main() -> int:
    from app.settings import Settings

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    settings = Settings()
    thresholds = yaml.safe_load(THRESHOLDS.read_text(encoding="utf-8"))
    version, golden_cases = load_golden()
    dev_cases = load_dev_cases()
    searcher = LiveSearcher(settings)

    golden = score_cases(searcher, golden_cases)
    dev = score_cases(searcher, dev_cases)

    run_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta = {
        "run_at": run_at,
        "embed_model": settings.deployment("embed"),
        "index": settings.search_index,
        "search_api_version": settings.search_api_version,
        "retrieval_mode": settings.retrieval_mode,
        "cases_version": version,
        "golden_cases": len(golden_cases),
        "dev_cases": len(dev_cases),
        "usage": searcher.llm.ledger.summary(),
    }
    report = build_report(golden, dev, meta, thresholds)
    RUNS.mkdir(parents=True, exist_ok=True)
    stem = RUNS / f"retrieval-{run_at.replace(':', '').replace('-', '')}"
    stem.with_suffix(".json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    stem.with_suffix(".md").write_text(render_markdown(report), encoding="utf-8")
    print(render_markdown(report))
    print(f"report: {stem.relative_to(ROOT).as_posix()}.{{json,md}}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
