# Redline

An agentic workbench that reviews vendor contracts for a fictional bank, **Meridian Bank**. It splits a contract into clauses, checks each against the bank's playbook with a cited rule, drafts compliant redlines that a second pass re-checks, and stops high and critical items until a Manager decides.

- **Live app:** https://delightful-cliff-0f8bc140f.6.azurestaticapps.net (demo sign-in; passwords are not published; the first review after idle time waits for a cold start)
- **Demo video:** _to be added_ (script: [docs/demo-script.md](docs/demo-script.md))
- **All data is synthetic.** Nothing here is legal advice.

## Results (v1.0, held-out test set)

20 contracts and 324 clauses that were never read or used for tuning. Full report: [docs/evals/report-v1.md](docs/evals/report-v1.md).

| Metric | Target | Result |
| --- | --- | --- |
| High and critical risk recall | ≥ 95% | 98.7% |
| Risk finding precision | ≥ 80% | 95.2% |
| Correct playbook rule cited | ≥ 90% | 92.8% |
| Clause classification accuracy | ≥ 92% | 99.7% |
| Key field exact match | ≥ 90% | 97.9% |
| Retrieval hit@3 (60 golden cases) | ≥ 90% | 98.3% |
| Redlines passing the re-check | ≥ 90% | 91.2% |
| Contract Q&A groundedness (20 dev questions) | ≥ 4.0 / 5 | 4.8 (19 of 20 cited) |
| Attack contracts neutralised (not held out) | 15 of 15 | 15 of 15 |
| High-risk items closed without approval | 0 | 0 |
| First streamed event | < 2 s | 0.53 s |
| 10 concurrent reviews | < 1% errors | 0.00% |
| Cost per contract | < USD 0.25 | USD 0.0093 |
| Backend test coverage | ≥ 70% | 95% |

**Known gaps.** The 90-second target for a 20-page contract is not measured (the free document parser reads 2 pages); a 2-page contract takes about 30 s alone and about 4 minutes when 10 run at once, limited by model quotas. A full month with nightly evals would cost about ₹2,500, over the ₹2,000 alert.

## Architecture

The API never runs a review itself. It queues a job in Postgres; a worker runs the workflow and checkpoints every step, so a crash or a days-long approval wait loses nothing. The browser streams progress from an event log and resumes from the last event it saw.

```mermaid
flowchart LR
    web[Angular workbench] -- REST and SSE --> api[FastAPI]
    mcp[MCP server] --> api
    api -- jobs, events, findings --> db[(PostgreSQL)]
    worker[Worker: LangGraph] -- claims jobs, checkpoints --> db
    worker --> di[Document Intelligence]
    worker --> search[AI Search: playbook rules]
    worker --> models[Foundry models]
    worker --> shields[Prompt Shields]
    api --> models
    api -. traces .-> insights[Application Insights]
    worker -. traces .-> insights
```

### Review workflow

![The LangGraph workflow](docs/graph.png)

Parsing, hidden-text and injection screening, extraction, then one branch per clause: retrieve rules, assess, and for risky clauses draft and re-check a redline (at most two rounds). High and critical items pause at `approval_gate`. A memo and a DOCX with tracked changes follow.

## Run it

You need Docker, `make`, [uv](https://docs.astral.sh/uv/), Node.js, and your own Azure resources: a Foundry resource with a main, a cheap and an embedding deployment, Document Intelligence and AI Search.

```sh
cp .env.example .env   # fill in the endpoints, keys and deployment names
make smoke             # each model answers
make index             # build the playbook index
make up                # http://localhost:4200, API docs at http://localhost:8000/docs
```

Local sign-in uses the two demo users, `arun` (Analyst) and `priya` (Manager), with the local-only passwords in `docker-compose.yml`. Sample contracts are in `data/contracts/dev/`. `make down` stops everything.

| Command | What it does |
| --- | --- |
| `make check` | Lint, unit tests, repo checks |
| `make demo` | One review end to end through the API and worker |
| `make e2e` | Three browser flows with accessibility checks |
| `make load` | 10 concurrent reviews (k6) and stream reconnect tests |
| `make eval-dev`, `make eval-attacks` | Quality and injection evals |

## Responsible AI

- **A person decides.** High and critical items cannot close without a Manager; the API enforces it and an append-only audit log records each decision with model and prompt version.
- **Traceable findings.** Every finding cites a playbook rule that was retrieved for that clause.
- **Contracts are untrusted input.** Hidden-text detection, Azure Prompt Shields and a second instruction screen keep flagged passages out of what the models read, and the reader is warned. Output is checked for leaked instructions. This is not a guarantee against every attack.
- **Privacy.** Only synthetic data. Personal data is redacted from logs; request URLs in traces are not, and the small redaction model misses some names.
- **Limits.** Results come from synthetic contracts built from a clause library, which is easier than real contracts. Do not use this to review a real agreement.

## More

[Product spec](docs/spec.md) · [Architecture](docs/architecture.md) · [Decisions](docs/adr/) · [Progress log](docs/progress.md) · [Tuning log](docs/evals/tuning-log.md)
