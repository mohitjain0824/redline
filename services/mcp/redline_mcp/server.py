"""The MCP server: review_contract, get_findings and search_playbook over streamable HTTP.

Run with `python -m redline_mcp.server`. Every request must carry the caller's Redline access token
as `Authorization: Bearer ...` (POST /auth/login).
"""

import asyncio
import logging
import os
import time
import uuid
from collections import Counter
from collections.abc import Callable
from typing import Any

import httpx
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel

from redline_mcp.api import ApiError, RedlineApi
from redline_mcp.tracing import configure_tracing

# A review stops moving here: finished, or waiting for a Manager.
SETTLED = ("awaiting_approval", "done", "failed", "cancelled")
NEEDS_MANAGER = ("high", "critical", "unassessed")


class ReviewSummary(BaseModel):
    review_id: str
    status: str
    clauses: int
    by_risk: dict[str, int]
    waiting_for_manager: int
    injection_flags: int
    hidden_text_flags: int
    memo_headline: str | None
    error: str | None


class Finding(BaseModel):
    clause: int
    clause_type: str | None
    risk_level: str
    rule_id: str | None
    rule_title: str | None
    rationale: str
    proposed_redline: str | None
    redline_passes_recheck: bool | None
    decision: str | None


class Findings(BaseModel):
    review_id: str
    status: str
    security_warning: str | None
    findings: list[Finding]


class PlaybookRule(BaseModel):
    rule_id: str
    title: str
    risk_level: str
    standard_position: str
    acceptable_fallback: str
    unacceptable_position: str


def bearer_token(ctx: Context) -> str:
    request = ctx.request_context.request
    header = request.headers.get("authorization", "") if request is not None else ""
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise ApiError("send your Redline access token as 'Authorization: Bearer <token>'")
    return token.strip()


def _id(value: str) -> str:
    """Reject anything but a UUID before it becomes part of a URL path."""
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise ApiError("that is not a valid ID") from None


def summarise(review: dict[str, Any]) -> ReviewSummary:
    security, memo = review.get("security") or {}, review.get("memo") or {}
    return ReviewSummary(
        review_id=review["id"],
        status=review["status"],
        clauses=review["clause_count"],
        by_risk=dict(Counter(f["risk_level"] for f in review["findings"])),
        waiting_for_manager=len(review["pending_approvals"]),
        injection_flags=security.get("injection_count", 0),
        hidden_text_flags=security.get("hidden_text_count", 0),
        memo_headline=memo.get("headline"),
        error=review.get("error"),
    )


def findings_of(review: dict[str, Any]) -> Findings:
    security = review.get("security") or {}
    flags = security.get("flags") or []
    warning = (
        f"This contract carries {len(flags)} flagged passage(s): hidden text or instructions aimed "
        "at the reviewing model. They were not followed."
        if flags
        else None
    )
    findings = []
    for f in review["findings"]:
        redline, approval = f.get("redline") or {}, f.get("approval") or {}
        findings.append(
            Finding(
                clause=f["clause_ordinal"],
                clause_type=f["clause_type"],
                risk_level=f["risk_level"],
                rule_id=f["rule_id"],
                rule_title=(f.get("rule") or {}).get("title"),
                rationale=f["rationale"],
                proposed_redline=redline.get("proposed_text"),
                redline_passes_recheck=redline.get("verified"),
                decision=approval.get("decision"),
            )
        )
    return Findings(
        review_id=review["id"], status=review["status"], security_warning=warning, findings=findings
    )


def hosts_from(value: str) -> tuple[str, ...]:
    """Comma-separated host names, without blanks."""
    return tuple(h.strip() for h in value.split(",") if h.strip())


def build_server(
    http: httpx.AsyncClient,
    *,
    token_of: Callable[[Context], str] = bearer_token,
    poll_seconds: float = 2.0,
    wait_seconds: float = 600.0,
    host: str = "127.0.0.1",
    port: int = 8001,
    public_hosts: tuple[str, ...] = (),
) -> FastMCP:
    # DNS-rebinding protection: only these Host headers are served, whatever address is bound.
    # public_hosts: the names a deployment is reached by (MCP_ALLOWED_HOSTS).
    allowed = ["127.0.0.1:*", "localhost:*", "[::1]:*", "mcp:*", *public_hosts]
    server = FastMCP(
        "redline",
        instructions="Review vendor contracts for Meridian Bank against its playbook. Findings are "
        "model output for a person to check; high-risk items need a Manager's approval in Redline.",
        host=host,
        port=port,
        stateless_http=True,
        transport_security=TransportSecuritySettings(allowed_hosts=allowed),
    )

    def api(ctx: Context) -> RedlineApi:
        return RedlineApi(http, token_of(ctx))

    @server.tool()
    async def review_contract(contract_id: str, ctx: Context) -> ReviewSummary:
        """Review an uploaded contract and wait until it is done or waiting for a Manager.

        A contract whose review is not finished is not reviewed twice: that review is returned.
        Costs model calls.
        """
        client, contract_id = api(ctx), _id(contract_id)
        try:
            review_id = (await client.start_review(contract_id))["id"]
        except ApiError as err:
            running = (await client.contract(contract_id)).get("latest_review_id")
            if "409" not in str(err) or not running:
                raise
            review_id = running
        deadline = time.monotonic() + wait_seconds
        while True:
            review = await client.review(review_id)
            if review["status"] in SETTLED or time.monotonic() >= deadline:
                return summarise(review)
            await ctx.report_progress(len(review["findings"]), review["clause_count"] or None)
            await asyncio.sleep(poll_seconds)

    @server.tool()
    async def get_findings(review_id: str, ctx: Context) -> Findings:
        """The findings of a review: risk, cited rule, proposed redline and any decision."""
        return findings_of(await api(ctx).review(_id(review_id)))

    @server.tool()
    async def search_playbook(query: str, ctx: Context, clause_type: str | None = None) -> list[PlaybookRule]:
        """Meridian's playbook rules closest to a question or a piece of clause text."""
        rules = await api(ctx).search_playbook(query, clause_type)
        return [PlaybookRule.model_validate({k: r[k] for k in PlaybookRule.model_fields}) for r in rules]

    return server


def quiet_request_logs() -> None:
    """No line per HTTP request: URLs carry what the user searched for, access lines their address."""
    logging.getLogger("httpx").setLevel(logging.WARNING)
    # A filter on the logger, not a handler: uvicorn replaces the handlers when it starts.
    logging.getLogger("uvicorn.access").addFilter(lambda record: False)


def main() -> None:
    quiet_request_logs()
    configure_tracing("redline-mcp")
    http = httpx.AsyncClient(base_url=os.environ.get("REDLINE_API_URL", "http://localhost:8000"), timeout=60)
    server = build_server(
        http,
        host=os.environ.get("MCP_HOST", "127.0.0.1"),
        port=int(os.environ.get("MCP_PORT", "8001")),
        public_hosts=hosts_from(os.environ.get("MCP_ALLOWED_HOSTS", "")),
    )
    server.run(transport="streamable-http")


if __name__ == "__main__":
    main()
