import json
import logging
from collections.abc import Callable
from typing import Literal

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from app.llm import EmbeddingDimensionError, InvalidOutputError, LLMClient
from app.llm.client import RateLimiter
from app.settings import Settings

Handler = Callable[[httpx.Request], httpx.Response]


class Probe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clause_type: str
    risk_level: Literal["low", "medium", "high", "critical"]


MESSAGES = [{"role": "user", "content": "classify"}]


def chat_reply(content: str, prompt_tokens: int = 100, completion_tokens: int = 20) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "x",
            "object": "chat.completion",
            "created": 0,
            "model": "served-model",
            "choices": [
                {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
            ],
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
        },
    )


class Recorder:
    def __init__(self, *responses: httpx.Response) -> None:
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.responses.pop(0)

    def body(self, i: int = 0) -> dict:
        return json.loads(self.requests[i].content)


def make_client(settings: Settings, handler: Handler, **overrides) -> LLMClient:
    s = settings.model_copy(update=overrides)
    return LLMClient(
        s, http_client=httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda _: None
    )


VALID = '{"clause_type": "limitation_of_liability", "risk_level": "critical"}'


def test_structured_reply_parses_and_records_stats(settings: Settings) -> None:
    rec = Recorder(chat_reply(VALID))
    client = make_client(settings, rec, model_main_price_in_per_mtok=0.5, model_main_price_out_per_mtok=1.5)

    probe, stats = client.chat_structured("main", MESSAGES, Probe, prompt_version="probe_v1")

    assert probe.risk_level == "critical"
    body = rec.body()
    assert rec.requests[0].url.path.endswith("/openai/v1/chat/completions")
    assert body["model"] == "main-deployment"
    assert body["temperature"] == 0
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert stats.model == "served-model"
    assert stats.prompt_version == "probe_v1"
    assert (stats.prompt_tokens, stats.completion_tokens, stats.invalid_retries) == (100, 20, 0)
    assert stats.cost_usd == pytest.approx(100 * 0.5 / 1e6 + 20 * 1.5 / 1e6)
    assert client.ledger.summary()["calls"] == 1


def test_reasoning_effort_sent_only_when_set(settings: Settings) -> None:
    rec = Recorder(chat_reply(VALID), chat_reply(VALID))
    client = make_client(settings, rec, model_cheap_reasoning_effort="low")

    client.chat_structured("main", MESSAGES, Probe, prompt_version="v1")
    client.chat_structured("cheap", MESSAGES, Probe, prompt_version="v1")

    assert "reasoning_effort" not in rec.body(0)
    assert rec.body(1)["reasoning_effort"] == "low"
    assert rec.body(1)["model"] == "cheap-deployment"


def test_invalid_output_is_retried_and_logged(settings: Settings, caplog: pytest.LogCaptureFixture) -> None:
    rec = Recorder(chat_reply('{"clause_type": "x", "risk_level": "extreme"}'), chat_reply(VALID))
    client = make_client(settings, rec)

    with caplog.at_level(logging.WARNING, logger="app.llm"):
        probe, stats = client.chat_structured("main", MESSAGES, Probe, prompt_version="v1")

    assert probe.risk_level == "critical"
    assert stats.invalid_retries == 1
    assert (stats.prompt_tokens, stats.completion_tokens) == (200, 40)
    assert any("invalid structured output" in r.message for r in caplog.records)
    retry_messages = rec.body(1)["messages"]
    assert retry_messages[-2]["role"] == "assistant"
    assert "did not match the JSON schema" in retry_messages[-1]["content"]


def test_gives_up_after_max_invalid_retries(settings: Settings) -> None:
    rec = Recorder(*(chat_reply("not json") for _ in range(3)))
    client = make_client(settings, rec, llm_max_invalid_retries=2)

    with pytest.raises(InvalidOutputError):
        client.chat_structured("main", MESSAGES, Probe, prompt_version="v1")
    assert len(rec.requests) == 3
    assert client.ledger.calls[0].invalid_retries == 3


def test_cost_is_none_without_prices(settings: Settings) -> None:
    client = make_client(settings, Recorder(chat_reply(VALID)))
    _, stats = client.chat_structured("main", MESSAGES, Probe, prompt_version="v1")
    assert stats.cost_usd is None
    assert client.ledger.cost_usd is None


def cohere_reply(vectors: list[list[float]], tokens: int = 12) -> httpx.Response:
    return httpx.Response(
        200, json={"embeddings": {"float": vectors}, "meta": {"billed_units": {"input_tokens": tokens}}}
    )


def test_cohere_embed_uses_provider_route(settings: Settings) -> None:
    rec = Recorder(cohere_reply([[0.1, 0.2, 0.3]]))
    client = make_client(
        settings, rec, embed_api="cohere", embed_dimensions=3, model_embed_price_in_per_mtok=0.12
    )

    vectors, stats = client.embed(["clause"], input_type="search_query")

    req = rec.requests[0]
    assert req.url.path == "/providers/cohere/v2/embed"
    assert req.headers["api-key"] == "test-key"
    assert rec.body()["input_type"] == "search_query"
    assert rec.body()["model"] == "embed-deployment"
    assert vectors == [[0.1, 0.2, 0.3]]
    assert stats.prompt_tokens == 12
    assert stats.cost_usd == pytest.approx(12 * 0.12 / 1e6)


def test_cohere_embed_retries_on_429(settings: Settings) -> None:
    rec = Recorder(httpx.Response(429), cohere_reply([[1.0]]))
    client = make_client(settings, rec, embed_api="cohere")
    vectors, _ = client.embed(["clause"])
    assert vectors == [[1.0]]
    assert len(rec.requests) == 2


def test_openai_embed_route(settings: Settings) -> None:
    rec = Recorder(
        httpx.Response(
            200,
            json={
                "object": "list",
                "model": "embed-model",
                "data": [{"object": "embedding", "index": 0, "embedding": [0.5, 0.5]}],
                "usage": {"prompt_tokens": 4, "total_tokens": 4},
            },
        )
    )
    client = make_client(settings, rec, embed_api="openai")
    vectors, stats = client.embed(["clause"])
    assert rec.requests[0].url.path.endswith("/openai/v1/embeddings")
    assert vectors == [[0.5, 0.5]]
    assert stats.prompt_tokens == 4


def test_dimension_mismatch_raises(settings: Settings) -> None:
    client = make_client(
        settings, Recorder(cohere_reply([[0.1, 0.2]])), embed_api="cohere", embed_dimensions=3
    )
    with pytest.raises(EmbeddingDimensionError):
        client.embed(["clause"])


def test_rate_limited_chat_waits_for_retry_after_then_succeeds(settings: Settings) -> None:
    limited = httpx.Response(429, headers={"retry-after": "7"}, json={"error": {"message": "slow down"}})
    rec = Recorder(limited, limited, chat_reply(VALID))
    waits: list[float] = []
    s = settings.model_copy(update={"llm_max_retries": 0})
    client = LLMClient(s, http_client=httpx.Client(transport=httpx.MockTransport(rec)), sleep=waits.append)

    probe, _ = client.chat_structured("main", MESSAGES, Probe, prompt_version="probe_v1")

    assert probe.risk_level == "critical" and len(rec.requests) == 3
    assert len(waits) == 2 and all(7 <= w < 8 for w in waits)


def test_rate_limit_gives_up_after_the_configured_retries(settings: Settings) -> None:
    from openai import RateLimitError

    limited = httpx.Response(429, json={"error": {"message": "slow down"}})
    rec = Recorder(*[limited] * 3)
    s = settings.model_copy(update={"llm_max_retries": 0, "llm_rate_limit_retries": 2})
    client = LLMClient(s, http_client=httpx.Client(transport=httpx.MockTransport(rec)), sleep=lambda _: None)
    with pytest.raises(RateLimitError):
        client.chat_structured("main", MESSAGES, Probe, prompt_version="probe_v1")
    assert len(rec.requests) == 3


def test_cohere_embed_429_honours_retry_after(settings: Settings) -> None:
    ok = httpx.Response(200, json={"embeddings": {"float": [[0.1, 0.2]]}, "meta": {}})
    rec = Recorder(httpx.Response(429, headers={"retry-after-ms": "1500"}), ok)
    waits: list[float] = []
    s = settings.model_copy(update={"embed_api": "cohere"})
    client = LLMClient(s, http_client=httpx.Client(transport=httpx.MockTransport(rec)), sleep=waits.append)
    vectors, _ = client.embed(["clause"], input_type="search_query")
    assert vectors == [[0.1, 0.2]] and len(waits) == 1 and 1.5 <= waits[0] < 2.5


def test_ledger_rolls_up_cost_per_step() -> None:
    from app.llm import CallStats, UsageLedger

    ledger = UsageLedger()
    v1 = "compliance_v1"
    ledger.add(CallStats(role="main", model="m", prompt_version=v1, prompt_tokens=10, cost_usd=0.1))
    ledger.add(CallStats(role="main", model="m", prompt_version=v1, prompt_tokens=5, cost_usd=0.2))
    r1 = "redline_v1"
    ledger.add(CallStats(role="main", model="m2", prompt_version=r1, completion_tokens=7, cost_usd=0.3))
    ledger.add(CallStats(role="embed", model="e", prompt_tokens=3, cost_usd=None))

    steps = ledger.summary()["by_step"]
    assert list(steps) == ["compliance_v1", "redline_v1", "embed"]
    assert steps["compliance_v1"] == {
        "calls": 2,
        "prompt_tokens": 15,
        "completion_tokens": 0,
        "cost_usd": 0.3,
        "models": ["m"],
    }
    assert steps["redline_v1"]["completion_tokens"] == 7
    assert steps["embed"]["cost_usd"] is None


def test_rate_limiter_spaces_requests_evenly() -> None:
    now = [100.0]
    waits: list[float] = []
    limiter = RateLimiter(20, clock=lambda: now[0])

    for _ in range(3):
        limiter.acquire(waits.append)
    assert waits == [3.0, 6.0]

    now[0] += 60
    limiter.acquire(waits.append)
    assert waits == [3.0, 6.0]  # quiet for a while: no wait


def test_a_deployment_limit_paces_every_client(settings: Settings) -> None:
    rec = Recorder(chat_reply(VALID), chat_reply(VALID))
    waits: list[float] = []
    s = settings.model_copy(update={"model_main": "paced-deployment", "model_main_rpm": 20})
    for _ in range(2):  # each job makes its own client
        client = LLMClient(
            s, http_client=httpx.Client(transport=httpx.MockTransport(rec)), sleep=waits.append
        )
        client.chat_structured("main", MESSAGES, Probe, prompt_version="probe_v1")

    assert len(waits) == 1 and 2.0 < waits[0] <= 3.0


def tool_reply(*calls: tuple[str, str]) -> httpx.Response:
    response = chat_reply("").json()
    response["choices"][0] = {
        "index": 0,
        "finish_reason": "tool_calls",
        "message": {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {"id": f"call-{i}", "type": "function", "function": {"name": n, "arguments": a}}
                for i, (n, a) in enumerate(calls)
            ],
        },
    }
    return httpx.Response(200, json=response)


def test_a_tool_turn_returns_the_calls_and_is_accounted_for(settings: Settings) -> None:
    rec = Recorder(tool_reply(("search_contract", '{"query": "notice"}')))
    client = make_client(settings, rec, model_cheap_reasoning_effort="low")
    tools = [{"type": "function", "function": {"name": "search_contract", "parameters": {}}}]

    turn, stats = client.chat_tools("cheap", MESSAGES, tools, prompt_version="qa_v1")

    assert [(c.name, c.arguments) for c in turn.tool_calls] == [("search_contract", '{"query": "notice"}')]
    assert turn.content == ""
    assert (rec.body()["tools"], rec.body()["reasoning_effort"]) == (tools, "low")
    assert "response_format" not in rec.body()
    assert (stats.prompt_tokens, stats.prompt_version) == (100, "qa_v1")
    assert client.ledger.summary()["calls"] == 1


FALLBACK = {
    "model_fallback": "fallback-deployment",
    "model_fallback_reasoning_effort": "low",
    "model_fallback_price_in_per_mtok": 0.1,
    "model_fallback_price_out_per_mtok": 0.2,
    "llm_max_retries": 0,
    "llm_rate_limit_retries": 0,
}


def error_reply(status: int) -> httpx.Response:
    return httpx.Response(status, headers={"retry-after-ms": "1"}, json={"error": {"message": "no"}})


def test_a_chat_503_is_retried_by_the_sdk(settings: Settings) -> None:
    rec = Recorder(error_reply(503), chat_reply(VALID))
    client = make_client(settings, rec, llm_max_retries=1)
    _, stats = client.chat_structured("main", MESSAGES, Probe, prompt_version="v1")
    assert len(rec.requests) == 2 and not stats.fallback


@pytest.mark.parametrize("status", [429, 503])
def test_a_failing_main_model_is_answered_by_the_fallback(settings: Settings, status: int) -> None:
    rec = Recorder(error_reply(status), chat_reply(VALID))
    client = make_client(settings, rec, **FALLBACK)

    _, stats = client.chat_structured("main", MESSAGES, Probe, prompt_version="v1")

    assert rec.body(1)["model"] == "fallback-deployment"
    assert rec.body(1)["reasoning_effort"] == "low"
    assert rec.body(1)["response_format"]["type"] == "json_schema"
    assert stats.fallback
    assert stats.cost_usd == pytest.approx(100 * 0.1 / 1e6 + 20 * 0.2 / 1e6)


def test_a_timeout_falls_back_and_later_attempts_stay_there(settings: Settings) -> None:
    models: list[str] = []
    replies = ["not json", VALID]

    def handler(request: httpx.Request) -> httpx.Response:
        models.append(json.loads(request.content)["model"])
        if models[-1] == "main-deployment":
            raise httpx.ReadTimeout("slow", request=request)
        return chat_reply(replies.pop(0))

    client = make_client(settings, handler, **FALLBACK)
    _, stats = client.chat_structured("main", MESSAGES, Probe, prompt_version="v1")

    assert models == ["main-deployment", "fallback-deployment", "fallback-deployment"]
    assert stats.fallback and stats.invalid_retries == 1


def test_no_fallback_for_the_cheap_role_or_without_a_setting(settings: Settings) -> None:
    from openai import InternalServerError

    for role, overrides in (("cheap", FALLBACK), ("main", {"llm_max_retries": 0})):
        rec = Recorder(error_reply(500))
        client = make_client(settings, rec, **overrides)
        with pytest.raises(InternalServerError):
            client.chat_structured(role, MESSAGES, Probe, prompt_version="v1")
        assert len(rec.requests) == 1


def test_a_bad_request_never_falls_back(settings: Settings) -> None:
    from openai import BadRequestError

    rec = Recorder(error_reply(400))
    client = make_client(settings, rec, **FALLBACK)
    with pytest.raises(BadRequestError):
        client.chat_structured("main", MESSAGES, Probe, prompt_version="v1")
    assert len(rec.requests) == 1


def test_embeddings_never_fall_back(settings: Settings) -> None:
    rec = Recorder(error_reply(503))
    client = make_client(settings, rec, embed_api="cohere", **FALLBACK)
    with pytest.raises(httpx.HTTPStatusError):
        client.embed(["clause"])
    assert len(rec.requests) == 1


def test_connect_and_read_timeouts_are_set(settings: Settings) -> None:
    rec = Recorder(chat_reply(VALID))
    client = make_client(settings, rec, llm_timeout_seconds=30.0, llm_connect_timeout_seconds=4.0)
    client.chat_structured("main", MESSAGES, Probe, prompt_version="v1")
    timeout = rec.requests[0].extensions["timeout"]
    assert (timeout["connect"], timeout["read"]) == (4.0, 30.0)
