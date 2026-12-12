"""Calls to the Redline API with the MCP caller's own bearer token.

The server holds no credentials: what a caller may do, the rate limits and the audit entries are
the API's, exactly as in the web app.
"""

from typing import Any

import httpx


class ApiError(RuntimeError):
    """A refusal or failure from the API, worded for the MCP client."""


class RedlineApi:
    def __init__(self, http: httpx.AsyncClient, token: str) -> None:
        self.http = http
        self._headers = {"Authorization": f"Bearer {token}"}

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = await self.http.request(method, path, headers=self._headers, **kwargs)
        except httpx.TransportError as err:
            raise ApiError(f"the Redline API is unreachable ({type(err).__name__})") from err
        if response.is_error:
            try:
                detail = response.json().get("detail")
            except ValueError:
                detail = None
            raise ApiError(f"the Redline API answered {response.status_code}: {detail or 'error'}")
        return response.json()

    async def contract(self, contract_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/contracts/{contract_id}")

    async def start_review(self, contract_id: str) -> dict[str, Any]:
        return await self._request("POST", "/reviews", json={"contract_id": contract_id})

    async def review(self, review_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/reviews/{review_id}")

    async def search_playbook(self, query: str, clause_type: str | None) -> list[dict[str, Any]]:
        params = {"query": query} | ({"clause_type": clause_type} if clause_type else {})
        return await self._request("GET", "/playbook/search", params=params)
