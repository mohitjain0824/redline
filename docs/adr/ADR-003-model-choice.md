# ADR-003: Model per step (M04)

## Status

Accepted, 2026-12-11. Evidence: `docs/evals/tuning-log.md` (dev set only).

## Context

M04 asks which model runs each step, with real cost and latency. Compliance (the step with the most calls) ran on
the main model (`mistral-large-3`, 20 requests a minute) after M03. The cheap model (`gpt-oss-120b`, low reasoning
effort, 500 requests a minute) is the candidate. Redline and verifier are new in M04.

## Decision

| Step | Model | Prompt | Why |
| --- | --- | --- | --- |
| Classification, key fields | `gpt-oss-120b`, effort low (cheap) | `classify_v1`, `keyfields_v1` | M02: 100% / 97.1% on dev |
| Query embedding, playbook index | `cohere-embed-v5-pro` | n/a | M03 |
| **Compliance** | **`gpt-oss-120b`, effort low (cheap)** | `compliance_v3` | This ADR: as accurate as the main model, 2.3x faster, 1.8x cheaper, 25x the rate limit |
| Redline | `mistral-large-3` (main) | `redline_v1` | Drafts contract language; not compared (see below) |
| Verifier | `mistral-large-3` (main) | `verifier_v1` | Same |

Each step's model is a setting (`COMPLIANCE_ROLE`, `REDLINE_ROLE`, `VERIFIER_ROLE`), so changing it is a `.env`
edit. `COMPLIANCE_PROMPT_VERSION` selects the compliance prompt.

## Main vs cheap for compliance

Same prompt (`compliance_v3`), same retrieval, 10 dev contracts, compliance only, two runs each (temperature 0 is
not deterministic, so one run is not enough):

| | mistral-large-3 run 1 / run 2 | gpt-oss-120b run 1 / run 2 | mean main | mean cheap |
| --- | --- | --- | --- | --- |
| High+critical recall | 100% / 92.1% | 100% / 100% | 96.1% | 100% |
| Risky-finding precision | 96.7% / 94.9% | 98.3% / 95.0% | 95.8% | 96.7% |
| Rule cited | 91.5% / 86.4% | 96.6% / 89.8% | 89.0% | 93.2% |
| Medium recall | 95.2% / 95.2% | 100% / 90.5% | 95.2% | 95.2% |
| Critical recall (exact level) | 94.7% / 89.5% | 89.5% / 78.9% | 92.1% | 84.2% |
| Seconds per contract | 30.6 / 30.8 | 13.3 / 13.0 | 30.7 | 13.2 |
| USD per contract (extraction + embedding + compliance) | 0.0063 / 0.0063 | 0.0040 / 0.0041 | 0.0063 | 0.0041 |
| Compliance step only, USD per 10 contracts | 0.052 / 0.053 | 0.029 / 0.030 | 0.053 | 0.030 |
| Deployment rate limit (requests / minute) | 20 | 500 | | |

The cheap model matches or beats the main model on every headline metric except exact critical recall: it
sometimes calls a critical clause high (2 of 19 and 4 of 19 critical clauses in the two runs, against 1 and 2 for the main model). That error
keeps the clause flagged and on the Manager's approval path (high and critical both pause for approval); it
changes the badge, not the routing. Reasoning tokens are billed as completion tokens: the cheap model used 27k
completion tokens for 99 calls against 6k for the main model, and is still cheaper per token.

Trade-offs accepted:
- Critical-vs-high severity is the cheap model's weak point. If M07 makes critical items routed differently from
  high ones, re-run this comparison first.
- Redline and verifier stay on the main model: drafting legal text is the step where a weaker model costs most,
  and it was not compared. With compliance on the cheap model the redline and verifier calls are 57% of the
  per-contract cost (USD 0.0093 total, of which 0.0053 redline + verifier). Comparing them is open.
- `gpt-5.4-mini` (the M04 question in CLAUDE.md) was not tested: no new deployment was created.

## Cost and latency targets against real token counts

From the final dev run (162 clauses over 10 contracts, 2 pages each, 271 calls, 205k in / 45k out tokens):

- **Cost per review: USD 0.0093 per 16-clause contract** (extraction 0.0010, compliance 0.0029, redline 0.0036,
  verifier 0.0016, embedding 0.0001). Scaled linearly to a 20-page contract (about 160 clauses) it is about
  USD 0.09, under the spec's USD 0.25. **Target kept** (< USD 0.25).
- **Latency: 37.9 s mean per dev contract** with redlines (max 53.5 s), including waits on the main model's
  20-requests-a-minute limit. The spec's p50 < 90 s is for a 20-page contract; Document Intelligence F0 only reads 2
  pages, so no 20-page contract can be measured yet. A 160-clause review makes about 10x the compliance calls; at
  the review's concurrency of 4 on the cheap model (13 s per 16 clauses) that is about 130 s for compliance alone.
  **Target not confirmed:** raising `REVIEW_MAX_CONCURRENCY` for the cheap model is the lever, and redline calls on
  the main model need more than 20 requests a minute (quota change, needs approval). Measure in M10 with a
  multi-page file; adjust the target once, there, with real numbers.
- The 10-concurrent-reviews target (M10) is not reachable on the main deployment at 20 requests a minute.

## Consequences

- `COMPLIANCE_ROLE` defaults to `cheap` and `COMPLIANCE_PROMPT_VERSION` to `compliance_v3`.
- The compliance, redline and verifier prompt versions are recorded on every finding and redline.
- Adding the gate run: the same configuration runs once on the test set (`make eval-test`).

## Addendum (M07, Sat 19 Dec): the verifier moves to the cheap model

The M07 gate needs the whole eval suite in under 15 minutes. With redline and verifier both on
`mistral-large-3`, the suite makes about 450 main-model calls, and that deployment allows 20 requests a
minute (Global Standard quota 20 of 20, so capacity cannot be raised): at least 22 minutes. The verifier
judges a drafted clause against one rule, which is closer to compliance (already on the cheap model) than to
drafting.

One dev run each (`make eval-dev`, 10 contracts):

| | verifier on main (M04 final) | verifier on cheap (M07) |
| --- | --- | --- |
| Redlines passing the re-check | 95.0% (57/60) | 94.8% (55/58) |
| Average rounds | 1.18 | 1.12 |
| High+critical recall / risky precision / rule cited | 100% / 98.3% / 93.2% | 100% / 100% / 91.5% |
| USD per contract | 0.0093 | 0.0080 |

Decision: `VERIFIER_ROLE=cheap` is the default. The redline drafter stays on the main model. The run-to-run
noise noted above (about 5 points) is larger than the differences here. A more lenient verifier would
raise the pass rate; it did not.

## Addendum (M10): a fallback model

`MODEL_FALLBACK` answers a `main` chat call (redline drafting, memo) that still fails with a 429, a 5xx or a timeout after its retries. The deployed default is the cheap model, so no new deployment is needed. The finding records the model that actually answered, priced with the fallback's own prices. A bad request (400, content filter) never falls back, and embeddings never do, because another model's vectors are not comparable. Quality on the fallback has not been measured: it is there to finish a review, not to match the main model.
