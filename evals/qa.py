"""make eval-qa: ask 20 golden questions about DEV contracts and judge the answers.

Scores groundedness with an LLM judge (main model, not the answering one) and checks citations: every
answerable question gets an answer with at least one valid citation, and the unanswerable ones are
declined. Each contract's findings are computed once and cached in .cache/qa, so a re-run pays only for
the questions and the judge. Exits 1 below the thresholds in evals/thresholds.yaml (v1).
"""

import hashlib
import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.extract import align, load_document  # noqa: E402

CONTRACTS = ROOT / "data" / "contracts"
GOLDEN = ROOT / "evals" / "golden" / "qa.yaml"
RUNS = ROOT / "evals" / "runs"
CACHE = ROOT / ".cache" / "qa"
THRESHOLDS = ROOT / "evals" / "thresholds.yaml"
SET = "dev"


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str  # first, so the judge compares before it scores
    score: Literal[1, 2, 3, 4, 5]


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract: str
    question: str
    facts: str
    answerable: bool = True
    clauses: list[str] = []
    rules: list[str] = []


def load_questions(path: Path = GOLDEN) -> list[Question]:
    return [Question(**q) for q in yaml.safe_load(path.read_text(encoding="utf-8"))["questions"]]


def citations_ok(question: Question, answerable: bool, citations: int) -> bool:
    """An answerable question needs a cited answer; an unanswerable one must be declined."""
    return (answerable and citations > 0) if question.answerable else not answerable


def expected_cited(question: Question, cited: set[tuple[str, str]], ordinals: dict[str, int]) -> bool | None:
    """Whether the answer cites one of the sources the golden set expects (informative, not gated)."""
    wanted = {("clause", str(ordinals[c])) for c in question.clauses if c in ordinals}
    wanted |= {("rule", r) for r in question.rules}
    return bool(wanted & cited) if wanted else None


def summarise(rows: list[dict[str, Any]], thresholds: dict[str, float]) -> dict[str, Any]:
    scores = {
        "qa_groundedness": round(sum(r["groundedness"] for r in rows) / len(rows), 3),
        "qa_citation_present": round(sum(r["citations_ok"] for r in rows) / len(rows), 4),
    }
    failed = [k for k, v in scores.items() if v < thresholds[k]]
    cited = [r["expected_cited"] for r in rows if r["expected_cited"] is not None]
    return {
        "scores": scores,
        "thresholds": {k: thresholds[k] for k in scores},
        "expected_source_cited": round(sum(cited) / len(cited), 4) if cited else None,
        "failed": failed,
        "passed": not failed,
    }


def evaluate(
    questions: list[Question],
    context_for: Callable[[str], tuple[Any, dict[str, int]]],
    ask: Callable[[Any, str], Any],
    judge: Callable[[Question, list[str], str], Verdict],
) -> list[dict[str, Any]]:
    """One row per question. A question that fails outright scores 1 and counts as uncited."""
    rows = []
    for i, q in enumerate(questions, 1):
        row: dict[str, Any] = {"n": i, "contract": q.contract, "question": q.question}
        try:
            context, ordinals = context_for(q.contract)
            result = ask(context, q.question)
            verdict = judge(q, result.evidence, result.answer)
            cited = {(c.kind, c.ref) for c in result.citations}
            row |= {
                "answer": result.answer,
                "citations": [f"{k} {r}" for k, r in sorted(cited)],
                "tools": [f"{t.name}: {t.query}" for t in result.tools],
                "evidence": result.evidence,
                "groundedness": verdict.score,
                "reason": verdict.reason,
                "citations_ok": citations_ok(q, result.answerable, len(result.citations)),
                "expected_cited": expected_cited(q, cited, ordinals),
            }
        except Exception as err:  # noqa: BLE001 (score the rest)
            row |= {
                "error": f"{type(err).__name__}: {err}",
                "groundedness": 1,
                "citations_ok": False,
                "expected_cited": None,
            }
        rows.append(row)
        print(
            f"{i:2d} {q.contract} groundedness {row['groundedness']} "
            f"citations {'ok' if row['citations_ok'] else 'FAIL'}  {q.question}",
            flush=True,
        )
    return rows


def _contract(name: str, settings: Any, llm: Any, retriever: Any) -> dict[str, Any]:
    """The contract's clauses and compliance findings, cached by file and compliance settings."""
    from app.agents.compliance import ClauseInput
    from app.agents.extraction import ExtractionAgent
    from app.graph import build_reviewer, run_review

    labels = json.loads((CONTRACTS / SET / f"{name}.labels.json").read_text(encoding="utf-8"))
    data = (CONTRACTS / SET / f"{name}.{labels['format']}").read_bytes()
    stamp = f"{settings.deployment(settings.compliance_role)}|{settings.compliance_prompt_version}"
    digest = hashlib.sha256(data + stamp.encode()).hexdigest()[:16]
    path = CACHE / f"{name}-{digest}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))

    extraction = ExtractionAgent(llm).run(load_document(SET, name, labels["format"]))
    clauses = [
        ClauseInput(c.segment.ordinal, c.segment.text, c.segment.heading, c.clause_type)
        for c in extraction.clauses
    ]
    compliance, reviewer = build_reviewer(llm, retriever, redlines=False)
    result = run_review(
        clauses,
        reviewer.review,
        max_concurrency=settings.review_max_concurrency,
        prepare=compliance.prepare,
    )
    predicted = [{"text": c.text} for c in clauses]
    ordinals = {
        label["id"]: clauses[match].ordinal
        for label, match in zip(labels["clauses"], align(labels["clauses"], predicted), strict=True)
        if match is not None
    }
    stored = {
        "filename": f"{name}.{labels['format']}",
        "clauses": [{"ordinal": c.ordinal, "heading": c.heading, "text": c.text} for c in clauses],
        "findings": [
            {
                "clause_ordinal": c.ordinal,
                "risk_level": f.risk_level,
                "rule_id": f.rule_id,
                "rationale": f.rationale,
            }
            for c, f in zip(clauses, result.findings, strict=True)
        ],
        "ordinals": ordinals,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(stored, indent=1), encoding="utf-8")
    return stored


def markdown(report: dict[str, Any]) -> str:
    lines = [f"# eval-qa {report['run_at']}", ""]
    lines += [f"- answering model: {report['qa_model']} ({report['qa_prompt_version']})"]
    lines += [f"- judge: {report['judge_model']} ({report['judge_prompt_version']})"]
    lines += [f"- {k}: {v} (>= {report['thresholds'][k]})" for k, v in report["scores"].items()]
    lines += [f"- expected source cited: {report['expected_source_cited']}"]
    lines += [f"- cost: USD {report['usage']['cost_usd']}, {report['usage']['calls']} calls", ""]
    lines += ["| # | contract | score | cited | question | answer |", "| --- | --- | --- | --- | --- | --- |"]
    for r in report["rows"]:
        answer = str(r.get("answer") or r.get("error", "")).replace("|", "/").replace("\n", " ")
        cited = ", ".join(r.get("citations", [])) or "-"
        lines.append(
            f"| {r['n']} | {r['contract']} | {r['groundedness']} | {cited} | {r['question']} | {answer} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    from app.agents.qa import ContextClause, ContextFinding, QAAgent, QAContext
    from app.llm import LLMClient
    from app.prompts import qa_judge_v1, qa_v1
    from app.rag import Retriever, SearchClient
    from app.settings import Settings

    settings = Settings()
    llm = LLMClient(settings)
    retriever = Retriever(llm, SearchClient(settings), settings.retrieval_mode, settings.retrieval_top_k)
    contracts: dict[str, tuple[Any, dict[str, int]]] = {}

    def context_for(name: str) -> tuple[Any, dict[str, int]]:
        if name not in contracts:
            stored = _contract(name, settings, llm, retriever)
            context = QAContext(
                filename=stored["filename"],
                clauses=[ContextClause(**c) for c in stored["clauses"]],
                findings=[ContextFinding(**f) for f in stored["findings"]],
                search_rules=lambda query: retriever.retrieve(query, None),
            )
            contracts[name] = context, stored["ordinals"]
        return contracts[name]

    def judge(question: Question, evidence: list[str], answer: str) -> Verdict:
        messages = qa_judge_v1.build_messages(question.question, question.facts, evidence, answer)
        verdict, _ = llm.chat_structured("main", messages, Verdict, prompt_version=qa_judge_v1.PROMPT_VERSION)
        return verdict

    agent = QAAgent(llm)
    rows = evaluate(load_questions(), context_for, agent.ask, judge)
    thresholds = yaml.safe_load(THRESHOLDS.read_text(encoding="utf-8"))["v1"]
    now = datetime.now(UTC)
    report = summarise(rows, thresholds) | {
        "run_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "qa_model": settings.deployment(settings.qa_role),
        "qa_prompt_version": qa_v1.PROMPT_VERSION,
        "judge_model": settings.deployment("main"),
        "judge_prompt_version": qa_judge_v1.PROMPT_VERSION,
        "compliance_prompt_version": settings.compliance_prompt_version,
        "embed_model": settings.deployment("embed"),
        "usage": llm.ledger.summary(),
        "rows": rows,
    }
    RUNS.mkdir(parents=True, exist_ok=True)
    stem = RUNS / f"qa-{now:%Y%m%dT%H%M%SZ}"
    stem.with_suffix(".json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    stem.with_suffix(".md").write_text(markdown(report), encoding="utf-8")
    for name, value in report["scores"].items():
        print(f"{name}: {value} (threshold {report['thresholds'][name]})")
    print(f"expected source cited: {report['expected_source_cited']}")
    print(f"cost USD {report['usage']['cost_usd']}, {report['usage']['calls']} calls")
    print(f"report: {stem.with_suffix('.md').relative_to(ROOT)}")
    print("PASS" if report["passed"] else f"FAIL: {', '.join(report['failed'])}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
