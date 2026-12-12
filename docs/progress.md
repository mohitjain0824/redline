# Progress

**Status:** M04 done (merged, PR #4): the quality gate passed on the test set. M05 done (merged, PR #5). M06 done on branch `m06`, not pushed.

| Milestone | Date | Status | Numbers | Open issues |
| --- | --- | --- | --- | --- |
| Day 0 setup | Fri 11 Dec | Done | `make smoke`: 3 of 3 OK from `.env`. Main `mistral-large-3` (strict JSON schema, 21 completion tokens); cheap `gpt-oss-120b` (strict JSON schema, effort low, 78 completion tokens); embed Cohere 2048 dims | None |
| M01 Foundation and corpus | Sat 12 Dec | Done (merged, CI green) | `make check`: 49 pytest + 7 Vitest green, backend coverage 94%; smoke 3 of 3 OK via the wrapper; `make contracts`: 10/20/5/15, 486 clauses, 115 risky, byte-identical rebuild; `make up`: `/docs` and `:4200` load | Supporting policies shorter than spec (4 and 3 pages vs ~10 and ~8) |
| M02 Ingestion and extraction | Sun 13 Dec | Done (merged, PR #2) | `make ingest`: 50 of 50, 82 pages, 123 of 500 F0 page units, 7.0 s/page mean (22.9 max), 6 hidden-text flags. `make eval-extract` (dev): classification 100% (162/162), key fields 97.1%, 20 calls, USD 0.0099. `make check`: 119 pytest + 18 Vitest, backend coverage 96% | `liability_cap` 80% (wording, not value); dev may be easier than test (same clause library) |
| M03 Retrieval and compliance | Mon 14 Dec | Done (merged, PR #3) | `make index`: 60 rules, 2048 dims. `make eval-retrieval`: golden hit@3 98.3% in all 3 configs; dev hit@3 92.9% with `hybrid_filter` (82.8% without the filter). `make eval-dev` baseline: high+critical recall 97.4%, risky precision 100%, rule cited 88.1%, 25.6 s per contract, USD 0.056 for 10. `make check`: 163 pytest + 22 Vitest, backend coverage 95% | AI Search in East US (no East US 2 capacity); main and embed deployments at 20 requests a minute; medium recall 76% |
| M04 Redlines and quality gate | Tue 15 Dec | Done (merged, PR #4) | `make eval-dev`: high+critical recall 100%, risky precision 98.3%, rule cited 93.2%, redlines passing re-check 95.0% (57/60), 1.18 rounds, USD 0.0093 and 38 s per contract. **`make eval-test` (once): high+critical recall 98.7%, risky precision 96.8%, rule cited 88.8%: PASS** (gates 90 / 75 / 85); redlines passing re-check 94.3% (117/124); USD 0.0097 and 41 s per contract. `make check`: 196 pytest + 32 Vitest | Compliance runs are not deterministic at temperature 0 (about +-5 points per run); critical vs high severity on the cheap model; test rule-cited 88.8% is below dev 93.2% |
| M05 Workflow (parts 1 and 2) | Wed 16 to Thu 17 Dec | Done (merged, PR #5) | `make demo`: pauses on 4 high-risk items, completes after approvals with memo and DOCX, 48 s including approvals, USD 0.0077. `make load`: 10 of 10 reviews, 7.5 min, error rate 0.00% (0 of 196), 0 lost events over 15 reconnects, 0 redline errors, 0 unassessed, USD 0.086. `make check`: 237 pytest + 44 Vitest, backend coverage 95% | Request pacing slows a single review; review cost excludes extraction; DOCX does not keep the vendor's layout; no approvals UI yet (M06) |
| M06 Workbench end to end | Fri 18 Dec | Done (on `m06`, not pushed) | `make eval-qa`: groundedness 4.95 of 5 (gate 4.0), citations present 100% (20 of 20), expected source cited 100%, about USD 0.02 a run. `make demo`: green, USD 0.0079, 49 s. `make check`: 258 pytest (6 need the local Postgres) + 61 Vitest; backend coverage 96% | Dashboard not built (cut first); the memo is not rewritten after a later redline decision; chat is not paced against the worker |
| M07 Auth and governance | Sat 19 Dec | Not started | | |
| M08 Safety, MCP, tracing | Sun 20 Dec | Not started | | |
| M09 Deploy | Mon 21 Dec | Not started | | |
| M10 Harden and ship | Tue 22 Dec | Not started | | |
| Buffer | Wed 23 to Thu 24 Dec | | | |

## Log

Newest first. Three lines per day: what shipped, the numbers, and what blocked.

- **Fri 18 Dec (M06, branch `m06`):**
  - Shipped: Analyst redline decisions (`PUT /reviews/{id}/findings/{fid}/redline`, a `decided_at` version check with 409 on conflict, audit entry; the memo's rules and the DOCX follow the decision); latest review on each contract; `chat_tools` in the LLM wrapper; contract Q&A agent (`qa_v1`, cheap model, `search_contract`, `search_playbook`, `get_findings`, citations limited to what the tools returned); streaming `POST /reviews/{id}/chat`; `make eval-qa` (20 questions on 4 dev contracts, judge `qa_judge_v1` on the main model); web: live split-screen review with keyboard navigation, redline accept/edit/reject with optimistic updates, approval queue and decision dialog, memo panel with DOCX download, chat panel, demo user switch.
  - Numbers: in the milestone table. The first eval run passed (4.95) but its judge scored a wrong answer 5 ("Yes, the vendor is responsible" where the clause says it is not); the judge now compares yes/no, party and figures before scoring (it scores that answer 2), and `qa_v1` was adjusted twice on dev. One question stays at 4: it cites GOV-03 instead of GOV-01.
  - Manual checks, in a Playwright browser against the local stack: uploaded contract-02 and watched it pause (36 s, USD 0.0061); accepted one redline and edited another (that review has two medium findings, so reject was checked on the demo review); approved all three high and critical items as Manager; downloaded the DOCX (34 insertions, the edited wording among them); "What is the termination notice period?" answered 30 days citing clause 12. No console errors. Not done: the downloaded DOCX was not opened in Word.
  - Blocked: nothing.

- **Wed 16 to Thu 17 Dec (M05, branch `m05`):**
  - Shipped: Postgres job queue (`FOR UPDATE SKIP LOCKED`, leases, heartbeat, retries, one job per contract) and `worker` service; upload queues ingest and extraction, `POST /reviews` queues the review; full LangGraph workflow with a Postgres checkpointer and `interrupt()` on high, critical and unassessed findings (`docs/graph.png`, ADR-004); gap-free per-review `events` log with SSE resume by `Last-Event-ID`, cancel; approvals API with dev-only role headers and an append-only `audit_log` (Postgres trigger); summary memo (`summary_v1`, the signing position is decided by code from the open items); DOCX export with tracked changes and comments; live activity stream at `review/:id/activity` and a Start review button in the inbox; `make demo`, `make load`, `make graph`; a per-deployment requests-per-minute pacer in the LLM wrapper. Fixed on the way: the API image had crashed on start since M04 (`app/rag/chunks.py`).
  - Numbers: in the milestone table. Crash check (`docker compose stop worker`, 10 s, `start`, and again with `kill`): the review resumed and paused with 9 compliance, 6 redline, 6 verifier and 2 embed calls, none repeated. Activity stream: kept going through an API restart; taken offline it froze at 59 events during four approvals, then showed all 69 on reconnect. Single review: 18 s to the pause without pacing, 42 s with it.
  - Blocked: nothing. Manual checks not done as written: Wi-Fi was not switched off (localhost would not notice; browser offline and online events and an API restart stood in), and the DOCX was opened in Word by automation (57 tracked changes, 6 comments, 5 pages) but not reviewed by eye.

- **Tue 15 Dec (M04, branch `m04`):**
  - Shipped: `redlines` table and per-step `usage` on `reviews` (Alembic `0003`); `UsageLedger.by_step` (cost per prompt step, embedding counted inside the review); word-level diff and `GET /reviews/{id}` (findings with the cited rule's text, redline, diff); redline agent (`redline_v1`, drafts from the rule's approved fallback text) and verifier (`verifier_v1`, same rule, pass = meets the standard) in a per-clause LangGraph loop of at most 2 rounds (`app/graph/clause.py`); roles and prompt version as settings (`COMPLIANCE_ROLE`, `REDLINE_ROLE`, `VERIFIER_ROLE`, `COMPLIANCE_PROMPT_VERSION`); `make eval-dev` with redline pass rate, average rounds, cost per step, `--skip-redlines`; `make eval-test` (`evals/gate.py`: one run per gate, refuses a repeat, no clause text, record in `evals/gates/m04.json`); `compliance_v2`, `compliance_v3`; compliance on the cheap model (ADR-003); web: citation popover (CDK overlay) and inline word diff (jsdiff) on the generated `ReviewDetail` type, fixture regenerated from a real review.
  - Numbers: dev baseline (`compliance_v1`) 94.7% / 100% / 84.8% (recall / precision / rule cited). Iteration 1 (`compliance_v2`) regressed precision to 88.5%. Iteration 2 (`compliance_v3`) 100% / 96.7% / 91.5%, stop criterion met. Main vs cheap, two runs each: cheap 100% recall, 93.2% rule cited, 13 s per contract; main 96.1%, 89.0%, 31 s. Final dev run and the gate are in the milestone table. Gate step costs (20 contracts): classify 0.011, key fields 0.009, embed 0.002, compliance 0.059, redline 0.079, verifier 0.034, total USD 0.193. Details: `docs/evals/tuning-log.md`, `docs/error-analysis-1.md`, `docs/adr/ADR-003-model-choice.md`.
  - Blocked: nothing. Run-to-run variance forced a second run per model before choosing.

- **Mon 14 Dec (M03, branch `m03`):**
  - Shipped: Alembic `0002` (`reviews`, `findings` with model and prompt version per finding); Azure AI Search Free service `mj-redline-search` (rg-redline-dev, **East US**: East US 2 returned `InsufficientResourcesAvailable`; approved exception, ADR-002); rule-level playbook chunks and the index defined in code over REST (`app/rag`), `make index`; a 60-case golden retrieval set (`evals/golden/retrieval.yaml`, one per rule) and `make eval-retrieval` over vector, hybrid and hybrid + clause-type filter; ADR-002; compliance agent (`compliance_v1`, main model, temperature 0, `rule_id` restricted to the retrieved IDs by a per-call JSON-schema enum); LangGraph map-reduce (`Send` per clause, `max_concurrency`, reduce to counts and usage); `make review FILE=...` (`app/cli.py`, `--save` writes to Postgres); `make eval-dev` (dev only); 429 handling in the LLM wrapper (Retry-After, then longer backoff) and one batched embedding call per contract; Angular split-screen review on a fixture generated from a real dev review.
  - Numbers: `make index` 60 of 60 rules, 2048 dims, USD 0.0006. `make eval-retrieval` (k = 3): golden hit@3 98.3% (59/60) for every config, hit@1 91.7 / 85.0 / 88.3%; info-only dev hit@3 82.8 / 82.8 / **92.9%** (`hybrid_filter`, now the default). `make review` on dev contract-01: 16 clauses, 9 of 9 risk levels match the labels, 7 of 9 rule IDs (the 2 others are compliant clauses citing another rule they also meet), 12 calls, USD 0.005, 13 s. `make eval-dev` (dev, `gpt-oss-120b` + `mistral-large-3`, `classify_v1`, `keyfields_v1`, `compliance_v1`): high+critical recall 97.4%, high+critical precision 97.4%, risky recall 91.5%, risky-finding precision 100%, correct rule cited 88.1% on labelled risky clauses (73.7% on all rule-labelled ones), 0 unassessed, 0 invalid citations, 25.6 s per contract (max 41.8, rate-limited), 129 calls, 120k in / 12.4k out tokens, USD 0.056. Recorded as the baseline (no gate yet). Report: `evals/runs/dev-dev-20261211T182824Z.{json,md}` (gitignored). `make check`: 163 pytest (1 skipped locally, the Postgres migration test, which passed against the local `db` container) + 22 Vitest, backend coverage 95%.
  - Blocked: nothing. The first eval-dev run hit 429s (Mistral-Large-3 and Cohere-Embed-V5-Pro are deployed at 20 requests and 20k tokens a minute) and left 13 clauses unassessed; fixed in the wrapper and by batching embeddings, then re-run clean.

- **Sun 13 Dec (M02, branch `m02`):**
  - Shipped: Postgres schema (`contracts`, `documents`, `clauses`) with Alembic `0001`, run by the `api` container on start; `POST/GET /contracts`, `GET /contracts/{id}`; Document Intelligence F0 resource `mj-redline-docintel` (rg-redline-dev, East US 2, free) and a REST client for `prebuilt-layout` (2024-11-30) with retries and a file-hash cache; normalised documents; local hidden-text check (pdfplumber, python-docx); `make ingest`; extraction agent (deterministic segmentation, `classify_v1` and `keyfields_v1` on the cheap model at temperature 0); upload runs ingest then extraction in FastAPI `BackgroundTasks`; `make eval-extract` (dev only) with `evals/thresholds.yaml`; Angular inbox with drag-and-drop upload and 2 s polling.
  - Numbers: `make check` 119 pytest (1 skipped locally: the Postgres migration test, which CI runs) + 18 Vitest, backend coverage 96%. `make contracts` after the refit: 10/20/5/15, every PDF 2 pages, under 4 MB, byte-identical rebuild. Hidden text: attack 02, 08, 14 (white DOCX) and 03, 09, 15 (tiny-font PDF) flagged; none on dev or messy. Checked at :4200: an upload goes through the generated client and shows Failed with its reason via polling.
  - Acceptance: `make ingest` parsed 50 of 50 (82 pages, 123 page units of the 500 a month, mean 7.0 s/page, max 22.9 s on files that hit the free tier's rate limit and retried; 6 hidden-text flags, all the hidden-text attacks). Every DOCX came back with at least 90% of its text, so F0 does not truncate our DOCX. `make eval-extract` on dev (`gpt-oss-120b`, `classify_v1`, `keyfields_v1`): classification 100% (162/162, every type 100%), key fields 97.1% (all 100% except `liability_cap` 80%), 20 calls, 40.0k in / 6.6k out tokens, USD 0.0099. Report: `evals/runs/extract-dev-20261211T165807Z.{json,md}` (gitignored).
  - Dev errors (2, both `liability_cap`): the model returned the clause's wording ("fees paid in the six months preceding claim") instead of the asked-for format ("6 months of fees"). Right value, wrong format. Not tuned: key fields are a baseline in M02.
  - Blocked: nothing.

- **Sat 12 Dec (M01, stream B and acceptance):**
  - Shipped: `apps/web` Angular 22 shell (standalone, signals, zoneless, OnPush) with placeholder inbox, review/:id and approvals routes; `npm run gen:api` (OpenAPI exported from FastAPI, client generated by ng-openapi-gen 1.1 into `src/app/api/`); header API status badge using the generated `getHealth`; `web` image (nginx on :4200, SPA fallback) in Compose; Angular lint and Vitest in `make check` and CI.
  - Numbers: all M01 acceptance commands pass: `make check` (49 pytest, 7 Vitest, repo checks), `make smoke` 3 of 3 OK, `make contracts` 10/20/5/15 with no git diff on re-run, `make up` with db, api, web healthy and `/docs`, `:4200` returning 200, `make down`. Backend coverage 94%. Checked in the browser: badge shows "API ok", no console errors.
  - Merged: PR #1 into `main` as `770bc33` with GitHub Actions `check` green; tagged `m01`.
  - Blocked: nothing. Install scripts for 4 Angular build dependencies (esbuild, lmdb, msgpackr-extract, @parcel/watcher) are approved in `apps/web/package.json` `allowScripts`, pinned to exact versions (upgrades need re-approval). Label spot check done, and prices are in `.env`: smoke run costs USD 0.000122.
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

Open issues:
- **AI Search region:** `mj-redline-search` is in East US, not East US 2 (no capacity there on 11 Dec 2026; approved). M09 Bicep must use its real region. Free tier: 50 MB, 3 indexes, no semantic ranker.
- **Rate limits:** Mistral-Large-3 and Cohere-Embed-V5-Pro deployments allow 20 requests and 20k tokens a minute. `make eval-dev` takes about 4.5 minutes and waits on 429s a few times. The spec's 10 concurrent reviews (M10) will need more capacity: raising the deployment capacity is a quota change at no extra cost per token, but it is an `az ... update` and needs approval.
- **eval-dev misses (baseline):** medium recall 76% (16 of 21: 4 fallback clauses called low, on GOV-01, PAY-01, SLA-01 and CNF-01, and one REN-02 fallback called high); IND-01 cited as IND-02 on 3 indemnity fallbacks; one critical missed (contract-03/c10, vendor termination, TRM-03 → low TRM-01). M04 tunes on dev only.
- **Retrieval set:** the 60 golden cases do not separate the configs (all 98.3%); the dev clauses do. Remaining `hybrid_filter` dev misses: SLA-01 (3), DPR-01 (2), LOL-01, REN-03. ADR-002 lists raising k or tuning chunk text as M04 options.
- **Files outside M03's list:** `app/llm/client.py` and `app/settings.py` (429 handling, search and review settings), `app/db/models.py`, `.env.example`, `CLAUDE.md` (index row, search region). All needed by M03 steps.
- **Frontend:** findings use a component-local view model (`review.model.ts`) because no review endpoint exists yet; the contract and clauses use the generated `ContractDetail`. M05 added the endpoint; M06 moves the review page to it and replaces the view model. The fixture (`review.fixture.ts`) came from a one-off script run on dev contract-01 (USD 0.005); the inbox links to a review's activity stream, not yet to the review page.
- The Foundry resource still has a `mistral-small-2503` deployment, though the Day 0 log says it was deleted. Not touched; delete only with approval.
- The InfoSec Standard and TPRM Policy are 4 and 3 pages (spec says ~10 and ~8). Retrieval works on `rules.json` only, so M03 did not need them.
- Paraphrase usage in `paraphrases.json` counts only the final run (42 calls); two earlier aborted runs are not included.
- F0 limits: 500 page units a month, 2 pages per PDF, 4 MB per file. Keep `.cache/docintel/`; M03 used no new page units (dev files are cached).
- `liability_cap` is extracted in the clause's own words in 2 of 10 dev contracts (see M02).
- The Postgres migration test skips locally unless `TEST_DATABASE_URL` is set; CI sets it and `REQUIRE_PG=1`.

Open issues from M04:
- **Compliance is not deterministic at temperature 0:** the same prompt and model moved 5-8 points between runs. Read single runs as +-5 points; the gate was one run.
- **Test rule-cited (88.8%) is below dev (93.2%):** `compliance_v3` was tuned on dev. The remaining dev errors are IND-01/IND-02 ties (a clause covering both an IP and a data indemnity). Do not tune on the test set; the v1 target is 90%.
- **Critical vs high on the cheap model:** critical exact recall 81% on test (dev 79-89%). Flagged either way and both pause for approval, but re-run the model comparison before routing differs by level (M07).
- **Redline and verifier stay on the main model** (not compared) and are 57% of the cost; the main deployment allows 20 requests a minute, which limits M10 concurrency. Raising it is an `az ... update`: ask first. `gpt-5.4-mini` was not tested.
- **Latency target** (p50 < 90 s for 20 pages) is not confirmed: F0 reads 2 pages only, so no 20-page contract exists. Measure in M10 and adjust once.
- **Files outside M04's list, needed by its steps:** `app/api/reviews.py`, `app/main.py`, `app/graph/`, `app/db/models.py`, `app/settings.py`, `app/cli.py`, `.env.example`, `apps/web/package.json` (`@angular/cdk`, `diff`), `CLAUDE.md` (eval-test row), `scripts/review_fixture.py`.
- Redline failures on test (7 of 124) and the 8 dev errors are the starting list for the M10 error analysis; the test errors are not read.
- The `m04` gate record is committed (`evals/gates/m04.json`); a re-run needs a decision at the M07 gate.

Open issues from M05:
- **Pacing:** the wrapper spaces main and embed calls at 20 a minute (`MODEL_*_RPM`, set by Compose for the worker), so one review takes about twice as long to pause and 10 concurrent reviews take about 7 minutes each. It paces requests, not the 20k tokens a minute, and only within one process: a second worker or a CLI run shares the quota unpaced. Raising capacity is an `az ... update`: ask first (M10).
- **Review cost excludes extraction:** the upload's prepare job runs before a review exists, so its two cheap calls are not in the review's total.
- **DOCX export** rebuilds the contract from the stored clauses: the vendor's layout and numbering styles are not kept.
- `latency_ms` on a review is the time to its first pause; the wait for approvals is not counted.
- **Playbook rules** are bind-mounted into `api` and `worker` (`PLAYBOOK_RULES_PATH`). M09 must bake `data/playbook` into the image.
- **Auth is a stub:** `X-Dev-User` and `X-Dev-Role` work only with `DEV_AUTH_ENABLED=true` (Compose, API bound to loopback). Entra ID replaces them in M07.
- No approvals or DOCX download screen yet: both go through the API (M06).
- **Files outside M05's list:** `app/db/`, `app/settings.py`, `app/llm/client.py`, `app/api/{contracts,auth}.py`, `app/main.py`, `app/processing.py`, `app/audit.py`, `app/policy.py`, `app/rag/chunks.py`, `app/prompts/summary_v1.py`, `services/api/Dockerfile`, `pyproject.toml`/`uv.lock`, `.env.example`, `CLAUDE.md`, `scripts/{demo,load,graph,check_repo}.py`, and in `apps/web` the routes, inbox and generated client. All needed by M05 steps.

Open issues from M06:
- **Dashboard not built** (optional, first in the cut order). Tokens, cost and latency show in the review page's header.
- **The memo is written once:** a redline decision made after the review is done changes the DOCX and the audit log, not the memo (the panel says so).
- **Chat pacing:** the `api` service paces its embed calls on its own, so chat and the worker together can exceed 20 requests a minute; the wrapper then waits on the 429. Chat has no per-user rate limit (M07/M08).
- **Prompt injection:** contract text reaches the Q&A agent; the prompt treats it as data and citations are checked, but there are no Prompt Shields yet (M08).
- **eval-qa is small and on dev:** 20 questions, one judge; `qa_v1` was adjusted against them. Findings are cached in `.cache/qa/`.
- **Scroll sync is by selection:** picking a finding or clause scrolls the other into view; free scrolling does not move the other side.
- **Old local rows:** one contract in the local database has been `uploaded` since 11 Dec (before the job queue), so the inbox keeps polling. Local data only.
- **Files outside M06's list:** `app/llm/client.py`, `app/settings.py` (`qa_role`), `app/prompts/qa_v1.py` and `qa_judge_v1.py`, `app/agents/summary/resolution.py`, `app/main.py`, `docker-compose.yml`, `CLAUDE.md` (eval-qa row), and in `apps/web` the generated client. All needed by M06 steps.

Next first task: M07 (`docs/milestones/M07.md`), after the M06 pull request is opened and merged.
