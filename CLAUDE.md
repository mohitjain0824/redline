# Redline

Agentic workbench that reviews vendor contracts for a fictional bank, **Meridian Bank**. It extracts clauses, checks each against Meridian's playbook with a cited rule, drafts compliant redlines (verified by a second pass), and pauses high and critical items for a Manager's approval. Users: **Analyst** (uploads, reviews, accepts or edits redlines) and **Manager** (approves, edits or rejects high/critical items). Full spec: `docs/spec.md`. Architecture: `docs/architecture.md`. Current state: `docs/progress.md`. Today's work: `docs/milestones/M0X.md`.

## Fixed decisions (do not revisit)

- **Azure:** region East US 2, resource group `rg-redline-dev` only, Foundry project `mj-redline`. AI Search on the **Free** tier: `mj-redline-search` is the one exception to the region, in East US, because East US 2 had no search capacity (ADR-002). The deployed Postgres is the other, in Central US, because East US 2 refused the B1ms size (ADR-006).
- **Models:**
  - Today: `mistral-large-3` (main: compliance, redlines, memo), `gpt-oss-120b` with `reasoning_effort=low` (cheap: classification, routing, Q&A), `cohere-embed-v5-pro` (embeddings).
  - `gpt-oss-120b` replaced `mistral-small-2503`, which rejects `json_schema` output. Its reasoning tokens are billed inside `completion_tokens`, so count them in cost.
  - Later `gpt-5.4` and `text-embedding-3-large`. M04 decides whether `gpt-5.4-mini` replaces the cheap model.
  - Switching is a `.env` edit (`MODEL_*`, `MODEL_*_REASONING_EFFORT`, `EMBED_API`, `EMBED_DIMENSIONS`), plus `make index` when the embedding model changes.
- **One LLM client wrapper:** `services/api/app/llm/client.py`. It uses the `openai` SDK, `OpenAI(base_url=FOUNDRY_OPENAI_BASE_URL, api_key=FOUNDRY_API_KEY)`, on the Foundry resource's OpenAI-compatible `/openai/v1/` endpoint, with `chat.completions` and `embeddings` only. Don't use `azure-ai-inference` (being retired) or the Responses API (non-OpenAI deployments reject it). Exception: Cohere embedding deployments reject the OpenAI embeddings route, so when `EMBED_API=cohere` the wrapper calls `/providers/cohere/v2/embed` instead. Retries, timeouts, token and cost accounting live in the wrapper.
- **Stack:** Python 3.12, uv, FastAPI, Pydantic v2, LangGraph; Angular latest (standalone components, signals, zoneless); Postgres 16 in Docker locally. Full table: `docs/architecture.md`.
- **Docker Compose services:** `db`, `api`, `worker` (from M05), `web`, `mcp` (from M08). Don't rename them; checks depend on them.

## Repo layout

```text
apps/web/                 Angular workbench
services/api/             FastAPI: upload, reviews, SSE, approvals, chat, audit
  app/graph/              LangGraph workflow, state, nodes, routing
  app/agents/             extraction, compliance, redline, verifier, summary, qa
  app/prompts/            versioned prompts (one file per prompt + version)
  app/rag/                playbook indexing and retrieval
  app/ingest/             Document Intelligence, normalisation, hidden-text check
  app/guardrails/         Prompt Shields, output validation, PII redaction
  app/jobs/               Postgres queue, worker loop
  app/llm/                the one client wrapper, retries, token and cost accounting
  app/observability/      OpenTelemetry setup
  tests/
services/mcp/             MCP server (FastMCP, streamable HTTP)
data/playbook/            Meridian Bank policy documents
data/clause_library/      clause variants with risk labels
data/generator/           builds contracts + ground truth
data/contracts/           dev/ test/ messy/ attack/ sets + labels
evals/                    golden sets, runners, thresholds.yaml, reports
infra/                    Bicep
scripts/                  repo tooling (smoke, checks)
docs/                     spec, architecture, milestones/, adr/, evals/, progress.md
.github/workflows/        ci, evals, deploy
```

## Commands

These 12 targets must keep working in every milestone. A stub prints `not built yet (M0X)` and exits 1 until its milestone replaces it.

| Target | What it does | Built in |
| --- | --- | --- |
| `make up` / `make down` | Start / stop `db`, `api` (:8000/docs), `web` (:4200), later `worker` | M01 |
| `make check` | Lint, format check, unit tests, repo checks. Must be green to finish a step | Day 0, grows each milestone |
| `make smoke` | Call each Foundry deployment; JSON-schema output on main and cheap; prints OK per model | Day 0 |
| `make ingest` | Parse all 50 contracts with Document Intelligence F0 (cached by file hash) and print pages, seconds per page and hidden-text flags | M02 |
| `make index` | Rebuild the AI Search playbook index from `rules.json` (one chunk per rule). Re-run after the embedding model changes | M03 |
| `make eval-extract` | Classification and key-field scorecard on dev | M02 |
| `make review FILE=...` | Review one contract from the CLI and print findings | M03 |
| `make eval-retrieval` | Hit@3 on 60 clause-to-rule cases | M03 |
| `make eval-dev` | Risk recall, precision, rule cited, redline re-check, cost on dev | M03 |
| `make eval-test` | Same on the held-out test set, **gates only**: one run per gate, refuses a second (`evals/gates/m04.json`, `m07.json`, `m10.json`), prints no clause text. The M07 and M10 gates also run eval-extract, eval-retrieval, eval-dev and eval-qa beside it and fail above 15 min; M10 checks every `v1` target | M04, M07, M10 |
| `make demo` | One end-to-end review through the API and worker: pause, approvals, memo and DOCX (needs `make up`, about USD 0.01) | M05 |
| `make eval-qa` | 20 contract Q&A questions on dev: groundedness (LLM judge) at least 4.0 of 5, citations present | M06 |
| `make load` | k6 (Docker image) runs 10 concurrent reviews, then 5 SSE reconnect tests; fails at 1% errors, any lost event or a first event of 2 s or more (needs `make up` and Docker, about 15 min, USD 0.15) | M05, M10 |
| `make graph` | Redraw `docs/graph.mmd` and `docs/graph.png` from the workflow (the PNG is rendered by mermaid.ink) | M05 |
| `make e2e` | Three Playwright flows (Analyst uploads and reviews, Manager approves, Analyst blocked) against the stack (needs `make up`, about USD 0.01) | M07 |
| `make contracts` | Build playbook outputs and the 50 labelled contracts (seeded, reproducible) | M01 |
| `make paraphrases` | One-off: generate clause paraphrases through the wrapper (saved, never regenerated) | M01 |
| `make deploy` | Bicep to `rg-redline-dev` in two stages (what-if, then y/N), images in ACR, web to Static Web Apps (ADR-006) | M09 |
| `make secrets-scan` | gitleaks over the git history and uncommitted changes; exits 1 on any finding (needs Docker) | M09 |
| `make seed-demo` | One finished and one waiting review on the deployed app (about USD 0.02 the first time) | M09 |
| `make eval-attacks` | 15 attack contracts through the workflow; exits 1 unless all 15 are neutralised (about USD 0.15) | M08, M10 |
| `make mcp-smoke` | Call `review_contract`, `get_findings` and `search_playbook` over streamable HTTP (needs `make up`, about USD 0.01) | M08 |

Milestones add: `ingest` (M02), `index` (M03), `load` (M05, k6 in M10), `eval-qa` (M06), `secrets-scan`, `deploy` and `seed-demo` (M09). Add new targets to this table.

Makefile recipes run under both cmd.exe and sh: one command per line, no shell `if`/`for`, no `$(shell ...)`, relative paths only. Put logic in Python and run it with `uv run`.

## Coding rules

- **Models:** endpoint, key and deployment names come from `.env` only. Never hardcode a model or deployment name. Every model call goes through the one wrapper.
- **Typed LLM output:** every LLM output is a Pydantic v2 model sent as a JSON-schema `response_format`. Invalid output is retried, and the retry is logged.
- **Temperature:** 0 for extraction and compliance.
- **Prompts:** every prompt lives in `app/prompts/` with a version. Every finding records the model and prompt version. Every eval report records the model and prompt versions it ran.
- **Evals:** each eval target exits non-zero when a score is below its threshold. Thresholds live in `evals/thresholds.yaml`, in two sections: `m04_gate` and `v1`.
- **Test set:** runs only at the M04, M07 and M10 gates. Never read test contracts while tuning, and never tune on test results.
- **Data:** synthetic Meridian Bank data only. No real contracts, brands or personal data in any file or model call.
- **Secrets:** never read, print or commit `.env`, keys or connection strings. Azure uses Key Vault and managed identity; GitHub deploys use OIDC.
- **Azure:** ask before any `az ... create`, `update` or `delete`. Work only in `rg-redline-dev`, East US 2.
- **Scope:** stay inside the current milestone's files and scope. Anything else goes in `docs/progress.md` under open issues.
- **Commits:** commit after each step, with conventional messages (`feat(api): ...`).
- **Angular:** standalone, signals, zoneless. API types come only from the generated OpenAPI client; there are zero hand-written API types.
- **Tests:** backend features get pytest tests, with backend coverage at least 70% by v1.0. Async UI flows get Playwright tests.

## Definition of done (every step and every milestone)

1. The milestone's acceptance tests in `docs/milestones/M0X.md` pass, run as the listed `make` commands.
2. `make check` is green.
3. `docs/progress.md` is updated with what shipped, the numbers, open issues and the next first task.

## Cut order if time runs short

Cut from the top:
1. Dashboard and Lighthouse polish
2. k6 load test, reduced to a smoke test
3. Contract Q&A chat (keep the MCP server)
4. DOCX export, reduced to a PDF memo
5. Entra ID, replaced by a two-user demo login

**Never cut:** corpus with ground truth, compliance with citations, redline + verifier, human approval with audit log, durable jobs and resumable streams, injection defences, the eval gate, public deployment.
