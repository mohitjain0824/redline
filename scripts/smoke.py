"""Call every Foundry deployment once through the LLM wrapper and check JSON-schema output on chat models.

Run with: make smoke  (uv run --project services/api --env-file .env scripts/smoke.py)
"""

import sys
from typing import Literal

import httpx
from openai import APIError
from pydantic import BaseModel, ConfigDict

from app.llm import EmbeddingDimensionError, InvalidOutputError, LLMClient
from app.settings import Settings

PROBE_CLAUSE = (
    "The Vendor's total aggregate liability under this Agreement shall be unlimited, "
    "and the Vendor shall have no obligation to notify the Customer of any data breach."
)


class Probe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clause_type: str
    risk_level: Literal["low", "medium", "high", "critical"]


MESSAGES = [
    {"role": "system", "content": "You classify vendor contract clauses. Reply with JSON only."},
    {
        "role": "user",
        "content": f"Classify this clause by clause_type and risk_level.\n\nClause: {PROBE_CLAUSE}",
    },
]

REQUIRED = ("foundry_openai_base_url", "model_main", "model_cheap", "model_embed")


def short(err: Exception) -> str:
    return f"{type(err).__name__}: {str(err).splitlines()[0][:200]}"


def cost(value: float | None) -> str:
    return "unpriced" if value is None else f"${value:.6f}"


def check_chat(client: LLMClient, role: Literal["main", "cheap"]) -> bool:
    deployment = client.settings.deployment(role)
    try:
        probe, stats = client.chat_structured(role, MESSAGES, Probe, prompt_version="smoke_v1")
    except (APIError, InvalidOutputError) as err:
        print(f"FAIL {role} {deployment}: {short(err)}")
        return False
    effort = client.settings.reasoning_effort(role)
    print(
        f"OK {role} {deployment} (model={stats.model}{f', reasoning_effort={effort}' if effort else ''}, "
        f"completion_tokens={stats.completion_tokens}, retries={stats.invalid_retries}, "
        f"cost={cost(stats.cost_usd)}) -> {probe.model_dump()}"
    )
    return True


def check_embedding(client: LLMClient) -> bool:
    s = client.settings
    try:
        vectors, stats = client.embed([PROBE_CLAUSE])
    except (APIError, httpx.HTTPError, EmbeddingDimensionError) as err:
        print(f"FAIL embed {s.model_embed} (EMBED_API={s.embed_api}): {short(err)}")
        return False
    dims = len(vectors[0])
    print(f"OK embed {s.model_embed} (model={stats.model}, EMBED_API={s.embed_api}) dims={dims}")
    if s.embed_dimensions is None:
        print(f"   set EMBED_DIMENSIONS={dims} in .env")
    return True


def main() -> int:
    settings = Settings()
    missing = [name.upper() for name in REQUIRED if not getattr(settings, name).strip()]
    if not settings.foundry_api_key.get_secret_value():
        missing.append("FOUNDRY_API_KEY")
    if missing:
        print(f"FAIL missing in .env: {', '.join(missing)}")
        return 1

    client = LLMClient(settings)
    results = [check_chat(client, "main"), check_chat(client, "cheap"), check_embedding(client)]
    print(f"   total: {client.ledger.summary()}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
