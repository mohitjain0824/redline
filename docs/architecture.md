# Redline: architecture

Condensed from `docs/source-plan-spec.md`. Both diagrams are kept as text so every session can read them.

## System architecture

The API never runs a review itself. It queues a job in Postgres, and a worker runs the LangGraph workflow, checkpointing every step. A crash or a days-long approval wait loses nothing. The UI streams progress from the event log, so a dropped connection resumes from the last event it saw.

```text
                    Entra ID (Analyst, Manager app roles)
                              |  MSAL login, JWT
                              v
+--------------------+  REST + SSE   +-----------------------------+
| Angular workbench  | ------------> | FastAPI  (services/api)     |
| apps/web           | <------------ | upload, reviews, SSE,       |
| (Static Web Apps)  |  events with  | approvals, chat, audit      |
+--------------------+  Last-Event-ID+-----------------------------+
                                        |  enqueue job   ^ read events, findings
                                        v                |
                     +-------------------------------------------------+
                     | PostgreSQL 16                                    |
                     | contracts, documents, clauses, findings,         |
                     | redlines, decisions, jobs, events, audit_log,     |
                     | LangGraph checkpoints                            |
                     +-------------------------------------------------+
                                        ^  SELECT ... FOR UPDATE SKIP LOCKED
                                        |  checkpoints, events
                     +-------------------------------------------------+
                     | Worker  (same codebase, app/jobs + app/graph)    |
                     | runs the LangGraph review workflow               |
                     +-------------------------------------------------+
                        |            |              |              |
                        v            v              v              v
              Document Intelligence  AI Search    Foundry models   Content Safety
              (layout, OCR)          (hybrid,     (main, cheap,    (Prompt Shields)
                                     playbook     embed) via the
                                     rules)       one LLM wrapper

+--------------------+                    OpenTelemetry from api, worker, mcp
| MCP server         |  review_contract,  ---> Application Insights
| services/mcp       |  get_findings,         (one trace per review)
| (streamable HTTP)  |  search_playbook
+--------------------+
```

Hosting: Azure Container Apps (`api`, `worker`, `mcp`), Static Web Apps (`web`), Postgres Flexible Server B1ms, AI Search Free, Key Vault with managed identity, ACR. Delivery is Bicep plus GitHub Actions with OIDC.

## Agent workflow

The workflow is a fixed graph. Each clause's risk level decides its path. Agent autonomy is limited to the redline-verifier loop and the contract Q&A chat.

```text
upload
  |
  v
ingest ---------------- Document Intelligence layout -> normalised document
  |                     hidden-text check, Prompt Shields on document text
  v
extract --------------- segment clauses, classify (12 types), 7 key fields   [cheap model]
  |
  v
fan-out (Send, one branch per clause, concurrency limit)
  |
  +--> retrieve rules (AI Search hybrid + clause-type filter)
  |      |
  |      v
  |    assess compliance -> finding {risk, rule_id, rationale}             [main model]
  |      |    (finding must cite a retrieved rule)
  |      v
  |    route by risk
  |      |-- low ----------------------> done
  |      |-- medium -------------------> redline -> verify (<= 2 rounds) -> Analyst decides
  |      '-- high / critical ----------> redline -> verify (<= 2 rounds)
  |                                         |
  |                                         v
  |                                  interrupt(): Manager approval queue
  |                                  approve / edit / reject -> resume (can wait days)
  v
reduce (all clauses resolved)
  |
  v
summary memo -> DOCX export (redlines + memo)                                    [main model]

side channel: contract Q&A agent (tools: search_contract, search_playbook, get_findings)  [cheap model]
```

Every high or critical clause stops at a LangGraph `interrupt()` until a Manager decides. The summary runs only after every flagged clause is resolved.

## Components

| Component | Responsibility |
| --- | --- |
| `app/ingest` | Document Intelligence layout to a normalised document (sections, paragraphs, page numbers); hidden-text detection (white text, tiny fonts) |
| `app/agents/extraction` | Clause segmentation, classification, key fields; Pydantic output |
| `app/rag` | Rule-level playbook chunks with metadata (rule ID, clause type, risk, fallback text); index build (`make index`); hybrid retrieval with filters |
| `app/agents/compliance` | Typed finding per clause with risk level and cited rule ID |
| `app/agents/redline`, `verifier` | Replacement text from approved fallbacks; re-check against the same rule |
| `app/agents/summary` | One-page risk memo |
| `app/agents/qa` | Tool-calling Q&A over the contract, playbook and findings, with citations |
| `app/graph` | LangGraph state, nodes, routing, Send fan-out, interrupt, Postgres checkpointer |
| `app/jobs` | Postgres job queue (SKIP LOCKED), worker loop, idempotent steps, cancel |
| `app/guardrails` | Prompt Shields, citation validation, Presidio PII redaction in logs, rate limits |
| `app/llm` | The one client wrapper: `.env` config, retries with backoff and jitter, 429 handling, fallback model, token and cost accounting |
| `app/observability` | OpenTelemetry spans for API, worker, graph nodes, LLM calls (model, tokens, cost) |
| `services/mcp` | FastMCP server exposing `review_contract`, `get_findings`, `search_playbook` |
| `apps/web` | Inbox, split-screen review, activity stream, approval queue, chat, metrics header |

## Data model (outline)

| Table | Holds |
| --- | --- |
| `contracts` | Uploaded file, type (MSA/SOW/DPA), status, uploader |
| `documents` | Normalised document JSON: sections, paragraphs, pages, hidden-text flags |
| `clauses` | Text span, page, clause type, key fields per contract |
| `reviews` | One run of the workflow over a contract; status, totals (tokens, cost, latency) |
| `findings` | Clause, risk level, cited rule ID, rationale, model and prompt version |
| `redlines` | Proposed text, verifier result, rounds, Analyst decision |
| `approvals` | Manager decision on high/critical items: approve, edit, reject, comment |
| `jobs` | Queue rows: state, attempts, lease, payload |
| `events` | Append-only per-review event stream; SSE id = event id |
| `audit_log` | Append-only: user, role, action, target, model, prompt version, time |
| LangGraph checkpoint tables | Managed by the Postgres checkpointer |

## Tech stack

| Layer | Choice | Why |
| --- | --- | --- |
| Frontend | Angular (latest), standalone, signals, zoneless | The workbench is the showpiece |
| Frontend libs | Angular CDK (virtual scroll, overlays), jsdiff, ECharts | Large streams, inline diffs, metrics |
| Auth | Microsoft Entra ID, MSAL Angular, app roles Analyst and Manager | Enterprise RBAC and governance |
| Backend API | Python 3.12, FastAPI, Pydantic v2, uv | Async and SSE |
| Orchestration | LangGraph | Graphs, map-reduce (Send), checkpoints, `interrupt()` |
| Background work | Worker + Postgres job queue (SKIP LOCKED) | Long reviews survive restarts with no extra infrastructure |
| Models | Foundry: main + cheap chat models, one embedding model, through one OpenAI-compatible wrapper | Routing by task; model swap is a `.env` change |
| Retrieval | Azure AI Search, Free tier: hybrid (vector + keyword), clause-type filters | Measurable RAG |
| Document parsing | Azure AI Document Intelligence (layout) | Scanned PDFs, headings and tables |
| Database | PostgreSQL 16 (Docker locally, Flexible Server B1ms in Azure) | Everything in one place |
| Guardrails | Content Safety Prompt Shields, Presidio, hidden-text detection | Direct and indirect injection, PII-free logs |
| Export | python-docx | Redlined DOCX |
| Tool interop | MCP Python SDK (FastMCP), streamable HTTP | Tools usable from any MCP client |
| Evals | pytest + LLM judge through the same wrapper | Deterministic metrics plus groundedness |
| Observability | OpenTelemetry to Application Insights | One trace per review |
| Hosting | Container Apps (api, worker, mcp), Static Web Apps (web) | Scale to zero |
| Infra and delivery | Bicep, GitHub Actions with OIDC, ACR, Key Vault, managed identity | No secrets in the repo |
| Testing | pytest, Vitest, Playwright, k6 | Unit, e2e, load |
