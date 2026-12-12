"""Search the playbook's rules, as contract Q&A does (used by the MCP server's search_playbook)."""

from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.api.reviews import RuleOut, playbook_rules, rule_out
from app.guardrails.rate_limits import rate_limited
from app.llm.client import LLMClient
from app.rag.retriever import Retriever
from app.rag.search import SearchClient, SearchError
from app.settings import Settings

router = APIRouter(prefix="/playbook", tags=["playbook"])


def build_retriever(settings: Settings) -> Retriever:
    http = httpx.Client(timeout=settings.llm_timeout_seconds)
    llm = LLMClient(settings, http_client=http)
    search = SearchClient(settings, http_client=http)
    return Retriever(llm, search, settings.retrieval_mode, settings.retrieval_top_k)


@router.get(
    "/search",
    operation_id="searchPlaybook",
    dependencies=[Depends(rate_limited("search"))],
    responses={
        429: {"description": "Too many searches this minute"},
        503: {"description": "The playbook index is unavailable"},
    },
)
def search_playbook(
    request: Request,
    query: Annotated[str, Query(min_length=2, max_length=1_000)],
    clause_type: Annotated[str | None, Query(pattern=r"^[a-z_]{1,60}$")] = None,
) -> list[RuleOut]:
    """The rules closest to a question or a piece of clause text, best first."""
    settings: Settings = request.app.state.settings
    try:
        found = build_retriever(settings).retrieve(query, clause_type)
    except (SearchError, httpx.HTTPError) as err:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The playbook index is unavailable") from err
    rules = playbook_rules(settings.playbook_rules_path)
    return [out for hit in found if (out := rule_out(hit.rule_id, rules))]
