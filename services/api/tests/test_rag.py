import json
from collections import Counter

import httpx
import pytest
from pydantic import SecretStr

from app.llm.client import CallStats, UsageLedger
from app.rag import MODES, Retriever, SearchClient, SearchError, SearchNotConfiguredError, load_chunks
from app.rag.indexer import build_index
from app.rag.search import index_definition, query_body
from app.settings import Settings


class FakeEmbedLLM:
    """Stands in for LLMClient.embed: 4-dim vectors, records each call's batch and input type."""

    def __init__(self) -> None:
        self.ledger = UsageLedger()
        self.calls: list[tuple[int, str]] = []

    def embed(self, texts: list[str], *, input_type: str = "search_document"):
        self.calls.append((len(texts), input_type))
        stats = CallStats(role="embed", model="embed-deployment", prompt_tokens=len(texts))
        self.ledger.add(stats)
        return [[float(len(t)), 1.0, 0.0, 0.5] for t in texts], stats


class FakeSearch:
    """An in-memory AI Search service behind httpx.MockTransport."""

    def __init__(self) -> None:
        self.docs: dict[str, dict] = {}
        self.index: dict | None = None
        self.requests: list[httpx.Request] = []
        self.fail_upload = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path, method = request.url.path, request.method
        if method == "DELETE":
            existed, self.index = self.index is not None, None
            self.docs.clear()
            return httpx.Response(204 if existed else 404)
        if method == "PUT":
            self.index = json.loads(request.content)
            return httpx.Response(201, json=self.index)
        if path.endswith("/docs/index"):
            values = json.loads(request.content)["value"]
            for v in values:
                self.docs[v["id"]] = v
            return httpx.Response(
                200, json={"value": [{"key": v["id"], "status": not self.fail_upload} for v in values]}
            )
        if path.endswith("/docs/$count"):
            return httpx.Response(200, text=f"﻿{len(self.docs)}")
        if path.endswith("/docs/search"):
            body = json.loads(request.content)
            docs = list(self.docs.values())
            if "filter" in body:
                wanted = body["filter"].split("'")[1]
                docs = [d for d in docs if d["clause_type"] == wanted]
            hits = [{**d, "@search.score": 1.0 / (i + 1)} for i, d in enumerate(docs)]
            return httpx.Response(200, json={"value": hits[: body["top"]]})
        return httpx.Response(400, text="unexpected")


def search_client(settings: Settings, fake: FakeSearch, **overrides) -> SearchClient:
    update = {"search_endpoint": "https://svc.search.windows.net/", "search_api_key": SecretStr("k")}
    s = settings.model_copy(update={**update, **overrides})
    http = httpx.Client(transport=httpx.MockTransport(fake))
    return SearchClient(s, http_client=http, sleep=lambda _: None)


def test_one_chunk_per_rule_with_metadata() -> None:
    chunks = load_chunks()
    assert len(chunks) == 60
    assert len({c.id for c in chunks}) == 60
    assert set(Counter(c.clause_type for c in chunks).values()) == {5}
    lol = next(c for c in chunks if c.rule_id == "LOL-01")
    assert lol.risk_level == "high" and lol.approved_fallback_text
    assert "Standard:" in lol.content and "Unacceptable:" in lol.content
    assert lol.search_document()["content"] == lol.content


def test_index_definition_filters_and_vector_dims() -> None:
    fields = {f["name"]: f for f in index_definition("rules", 2048)["fields"]}
    assert fields["id"]["key"] is True
    assert fields["clause_type"]["filterable"] and fields["risk_level"]["filterable"]
    assert fields["content"]["searchable"] and not fields["approved_fallback_text"]["searchable"]
    assert fields["embedding"]["dimensions"] == 2048 and fields["embedding"]["retrievable"] is False


@pytest.mark.parametrize("mode", MODES)
def test_query_body_per_mode(mode: str) -> None:
    body = query_body(mode, "cap of one month", [0.1, 0.2], 3, "limitation_of_liability")
    assert body["top"] == 3 and body["vectorQueries"][0]["k"] == 3
    assert ("search" in body) == (mode != "vector")
    assert ("filter" in body) == (mode == "hybrid_filter")
    if mode == "hybrid_filter":
        assert body["filter"] == "clause_type eq 'limitation_of_liability'"
        assert body["vectorFilterMode"] == "preFilter"


def test_filter_escapes_quotes() -> None:
    assert query_body("hybrid_filter", "x", [0.0], 3, "a'b")["filter"] == "clause_type eq 'a''b'"


def test_build_index_embeds_documents_and_uploads_all_rules(settings: Settings) -> None:
    fake, llm = FakeSearch(), FakeEmbedLLM()
    result = build_index(llm, search_client(settings, fake))  # type: ignore[arg-type]

    assert (result.documents, result.count, result.dimensions) == (60, 60, 4)
    assert llm.calls == [(60, "search_document")]
    assert fake.index["fields"][-1]["dimensions"] == 4
    assert [r.method for r in fake.requests[:2]] == ["DELETE", "PUT"]
    assert all(r.headers["api-key"] == "k" for r in fake.requests)
    assert all(r.url.params["api-version"] == "2024-07-01" for r in fake.requests)


def test_upload_failure_raises(settings: Settings) -> None:
    fake = FakeSearch()
    fake.fail_upload = True
    with pytest.raises(SearchError, match="upload failed"):
        build_index(FakeEmbedLLM(), search_client(settings, fake))  # type: ignore[arg-type]


def test_missing_configuration_is_reported(settings: Settings) -> None:
    client = search_client(settings, FakeSearch(), search_endpoint="", search_api_key=SecretStr(""))
    with pytest.raises(SearchNotConfiguredError):
        client.count()


def test_retriever_embeds_query_and_filters_by_type(settings: Settings) -> None:
    fake, llm = FakeSearch(), FakeEmbedLLM()
    client = search_client(settings, fake)
    build_index(llm, client)  # type: ignore[arg-type]
    retriever = Retriever(llm, client, "hybrid_filter", k=3)  # type: ignore[arg-type]

    rules = retriever.retrieve("The Vendor may subcontract freely.", "subcontracting")

    assert len(rules) == 3 and {r.clause_type for r in rules} == {"subcontracting"}
    assert llm.calls[-1] == (1, "search_query")
    assert rules[0].score >= rules[1].score


def test_retryable_status_is_retried(settings: Settings) -> None:
    responses = [httpx.Response(503), httpx.Response(200, text="7")]
    client = SearchClient(
        settings.model_copy(update={"search_endpoint": "https://s", "search_api_key": SecretStr("k")}),
        http_client=httpx.Client(transport=httpx.MockTransport(lambda r: responses.pop(0))),
        sleep=lambda _: None,
    )
    assert client.count() == 7


def test_build_index_waits_for_the_count_to_settle(settings: Settings) -> None:
    fake = FakeSearch()
    counts = iter([0, 30, 60])
    original = fake.__call__

    def lagging(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/docs/$count"):
            return httpx.Response(200, text=str(next(counts)))
        return original(request)

    http = httpx.Client(transport=httpx.MockTransport(lagging))
    s = settings.model_copy(update={"search_endpoint": "https://s", "search_api_key": SecretStr("k")})
    waits: list[float] = []
    result = build_index(FakeEmbedLLM(), SearchClient(s, http_client=http), sleep=waits.append)  # type: ignore[arg-type]
    assert result.count == 60 and waits == [1.0, 1.0]
