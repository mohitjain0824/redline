"""make mcp-smoke: call all three MCP tools from a real streamable HTTP client.

Signs in as the demo Analyst, uploads a dev contract, then reviews it, reads the findings and searches
the playbook through the MCP server. Needs the stack up (make up). About USD 0.01 in model calls.
"""

import asyncio
import os
import sys
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "data" / "contracts" / "dev" / "contract-01.pdf"
API_URL = os.environ.get("REDLINE_API_URL", "http://localhost:8000")
MCP_URL = os.environ.get("REDLINE_MCP_URL", "http://localhost:8001/mcp")
TIMEOUT_SECONDS = 15 * 60


class SmokeError(RuntimeError):
    pass


def check(response: httpx.Response) -> Any:
    if response.is_error:
        raise SmokeError(f"{response.request.url.path}: {response.status_code} {response.text[:300]}")
    return response.json()


def prepare() -> tuple[str, str]:
    """An Analyst's token and a processed contract to review."""
    password = os.environ.get("DEMO_ANALYST_PASSWORD") or "analyst-local-only"
    with httpx.Client(base_url=API_URL, timeout=60) as api:
        token = check(api.post("/auth/login", json={"username": "arun", "password": password}))[
            "access_token"
        ]
        api.headers["Authorization"] = f"Bearer {token}"
        with CONTRACT.open("rb") as handle:
            contract = check(
                api.post("/contracts", files={"file": (CONTRACT.name, handle, "application/pdf")})
            )
        deadline = time.monotonic() + TIMEOUT_SECONDS
        while contract["status"] not in ("ready", "failed"):
            if time.monotonic() > deadline:
                raise SmokeError("the contract was not processed in time: is the worker running?")
            time.sleep(1)
            contract = check(api.get(f"/contracts/{contract['id']}"))
    if contract["status"] == "failed":
        raise SmokeError(f"the contract could not be processed: {contract['error']}")
    return token, contract["id"]


async def call(session: ClientSession, tool: str, arguments: dict[str, Any]) -> Any:
    result = await session.call_tool(tool, arguments, read_timeout_seconds=timedelta(seconds=TIMEOUT_SECONDS))
    if result.isError:
        raise SmokeError(f"{tool}: {result.content[0].text[:300]}")
    return result.structuredContent


async def smoke(token: str, contract_id: str) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    async with (
        streamablehttp_client(MCP_URL, headers=headers, sse_read_timeout=TIMEOUT_SECONDS) as (read, write, _),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        review = await call(session, "review_contract", {"contract_id": contract_id})
        if review["status"] not in ("awaiting_approval", "done"):
            raise SmokeError(f"review_contract: the review ended {review['status']}: {review['error']}")
        print(f"OK review_contract: {review['status']}, {review['clauses']} clauses, {review['by_risk']}")

        findings = (await call(session, "get_findings", {"review_id": review["review_id"]}))["findings"]
        if not findings:
            raise SmokeError("get_findings: no findings")
        cited = sum(bool(f["rule_id"]) for f in findings)
        print(f"OK get_findings: {len(findings)} findings, {cited} cite a rule")

        rules = (await call(session, "search_playbook", {"query": "vendor liability cap"}))["result"]
        if not rules:
            raise SmokeError("search_playbook: no rules")
        print(f"OK search_playbook: {', '.join(r['rule_id'] for r in rules)}")


def main() -> int:
    try:
        token, contract_id = prepare()
        asyncio.run(smoke(token, contract_id))
    except (SmokeError, httpx.HTTPError) as err:
        print(f"FAIL {err}")
        return 1
    except ExceptionGroup as group:  # the MCP client's task group wraps errors
        print(f"FAIL {'; '.join(str(e) for e in group.exceptions)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
