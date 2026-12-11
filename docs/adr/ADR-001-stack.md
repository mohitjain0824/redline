# ADR-001: Stack and the one LLM client wrapper

## Status

Accepted, 12 Dec 2026 (M01).

## Context

Redline must be built in eleven days by one person with Claude Code, run locally with one command, deploy to Azure on a small budget, and swap models without code changes: GPT quota was not available on Day 0, so the build starts on Mistral, gpt-oss and Cohere models and moves to GPT models later. The workflow is long-running (approvals can wait days), so durability matters more than raw throughput.

## Decision

| Layer | Choice |
| --- | --- |
| Backend | Python 3.12, uv, FastAPI, Pydantic v2, pydantic-settings |
| Orchestration | LangGraph with a Postgres checkpointer (from M05) |
| Background work | Postgres job queue (SKIP LOCKED) and a worker from the same codebase (M05) |
| Database | Postgres 16: Docker locally, Flexible Server B1ms in Azure |
| Frontend | Angular (latest), standalone components, signals, zoneless; API types generated from OpenAPI only |
| Models | Microsoft Foundry deployments in East US 2, named in `.env` only |
| Local run | Docker Compose services `db`, `api`, `web` (and `worker` from M05) |
| CI | GitHub Actions runs `make check`; no Azure calls |

**One LLM client wrapper** (`services/api/app/llm/client.py`) handles every model call:

- It uses the `openai` SDK against the Foundry resource's OpenAI-compatible `/openai/v1/` endpoint, with `chat.completions` and `embeddings` only. Not `azure-ai-inference` (being retired) and not the Responses API (non-OpenAI deployments reject it).
- **Exception:** Cohere embedding deployments reject the OpenAI embeddings route, so with `EMBED_API=cohere` the wrapper posts to `/providers/cohere/v2/embed` with the same key.
- Structured output is always a Pydantic model sent as a strict `json_schema` response format. Output that fails validation is retried with the error fed back, up to `LLM_MAX_INVALID_RETRIES`, and every retry is logged.
- `reasoning_effort` is sent only when `MODEL_<ROLE>_REASONING_EFFORT` is set (Mistral rejects it).
- Transport retries (429, 5xx, timeouts) use the SDK's backoff for chat and the wrapper's own jittered backoff for the Cohere route.
- Every call returns `CallStats` (model, prompt version, prompt and completion tokens, latency, cost from `.env` prices) and adds it to a `UsageLedger` for per-run totals. Reasoning tokens are billed inside `completion_tokens`, so they are counted.

## Consequences

- Switching models is a `.env` edit (deployment names, reasoning effort, `EMBED_API`, `EMBED_DIMENSIONS`, prices), plus `make index` when the embedding model changes.
- Nothing outside `app/llm` imports `openai` or calls a model endpoint, so retries, timeouts and cost accounting live in one place and are unit-tested with a fake transport.
- Prices in `.env` must be updated by hand when a model changes; an unpriced model shows cost as unpriced rather than zero.
- Local infrastructure is Postgres only: no Redis, no message broker. The job queue and checkpoints share the one database.
