# Progress

**Status:** Day 0. The spec pack is in place; no app code yet.

| Milestone | Date | Status | Numbers | Open issues |
| --- | --- | --- | --- | --- |
| Day 0 setup | Fri 11 Dec | Done (push pending) | `make smoke`: 3 of 3 OK. Main `mistral-large-3` (strict JSON schema, 21 completion tokens); cheap `gpt-oss-120b` (strict JSON schema, effort low, 74 completion tokens); embed Cohere 2048 dims | In `.env`, set `MODEL_CHEAP=gpt-oss-120b` and `EMBED_DIMENSIONS=2048` (smoke was verified with these passed as environment variables) |
| M01 Foundation and corpus | Sat 12 Dec | Not started | | |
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

- **Fri 11 Dec (Day 0, part 3):**
  - Shipped: deployed `gpt-oss-120b` v4 (Global Standard, capacity 500) as the cheap model. Smoke sends `reasoning_effort` from `MODEL_<ROLE>_REASONING_EFFORT`.
  - Numbers: smoke 3 of 3 OK. On the probe, low effort used 41 completion tokens vs 187 for medium; reasoning tokens are billed as completion tokens.
  - Blocked: nothing. `mistral-small-2503` is still deployed but unused; delete it once you're sure.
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
1. Set `MODEL_CHEAP=gpt-oss-120b`, `MODEL_CHEAP_REASONING_EFFORT=low` and `EMBED_DIMENSIONS=2048` in `.env`, then run `make smoke` once more.
2. Push.
3. Before M01: close the session and move the repo to `C:\MJ\Projects\PersonalProjects\RedlineAIApp\redline` (no spaces), then reopen it on the new path.

Then M01, step A1.
