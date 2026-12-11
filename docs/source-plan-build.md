# Fast build with Claude Code (active plan)

## TL;DR

Redline gets built on the Azure stack in **11 build days plus 2 buffer days**, on your existing Pro plan in the Claude Code desktop app, one session at a time. Working 9 to 12 hours a day from Sat 12 Dec, weekend included, v1.0 ships Tue 22 Dec, with Wed 23 and Thu 24 as buffer.

- **Product, architecture, stack and success metrics:** unchanged; they live in the Azure plan tab, which is the spec Claude Code builds from.
- **What makes it fast on one session:** a spec pack in the repo (CLAUDE.md + 10 milestone files with acceptance tests), Plan mode once per milestone, Accept edits for the build, and evals that tell Claude Code when it's done.
- **The real limit is Pro usage, not code:** Pro limits reset every 5 hours, so each day runs on 2 usage windows. You do Azure work, testing and review while Claude works or the limit resets.
- **Your job each day (9 to 12 hrs):** kick off the milestone, approve the plan, unblock Azure access, run the demo, check the numbers, merge.
- **Cost:** Azure about ₹0 to ₹5,000 on a new free account; Claude stays on your existing Pro plan.
- **Not in scope now:** teaching, videos, the free stack. Learning comes after v1.

## How the build runs

Claude Code is fast when it always knows three things: what to build, how to check it, and when to stop. The repo carries all three, so every session starts with full context and you never re-explain.

**The spec pack (generated on Day 0, lives in the repo)**

| File | Holds |
| --- | --- |
| `CLAUDE.md` | Product summary, fixed stack, repo layout, commands (`make up`, `make check`, `make eval`), coding rules, definition of done |
| `docs/spec.md` | The Azure plan tab: product, flows, clause types, metrics |
| `docs/architecture.md` | Both diagrams as text, component responsibilities, data model |
| `docs/milestones/M01.md` to `M10.md` | Goal, scope, files to touch, acceptance tests, out of scope |
| `docs/progress.md` | What's done, numbers, open issues; Claude Code updates it at the end of every milestone |

**Daily loop**

1. **Window 1, morning:** open a new session on the `redline` folder, set the permission mode to **Plan**, paste prompt 2 for the day's milestone, read the plan and correct scope. Then switch to **Accept edits** and let it build.
2. **While Claude works or the limit resets:** run the app and `make eval-dev` yourself in the terminal pane (Ctrl+\`), do Azure portal work, and review changes in the diff view.
3. **Window 2, afternoon to evening:** finish the milestone, fix what you found, run `/code-review`, open the PR.
4. **Merge and log (30 min):** merge, paste prompt 5, tag the milestone (`m01`, `m02`, and so on).

**Making Pro usage last**

- One session at a time, a fresh session per milestone. Long conversations use up the limit faster.
- Build with Sonnet. Switch to Opus only to plan a milestone or fix a bug Sonnet can't.
- Run tests, evals, `make up` and Azure CLI commands yourself in the terminal pane; ask Claude only to fix what fails.
- Point Claude at files with @ (for example `@docs/milestones/M03.md`) instead of pasting content.
- Keep Claude chat use light on build days; chat and Claude Code share one limit.
- When you hit the limit, use the wait for verification and Azure work.

**Your role vs Claude Code's**

| You | Claude Code |
| --- | --- |
| Decide scope, approve plans, accept or reject milestones | Write all code, tests, Bicep, CI, docs, ADR drafts |
| Own the Azure account, quotas, logins, costs | Run `az` and Bicep inside the Redline resource group only |
| Spot-check corpus labels and demo quality | Generate the playbook, clause library, contracts, eval sets |
| Record the demo video | Write the demo script and README |

## Day 0: setup (today, Fri 11 Dec)

Day 0 removes every blocker Claude Code can't clear itself: accounts, quotas, logins. Finish it today so Saturday starts with code.

**Things only you can do**

- [ ] Create the Azure free account (needs a credit or debit card and phone). Set a budget alert at ₹2,000 with email alerts at 50%, 80%, 100%.
- [ ] Create resource group `rg-redline-dev` in one region that offers your Foundry models (check model availability before choosing the region).
- [ ] Create a Foundry project and deploy 1 primary model + 1 mini model + 1 embedding model. If quota blocks a deployment, request it now; approvals can take days.
- [ ] Install locally: Git, Docker Desktop, Node LTS, Python 3.12 + uv, Azure CLI, GitHub CLI, and the Claude desktop app (sign in with your Pro account, open the Code tab). Run `az login` and `gh auth login`.
- [ ] Create a public GitHub repo `redline` with one initial commit (worktrees need at least one commit).
- [ ] Export three tabs of this doc as Markdown into the repo's `docs` folder: Redline spec (Azure) as `source-plan-spec.md`, Fast build as `source-plan-build.md`, Daily playbook as `source-plan-playbook.md`.

**Then Claude Code does the rest of Day 0**

- [ ] Ask Claude Code to add MCP servers to \`.mcp.json\` at the repo root: Azure MCP Server (Azure resources), Microsoft Learn docs MCP (current Azure docs), Playwright MCP (drives the browser for UI checks).
- [ ] Generate the spec pack from `docs/source-plan.md` (prompt 1 below).
- [ ] Set up project permissions in `.claude/settings.json`: allow `make`, `uv`, `npm`, `docker compose`, `git`, `gh`, `az` read commands; ask before `az ... create/delete` and `git push`.
- [ ] Add a hook that runs the linter after each file edit, and `.worktreeinclude` so `.env` copies into every worktree.
- [ ] Smoke test: a script calls each Foundry deployment and prints a structured answer.

**Day 0 is done when:** the smoke test passes, the spec pack is committed, and you have read the 10 milestone files and agree with them.

## Day-by-day build

Ten milestones over eleven build days, one per day (M05 takes two). One session works through each milestone in the order listed: backend first, then AI and data, then frontend, so each layer sits on a working one below it. Targets come from Success metrics in the Azure plan tab.

| When | Milestone | Build in this order (one session) | Done when |
| --- | --- | --- | --- |
| Sat 12 Dec | M01 Foundation and corpus | 1. FastAPI skeleton, Docker Compose (Postgres), Makefile, CI, `make check` 2. Meridian playbook (3 docs, \~60 rules), clause library, contract generator with ground truth 3. Angular shell (standalone, signals, zoneless) and OpenAPI client generation | `make up` runs; CI green; 50 contracts + labels exist; you spot-check 20 clauses |
| Sun 13 Dec | M02 Ingestion and extraction | 1. Document Intelligence ingestion into a normalised document model; hidden-text check 2. Extraction agent with structured outputs; eval runner 3. Contract inbox and upload UI against a stub | 50 of 50 files parsed; classification at least 85% on dev |
| Mon 14 Dec | M03 Retrieval and compliance | 1. AI Search index (Free tier), rule-level chunks, hybrid + clause-type filters; 60-case retrieval eval 2. Compliance agent with LangGraph map-reduce; CLI review 3. Split-screen review on fixture data | Hit@3 at least 85%; dev recall and precision recorded |
| Tue 15 Dec | M04 Redlines and quality loop | 1. Redline agent + verifier 2. Prompt tuning against dev, max 4 rounds 3. Primary vs mini model comparison; cost per contract 4. Findings pane, citation popovers, word-level diff component | **Quality gate** on test: high-risk recall at least 90%, precision at least 75%, rule cited at least 85% |
| Wed 16 Dec | M05 Workflow, part 1 | Full LangGraph graph with risk routing and interrupt; Postgres checkpointer; Postgres job queue and worker | A review runs via the API and pauses on high risk; a worker killed mid-review resumes |
| Thu 17 Dec | M05 Workflow, part 2 | SSE with Last-Event-ID; approvals API; audit log; summary agent; DOCX export; live activity stream in the UI | 10 concurrent reviews; 0 lost events in 5 reconnects |
| Fri 18 Dec | M06 Workbench end to end | Wire the whole UI live: upload, stream, review, accept/edit/reject, approval queue, memo, export; contract Q&A agent + 20-case groundedness eval | A full review completes in the UI; groundedness at least 4.0 |
| Sat 19 Dec | M07 Auth and governance | Entra ID app registration with Analyst and Manager roles (scripted with `az`, you consent); JWT and role checks; MSAL login; Manager-only approvals; bypass tests; 3 Playwright e2e flows | **Feature-complete gate:** 0 of 10 bypasses succeed; 3 e2e flows green |
| Sun 20 Dec | M08 Safety, MCP, tracing | Prompt Shields on input and document text; citation validation; Presidio; rate limits; 15 attack contracts; MCP server with 3 tools; OpenTelemetry to App Insights; metrics header in the UI | At least 14 of 15 attacks neutralised; one review is one trace; MCP tools callable |
| Mon 21 Dec | M09 Deploy | Bicep: Container Apps (api, worker, mcp), Static Web Apps, Postgres B1ms, AI Search Free, Doc Intelligence, Content Safety, Key Vault, App Insights, managed identity; GitHub Actions with OIDC; eval CI gate; demo accounts | Public URL works for both roles; deploy under 10 min; 0 secrets in repo |
| Tue 22 Dec | M10 Harden and ship | k6 load test, retries, 429 handling, fallback model, caching, scale to zero; UI polish and accessibility; final test-set eval report; README, diagrams, 6 ADRs, responsible AI note, demo script | **Ship gate:** every Success metric met or the gap documented; you record the 4-min demo; tag v1.0 |
| Wed 23 to Thu 24 Dec | Buffer | Fix any metric or gate that slipped |  |

**If a gate fails:** stop new features, spend the next morning on the failure with Claude Code (error analysis first, then fixes), and push later work into the buffer.

## Prompts to paste into Claude Code

Five prompts cover the whole build. Replace the bracketed parts; everything else stays the same every day.

**1. Day 0: generate the spec pack (plan mode)**

```text
Read docs/source-plan-spec.md (product spec, Azure stack), docs/source-plan-build.md (execution plan, milestones, prompts) and docs/source-plan-playbook.md (daily steps and checks).

Fixed decisions:
- Azure region East US 2, resource group rg-redline-dev, Foundry project mj-redline.
- Models today: mistral-large-3 (main), mistral-small-2503 (cheap), cohere-embed-v5-pro (embeddings). GPT quota is pending; later these switch to gpt-5.4, gpt-5.4-mini and text-embedding-3-large.
- Read the endpoint, key and deployment names from .env only. Never hardcode a model name. Call every model through one client wrapper on the Foundry project's endpoint, so switching models is a .env change (plus a re-index when the embedding model changes).
- Python 3.12 + uv + FastAPI + LangGraph; Angular latest; Postgres in Docker locally.

Create, without writing any app code:
- CLAUDE.md: product summary, fixed decisions, repo layout, coding rules, definition of done (acceptance tests pass + make check green + docs/progress.md updated).
- Makefile targets every milestone must keep working: up, down, check, smoke, demo, review FILE=..., eval-extract, eval-retrieval, eval-dev, eval-test, eval-attacks, e2e. Stub the ones not built yet so they print "not built yet".
- docs/spec.md and docs/architecture.md from the spec file.
- docs/milestones/M01.md to M10.md from the day-by-day table: goal, build order (backend, then AI and data, then frontend), files, acceptance tests as runnable make commands, out of scope.
- docs/progress.md, .claude/settings.json permissions (allow make, uv, npm, docker compose, git, gh, read-only az; ask before az create/delete and git push), a lint hook after edits, .gitignore with .env, and .env.example.
- make smoke: calls each deployment, checks that JSON-schema structured output works on the main and cheap models, prints OK per model.

Show me the plan first.
```

**2. Each milestone: start the session**

```text
Read CLAUDE.md, @docs/progress.md and @docs/milestones/[M0X].md.
Plan the milestone as small steps in this order: backend (stream A), then AI and data (stream C), then frontend (stream B). Give each step a test.
After I approve: implement step by step, run make check and the milestone's acceptance tests, fix until green, update docs/progress.md with the numbers, and commit after each step.
Ask me before creating or deleting any Azure resource. Work only in resource group rg-redline-dev.
```

In the desktop app: Code tab, new session, Local environment, the `redline` folder, permission mode **Plan**. After you approve the plan, switch to **Accept edits**.

**3. M04: quality loop (stream C)**

```text
Run make eval-dev. Do error analysis by clause type and failure mode. Propose the top 3 fixes and apply them one at a time, re-running make eval-dev after each. Log prompt version vs recall, precision, cost per contract in docs/evals/tuning-log.md.
Stop when dev high-risk recall is at least 95% and precision at least 80%, or after 4 iterations. Never read or tune on the test set. Then run make eval-test once and report the numbers.
```

**4. Before merging: review**

```text
Run /code-review, then check this branch against @docs/milestones/[M0X].md for: missing acceptance tests, scope creep, security problems, secrets in code. Report findings, then fix the ones you confirm.
```

**5. End of day**

```text
Update docs/progress.md: what shipped, the numbers, open issues, and tomorrow's first task. Tag the merge commit [m0X] and push.
```

## Guardrails and cost

Speed with an agent is safe only if it can't spend money or break things outside the project. These rules go into CLAUDE.md and settings on Day 0.

**Guardrails**

- **Money:** one resource group, `rg-redline-dev`; budget alert at ₹2,000; Claude Code asks before any `az ... create` or `delete`. Use AI Search Free tier; Basic only if you decide the semantic ranker is worth \~₹6,500/month.
- **Secrets:** `.env` stays gitignored; Key Vault and managed identity in Azure; GitHub OIDC for deploys, no stored cloud keys. The review prompt checks every PR for secrets.
- **Data:** synthetic Meridian contracts only. No real contracts in any model call.
- **Permissions:** Use Plan, then Accept edits. Keep command approvals on, and don't use Auto mode for anything that touches Azure.
- **Quality:** a milestone is accepted only when its acceptance tests pass. Test-set evals run only at the three gates (M04, M07, M10).

**Cost**

| Item | Estimate |
| --- | --- |
| Azure, new free account, build period | ₹0 to ₹5,000, mostly Foundry tokens; the first-month $200 credit likely covers it |
| Azure after launch (demo kept running) | \~₹500 to ₹1,500 / month in tokens; Postgres free for 12 months |
| Claude | Your existing Pro plan, no upgrade. If a day's limit runs out early, move that day's remaining work into the buffer |

## Risks and cut order

The build will slip on Azure access and eval quality, not on code. Clear those early and protect the gates.

| Risk | Early signal | Fallback |
| --- | --- | --- |
| Pro limit runs out before the milestone is done | Limit warning in the first window | Do verification and Azure work during the reset; finish in window 2; if still short, take a buffer day |
| Foundry quota or model not available in your region | Deployment fails on Day 0 | Request quota now; pick another region; start with whatever mini model you get |
| Quality gate fails on Tue 15 Dec | Test recall under 90% | Spend Wednesday morning on error analysis; use the primary model for the compliance step; push Q&A to the buffer |
| Claude Code drifts from the spec | Changes outside the milestone's files | Stop it, point it back to the milestone file, keep milestones small |
| Entra ID setup friction | Admin consent or app registration errors on Sat 19 Dec | Ship with a demo login (two seeded users) and add Entra ID in the buffer |
| You can't defend code you didn't write | Any technical interview | After v1.0, spend 3 to 4 days with Claude Code walking you through the repo, using the Interview question bank tab, before you interview |

**Cut order if time runs short (cut from the top):**

1. Dashboard and Lighthouse polish
2. k6 load test, reduced to a smoke test
3. Contract Q&A chat (keep the MCP server)
4. DOCX export, reduced to a PDF memo
5. Entra ID, replaced by demo login

**Never cut:** corpus with ground truth, compliance with citations, redline + verifier, human approval with audit log, durable jobs and resumable streams, injection defences, the eval gate, public deployment.
