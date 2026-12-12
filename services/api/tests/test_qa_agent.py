"""The Q&A agent: its tools, the tool loop, and citations limited to what the tools returned."""

import json

import httpx
from test_llm_client import Recorder, chat_reply, make_client, tool_reply

from app.agents.qa import ContextClause, ContextFinding, QAAgent, QAContext
from app.agents.qa.tools import Seen, rank_clauses, run_tool
from app.rag.retriever import RetrievedRule
from app.rag.search import SearchError
from app.settings import Settings

NOTICE = "Meridian may terminate this Agreement on 90 days' written notice."
CLAUSES = [
    ContextClause(1, "1. Definitions", "In this Agreement, Services means the services described."),
    ContextClause(2, "9. Termination", NOTICE),
    ContextClause(3, "4. Fees", "Invoices are payable within 45 days of receipt."),
]
RULE = RetrievedRule(
    "TRM-01", "termination", "high", "Exit", "90 days.", "120 days.", "No exit.", "text", 1.0
)


def context(**overrides) -> QAContext:  # type: ignore[no-untyped-def]
    values = {
        "filename": "acme.pdf",
        "clauses": CLAUSES,
        "findings": [ContextFinding(3, "medium", "PAY-01", "45 days is short.", "Redline accepted.")],
        "search_rules": lambda _q: [RULE],
    }
    return QAContext(**(values | overrides))


def answer(*citations: tuple[str, str, str], answerable: bool = True) -> httpx.Response:
    return chat_reply(
        json.dumps(
            {
                "answer": " Ninety days. ",
                "answerable": answerable,
                "citations": [{"kind": k, "ref": r, "quote": q} for k, r, q in citations],
            }
        )
    )


def test_clause_search_matches_word_forms_and_skips_unrelated_clauses() -> None:
    found = rank_clauses(CLAUSES, "what is the termination notice period?")

    assert [c.ordinal for c in found] == [2]
    assert rank_clauses(CLAUSES, "zebra") == []


def test_tools_return_evidence_and_remember_what_may_be_cited() -> None:
    seen = Seen()

    _, findings = run_tool(context(), "get_findings", "{}", seen)
    _, rules = run_tool(context(), "search_playbook", '{"query": "exit"}', seen)

    assert "medium risk, rule PAY-01" in findings and "Decision: Redline accepted." in findings
    assert "Rule TRM-01 (high)" in rules
    assert (set(seen.clauses), set(seen.rules)) == ({"3"}, {"PAY-01", "TRM-01"})


def test_a_broken_call_or_search_is_reported_to_the_model_not_raised() -> None:
    def down(_q: str) -> list[RetrievedRule]:
        raise SearchError("down")

    assert "not a JSON object" in run_tool(context(), "search_contract", "[1]", Seen())[1]
    assert "no tool" in run_tool(context(), "delete_contract", '{"query": "x"}', Seen())[1]
    unavailable = run_tool(context(search_rules=down), "search_playbook", '{"query": "x"}', Seen())
    assert "not available" in unavailable[1]


def test_the_agent_searches_then_answers_with_checked_citations(settings: Settings) -> None:
    rec = Recorder(
        tool_reply(("search_contract", '{"query": "termination notice"}')),
        chat_reply("DONE"),
        answer(("clause", "2", "on 90 days'  written notice"), ("clause", "2", "again")),
    )
    used: list[str] = []

    result = QAAgent(make_client(settings, rec)).ask(
        context(), "What is the notice period?", [("Hi", "Hello")], lambda t: used.append(t.name)
    )

    assert (result.answer, result.answerable, used) == ("Ninety days.", True, ["search_contract"])
    [citation] = result.citations
    assert (citation.ref, citation.quote) == ("2", "on 90 days'  written notice")
    assert result.prompt_version == "qa_v1" and "90 days" in result.evidence[0]
    assert rec.body(1)["messages"][-1]["role"] == "tool"
    final = rec.body(2)
    assert NOTICE in final["messages"][-1]["content"] and final["messages"][1]["content"] == "Hi"
    assert '"enum"' not in final["messages"][0]["content"]
    assert final["response_format"]["json_schema"]["schema"]["$defs"]["QACitation"]["properties"]["ref"]


def test_a_model_that_skips_the_tools_still_gets_evidence(settings: Settings) -> None:
    rec = Recorder(chat_reply("It is 30 days."), answer(("clause", "2", "not in the clause")))

    result = QAAgent(make_client(settings, rec)).ask(context(), "termination notice period")

    assert [t.name for t in result.tools] == ["search_contract"]
    assert [(c.ref, c.quote) for c in result.citations] == [("2", "")]


def test_an_answer_without_a_citation_is_asked_for_one(settings: Settings) -> None:
    rec = Recorder(chat_reply("DONE"), answer(), answer(("clause", "2", "")))

    result = QAAgent(make_client(settings, rec)).ask(context(), "termination notice period")

    assert len(result.citations) == 1 and len(rec.requests) == 3


def test_an_unanswerable_question_carries_no_citation(settings: Settings) -> None:
    rec = Recorder(chat_reply("DONE"), answer(("clause", "2", ""), answerable=False))

    result = QAAgent(make_client(settings, rec)).ask(context(), "termination notice period")

    assert (result.answerable, result.citations) == (False, [])
