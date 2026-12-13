"""The one LLM client wrapper. Every model call in Redline goes through LLMClient.

Chat uses the Foundry resource's OpenAI-compatible /openai/v1/ endpoint (chat.completions only).
Embeddings use the same endpoint, except Cohere deployments (EMBED_API=cohere), which reject the
OpenAI embeddings route and are called at /providers/cohere/v2/embed instead.
"""

import logging
import random
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx
from openai import APIConnectionError, InternalServerError, OpenAI, RateLimitError
from opentelemetry import trace
from pydantic import BaseModel, ValidationError

from app.observability.tracing import traced
from app.settings import Role, Settings

log = logging.getLogger("app.llm")

ChatRole = Literal["main", "cheap"]
EmbedInputType = Literal["search_document", "search_query"]

RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504}
# What MODEL_FALLBACK covers, once retries are used up (timeouts are connection errors).
FALLBACK_ERRORS = (RateLimitError, InternalServerError, APIConnectionError)
MAX_RATE_LIMIT_WAIT = 60.0


def retry_after_seconds(headers: Any) -> float | None:
    """Seconds from a Retry-After (or retry-after-ms) header, when the service sends one."""
    if headers is None:
        return None
    if (ms := headers.get("retry-after-ms")) is not None:
        try:
            return float(ms) / 1000
        except ValueError:
            pass
    value = headers.get("retry-after")
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


class RateLimiter:
    """Spaces one deployment's requests evenly, so parallel reviews queue instead of collecting 429s."""

    def __init__(self, requests_per_minute: int, clock: Any = time.monotonic) -> None:
        self._interval = 60.0 / requests_per_minute
        self._clock = clock
        self._lock = threading.Lock()
        self._next = 0.0

    def acquire(self, sleep: Any) -> None:
        with self._lock:
            now = self._clock()
            slot = max(now, self._next)
            self._next = slot + self._interval
        if slot > now:
            sleep(slot - now)


# One per deployment for the whole process: every client (each job makes its own) shares the quota.
_limiters: dict[tuple[str, int], RateLimiter] = {}
_limiters_lock = threading.Lock()


def limiter_for(deployment: str, requests_per_minute: int) -> RateLimiter:
    with _limiters_lock:
        key = (deployment, requests_per_minute)
        if key not in _limiters:
            _limiters[key] = RateLimiter(requests_per_minute)
        return _limiters[key]


class InvalidOutputError(RuntimeError):
    """The model kept replying with output that does not match the requested schema."""


class EmbeddingDimensionError(ValueError):
    """The embedding length differs from EMBED_DIMENSIONS."""


class CallStats(BaseModel):
    role: Role
    model: str
    prompt_version: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    invalid_retries: int = 0
    cost_usd: float | None = None
    fallback: bool = False  # MODEL_FALLBACK answered, not the role's deployment


@dataclass
class ToolCall:
    """One tool the model asked for. `arguments` is the raw JSON text it sent."""

    id: str
    name: str
    arguments: str


@dataclass
class ToolTurn:
    content: str
    tool_calls: list[ToolCall]


@dataclass
class UsageLedger:
    """Running totals for one run (a review, an eval, a build script)."""

    calls: list[CallStats] = field(default_factory=list)

    def add(self, stats: CallStats) -> None:
        self.calls.append(stats)

    @property
    def prompt_tokens(self) -> int:
        return sum(c.prompt_tokens for c in self.calls)

    @property
    def completion_tokens(self) -> int:
        return sum(c.completion_tokens for c in self.calls)

    @property
    def cost_usd(self) -> float | None:
        costs = [c.cost_usd for c in self.calls]
        return None if any(c is None for c in costs) else round(sum(costs), 6)  # type: ignore[arg-type]

    def summary(self) -> dict[str, Any]:
        return {
            "calls": len(self.calls),
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cost_usd": self.cost_usd,
            "by_step": self.by_step(),
        }

    def by_step(self) -> dict[str, dict[str, Any]]:
        """Totals per step: the prompt version for chat calls, the role (embed) otherwise."""
        steps: dict[str, UsageLedger] = {}
        models: dict[str, list[str]] = {}
        for c in self.calls:
            key = c.prompt_version or c.role
            steps.setdefault(key, UsageLedger()).add(c)
            if c.model not in models.setdefault(key, []):
                models[key].append(c.model)
        return {
            key: {
                "calls": len(ledger.calls),
                "prompt_tokens": ledger.prompt_tokens,
                "completion_tokens": ledger.completion_tokens,
                "cost_usd": ledger.cost_usd,
                "models": models[key],
            }
            for key, ledger in steps.items()
        }


def response_format_for(schema: type[BaseModel]) -> dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {"name": schema.__name__, "strict": True, "schema": schema.model_json_schema()},
    }


def _annotate(span: trace.Span, stats: CallStats, deployment: str) -> None:
    """Model, tokens and cost on the call's span; never the messages."""
    attributes = {
        "gen_ai.request.model": deployment,
        "gen_ai.response.model": stats.model,
        "gen_ai.usage.input_tokens": stats.prompt_tokens,
        "gen_ai.usage.output_tokens": stats.completion_tokens,
        "redline.role": stats.role,
        "redline.prompt_version": stats.prompt_version,
        "redline.invalid_retries": stats.invalid_retries,
        "redline.cost_usd": stats.cost_usd,
    }
    span.set_attributes({k: v for k, v in attributes.items() if v is not None})


class LLMClient:
    def __init__(
        self,
        settings: Settings,
        http_client: httpx.Client | None = None,
        ledger: UsageLedger | None = None,
        sleep: Any = time.sleep,
    ) -> None:
        self.settings = settings
        self.ledger = ledger if ledger is not None else UsageLedger()
        self._timeout = httpx.Timeout(
            settings.llm_timeout_seconds, connect=settings.llm_connect_timeout_seconds
        )
        self._http = http_client or httpx.Client(timeout=self._timeout)
        self._sleep = sleep
        self._openai = OpenAI(
            base_url=settings.foundry_openai_base_url,
            api_key=settings.foundry_api_key.get_secret_value(),
            timeout=self._timeout,
            max_retries=settings.llm_max_retries,
            http_client=self._http,
        )

    # --- chat ----------------------------------------------------------------------------------

    @traced("llm.chat")
    def chat_structured[T: BaseModel](
        self,
        role: ChatRole,
        messages: list[dict[str, Any]],
        schema: type[T],
        *,
        prompt_version: str,
        temperature: float = 0.0,
    ) -> tuple[T, CallStats]:
        """Ask for JSON matching `schema`; retry (and log) when the reply does not validate."""
        deployment = self.settings.deployment(role)
        conversation = list(messages)
        stats = CallStats(role=role, model=deployment, prompt_version=prompt_version)
        started = time.perf_counter()
        last_error = ""
        for attempt in range(self.settings.llm_max_invalid_retries + 1):
            resp = self._completion(
                role,
                stats,
                messages=conversation,
                temperature=temperature,
                response_format=response_format_for(schema),
            )
            if resp.usage:
                stats.prompt_tokens += resp.usage.prompt_tokens
                stats.completion_tokens += resp.usage.completion_tokens
            stats.model = resp.model or stats.model
            content = resp.choices[0].message.content or ""
            try:
                parsed = schema.model_validate_json(content)
            except ValidationError as err:
                last_error = str(err).splitlines()[0]
                stats.invalid_retries = attempt + 1
                log.warning(
                    "invalid structured output, retrying",
                    extra={
                        "role": role,
                        "model": stats.model,
                        "prompt_version": prompt_version,
                        "attempt": attempt + 1,
                        "error": last_error,
                    },
                )
                conversation = [
                    *messages,
                    {"role": "assistant", "content": content},
                    {
                        "role": "user",
                        "content": f"That reply did not match the JSON schema ({last_error}). "
                        "Reply again with JSON only, matching the schema exactly.",
                    },
                ]
                continue
            stats.invalid_retries = attempt
            return parsed, self._finish(stats, started)

        self._finish(stats, started)
        raise InvalidOutputError(
            f"{role} ({deployment}) returned invalid {schema.__name__} after "
            f"{self.settings.llm_max_invalid_retries + 1} attempts: {last_error}"
        )

    @traced("llm.chat")
    def chat_tools(
        self,
        role: ChatRole,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        prompt_version: str,
        temperature: float = 0.0,
    ) -> tuple[ToolTurn, CallStats]:
        """One turn of a tool-calling conversation: the model's text, or the tools it wants run."""
        stats = CallStats(role=role, model=self.settings.deployment(role), prompt_version=prompt_version)
        started = time.perf_counter()
        resp = self._completion(role, stats, messages=messages, tools=tools, temperature=temperature)
        if resp.usage:
            stats.prompt_tokens = resp.usage.prompt_tokens
            stats.completion_tokens = resp.usage.completion_tokens
        stats.model = resp.model or stats.model
        message = resp.choices[0].message
        calls = [
            ToolCall(id=c.id, name=c.function.name, arguments=c.function.arguments or "{}")
            for c in message.tool_calls or []
            if c.type == "function"
        ]
        return ToolTurn(content=message.content or "", tool_calls=calls), self._finish(stats, started)

    def _completion(self, role: ChatRole, stats: CallStats, **params: Any) -> Any:
        """One chat completion. A `main` call that still fails goes to MODEL_FALLBACK once."""
        deployment = self.settings.deployment(role)
        fallback = self.settings.model_fallback if role == "main" else None
        if not stats.fallback:  # after one fallback, later attempts of this call stay on it
            extra = self._effort(self.settings.reasoning_effort(role))
            try:
                return self._rate_limited(
                    role,
                    lambda: self._openai.chat.completions.create(model=deployment, **params, **extra),
                )
            except FALLBACK_ERRORS as err:
                if not fallback or fallback == deployment:
                    raise
                log.warning("%s failed (%s), using fallback %s", deployment, type(err).__name__, fallback)
                trace.get_current_span().add_event("fallback", {"error": type(err).__name__})
                stats.fallback, stats.model = True, fallback
        extra = self._effort(self.settings.model_fallback_reasoning_effort)
        return self._openai.chat.completions.create(model=fallback, **params, **extra)

    @staticmethod
    def _effort(effort: str | None) -> dict[str, Any]:
        return {"reasoning_effort": effort} if effort else {}

    def _throttle(self, role: Role) -> None:
        """Wait for this request's turn when the deployment has a MODEL_<ROLE>_RPM limit."""
        if rpm := self.settings.requests_per_minute(role):
            limiter_for(self.settings.deployment(role), rpm).acquire(self._sleep)

    def _rate_limited(self, role: Role, call: Any) -> Any:
        """Run a chat call; on 429 after the SDK's own retries, wait (Retry-After or a long backoff)."""
        deployment = self.settings.deployment(role)
        for attempt in range(self.settings.llm_rate_limit_retries + 1):
            self._throttle(role)
            try:
                return call()
            except RateLimitError as err:
                if attempt == self.settings.llm_rate_limit_retries:
                    raise
                wait = self._rate_limit_wait(attempt, retry_after_seconds(err.response.headers))
                trace.get_current_span().add_event("rate_limited", {"wait_seconds": round(wait, 1)})
                log.warning("rate limited by %s, waiting %.1f s (attempt %d)", deployment, wait, attempt + 1)
                self._sleep(wait)
        raise AssertionError("unreachable")

    @staticmethod
    def _rate_limit_wait(attempt: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return min(MAX_RATE_LIMIT_WAIT, retry_after + random.random())
        return min(MAX_RATE_LIMIT_WAIT, 5.0 * 2**attempt) * (0.5 + random.random() / 2)

    # --- embeddings ----------------------------------------------------------------------------

    @traced("llm.embed")
    def embed(
        self, texts: list[str], *, input_type: EmbedInputType = "search_document"
    ) -> tuple[list[list[float]], CallStats]:
        deployment = self.settings.deployment("embed")
        stats = CallStats(role="embed", model=deployment)
        started = time.perf_counter()
        if self.settings.embed_api == "cohere":
            vectors, tokens = self._embed_cohere(deployment, texts, input_type)
        else:
            self._throttle("embed")
            resp = self._openai.embeddings.create(model=deployment, input=texts)
            vectors = [item.embedding for item in resp.data]
            tokens = resp.usage.prompt_tokens if resp.usage else 0
            stats.model = resp.model or deployment
        stats.prompt_tokens = tokens

        expected = self.settings.embed_dimensions
        if expected is not None and any(len(v) != expected for v in vectors):
            got = sorted({len(v) for v in vectors})
            raise EmbeddingDimensionError(f"{deployment}: got {got} dims, EMBED_DIMENSIONS={expected}")
        return vectors, self._finish(stats, started)

    def _embed_cohere(
        self, deployment: str, texts: list[str], input_type: EmbedInputType
    ) -> tuple[list[list[float]], int]:
        root = self.settings.foundry_openai_base_url.rstrip("/").removesuffix("/openai/v1")
        body = self._post_with_retries(
            f"{root}/providers/cohere/v2/embed",
            {
                "model": deployment,
                "texts": texts,
                "input_type": input_type,
                "embedding_types": ["float"],
            },
        )
        tokens = body.get("meta", {}).get("billed_units", {}).get("input_tokens", 0)
        return body["embeddings"]["float"], int(tokens)

    def _post_with_retries(self, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        headers = {"api-key": self.settings.foundry_api_key.get_secret_value()}
        errors = rate_limits = 0
        while True:
            self._throttle("embed")
            try:
                resp = self._http.post(url, headers=headers, json=payload, timeout=self._timeout)
            except httpx.TransportError:
                errors += 1
                if errors > self.settings.llm_max_retries:
                    raise
                self._sleep(self._backoff(errors - 1))
                continue
            if resp.status_code == 429 and rate_limits < self.settings.llm_rate_limit_retries:
                wait = self._rate_limit_wait(rate_limits, retry_after_seconds(resp.headers))
                rate_limits += 1
                log.warning("rate limited by %s, waiting %.1f s", url.rsplit("/", 3)[-3:], wait)
                self._sleep(wait)
                continue
            if resp.status_code in RETRYABLE_STATUS - {429} and errors < self.settings.llm_max_retries:
                errors += 1
                log.warning("retryable status %s from %s", resp.status_code, url.rsplit("/", 3)[-3:])
                self._sleep(self._backoff(errors - 1))
                continue
            resp.raise_for_status()
            return resp.json()

    @staticmethod
    def _backoff(attempt: int) -> float:
        return min(8.0, 0.5 * 2**attempt) * (0.5 + random.random() / 2)

    # --- accounting ----------------------------------------------------------------------------

    def _finish(self, stats: CallStats, started: float) -> CallStats:
        stats.latency_ms = int((time.perf_counter() - started) * 1000)
        stats.cost_usd = self._cost(stats)
        self.ledger.add(stats)
        deployment = self.settings.model_fallback if stats.fallback else None
        _annotate(trace.get_current_span(), stats, deployment or self.settings.deployment(stats.role))
        return stats

    def _cost(self, stats: CallStats) -> float | None:
        price_in, price_out = (
            self.settings.fallback_prices() if stats.fallback else self.settings.prices(stats.role)
        )
        if price_in is None or (stats.completion_tokens and price_out is None):
            return None
        cost = stats.prompt_tokens * price_in / 1_000_000
        if price_out is not None:
            cost += stats.completion_tokens * price_out / 1_000_000
        return round(cost, 8)
