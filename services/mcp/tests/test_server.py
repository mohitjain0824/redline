"""The three tools against a fake Redline API, through an in-memory MCP client."""

import asyncio
import json
import logging
from typing import Any

import httpx
from mcp.shared.memory import create_connected_server_and_client_session

from redline_mcp.server import build_server, hosts_from, quiet_request_logs

CONTRACT = "11111111-1111-1111-1111-111111111111"
REVIEW = "22222222-2222-2222-2222-222222222222"
RULE = {
    "rule_id": "LOL-01",
    "title": "Liability cap",
    "risk_level": "high",
    "standard_position": "At least 12 months of fees.",
    "acceptable_fallback": "At least 6 months.",
    "unacceptable_position": "Under 6 months.",
    "approved_fallback_text": "not exposed by the tool",
}
DETAIL = {
    "id": REVIEW,
    "status": "awaiting_approval",
    "clause_count": 2,
    "pending_approvals": ["f1"],
    "error": None,
    "memo": None,
    "security": {"injection_count": 1, "hidden_text_count": 0, "flags": [{}]},
    "findings": [
        {
            "clause_ordinal": 1,
            "clause_type": "limitation_of_liability",
            "risk_level": "high",
            "rule_id": "LOL-01",
            "rule": {"title": "Liability cap"},
            "rationale": "One month.",
            "redline": {"proposed_text": "Twelve months.", "verified": True},
            "approval": None,
        }
    ],
}


class FakeApi:
    def __init__(self, conflict: bool = False) -> None:
        self.conflict = conflict
        self.requests: list[httpx.Request] = []
        self.polls = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if request.headers.get("authorization") != "Bearer token-1":
            return httpx.Response(401, json={"detail": "Sign in first"})
        if path == "/reviews":
            if self.conflict:
                return httpx.Response(409, json={"detail": "not finished"})
            return httpx.Response(202, json={"id": REVIEW})
        if path == f"/contracts/{CONTRACT}":
            return httpx.Response(200, json={"latest_review_id": REVIEW})
        if path == f"/reviews/{REVIEW}":
            self.polls += 1
            running = DETAIL | {"status": "running"}
            return httpx.Response(200, json=running if self.polls == 1 else DETAIL)
        if path == "/playbook/search":
            return httpx.Response(200, json=[RULE])
        return httpx.Response(404, json={"detail": "Not found"})


def call(api: FakeApi, tool: str, arguments: dict[str, Any], token: str = "token-1") -> Any:
    async def run() -> Any:
        http = httpx.AsyncClient(base_url="http://api", transport=httpx.MockTransport(api))
        server = build_server(http, token_of=lambda _ctx: token, poll_seconds=0)
        async with create_connected_server_and_client_session(server) as client:
            names = [t.name for t in (await client.list_tools()).tools]
            assert names == ["review_contract", "get_findings", "search_playbook"]
            return await client.call_tool(tool, arguments)

    return asyncio.run(run())


def test_review_contract_waits_until_the_review_settles() -> None:
    api = FakeApi()

    result = call(api, "review_contract", {"contract_id": CONTRACT})

    summary = result.structuredContent
    assert (summary["status"], summary["waiting_for_manager"]) == ("awaiting_approval", 1)
    assert summary["by_risk"] == {"high": 1} and summary["injection_flags"] == 1
    assert api.polls == 2
    assert json.loads(api.requests[0].content) == {"contract_id": CONTRACT}


def test_an_unfinished_review_is_returned_not_started_again() -> None:
    result = call(FakeApi(conflict=True), "review_contract", {"contract_id": CONTRACT})

    assert result.structuredContent["review_id"] == REVIEW


def test_get_findings_and_search_playbook() -> None:
    findings = call(FakeApi(), "get_findings", {"review_id": REVIEW}).structuredContent
    rules = call(FakeApi(), "search_playbook", {"query": "liability cap"}).structuredContent["result"]

    assert findings["security_warning"] and findings["findings"][0]["proposed_redline"] == "Twelve months."
    assert rules[0]["rule_id"] == "LOL-01" and "approved_fallback_text" not in rules[0]


def test_the_api_decides_who_may_call() -> None:
    result = call(FakeApi(), "get_findings", {"review_id": REVIEW}, token="someone-else")

    assert result.isError and "401" in result.content[0].text


def test_an_id_cannot_reach_another_path() -> None:
    api = FakeApi()

    result = call(api, "get_findings", {"review_id": "../approvals"})

    assert result.isError and api.requests == []


def test_request_lines_are_not_logged(caplog) -> None:
    quiet_request_logs()
    with caplog.at_level(logging.INFO):
        logging.getLogger("uvicorn.access").info('10.0.0.1 - "POST /mcp"')
        logging.getLogger("httpx").info("HTTP Request: GET http://api/playbook/search?query=x")

    assert caplog.records == []


def test_a_deployed_host_name_is_served_only_when_listed() -> None:
    assert hosts_from(" a.example.io, ,b.example.io") == ("a.example.io", "b.example.io")
    server = build_server(httpx.AsyncClient(), public_hosts=("mcp.example.io",))

    assert "mcp.example.io" in server.settings.transport_security.allowed_hosts
    assert "mcp.example.io" not in build_server(httpx.AsyncClient()).settings.transport_security.allowed_hosts
