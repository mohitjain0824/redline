"""Contract Q&A, streamed: what the agent is searching, then its answer with citations.

A POST with a Server-Sent Events response, so the browser reads it with fetch (not EventSource). Each
`data:` line is one ChatEvent. The agent is synchronous and runs in its own thread.
"""

import logging
import queue
import threading
import uuid
from collections.abc import Iterator
from functools import lru_cache
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session, sessionmaker

from app import audit
from app.agents.qa import Citation, ContextClause, ContextFinding, QAAgent, QAContext, QAResult, ToolUse
from app.agents.summary.resolution import resolution
from app.api.contracts import SessionDep
from app.api.reviews import RuleOut, playbook_rules, rule_out
from app.auth.deps import CurrentUser
from app.auth.tokens import User
from app.db.models import Review
from app.llm.client import LLMClient, UsageLedger
from app.policy import needs_approval
from app.rag.retriever import Retriever
from app.rag.search import SearchClient
from app.settings import Settings

router = APIRouter(prefix="/reviews", tags=["reviews"])
log = logging.getLogger("app.api.chat")


class ChatTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(max_length=1_000)
    answer: str = Field(max_length=4_000)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=1_000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=6)


class ChatTool(BaseModel):
    name: str
    query: str


class ChatCitation(Citation):
    # The playbook rule's text, for a rule citation.
    rule: RuleOut | None = None


class ChatAnswer(BaseModel):
    answer: str
    answerable: bool
    citations: list[ChatCitation]
    model: str
    prompt_version: str


class ChatDone(BaseModel):
    calls: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float | None


class ChatEvent(BaseModel):
    """One event of the stream; the field named by `type` is set."""

    type: Literal["tool", "answer", "done", "error"]
    tool: ChatTool | None = None
    answer: ChatAnswer | None = None
    done: ChatDone | None = None
    error: str | None = None


@lru_cache(maxsize=1)
def _http(timeout: float) -> httpx.Client:
    return httpx.Client(timeout=timeout)


def build_agent(settings: Settings, ledger: UsageLedger) -> tuple[QAAgent, Retriever]:
    llm = LLMClient(settings, http_client=_http(settings.llm_timeout_seconds), ledger=ledger)
    search = SearchClient(settings, http_client=_http(settings.llm_timeout_seconds))
    return QAAgent(llm), Retriever(llm, search, settings.retrieval_mode, settings.retrieval_top_k)


def _context(review: Review, retriever: Retriever) -> QAContext:
    contract = review.contract
    return QAContext(
        filename=contract.filename,
        clauses=[ContextClause(c.ordinal, c.heading, c.text) for c in contract.clauses],
        findings=[
            ContextFinding(
                f.clause_ordinal,
                f.risk_level,
                f.rule_id,
                f.rationale,
                resolution(f) if needs_approval(f.risk_level) or f.risk_level == "medium" else None,
            )
            for f in review.findings
        ],
        search_rules=lambda query: retriever.retrieve(query, None),
    )


def _sse(event: ChatEvent) -> str:
    return f"data: {event.model_dump_json(exclude_none=True)}\n\n"


def _answer_event(result: QAResult, rules_path: str | None) -> ChatEvent:
    rules = playbook_rules(rules_path)
    citations = [
        ChatCitation(**c.model_dump(), rule=rule_out(c.ref, rules) if c.kind == "rule" else None)
        for c in result.citations
    ]
    return ChatEvent(
        type="answer",
        answer=ChatAnswer(
            answer=result.answer,
            answerable=result.answerable,
            citations=citations,
            model=result.model,
            prompt_version=result.prompt_version,
        ),
    )


def _record(
    sessions: sessionmaker[Session],
    review_id: uuid.UUID,
    user: User,
    question: str,
    result: QAResult | None,
) -> None:
    with sessions() as session:
        audit.record(
            session,
            "chat.asked",
            actor=user.name,
            role=user.role,
            target_type="review",
            target_id=review_id,
            review_id=review_id,
            model=result.model if result else None,
            prompt_version=result.prompt_version if result else None,
            details={
                "question": question,
                "answered": bool(result and result.answerable),
                "citations": [f"{c.kind} {c.ref}" for c in result.citations] if result else [],
            },
        )
        session.commit()


@router.post(
    "/{review_id}/chat",
    operation_id="askReview",
    response_class=StreamingResponse,
    responses={
        200: {"model": ChatEvent, "description": "Server-Sent Events of ChatEvent"},
        404: {"description": "Not found"},
        409: {"description": "The contract has no clauses yet"},
        429: {"description": "Too many questions this minute"},
    },
)
def ask_review(
    review_id: uuid.UUID,
    body: ChatRequest,
    request: Request,
    session: SessionDep,
    user: CurrentUser,
) -> StreamingResponse:
    settings: Settings = request.app.state.settings
    review = session.get(Review, review_id)
    if review is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review not found")
    if not review.contract.clauses:
        raise HTTPException(status.HTTP_409_CONFLICT, "The contract has not been read yet")
    wait = request.app.state.auth.chat.take(user.sub)  # per user, counted once the question is valid
    if wait:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many questions this minute",
            headers={"Retry-After": str(wait)},
        )
    ledger = UsageLedger()
    agent, retriever = build_agent(settings, ledger)
    context = _context(review, retriever)  # read everything now: the thread has no session
    session.close()
    sessions = request.app.state.session_factory
    history = [(t.question, t.answer) for t in body.history]
    events: queue.Queue[ChatEvent | None] = queue.Queue()

    def on_tool(use: ToolUse) -> None:
        events.put(ChatEvent(type="tool", tool=ChatTool(name=use.name, query=use.query)))

    def work() -> None:
        result = None
        try:
            result = agent.ask(context, body.question, history, on_tool)
            events.put(_answer_event(result, settings.playbook_rules_path))
            usage = ledger.summary()
            events.put(ChatEvent(type="done", done=ChatDone(**{k: usage[k] for k in ChatDone.model_fields})))
        except Exception:
            log.exception("chat failed for review %s", review_id)
            events.put(ChatEvent(type="error", error="The question could not be answered. Try again."))
        finally:
            try:
                _record(sessions, review_id, user, body.question, result)
            finally:
                events.put(None)

    def stream() -> Iterator[str]:
        threading.Thread(target=work, daemon=True, name="chat").start()
        while (event := events.get()) is not None:
            yield _sse(event)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
