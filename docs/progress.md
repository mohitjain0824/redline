# Progress

**Status:** M01 in progress on branch `m01`. Streams A (backend) and C (corpus) done; frontend (B) next.

| Milestone | Date | Status | Numbers | Open issues |
| --- | --- | --- | --- | --- |
| Day 0 setup | Fri 11 Dec | Done (push pending) | `make smoke`: 3 of 3 OK from `.env`. Main `mistral-large-3` (strict JSON schema, 21 completion tokens); cheap `gpt-oss-120b` (strict JSON schema, effort low, 78 completion tokens); embed Cohere 2048 dims | None |
| M01 Foundation and corpus | Sat 12 Dec | In progress (A, C done) | `make check`: 48 tests green; smoke 3 of 3 OK via the wrapper; `make contracts`: 10/20/5/15, 486 clauses, 115 risky | Supporting policies shorter than spec (4 and 3 pages vs ~10 and ~8) |
| M02 Ingestion and extraction | Sun 13 Dec | Not started | | |
| M03 Retrieval and compliance | Mon 14 Dec | Not started | | |
| M04 Redlines and quality gate | Tue 15 Dec | Not started | | |
| M05 Workflow (parts 1 and 2) | Wed 16 to Thu 17 Dec | Not started | | |
| M06 Workbench end to end | Fri 18 Dec | Not started | | |
| M07 Auth and governance | Sat 19 Dec | Not started | | |
| M08 Safety, MCP, tracing | Sun 20 Dec | Not started | | |
| M09 Deploy | Mon 21 Dec | Not started | | |
| M10 Harden and ship | Tue 22 Dec | Not started | | |
| Buffer | Wed 23 to Thu 24 Dec | | | |

## Log

Newest first. Three lines per day: what shipped, the numbers, and what blocked.

- **Sat 12 Dec (M01, stream C):**
  - Shipped: playbook Markdown (60 rules, 12 types x 5) rendered to `rules.json` and 3 PDFs; clause library (48 base clauses + 14 boilerplate); 144 paraphrases via `make paraphrases` (prompt `paraphrase_v1`, mistral-large-3, temperature 0.8, validated for placeholders and numbers); seeded generator and `make contracts` (PDF, DOCX, scanned PDFs, bad DOCX, 15 attack contracts with 6 injection types).
  - Numbers: dev 10, test 20, messy 5, attack 15. Dev+test: 486 clauses (297 typed, 189 boilerplate), 115 risky (54 high, 61 critical), 69 medium. 20 injections. Playbook PDF 23 pages. Paraphrase run: 42 calls, 12.5k prompt + 14.4k completion tokens, about USD 0.03 (earlier aborted runs not counted). Rebuild is byte-identical (104 files). 48 tests green.
  - Blocked: nothing. Open: the InfoSec Standard and TPRM Policy render to 4 and 3 pages (spec says ~10 and ~8); expand only if M03 retrieval needs them.
- **Sat 12 Dec (M01, stream A):**
  - Shipped: `services/api` (FastAPI, `/health`, `/docs`, pydantic-settings), Compose `db` + `api`, `make up`/`make down`, pytest in `make check`, CI on `make check`, the LLM wrapper `app/llm/client.py` (strict JSON schema, invalid-output retry with logging, Cohere route, token and cost ledger), `make smoke` on the wrapper, ADR-001.
  - Numbers: 19 pytest tests green. Smoke 3 of 3 OK: main 21 completion tokens, cheap 75 (effort low), embed 2048 dims. Prices (USD/M tokens, Global Standard): main 0.50/1.50, cheap 0.15/0.60, embed 0.12.
  - Blocked: nothing. Copy the five `MODEL_*_PRICE_*` lines from `.env.example` into `.env` to get costs in smoke output.

- **Fri 11 Dec (Day 0, part 3):**
  - Shipped: deployed `gpt-oss-120b` v4 (Global Standard, capacity 500) as the cheap model. Smoke sends `reasoning_effort` from `MODEL_<ROLE>_REASONING_EFFORT`.
  - Numbers: smoke 3 of 3 OK. On the probe, low effort used 41 completion tokens vs 187 for medium; reasoning tokens are billed as completion tokens.
  - Blocked: nothing. `mistral-small-2503` deployment deleted. `make smoke` is 3 of 3 OK from `.env` alone (cheap: 78 completion tokens).
- **Fri 11 Dec (Day 0, part 2):**
  - Shipped: `.mcp.json` (Azure MCP read-only, Microsoft Learn MCP, Playwright MCP). Smoke now supports Cohere embeddings via `EMBED_API=cohere`. The lint hook now ignores files outside the repo.
  - Numbers: smoke 2 of 3 OK. The Cohere deployment rejects every OpenAI-style embeddings route; only `/providers/cohere/v2/embed` works.
  - Blocked: the cheap model choice. Quota exists for `gpt-5.4-mini` (DataZone Standard) and `gpt-oss-120b`; both are documented with structured outputs.

- **Fri 11 Dec (Day 0):**
  - Shipped: `CLAUDE.md`, `Makefile` (check and smoke live, the rest stubbed), `docs/spec.md`, `docs/architecture.md`, `docs/milestones/M01`–`M10`, Claude settings and lint hook.
  - Numbers: `make check` green.
  - Blocked: `make smoke` needs the endpoint and key in `.env`.

## Next

Finish Day 0:
1. Push.
2. Before M01: close the session and move the repo to `C:\MJ\Projects\PersonalProjects\RedlineAIApp\redline` (no spaces), then reopen it on the new path.

Then M01, step A1.
