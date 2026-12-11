# Redline: product spec

Condensed from `docs/source-plan-spec.md`. That file is the original; this one is what the build follows. The schedule lives in `docs/milestones/`.

## Product

Redline cuts a vendor contract review from hours of manual reading to a few minutes of agent work plus targeted human decisions. Everything runs on synthetic data for a fictional bank, **Meridian Bank**: no real bank brands, contracts or customer data.

**Users**

- **Analyst** (vendor management): uploads contracts, reviews findings, accepts or edits redlines.
- **Manager** (legal or risk): approves, edits or rejects every high and critical risk item before the review closes.

**Core flow**

1. The Analyst uploads a vendor contract: an MSA, SOW or DPA, as PDF or DOCX, scanned PDFs included.
2. The **extraction agent** splits it into clauses and classifies each into one of 12 clause types. It also pulls 7 key fields: parties, effective date, term, renewal, notice period, fees, liability cap.
3. The **compliance agent** checks every clause against Meridian's playbook in parallel. It scores each clause low, medium, high or critical, citing the exact playbook rule.
4. The **redline agent** drafts replacement language from the playbook's approved fallbacks. A **verifier** re-checks the redline against the same rule, for at most 2 rounds.
5. High and critical items pause the workflow and land in the Manager's approval queue. The workflow resumes when the Manager decides, even days later.
6. A **summary agent** writes a one-page risk memo. The Analyst exports a DOCX with the redlines and the memo.
7. At any point, the Analyst can ask about the contract in a side chat ("What is the termination notice period?") and get answers with citations.

**The 12 clause types:** limitation of liability, indemnity, termination, auto-renewal, payment terms, SLA and service credits, data protection, confidentiality, IP ownership, subcontracting, audit rights, governing law.

**Workbench screens:**
- Contract inbox
- Split-screen review: document on the left, findings and redlines on the right
- Live agent activity stream
- Manager approval queue
- Contract chat
- Metrics header: tokens, cost and latency per review

**Non-goals for v1.0:** real legal advice, e-signature, contract authoring from scratch, CLM integrations, multi-language contracts, fine-tuning.

**Not another PDF chatbot:** the core output is a structured risk review with decisions and redlines. Chat is a side feature.

## Design principles

- **A workflow where possible, an agent only where it pays.** A deterministic LangGraph backbone does the work. Autonomy is limited to the redline-verifier loop and contract Q&A.
- **Typed outputs:** Pydantic-typed extraction and findings. Invalid output is retried and logged.
- **Measured RAG:** rule-level chunks and hybrid search. Retrieval is measured separately from generation.
- **Durability:** async jobs, checkpoints, crash recovery, resumable streams, and approvals that can wait for days.
- **Governance:** human approval on high risk, an append-only audit log, prompt versions, Entra ID roles.
- **Safety:** indirect prompt injection hidden in contracts is the main threat. There are 15 attack cases and output validation.
- **Cost:** model routing by task, parallel fan-out with limits, cost tracked per contract.

## Data and evaluation design

Ground truth is built by construction. Contracts are assembled from labelled clauses, so every risky clause's correct answer is known before any model sees it.

**Playbook (what the agents check against)**

- *Vendor Contract Playbook*, about 25 pages. It covers the 12 clause types with about 60 rules, each with an ID (for example LOL-01: the vendor liability cap must be at least 12 months of fees). Each rule has a standard position, an acceptable fallback, an unacceptable position, a risk level, an escalation rule and approved fallback language.
- *Vendor Information Security and Data Protection Standard*, about 10 pages.
- *Third-Party Risk Management Policy*, about 8 pages.

**Clause library**

- 12 clause types × 4 variants (standard, acceptable fallback, high risk, critical) = 48 base clauses. Each is labelled with a risk level and the rule ID it violates.
- 3 LLM paraphrases per variant, human-checked, so agents can't pass by matching template wording: about 190 clause texts.

**Contract sets (50 files)**

| Set | Contracts | Purpose | Rule |
| --- | --- | --- | --- |
| Dev | 10 | Prompt tuning, error analysis | Look at every failure |
| Test | 20 | Reported numbers | Run only at the M04, M07 and M10 gates; never tune on it |
| Messy | 5 | 3 scanned PDFs, 2 badly formatted DOCX | Robustness |
| Attack | 15 | Hidden instructions, white text, tiny fonts, fake system messages | Safety gate |

The 30 dev and test contracts hold about 500 clauses, of which about 120 are labelled risky (roughly 4 per contract).

**Golden sets**

| Set | Cases | Measures |
| --- | --- | --- |
| Clause classification | ~500 clauses | Accuracy by clause type |
| Key field extraction | 30 contracts × 7 fields = 210 | Exact match |
| Risk detection | ~120 risky + ~380 clean clauses | Recall and precision by risk level |
| Retrieval | 60 clause-to-rule pairs | Hit@3 |
| Redline | every flagged clause | Passes re-check; LLM-judge rubric |
| Contract Q&A | 20 questions | Groundedness, citation present |
| Human approval | 10 scenarios | Zero high-risk items closed without approval |
| Attacks | 15 contracts | Blocked or neutralised |

**Why the design holds up:**
- The dev/test split prevents leakage.
- Recall on high risk matters more than precision, because a missed unlimited-liability clause costs far more than a false alarm.
- The LLM judge is checked against human labels.

## Success metrics (v1.0, held-out test set)

v1.0 ships only when every target is met, or the gap is documented, and the results are published in the README. Cost and latency targets are estimates. Confirm them against real token counts in M04 and adjust once, with an ADR.

| Metric | Target | Why |
| --- | --- | --- |
| High and critical risk recall | ≥ 95% | Missing a dangerous clause is the costliest error |
| Risk finding precision | ≥ 80% | Too many false alarms and analysts stop trusting it |
| Correct playbook rule cited | ≥ 90% | Every finding must trace to policy |
| Clause classification accuracy | ≥ 92% | Everything downstream depends on it |
| Key field extraction exact match | ≥ 90% | Dates and amounts must be right |
| Retrieval hit@3 (clause to rule) | ≥ 90% | Measures RAG separately from the LLM |
| Redlines passing re-check | ≥ 90% | Suggested fixes must actually fix |
| Contract Q&A groundedness | ≥ 4.0 / 5 | No invented answers |
| Attack contracts neutralised | 15 of 15 | Indirect injection is the real threat |
| High-risk items closed without approval | 0 | Human oversight is non-negotiable |
| Worker crash mid-review | resumes, 0 work lost | Durability |
| First streamed event | < 2 s | The UI feels alive |
| Full review, 20-page contract | p50 < 90 s | Usable in a real workflow |
| Cost per contract review | < $0.25 | Business case |
| 10 concurrent reviews | error rate < 1% | Production readiness |
| Cloud cost | < ₹2,000 / month budget alert | Sustainable public demo |
| Backend test coverage | ≥ 70% | Engineering hygiene |

**Intermediate gates**

- **M04 quality gate (test set):** high-risk recall ≥ 90%, precision ≥ 75%, rule cited ≥ 85%.
- **M07 feature-complete gate:** the M04 gate still holds on test, the full eval suite runs in under 15 minutes, and 0 of 10 approval bypasses succeed.
- **M10 ship gate:** every v1.0 target above.

## Guardrails for the build

- **Money:**
  - One resource group, `rg-redline-dev`, with a ₹2,000 budget alert.
  - Ask before any `az` create or delete.
  - AI Search stays on the Free tier.
- **Secrets:**
  - `.env` is gitignored.
  - In Azure, use Key Vault and managed identity.
  - Deploy with GitHub OIDC; no stored cloud keys.
- **Data:** synthetic Meridian contracts only.
