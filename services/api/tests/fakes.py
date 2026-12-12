"""Test doubles: a Document Intelligence result builder and a fake DI client."""

import hashlib
import json
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.models import Contract
from app.ingest.docintel import AnalyzeStats, DocIntelClient, DocIntelError
from app.settings import Settings

REPO = Path(__file__).resolve().parents[3]
CONTRACTS = REPO / "data" / "contracts"


def layout_result(
    paragraphs: list[tuple[str, str | None, int]],
    tables: list[dict[str, Any]] | None = None,
    with_regions: bool = True,
) -> dict[str, Any]:
    """Build an analyzeResult from (text, role, page) triples, as the layout model returns it."""
    content_parts, paras, page_spans = [], [], {}
    offset = 0
    for text, role, page in paragraphs:
        span = {"offset": offset, "length": len(text)}
        para: dict[str, Any] = {"content": text, "spans": [span]}
        if role:
            para["role"] = role
        if with_regions:
            para["boundingRegions"] = [{"pageNumber": page, "polygon": []}]
        paras.append(para)
        page_spans.setdefault(page, []).append(span)
        content_parts.append(text)
        offset += len(text) + 1
    pages = [
        {"pageNumber": n, "spans": [{"offset": min(s["offset"] for s in spans), "length": 1}]}
        for n, spans in sorted(page_spans.items())
    ]
    return {"content": "\n".join(content_parts), "pages": pages, "paragraphs": paras, "tables": tables or []}


def result_from_labels(labels: dict[str, Any], page_count: int = 2) -> dict[str, Any]:
    """A plausible layout result for a labelled contract: title, headings, bodies, footers."""
    rows: list[tuple[str, str | None, int]] = []
    for block in labels["text"].split("\n\n"):
        clause = next((c for c in labels["clauses"] if c["heading"] == block), None)
        if block == labels["title"].upper():
            rows.append((block, "title", 1))
        elif clause:
            rows.append((block, "sectionHeading", clause["page"] or 1))
        else:
            page = rows[-1][2] if rows else 1
            rows.append((block, None, page))
    for n in range(1, page_count + 1):
        rows.append((f"{labels['title']} | Meridian Bank and Vendor Page {n}", "pageFooter", n))
    return layout_result(rows)


class FakeDocIntel(DocIntelClient):
    """Returns canned results keyed by file hash; counts calls."""

    def __init__(self, settings: Settings, results: dict[str, dict[str, Any]] | None = None) -> None:
        super().__init__(settings)
        self.results = results or {}
        self.default: dict[str, Any] | None = None
        self.calls = 0

    def add(self, data: bytes, result: dict[str, Any]) -> None:
        self.results[hashlib.sha256(data).hexdigest()] = result

    def is_cached(self, data: bytes) -> bool:
        return False

    def analyze(self, data: bytes, sha256: str) -> tuple[dict[str, Any], AnalyzeStats]:
        self.calls += 1
        result = self.results.get(sha256, self.default)
        if result is None:
            raise DocIntelError("no canned Document Intelligence result for this file")
        return result, AnalyzeStats(seconds=1.5, cached=False, pages=len(result["pages"]))


# --- LLM and retrieval doubles (M03) -----------------------------------------------------------


def chat_response(content: str, model: str = "mistral-large-3", prompt_tokens: int = 50) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "x",
            "object": "chat.completion",
            "created": 0,
            "model": model,
            "choices": [
                {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
            ],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": 10, "total_tokens": 60},
        },
    )


class ScriptedChat:
    """httpx handler that replays chat responses in order and keeps each request body."""

    def __init__(self, *responses: Any) -> None:
        self.responses = list(responses)
        self.bodies: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        return self.responses.pop(0)


def scripted_llm(settings: Settings, script: ScriptedChat):  # type: ignore[no-untyped-def]
    from app.llm import LLMClient

    http = httpx.Client(transport=httpx.MockTransport(script))
    return LLMClient(settings, http_client=http, sleep=lambda _s: None)


class FakeRetriever:
    """Returns the playbook rules of the clause's type, in rules.json order, top k."""

    def __init__(self, k: int = 3) -> None:
        from app.rag import load_chunks

        self.k = k
        self.chunks = load_chunks()
        self.calls: list[tuple[str, str | None]] = []
        self.embedded: list[list[str]] = []
        self.vectors_seen: list[list[float] | None] = []

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        self.embedded.append(list(texts))
        return [[float(i)] for i, _ in enumerate(texts)]

    def retrieve(self, text: str, clause_type: str | None, *, vector: list[float] | None = None):  # type: ignore[no-untyped-def]
        from app.rag import RetrievedRule

        self.calls.append((text, clause_type))
        self.vectors_seen.append(vector)
        hits = [c for c in self.chunks if c.clause_type == clause_type][: self.k]
        return [RetrievedRule.from_hit({**c.search_document(), "@search.score": 1.0}) for c in hits]


def make_contract(session, **values) -> Contract:
    """A stored contract row for queue, worker and workflow tests."""
    contract = Contract(
        filename=values.pop("filename", "contract.pdf"),
        content_type="application/pdf",
        sha256="0" * 64,
        size_bytes=1,
        storage_path=values.pop("storage_path", "contract.pdf"),
        **values,
    )
    session.add(contract)
    session.commit()
    return contract


DEMO_NAMES = {"analyst": "arun", "manager": "priya"}


def bearer(app: FastAPI, role: str = "analyst", name: str | None = None) -> dict[str, str]:
    """An Authorization header with a token from the app's demo issuer."""
    name = name or DEMO_NAMES[role]
    token, _ = app.state.auth.issuer.mint(f"demo:{name}", name, role)
    return {"Authorization": f"Bearer {token}"}


def signed_in(app: FastAPI, role: str = "analyst") -> TestClient:
    """A test client that sends a demo token on every request."""
    return TestClient(app, headers=bearer(app, role))
