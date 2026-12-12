"""Contract Q&A: the cheap model picks tools, then writes an answer that cites what they returned."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.agents.qa.schemas import Citation, QAAnswer, answer_schema
from app.agents.qa.tools import TOOLS, QAContext, Seen, run_tool
from app.llm.client import LLMClient
from app.prompts import qa_v1

MAX_TOOL_ROUNDS = 4
MAX_CALLS_PER_ROUND = 3


@dataclass(frozen=True)
class ToolUse:
    name: str
    query: str


@dataclass(frozen=True)
class QAResult:
    answer: str
    answerable: bool
    citations: list[Citation]
    tools: list[ToolUse]
    evidence: list[str]
    model: str
    prompt_version: str


class QAAgent:
    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm
        self.role = llm.settings.qa_role

    def ask(
        self,
        context: QAContext,
        question: str,
        history: list[tuple[str, str]] | None = None,
        on_tool: Callable[[ToolUse], None] | None = None,
    ) -> QAResult:
        history = history or []
        seen = Seen()
        tools: list[ToolUse] = []
        evidence: list[str] = []

        def use(name: str, arguments: str) -> str:
            query, result = run_tool(context, name, arguments, seen)
            tools.append(ToolUse(name, query))
            if on_tool:
                on_tool(tools[-1])
            if result not in evidence:
                evidence.append(result)
            return result

        self._gather(context, question, history, use)
        if not tools:  # it answered from nothing: search, so there is something to cite
            use("search_contract", json.dumps({"query": question}))

        answer, model = self._answer(context.filename, history, question, evidence, seen)
        return QAResult(
            answer=answer.answer.strip(),
            answerable=answer.answerable,
            citations=_checked(answer.citations, seen) if answer.answerable else [],
            tools=tools,
            evidence=evidence,
            model=model,
            prompt_version=qa_v1.PROMPT_VERSION,
        )

    def _gather(
        self,
        context: QAContext,
        question: str,
        history: list[tuple[str, str]],
        use: Callable[[str, str], str],
    ) -> None:
        messages: list[dict[str, Any]] = qa_v1.search_messages(context.filename, history, question)
        for _ in range(MAX_TOOL_ROUNDS):
            turn, _stats = self.llm.chat_tools(
                self.role, messages, TOOLS, prompt_version=qa_v1.PROMPT_VERSION
            )
            calls = turn.tool_calls[:MAX_CALLS_PER_ROUND]
            if not calls:
                return
            messages.append(
                {
                    "role": "assistant",
                    "content": turn.content,
                    "tool_calls": [
                        {
                            "id": c.id,
                            "type": "function",
                            "function": {"name": c.name, "arguments": c.arguments},
                        }
                        for c in calls
                    ],
                }
            )
            for call in calls:
                result = use(call.name, call.arguments)
                messages.append({"role": "tool", "tool_call_id": call.id, "content": result})

    def _answer(
        self,
        filename: str,
        history: list[tuple[str, str]],
        question: str,
        evidence: list[str],
        seen: Seen,
    ) -> tuple[QAAnswer, str]:
        messages = qa_v1.answer_messages(filename, history, question, evidence)
        schema = answer_schema(sorted({*seen.clauses, *seen.rules}))
        answer, stats = self.llm.chat_structured(
            self.role, messages, schema, prompt_version=qa_v1.PROMPT_VERSION
        )
        if answer.answerable and not _checked(answer.citations, seen) and (seen.clauses or seen.rules):
            retry = [
                *messages,
                {"role": "assistant", "content": answer.model_dump_json()},
                {"role": "user", "content": "Cite the clause or rule the answer rests on."},
            ]
            answer, stats = self.llm.chat_structured(
                self.role, retry, schema, prompt_version=qa_v1.PROMPT_VERSION
            )
        return answer, stats.model


def _normalised(text: str) -> str:
    return " ".join(text.split()).casefold()


def _checked(citations: list[Citation], seen: Seen) -> list[Citation]:
    """Drop citations of anything the tools did not return, repeats, and quotes that are not in it."""
    kept: dict[tuple[str, str], Citation] = {}
    for citation in citations:
        source = (seen.clauses if citation.kind == "clause" else seen.rules).get(citation.ref)
        if source is None or (citation.kind, citation.ref) in kept:
            continue
        quote = citation.quote.strip()
        kept[citation.kind, citation.ref] = Citation(
            kind=citation.kind,
            ref=citation.ref,
            quote=quote if _normalised(quote) in _normalised(source) else "",
        )
    return list(kept.values())
