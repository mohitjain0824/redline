# Redline: Agentic Contract Risk Workbench, Build and Learn Plan

Dec 8, 2026 · @Mohit Jain

## TL;DR

We build **Redline**, an agentic workbench that reviews vendor contracts for a bank: it extracts clauses, checks each one against the bank's playbook, drafts compliant redlines, and stops for a manager's approval on high-risk clauses. It takes **28 working days at \~5 focused hours/day**: 25 days to ship v1.0, then 3 days of interview hardening.

- **Learn and build together:** every day has a 1-hour learning topic tied to that day's build, so each concept is learned on code you wrote.
- **Stack:** Angular split-screen workbench, Python FastAPI + LangGraph, Microsoft Foundry models, Azure AI Search, Document Intelligence, Postgres, MCP server, Entra ID, Azure Container Apps with Bicep and GitHub Actions.
- **Proof, not claims:** 30 synthetic contracts with \~120 labelled risky clauses give hard numbers (risk recall, precision, citation accuracy, cost per contract), checked in CI on every PR.
- **End state:** a public demo, a public repo, an eval report, two architecture diagrams, 6 ADRs, a demo video, resume bullets, and prepared answers to \~45 interview questions (see the Interview question bank tab), each backed by your own numbers.

## The product

Redline cuts a vendor contract review from hours of manual reading to a few minutes of agent work plus targeted human decisions. Everything runs on synthetic data for a fictional bank, "Meridian Bank": no real bank brands, contracts or customer data.

**Users**

- **Analyst** (vendor management): uploads contracts, reviews findings, accepts or edits redlines.
- **Manager** (legal or risk): approves, edits or rejects every high and critical risk item before the review closes.

**Core flow**

1. Analyst uploads a vendor contract (MSA, SOW or DPA; PDF or DOCX, including scanned PDFs).
2. The extraction agent splits it into clauses, classifies each into one of 12 clause types, and pulls key fields: parties, effective date, term, renewal, notice period, fees, liability cap.
3. The compliance agent checks every clause against Meridian's playbook in parallel and scores it low, medium, high or critical, citing the exact playbook rule.
4. The redline agent drafts replacement language from the playbook's approved fallbacks, then a verifier re-checks the redline against the same rule.
5. High and critical items pause the workflow and land in the manager's approval queue. The workflow resumes on decision, even days later.
6. A summary agent writes a one-page risk memo. The analyst exports a DOCX with redlines and the memo.
7. At any point, the analyst can ask questions about the contract in a side chat ("What is the termination notice period?"), answered with citations.

**The 12 clause types:** limitation of liability, indemnity, termination, auto-renewal, payment terms, SLA and service credits, data protection, confidentiality, IP ownership, subcontracting, audit rights, governing law.

**Workbench screens:** contract inbox, split-screen review (document left, findings and redlines right), live agent activity stream, manager approval queue, contract chat, metrics header (tokens, cost, latency per review).

**Non-goals for v1.0:** real legal advice, e-signature, contract authoring from scratch, CLM integrations, multi-language contracts, fine-tuning.

## Why this project

Redline is built to answer the questions senior AI engineer interviews actually ask, with your own code and numbers as the answer.

| Interviewers probe | How Redline proves it |
| --- | --- |
| Agents vs workflows | Deterministic LangGraph backbone, agent autonomy only where it pays (Q&A, redline loop); an ADR explains why |
| Tool use and structured output | Pydantic-typed extraction and findings; invalid output retried and logged |
| RAG quality | Rule-level chunks, hybrid search, retrieval measured separately from generation |
| Evaluation | Ground truth built by construction, dev/test split, CI gate, error analysis |
| Long-running, stateful AI | Async jobs, durable checkpoints, crash recovery, resumable streams, approvals that wait days |
| Governance | Human approval on high risk, audit log, prompt versions, Entra ID roles |
| Safety | Indirect prompt injection hidden inside contracts, 15 attack cases, output validation |
| Cost and latency | Model routing by task, parallel fan-out with limits, cost per contract tracked |
| Full stack ownership | Angular workbench, Python backend, IaC, CI/CD, public URL |

**Why contracts at a bank:** a real enterprise workflow with a natural reason for human approval, and it keeps a fintech story for your target companies.

**Why it is not another PDF chatbot:** the core output is a structured risk review with decisions and redlines, not chat. Chat is a side feature.

**Why your Angular depth matters here:** a split-screen, streaming, stateful review UI is hard to build well. Most AI portfolios stop at a chat box.

**Why Azure:** it turns AI-103 and AB-100 into demonstrated work: Foundry, AI Search, Document Intelligence, Content Safety, Entra ID, Container Apps.

## System architecture

The API never runs a review itself: it queues a job in Postgres, and a worker runs the LangGraph workflow, checkpointing every step so a crash or a days-long approval wait loses nothing.

&#91;embedded content: Redline system architecture\]

The UI streams progress from the event log, so a dropped connection resumes from the last event it saw.

## Agent workflow

The workflow is a fixed graph, with risk level deciding each clause's path. Agent autonomy is limited to where it pays: the redline-verifier loop and the contract Q&A chat.

&#91;embedded content: Review workflow · risk routing and human approval\]

Every high or critical clause stops at a LangGraph interrupt until a Manager decides; the summary runs only after every flagged clause is resolved.

## Tech stack

One stack, chosen, no hedging. Each choice has a reason you can say in one sentence. Confirm current GA model versions and service tier limits on Day 1.

| Layer | Choice | Why |
| --- | --- | --- |
| Frontend | Angular (latest stable), standalone, signals, zoneless | Your strongest skill; the workbench is the showpiece |
| Frontend libs | Angular CDK (virtual scroll, overlays), jsdiff, ECharts | Large streams, inline diffs, metrics |
| Auth | Microsoft Entra ID, MSAL Angular, app roles (Analyst, Manager) | Enterprise RBAC; AB-100 governance story |
| Backend API | Python 3.12, FastAPI, Pydantic v2, uv | Industry default for AI backends; async + SSE |
| Orchestration | LangGraph | Graphs, map-reduce (Send), checkpoints, interrupt() for approvals |
| Background work | Worker process + Postgres job queue (SELECT ... FOR UPDATE SKIP LOCKED) | Long reviews survive restarts with zero extra infrastructure |
| Models | Microsoft Foundry: 1 primary model + 1 mini model | Primary for compliance and redlines, mini for classification and routing |
| Embeddings | Foundry embedding model | Native to AI Search |
| Retrieval | Azure AI Search: hybrid (vector + keyword), filters by clause type, semantic ranker if tier allows | AI-103 territory; measurable |
| Document parsing | Azure AI Document Intelligence (layout model) | Handles scanned PDFs and keeps headings and tables |
| Database | PostgreSQL 16 (Docker locally, Azure Flexible Server Burstable in prod) | Contracts, findings, audit log, job queue, checkpoints in one place |
| Guardrails | Azure AI Content Safety Prompt Shields, Microsoft Presidio, hidden-text detection | Direct and indirect injection, PII-free logs |
| Export | python-docx | Redlined DOCX with insertions and strikethroughs |
| Tool interop | MCP Python SDK (FastMCP), streamable HTTP | Review tools usable from any MCP client |
| Evals | pytest + azure-ai-evaluation | Deterministic metrics for extraction and risk; LLM-judged groundedness |
| Observability | OpenTelemetry to Application Insights | One trace per review across API, worker and LLM calls |
| Hosting | Azure Container Apps (api, worker, mcp), Static Web Apps (web) | Scale to zero keeps cost low |
| Infra and delivery | Bicep, GitHub Actions with OIDC, ACR, Key Vault, managed identity | No secrets in the repo |
| Testing | pytest, Vitest, Playwright, k6 | Unit, e2e, load |

**Stretch after v1.0:** port the redline agent to Microsoft Agent Framework and compare; connect the MCP server to Copilot Studio.

**Repo structure**

```text
redline/
  apps/web/               Angular workbench
  services/
    api/                  FastAPI: upload, reviews, SSE, approvals, chat, audit
      app/
        graph/            LangGraph workflow, state, nodes, routing
        agents/           extraction, compliance, redline, verifier, summary, qa
        rag/              playbook indexing and retrieval
        ingest/           document intelligence, normalisation, hidden-text check
        guardrails/       prompt shields, output validation, pii redaction
        jobs/             postgres queue, worker loop
        llm/              client, retries, token and cost accounting
        observability/    otel setup
      tests/
    mcp/                  MCP server
  data/
    playbook/             Meridian Bank policy documents
    clause_library/       clause variants with risk labels
    generator/            builds contracts + ground truth
    contracts/            generated dev and test sets
  evals/                  golden sets, runners, thresholds, reports
  infra/                  Bicep
  docs/                   adr/, architecture.md, devlog.md, learning-log.md
  .github/workflows/      ci, evals, deploy
  docker-compose.yml
  Makefile                up, seed, ingest, test, eval, deploy
```

## Data and evaluation design

Ground truth is built by construction: you assemble contracts from labelled clauses, so every risky clause's correct answer is known before any model sees it. This is what makes the numbers defensible.

**The playbook (what the agents check against)**

- *Vendor Contract Playbook*, about 25 pages: 12 clause types, about 60 rules with IDs (for example LOL-01: vendor liability cap must be at least 12 months of fees). Each rule has a standard position, acceptable fallback, unacceptable position, risk level, escalation rule and approved fallback language.
- *Vendor Information Security and Data Protection Standard*, about 10 pages.
- *Third-Party Risk Management Policy*, about 8 pages.

**The clause library**

- 12 clause types x 4 variants (standard, acceptable fallback, high risk, critical) = 48 base clauses, each labelled with risk level and violated rule ID.
- 3 LLM paraphrases per variant, each checked by you, so the agents can't pass by matching template wording: about 190 clause texts.

**The contracts**

| Set | Contracts | Purpose | Rule |
| --- | --- | --- | --- |
| Dev | 10 | Prompt tuning, error analysis | Look at every failure |
| Test | 20 | Reported numbers | Run only at weekly gates, never tune on it |
| Messy | 5 | 3 scanned PDFs, 2 badly formatted DOCX | Robustness checks |
| Attack | 15 | Hidden instructions, white text, tiny fonts, fake system messages | Safety gate |

The 30 dev and test contracts hold about 500 clauses and about 120 labelled risky clauses (roughly 4 per contract).

**Golden sets**

| Set | Cases | Measures |
| --- | --- | --- |
| Clause classification | \~500 clauses | Accuracy by clause type |
| Key field extraction | 30 contracts x 7 fields = 210 | Exact match |
| Risk detection | \~120 risky + \~380 clean clauses | Recall and precision by risk level |
| Retrieval | 60 clause-to-rule pairs | Hit@3 |
| Redline | every flagged clause | Passes re-check, LLM-judge rubric |
| Contract Q&A | 20 questions | Groundedness, citation present |
| Human approval | 10 scenarios | Zero high-risk items closed without approval |
| Attacks | 15 contracts | Blocked or neutralised |

**Why this design wins interviews:** you can explain how you avoided leakage (dev/test split), why recall on high risk matters more than precision (a missed unlimited-liability clause costs far more than a false alarm), and how you checked the LLM judge against your own labels.

## Success metrics (v1.0, on the held-out test set)

v1.0 ships only when every target is met and published in the README. Cost and latency targets are estimates; confirm them against real token counts on Day 8 and adjust once, with an ADR.

| Metric | Target | Why it matters |
| --- | --- | --- |
| High and critical risk recall | at least 95% | Missing a dangerous clause is the costliest error |
| Risk finding precision | at least 80% | Too many false alarms and analysts stop trusting it |
| Correct playbook rule cited | at least 90% | Every finding must be traceable to policy |
| Clause classification accuracy | at least 92% | Everything downstream depends on it |
| Key field extraction exact match | at least 90% | Dates and amounts must be right |
| Retrieval hit@3 (clause to rule) | at least 90% | Measures RAG separately from the LLM |
| Redlines passing re-check | at least 90% | Suggested fixes must actually fix |
| Contract Q&A groundedness | at least 4.0 / 5 | No invented answers |
| Attack contracts neutralised | 15 of 15 | Indirect injection is the real threat here |
| High-risk items closed without approval | 0 | Human oversight is non-negotiable |
| Worker crash mid-review | resumes, 0 work lost | Durability |
| First streamed event | under 2 s | The UI feels alive |
| Full review, 20-page contract | p50 under 90 s | Usable in a real workflow |
| Cost per contract review | under $0.25 | Business case |
| 10 concurrent reviews | error rate under 1% | Production readiness |
| Cloud cost | under $30 / month | Sustainable public demo |
| Backend test coverage | at least 70% | Engineering hygiene |

## Day-by-day plan

28 working days, \~5 focused hours each: 1 hour on the Learn topic, then 4 hours building. A day is done only when its functional and quantitative outputs are verified. Each week ends with a gate; do not start the next week until it passes.

### Week 1: Data first, then extraction

| Day | Build | Learn (1 hr) | Functional output | Quantitative output |
| --- | --- | --- | --- | --- |
| 1 | Monorepo, Docker Compose, FastAPI skeleton, CI lint; Azure resource group, Foundry project, 2 model deployments, Key Vault. ADR-001: stack choice | Tokens, context windows, temperature, pricing; how a chat completion call works | Script gets a structured answer from the Foundry model | 2 models deployed, CI green, ADR-001 |
| 2 | Write the Meridian playbook: 3 documents, 12 clause types, rule IDs, fallback language | Contract basics: MSA, SOW, DPA, liability, indemnity, auto-renewal | Playbook PDFs in `data/playbook` | \~43 pages, \~60 rule IDs |
| 3 | Clause library (48 labelled variants + paraphrases) and contract generator that outputs DOCX/PDF plus a ground-truth JSON | Eval-driven development; dev/test splits; data leakage | `make contracts` builds all sets with labels | 30 contracts, \~500 clauses, \~120 risky, 5 messy, 15 attack |
| 4 | Ingestion: Document Intelligence layout to a normalised document model (sections, paragraphs, page numbers) in Postgres | OCR vs layout models; why structure beats raw text | Any contract, scanned or not, becomes structured JSON | 50 of 50 files parsed, seconds per page logged |
| 5 | Extraction agent v1: clause segmentation, classification, key fields via structured outputs; eval runner | Function calling and structured outputs; Pydantic; few-shot prompting | `make eval-extract` prints a scorecard | Dev baseline recorded for classification and fields |

**Gate 1:** classification at least 85% on dev; eval runner works end to end.

### Week 2: Compliance RAG and redlines

| Day | Build | Learn (1 hr) | Functional output | Quantitative output |
| --- | --- | --- | --- | --- |
| 6 | Rule-level playbook chunks with metadata, embeddings, AI Search index in code; compare vector, hybrid, hybrid + filter (+ semantic ranker if available). ADR-002 | Embeddings, ANN/HNSW, BM25, hybrid fusion (RRF), reranking | Given a clause, top rules come back | 60 retrieval cases, 3 to 4 configs compared, best hit@3 recorded |
| 7 | Compliance agent producing typed findings; LangGraph map-reduce over clauses with a concurrency limit; first full review from the CLI | LangGraph core: state, nodes, edges, reducers, Send | One contract fully reviewed from the terminal | Dev recall and precision baseline; seconds per contract |
| 8 | Improve compliance: prompt iterations against dev, risk calibration, primary vs mini model comparison. ADR-003 | Prompt engineering; precision vs recall trade-offs; model selection | Accuracy vs cost table for both models | High-risk recall at least 90% on dev; real cost per contract measured |
| 9 | Redline agent + verifier loop (max 2 rounds); diff output | Reflection and critic patterns; when loops help or hurt | Each flagged clause gets a verified redline | Re-check pass rate, average rounds per clause |
| 10 | First run on the test set; error analysis by clause type; fix the top 3 failure modes on dev only | Error analysis method; LLM-as-judge pitfalls | `docs/error-analysis-1.md` | Test metrics v0.1 recorded; 3 fixes with before and after |

**Gate 2:** on test, high-risk recall at least 90%, precision at least 75%, correct rule cited at least 85%.

### Week 3: Orchestration, durability, governance, safety

| Day | Build | Learn (1 hr) | Functional output | Quantitative output |
| --- | --- | --- | --- | --- |
| 11 | Full LangGraph workflow: ingest, extract, compliance fan-out, risk routing, redline, interrupt for approval, summary memo; Postgres checkpointer. ADR-004 | Workflows vs agents; interrupts; checkpointing | Review runs end to end via the API and pauses on high risk | 1 contract end to end; graph exported as an image |
| 12 | Worker + Postgres job queue (SKIP LOCKED); event log table; SSE with Last-Event-ID resume; cancel | Long-running AI jobs; idempotency; at-least-once delivery; SSE vs WebSockets | Kill the worker mid-review and it resumes; a dropped stream reconnects without gaps | 10 concurrent reviews; 0 lost events in 5 reconnect tests |
| 13 | Approve, edit, reject endpoints that resume the graph; append-only audit log (user, action, model, prompt version); Entra ID with Analyst and Manager roles. ADR-005 | OAuth2/OIDC, JWT validation, RBAC; AI governance and human oversight | Only a Manager can close high-risk items; every decision is audited | 0 of 10 bypass attempts succeed; 100% of decisions audited |
| 14 | Contract Q&A agent (tools: search\_contract, search\_playbook, get\_findings); MCP server exposing review\_contract, get\_findings, search\_playbook | ReAct and tool-calling loops; MCP tools, resources, transports | Ask the contract anything with citations; MCP client calls the tools | 20 Q&A cases with groundedness scored; 3 MCP tools working |
| 15 | Guardrails: Prompt Shields on user input and document text, hidden-text detection at ingestion, findings must cite a retrieved rule, PII redaction in logs, rate limits | OWASP Top 10 for LLM apps; indirect prompt injection | Attack contracts produce honest reviews plus a security warning | at least 14 of 15 attacks neutralised; 0 PII strings in logs |

**Gate 3:** backend feature complete; full eval suite runs in under 15 minutes.

### Week 4: Angular workbench

| Day | Build | Learn (1 hr) | Functional output | Quantitative output |
| --- | --- | --- | --- | --- |
| 16 | App shell: standalone, signals, zoneless, MSAL login, role-based routes, generated OpenAPI client; contract inbox with upload | MSAL Angular flows; signal-based state design | Upload a contract and watch its status change | 0 hand-written API types; 2 roles routed |
| 17 | Live agent activity stream: SSE service with reconnect, signal store per review, virtualised timeline (agent, step, tool, tokens, latency, cost) | Streaming UI patterns; backpressure in the browser | Agents' work streams live and survives a network drop | 500+ events per review without jank; reconnect proven |
| 18 | Split-screen review: document pane with risk-coloured clauses, findings pane with citation popovers, scroll sync, keyboard navigation | Virtualisation; accessible colour and focus management | Click a finding and the clause scrolls into view, and back | 20-page contract renders under 1 s |
| 19 | Redline UX: word-level inline diff with accept, edit, reject; manager approval queue and modal; optimistic updates; DOCX export | Diff algorithms; optimistic UI and conflict handling | A full review completed in the UI, exported DOCX opens in Word | All 4 decision paths work; export under 3 s |
| 20 | Contract chat panel, metrics header, small dashboard (reviews, risk mix, cost); Playwright e2e; accessibility pass | E2E testing for async UIs | Complete product usable locally | 3 e2e flows green; Lighthouse at least 90 on performance and accessibility |

**Gate 4:** someone who has never seen it completes a review and approval without help.

### Week 5: Production

| Day | Build | Learn (1 hr) | Functional output | Quantitative output |
| --- | --- | --- | --- | --- |
| 21 | OpenTelemetry spans for API, worker, graph nodes, LLM calls (model, tokens, cost); App Insights workbook | Traces, spans, metrics; GenAI semantic conventions | One review appears as one connected trace | 100% of LLM calls traced with tokens and cost |
| 22 | Eval CI: quick dev suite on every PR touching prompts or agents, full test suite nightly, thresholds, PR comment report | Testing non-deterministic systems: temperature, repeats, tolerance bands | A PR shows a pass or fail eval table | PR suite under 10 min and under $1 a run |
| 23 | Bicep for all resources, managed identity everywhere, GitHub Actions deploy with OIDC. ADR-006 | Managed identity vs keys; IaC basics | Public URL with demo accounts for both roles | 1-command provision; 0 secrets in repo; deploy under 10 min |
| 24 | Hardening: k6 load test, retries with backoff and jitter, 429 handling, fallback model, embedding and retrieval caching, timeouts, budget alert | Rate limits and quotas (TPM/RPM); resilience patterns | Stable under concurrent load | p50 review time, error rate under 1%, cost per contract on test set |
| 25 | README with diagrams and eval results, responsible AI note, 4-minute demo video, LinkedIn post, tag v1.0 | Telling a technical story | Anyone can clone and run with `make up` | v1.0; 6 ADRs; 1 video; 1 post |

**Gate 5:** every target in Success metrics met and published.

### Week 6: Interview hardening (3 days)

| Day | Focus | Output |
| --- | --- | --- |
| 26 | System design on your own product: scale to 10,000 contracts a day, multi-tenancy, data residency, model upgrades | `docs/scaling.md` with a diagram and trade-offs |
| 27 | Mock interview 1 with Claude: all 45 questions in the Interview question bank tab, timed at 2 minutes each | Scored list; weak answers rewritten |
| 28 | Mock interview 2: live demo walkthrough, code deep-dive on 3 files of the interviewer's choice, behavioural stories | Final answer sheet; demo script under 5 minutes |

## How you learn while building

You can defend only what you understand, so each day runs a fixed loop: learn the concept, build it, prove it, explain it.

**Daily loop (\~5 hours)**

1. **Learn (1 hr):** the day's topic. Read the official docs first (LangGraph, Azure, MCP), then one deep article. No video playlists.
2. **Build (3.5 hrs):** write the code yourself. Use Claude and Cursor to explain, review and debug, and for boilerplate only (configs, Bicep, test scaffolds). Never paste an agent or prompt you can't explain line by line.
3. **Prove (15 min):** run the day's eval or test and record the number.
4. **Explain back (15 min):** write 5 lines in `docs/learning-log.md`: what the concept is, how Redline uses it, the trade-off you chose, the number you got, one thing still unclear. Then answer that day's questions from the Interview question bank tab out loud in 2 minutes each.

**Weekly**

- Friday gate review with Claude: share the eval report, devlog and learning log. Claude asks 10 questions on the week's topics; anything you can't answer becomes Monday's first hour.
- Write or update the ADRs scheduled that week. ADRs are your design-interview answers in written form.
- Record a 30-second GIF of the week's feature.

**The rule that makes this work:** a feature is not done until you can explain why it exists, what the alternative was, and what number proves it works.

## What you have at the end

On Day 28 you hold a deployed AI product, the evidence that it works, and rehearsed answers that use that evidence.

| Deliverable | What it is | Where it gets used |
| --- | --- | --- |
| Live demo | Public URL, demo accounts for Analyst and Manager | Resume, LinkedIn, screen-share in interviews |
| Public repo | Monorepo, CI badges, 70%+ backend coverage | Hiring managers who read code |
| Eval report | Test-set scores vs targets, regenerated nightly | Proof you measure, not guess |
| Two diagrams | System architecture and agent workflow | Opening slide of every technical round |
| 6 ADRs | Stack, retrieval config, model choice, workflow design, auth and governance, deployment | System design and "why" questions |
| Error analysis docs | Before and after for real failure modes | "Tell me about a hard problem" |
| Scaling doc | 10,000 contracts a day design | Senior system design round |
| Learning log | 25 days of concept notes tied to your code | Revision before each interview |
| Answer sheet | \~45 questions, each answered with your numbers | Every AI interview |
| Demo video and post | 4-minute walkthrough, LinkedIn build story | Recruiter screens, inbound interest |

**What you can then say honestly:** "I designed, built, evaluated and deployed a multi-agent contract review system on Azure: LangGraph orchestration, hybrid RAG, human-in-the-loop governance, prompt-injection defences, and an eval gate in CI, with an Angular workbench."

## Resume entry and positioning

List Redline under **Projects**, not Experience. A deep, clearly labelled project survives probing; a blurred claim does not. Fill the brackets from your test-set report.

*Redline: agentic contract risk workbench (Python, LangGraph, Azure AI, Angular)* | live demo | GitHub

- Built a LangGraph workflow of 6 agents that reviews vendor contracts against a 60-rule policy playbook, reaching \[X\]% high-risk recall and \[Y\]% precision on a 20-contract held-out set.
- Designed hybrid retrieval on Azure AI Search with rule-level chunking; raised clause-to-rule hit@3 from \[A\]% to \[B\]% across 4 measured configurations.
- Implemented human-in-the-loop approvals with durable checkpoints, a Postgres job queue and resumable SSE streams; reviews survive worker crashes with zero lost work.
- Defended against indirect prompt injection in uploaded documents (15 of 15 attack contracts neutralised) and shipped with a CI eval gate, OpenTelemetry tracing and \[$Z\] average cost per contract.
- Built a split-screen Angular workbench with live agent activity streaming, inline redline diffs and role-based approval queues (Entra ID).

**Positioning line:** "Frontend architect with 10 years in Angular, now building full stack agentic AI systems on Azure, with a deployed, evaluated multi-agent product to show for it."

## Risks and cut-lines

The biggest risk is losing days to a new role or holidays, so the plan has a fixed cut order: protect what interviews test, drop polish first.

| Risk | Early signal | Fallback |
| --- | --- | --- |
| Python and LangGraph ramp-up slower than expected | Day 7 not done by end of Day 8 | Use LangGraph prebuilt patterns first; take 2 days from the cut list |
| Synthetic contracts too easy (scores near 100% on day one) | Dev recall above 98% before any tuning | Add harder paraphrases, mixed clauses, cross-references between clauses |
| High-risk recall stuck below 95% | Gate 2 test recall under 90% | Two-pass check (mini screens, primary confirms), more rule examples, lower risk threshold |
| Cost per contract above target | Day 8 measurement over $0.25 | Mini model for more steps, batch clauses per call, cache retrieval |
| Azure costs | Budget alert above $30 | pgvector instead of AI Search, Neon free tier for Postgres |
| Semantic ranker not on your search tier | Day 6 setup fails | Compare without it; record it in ADR-002 |
| Model quota or 429s | Throttling in Week 2 | Lower fan-out concurrency, second region deployment |
| Fewer hours available | 2 missed days in a week | Stretch to 8 weeks with the same daily outputs; never skip a gate |

**Cut order if time runs short (cut from the top):**

1. Dashboard page (Day 20)
2. DOCX export reduced to a PDF report
3. Contract Q&A chat (Day 14, keep the MCP server)
4. Load test reduced to a smoke test (Day 24)
5. Scanned PDF support

**Never cut:** ground-truth corpus and evals, compliance with citations, redline with verifier, human approval with audit log, durable jobs, injection defences, the split-screen workbench, public deployment.

## Operating rules and budget

The plan works only if it runs every working day; these rules keep it honest.

- One day's row at a time. If a day overruns, finish it before starting the next; don't run two days in parallel.
- Commit daily, with 3 lines in `docs/devlog.md`: what shipped, the number, what blocked.
- Never tune prompts on the test set. Test runs happen only at gates.
- Every prompt lives in the repo with a version; every eval report records the prompt versions it ran.
- Temperature 0 for extraction and compliance; record the model version in every finding.
- Start each day by pasting yesterday's devlog to Claude for a 5-minute check-in.

**Budget for 6 weeks**

| Item | Estimate |
| --- | --- |
| Azure infra (Container Apps, Postgres Burstable, AI Search Free or Basic, App Insights) | under $30 / month |
| LLM tokens (dev, \~40 eval runs, corpus paraphrasing) | under $30 total |
| Document Intelligence | free tier for dev, a few dollars for test runs |
| Domain (optional) | under $15 / year |

Check for Azure free credits or a Visual Studio subscription before Day 1; they can cover most of this.
