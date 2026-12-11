"""Azure AI Search over REST (httpx): the playbook index defined in code, uploads and the 3 query modes.

Free tier: 50 MB, 3 indexes, no semantic ranker, so ranking is BM25 + HNSW vectors fused by RRF.
"""

import logging
import random
import time
from typing import Any, Literal

import httpx

from app.settings import Settings

log = logging.getLogger("app.rag")

RetrievalMode = Literal["vector", "hybrid", "hybrid_filter"]
MODES: tuple[RetrievalMode, ...] = ("vector", "hybrid", "hybrid_filter")
RETRYABLE = {408, 429, 500, 502, 503, 504}
VECTOR_FIELD = "embedding"
SELECT = (
    "rule_id,clause_type,risk_level,title,standard_position,acceptable_fallback,"
    "unacceptable_position,approved_fallback_text,source"
)


class SearchError(RuntimeError):
    """AI Search refused a request."""


class SearchNotConfiguredError(SearchError):
    """SEARCH_ENDPOINT or SEARCH_API_KEY is missing."""


def index_definition(name: str, dimensions: int) -> dict[str, Any]:
    def text(field: str, **kw: Any) -> dict[str, Any]:
        return {"name": field, "type": "Edm.String", "searchable": False, "filterable": False, **kw}

    return {
        "name": name,
        "fields": [
            text("id", key=True, filterable=True),
            text("rule_id", filterable=True),
            text("clause_type", filterable=True, facetable=True),
            text("risk_level", filterable=True, facetable=True),
            text("title", searchable=True, analyzer="en.lucene"),
            text("content", searchable=True, analyzer="en.lucene"),
            text("standard_position"),
            text("acceptable_fallback"),
            text("unacceptable_position"),
            text("approved_fallback_text"),
            text("source", filterable=True),
            {
                "name": VECTOR_FIELD,
                "type": "Collection(Edm.Single)",
                "searchable": True,
                "retrievable": False,
                "dimensions": dimensions,
                "vectorSearchProfile": "rules-hnsw",
            },
        ],
        "vectorSearch": {
            "algorithms": [{"name": "hnsw", "kind": "hnsw", "hnswParameters": {"metric": "cosine"}}],
            "profiles": [{"name": "rules-hnsw", "algorithm": "hnsw"}],
        },
    }


def query_body(
    mode: RetrievalMode, text: str, vector: list[float], k: int, clause_type: str | None
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "top": k,
        "select": SELECT,
        "vectorQueries": [{"kind": "vector", "vector": vector, "fields": VECTOR_FIELD, "k": k}],
    }
    if mode in ("hybrid", "hybrid_filter"):
        body["search"] = text
        body["searchMode"] = "any"
    if mode == "hybrid_filter" and clause_type:
        escaped = clause_type.replace("'", "''")
        body["filter"] = f"clause_type eq '{escaped}'"
        body["vectorFilterMode"] = "preFilter"
    return body


class SearchClient:
    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.Client | None = None,
        sleep: Any = time.sleep,
        max_retries: int = 4,
    ) -> None:
        self.settings = settings
        self.index = settings.search_index
        self._http = http_client or httpx.Client(timeout=30.0)
        self._sleep = sleep
        self._max_retries = max_retries

    def recreate_index(self, dimensions: int) -> None:
        resp = self._request("DELETE", f"/indexes/{self.index}")
        if resp.status_code not in (204, 404):
            raise SearchError(f"delete index returned {resp.status_code}: {resp.text[:300]}")
        resp = self._request("PUT", f"/indexes/{self.index}", json=index_definition(self.index, dimensions))
        if resp.status_code not in (200, 201):
            raise SearchError(f"create index returned {resp.status_code}: {resp.text[:300]}")

    def upload(self, documents: list[dict[str, Any]]) -> int:
        actions = [{"@search.action": "upload", **d} for d in documents]
        resp = self._request("POST", f"/indexes/{self.index}/docs/index", json={"value": actions})
        if resp.status_code not in (200, 207):
            raise SearchError(f"upload returned {resp.status_code}: {resp.text[:300]}")
        failed = [r["key"] for r in resp.json()["value"] if not r.get("status")]
        if failed:
            raise SearchError(f"upload failed for {failed}")
        return len(actions)

    def count(self) -> int:
        resp = self._request("GET", f"/indexes/{self.index}/docs/$count")
        if resp.status_code != 200:
            raise SearchError(f"count returned {resp.status_code}: {resp.text[:300]}")
        return int(resp.text.strip().lstrip("﻿"))

    def search(
        self,
        mode: RetrievalMode,
        text: str,
        vector: list[float],
        k: int,
        clause_type: str | None = None,
    ) -> list[dict[str, Any]]:
        body = query_body(mode, text, vector, k, clause_type)
        resp = self._request("POST", f"/indexes/{self.index}/docs/search", json=body)
        if resp.status_code != 200:
            raise SearchError(f"search returned {resp.status_code}: {resp.text[:300]}")
        return resp.json()["value"][:k]

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        endpoint = self.settings.search_endpoint.rstrip("/")
        key = self.settings.search_api_key.get_secret_value()
        if not endpoint or not key:
            raise SearchNotConfiguredError("Set SEARCH_ENDPOINT and SEARCH_API_KEY in .env")
        url = f"{endpoint}{path}"
        params = {"api-version": self.settings.search_api_version}
        headers = {"api-key": key}
        for attempt in range(self._max_retries + 1):
            try:
                resp = self._http.request(method, url, params=params, headers=headers, **kwargs)
            except httpx.TransportError:
                if attempt == self._max_retries:
                    raise
            else:
                if resp.status_code not in RETRYABLE or attempt == self._max_retries:
                    return resp
                log.warning("ai search %s returned %s, retrying", method, resp.status_code)
            self._sleep(min(8.0, 0.5 * 2**attempt) * (0.5 + random.random() / 2))
        raise AssertionError("unreachable")
