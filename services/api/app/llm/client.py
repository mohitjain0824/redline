"""The one LLM client wrapper. Every model call in Redline goes through LLMClient.

Chat uses the Foundry resource's OpenAI-compatible /openai/v1/ endpoint (chat.completions only).
Embeddings use the same endpoint, except Cohere deployments (EMBED_API=cohere), which reject the
OpenAI embeddings route and are called at /providers/cohere/v2/embed instead.
"""

import logging
import random
import time
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx
from openai import OpenAI
from pydantic import BaseModel, ValidationError

from app.settings import Role, Settings

log = logging.getLogger("app.llm")

ChatRole = Literal["main", "cheap"]
EmbedInputType = Literal["search_document", "search_query"]

RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504}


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
        }


def response_format_for(schema: type[BaseModel]) -> dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {"name": schema.__name__, "strict": True, "schema": schema.model_json_schema()},
    }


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
        self._http = http_client or httpx.Client(timeout=settings.llm_timeout_seconds)
        self._sleep = sleep
        self._openai = OpenAI(
            base_url=settings.foundry_openai_base_url,
            api_key=settings.foundry_api_key.get_secret_value(),
            timeout=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
            http_client=self._http,
        )

    # --- chat ----------------------------------------------------------------------------------

    def chat_structured[T: BaseModel](
        self,
        role: ChatRole,
        messages: list[dict[str, str]],
        schema: type[T],
        *,
        prompt_version: str,
        temperature: float = 0.0,
    ) -> tuple[T, CallStats]:
        """Ask for JSON matching `schema`; retry (and log) when the reply does not validate."""
        deployment = self.settings.deployment(role)
        extra: dict[str, Any] = {}
        if effort := self.settings.reasoning_effort(role):
            extra["reasoning_effort"] = effort

        conversation = list(messages)
        stats = CallStats(role=role, model=deployment, prompt_version=prompt_version)
        started = time.perf_counter()
        last_error = ""
        for attempt in range(self.settings.llm_max_invalid_retries + 1):
            resp = self._openai.chat.completions.create(
                model=deployment,
                messages=conversation,  # type: ignore[arg-type]
                temperature=temperature,
                response_format=response_format_for(schema),  # type: ignore[arg-type]
                **extra,
            )
            if resp.usage:
                stats.prompt_tokens += resp.usage.prompt_tokens
                stats.completion_tokens += resp.usage.completion_tokens
            stats.model = resp.model or deployment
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
                        "model": deployment,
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

    # --- embeddings ----------------------------------------------------------------------------

    def embed(
        self, texts: list[str], *, input_type: EmbedInputType = "search_document"
    ) -> tuple[list[list[float]], CallStats]:
        deployment = self.settings.deployment("embed")
        stats = CallStats(role="embed", model=deployment)
        started = time.perf_counter()
        if self.settings.embed_api == "cohere":
            vectors, tokens = self._embed_cohere(deployment, texts, input_type)
        else:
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
        for attempt in range(self.settings.llm_max_retries + 1):
            try:
                resp = self._http.post(
                    url, headers=headers, json=payload, timeout=self.settings.llm_timeout_seconds
                )
            except httpx.TransportError:
                if attempt == self.settings.llm_max_retries:
                    raise
            else:
                if resp.status_code not in RETRYABLE_STATUS or attempt == self.settings.llm_max_retries:
                    resp.raise_for_status()
                    return resp.json()
                log.warning("retryable status %s from %s", resp.status_code, url.rsplit("/", 3)[-3:])
            self._sleep(self._backoff(attempt))
        raise AssertionError("unreachable")

    @staticmethod
    def _backoff(attempt: int) -> float:
        return min(8.0, 0.5 * 2**attempt) * (0.5 + random.random() / 2)

    # --- accounting ----------------------------------------------------------------------------

    def _finish(self, stats: CallStats, started: float) -> CallStats:
        stats.latency_ms = int((time.perf_counter() - started) * 1000)
        stats.cost_usd = self._cost(stats)
        self.ledger.add(stats)
        return stats

    def _cost(self, stats: CallStats) -> float | None:
        price_in, price_out = self.settings.prices(stats.role)
        if price_in is None or (stats.completion_tokens and price_out is None):
            return None
        cost = stats.prompt_tokens * price_in / 1_000_000
        if price_out is not None:
            cost += stats.completion_tokens * price_out / 1_000_000
        return round(cost, 8)
