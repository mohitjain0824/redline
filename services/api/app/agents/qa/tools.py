"""The Q&A agent's three tools, over one contract, its findings and the playbook."""

import json
import math
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.rag.retriever import RetrievedRule
from app.rag.search import SearchError

TOP_CLAUSES = 3
_WORD = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    "a an and are as at be by can contract do does for from how if in is it its may of on or our shall "
    "that the their there this to under we what when which who will with".split()
)


@dataclass(frozen=True)
class ContextClause:
    ordinal: int
    heading: str | None
    text: str


@dataclass(frozen=True)
class ContextFinding:
    clause_ordinal: int
    risk_level: str
    rule_id: str | None
    rationale: str
    decision: str | None = None


@dataclass
class QAContext:
    """What the agent may read: the API fills it from the database, the eval from a parsed file."""

    filename: str
    clauses: list[ContextClause]
    findings: list[ContextFinding]
    search_rules: Callable[[str], list[RetrievedRule]]


@dataclass
class Seen:
    """The sources the tools have returned, which are the only ones an answer may cite."""

    clauses: dict[str, str] = field(default_factory=dict)
    rules: dict[str, str] = field(default_factory=dict)


def _tokens(text: str) -> list[str]:
    # A six-letter stem, so that "terminate" finds "termination".
    return [w[:6] for w in _WORD.findall(text.lower()) if w not in _STOPWORDS]


def rank_clauses(clauses: list[ContextClause], query: str, k: int = TOP_CLAUSES) -> list[ContextClause]:
    """BM25 over heading and text. A contract has a few dozen clauses, so no index is needed."""
    if not clauses:
        return []
    docs = [Counter(_tokens(f"{c.heading or ''} {c.heading or ''} {c.text}")) for c in clauses]
    average = sum(sum(d.values()) for d in docs) / len(docs) or 1.0
    scores = [0.0] * len(docs)
    for term in set(_tokens(query)):
        containing = sum(term in d for d in docs)
        if not containing:
            continue
        idf = math.log(1 + (len(docs) - containing + 0.5) / (containing + 0.5))
        for i, doc in enumerate(docs):
            if tf := doc[term]:
                length = sum(doc.values()) / average
                scores[i] += idf * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75 * length))
    order = sorted(range(len(clauses)), key=lambda i: (-scores[i], clauses[i].ordinal))
    return [clauses[i] for i in order[:k] if scores[i] > 0]


def _spec(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    parameters = {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }
    return {
        "type": "function",
        "function": {"name": name, "description": description, "parameters": parameters},
    }


_QUERY = {"query": {"type": "string", "description": "A short search phrase"}}

TOOLS = [
    _spec("search_contract", "Find clauses of this contract.", _QUERY, ["query"]),
    _spec("search_playbook", "Find Meridian's playbook rules.", _QUERY, ["query"]),
    _spec(
        "get_findings",
        "The review's risk findings and decisions. Without risk_level: every clause that is not low risk.",
        {"risk_level": {"type": "string", "enum": ["critical", "high", "medium", "low", "unassessed"]}},
        [],
    ),
]


def _search_contract(context: QAContext, query: str, seen: Seen) -> str:
    found = rank_clauses(context.clauses, query)
    for clause in found:
        seen.clauses[str(clause.ordinal)] = clause.text
    return "\n".join(f"Clause {c.ordinal} ({c.heading or 'untitled'}): {c.text}" for c in found) or (
        "No clause of this contract matches."
    )


def _search_playbook(context: QAContext, query: str, seen: Seen) -> str:
    try:
        rules = context.search_rules(query)
    except SearchError:
        return "The playbook search is not available."
    lines = []
    for rule in rules:
        body = (
            f"{rule.title}. Standard: {rule.standard_position} Acceptable fallback: "
            f"{rule.acceptable_fallback} Unacceptable: {rule.unacceptable_position}"
        )
        seen.rules[rule.rule_id] = body
        lines.append(f"Rule {rule.rule_id} ({rule.risk_level}): {body}")
    return "\n".join(lines) or "No playbook rule matches."


def _get_findings(context: QAContext, risk_level: str | None, seen: Seen) -> str:
    wanted = [
        f for f in context.findings if (f.risk_level == risk_level if risk_level else f.risk_level != "low")
    ]
    clauses = {c.ordinal: c for c in context.clauses}
    lines = []
    for finding in wanted:
        clause = clauses.get(finding.clause_ordinal)
        if clause:
            seen.clauses[str(clause.ordinal)] = clause.text
        if finding.rule_id:
            seen.rules.setdefault(finding.rule_id, finding.rationale)
        heading = (clause.heading if clause else None) or "untitled"
        line = (
            f"Finding on clause {finding.clause_ordinal} ({heading}): {finding.risk_level} risk, "
            f"rule {finding.rule_id or '-'}. {finding.rationale}"
        )
        lines.append(f"{line} Decision: {finding.decision}" if finding.decision else line)
    return "\n".join(lines) or "No finding matches."


def run_tool(context: QAContext, name: str, arguments: str, seen: Seen) -> tuple[str, str]:
    """Run one tool call. Returns what was searched for and the text handed back to the model."""
    try:
        args = json.loads(arguments or "{}")
    except ValueError:
        args = None
    if not isinstance(args, dict):
        return "", "Those arguments were not a JSON object."
    if name == "get_findings":
        level = str(args.get("risk_level") or "") or None
        return level or "all", _get_findings(context, level, seen)
    query = str(args.get("query") or "").strip()
    if name == "search_contract":
        return query, _search_contract(context, query, seen)
    if name == "search_playbook" and query:
        return query, _search_playbook(context, query, seen)
    return query, f"There is no tool {name!r}, or the query was empty."
