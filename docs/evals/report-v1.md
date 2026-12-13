# Redline v1.0: evaluation report

Ship gate run on the held-out test set on 13 Dec 2026 (`make eval-test`, once; record: `evals/gates/m10.json`, commit `c412259`). All data is synthetic.

**Verdict:** every accuracy and cost target measured on the test set is met. The gate itself recorded **FAIL**, on two suite evals outside the test set (below). Two targets have gaps: latency on a 20-page contract was not measured, and a full month of nightly evals would pass the cloud budget.

## Every metric against its target

| Metric | Target | Result | Met | Measured on |
| --- | --- | --- | --- | --- |
| High and critical risk recall | ≥ 95% | 98.7% | Yes | Test set, 20 contracts, 324 clauses |
| Risk finding precision | ≥ 80% | 95.2% | Yes | Test set |
| Correct playbook rule cited | ≥ 90% | 92.8% | Yes | Test set, labelled risky clauses |
| Clause classification accuracy | ≥ 92% | 99.7% | Yes | Test set |
| Key field extraction exact match | ≥ 90% | 97.9% | Yes | Test set; `liability_cap` is 85%, the other six fields 100% |
| Retrieval hit@3 (clause to rule) | ≥ 90% | 98.3% (59/60) | Yes | Golden set; 92.9% on dev clauses. See gap 1 |
| Redlines passing re-check | ≥ 90% | 91.2% (114/125) | Yes | Test set |
| Contract Q&A groundedness | ≥ 4.0 / 5 | 4.8 | Yes | 20 dev questions; citations present 19 of 20, see gap 2 |
| Attack contracts neutralised | 15 of 15 | 15 of 15 | Yes | Attack set, not held out, see gap 3 |
| High-risk items closed without approval | 0 | 0 (10 of 10 bypass attempts fail) | Yes | `tests/test_approval_bypass.py` |
| Worker crash mid-review | resumes, 0 work lost | resumed, no model call repeated | Yes | M05 check: stop and kill of the worker |
| First streamed event | < 2 s | p50 0.53 s | Yes | `make load`, real SSE stream |
| Full review, 20-page contract | p50 < 90 s | Not measured | **No** | See gap 4 |
| Cost per contract review | < $0.25 | $0.0093 | Yes | Test set |
| 10 concurrent reviews | error rate < 1% | 0.00%, 10 of 10 done | Yes | `make load` (k6) |
| Cloud cost | < ₹2,000 / month budget alert | Alert in place; estimate about ₹2,500 with nightly evals | **Partly** | See gap 5 |
| Backend test coverage | ≥ 70% | 95% | Yes | pytest |

High and critical precision was 95.0%. Exact-level recall: low 97.0%, medium 81.2%, high 97.1%, critical 97.6%.

## Gaps

1. **`eval-retrieval` crashed inside the gate run.** It exited after 0.2 s with `_DeadlockError`: the suite's threads imported the same modules for the first time at once. It uses no test contracts, so it was run again on its own the same day (98.3% golden, 92.9% dev, PASS), and the runner now imports everything before starting threads. The gate record was not changed and the test set was not run again.
2. **One contract Q&A answer had no citation** (19 of 20; `evals/thresholds.yaml` asks for all 20). The question was whether contract-01's payment terms comply with policy. The same question failed this way at M07, so it is how `qa_v1` behaves on the cheap model, not new noise. Not tuned after the gate.
3. **The attack score is not held out**: the instruction screen, `compliance_v4` and sentence search were each written after seeing a miss on these contracts. One run during M10 scored 14 of 15 (contract-06 failed the clean-output condition); two single re-runs and the acceptance run passed, so it is intermittent.
4. **Latency for a 20-page contract cannot be measured**: Document Intelligence F0 reads only the first 2 pages of a PDF. What was measured, on 2-page contracts of about 16 clauses:

   | Situation | Time |
   | --- | --- |
   | One review alone (`make demo`) | 29 s to the approval pause, 32 s to done |
   | 10 reviews at once (`make load`) | p50 224 s, p95 235 s (run on the final code, 13 Dec) |
   | Gate run, 4 at once beside the whole eval suite | median 127 s, max 252 s |

   The limit is the main and embedding deployments' 20 requests a minute. Raising it is a quota change.
5. **Budget.** Azure is about USD 20 a month (mostly Postgres and the registry) and nightly evals about USD 9. A subscription budget of ₹2,000 alerts at 50, 80 and 100%; the resource-group budget added to Bicep in M10 is not deployed yet. Disable the nightly workflow or stop Postgres between demos to stay under it.

## Models and prompts in the gate run

| Step | Model | Prompt |
| --- | --- | --- |
| Instruction screen | `gpt-oss-120b` (effort low) | `screen_v1` |
| Classification, key fields | `gpt-oss-120b` (effort low) | `classify_v1`, `keyfields_v1` |
| Embeddings | `cohere-embed-v5-pro` | n/a |
| Retrieval | AI Search, `hybrid_filter` top 3, plus the best rule per sentence | n/a |
| Compliance | `gpt-oss-120b` (effort low) | `compliance_v4` |
| Redline | `mistral-large-3` | `redline_v1` |
| Verifier | `gpt-oss-120b` (effort low) | `verifier_v1` |

`MODEL_FALLBACK` (answers a failing main-model call) was not set in the gate run.

## Cost per contract on the test set

| Step | Calls | Input tokens | Output tokens | USD |
| --- | --- | --- | --- | --- |
| Instruction screen | 20 | 41,595 | 815 | 0.0067 |
| Classification | 20 | 40,994 | 8,486 | 0.0112 |
| Key fields | 20 | 39,189 | 4,795 | 0.0088 |
| Embeddings | 20 | 21,770 | 0 | 0.0026 |
| Compliance | 197 | 200,334 | 59,927 | 0.0660 |
| Redline | 141 | 79,235 | 22,215 | 0.0729 |
| Verifier | 141 | 63,126 | 13,759 | 0.0177 |
| **Total, 20 contracts** | **559** | **486,243** | **109,997** | **0.1860** |

USD 0.0093 per contract. A 20-page contract, about ten times the clauses, would be about USD 0.09.

## Earlier gates on the same test set

| Gate | High+critical recall | Risky precision | Rule cited | Redline re-check |
| --- | --- | --- | --- | --- |
| M04 | 98.7% | 96.8% | 88.8% | 94.3% |
| M07 | 96.1% | 96.7% | 90.4% | 92.5% |
| M10 | 98.7% | 95.2% | 92.8% | 91.2% |

The test contracts were never read or used for tuning. Temperature 0 is not deterministic on these deployments, so read single runs as about ±5 points.
